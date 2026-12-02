"""Chess twin: a move-prediction network personalised to one player.

Three parts:

1. **Base network** (ml/repcoach_ml/policy.py, ONNX, shared): given a position and a rating, a score
   for every move: how likely a human of that rating is to play it.
2. **Personal layer** (learned per player): one weight per move trait (see twin_features: captures,
   checks, retreats, which piece moves in which phase...) added to the network's scores, fine-tuned
   on the player's own moves. Positive weight = the player picks such moves more often than a typical
   player of their rating in the same positions. Few weights, so it generalises and reads as style.
3. **Opening memory**: positions the player has reached before remember the moves they chose; the
   prediction leans on that memory more the more often they've been there (n / (n + 2)).

Honest evaluation: the player's newest 15% of games are held out; we report how often the generic
network and the twin each predict the move the player actually chose. The stored twin is then refit
on all games.

(An earlier version fine-tuned a 0.5M-number linear layer on the network's position summary; on real
Lichess players it gained only about one point of accuracy, so it was replaced by this design, which
gained 3 to 6 points on the same players.)
"""

from __future__ import annotations

import io
import json
import logging
import math
import queue
import threading
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import chess
import chess.engine
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Move, Player, TwinModel
from . import blunder, twin_check
from .peer import encode_board, encode_rating
from .twin_features import N_TRAITS, TRAITS, move_features, phase

log = logging.getLogger(__name__)

HOLDOUT = 0.15
MIN_POSITIONS = 200
MAX_POSITIONS = 20_000  # about 600 games
EPOCHS = 40
LR = 0.05
L2 = 1e-2
MEMORY_K = 2.0  # memory weight = n / (n + K) after n visits


BUNDLED = Path(__file__).resolve().parents[2] / "models" / "policy-v2" / "policy.onnx"


def policy_path() -> str | None:
    """CHESSAPP_POLICY_PATH if set ("" turns the twin off); otherwise the network bundled with the API."""
    if settings.policy_path is not None:
        return settings.policy_path or None
    return str(BUNDLED) if BUNDLED.exists() else None


def policy_available() -> bool:
    path = policy_path()
    if not path or not Path(path).exists():
        return False
    try:
        import onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


@lru_cache(maxsize=2)
def _session(path: str):
    import onnxruntime as ort

    return ort.InferenceSession(path, providers=["CPUExecutionProvider"])


def base_name() -> str:
    return Path(policy_path() or "none").parent.name or "policy"


def move_index(move: chess.Move, turn: bool) -> int:
    f, t = move.from_square, move.to_square
    if turn == chess.BLACK:
        f, t = chess.square_mirror(f), chess.square_mirror(t)
    return f * 64 + t


def position_id(board: chess.Board) -> str:
    """Placement and side to move: the opening memory's key (transpositions share it)."""
    return f"{board.board_fen()} {'w' if board.turn else 'b'}"


def _forward(boards: list[chess.Board], rating: float) -> list[np.ndarray]:
    """Base network scores of each board's legal moves. The full 4096 scores per board would take 16 KB each, which
    adds up to gigabytes over a few thousand games, so only the legal ones are kept."""
    sess = _session(policy_path())
    out = []
    r = encode_rating(rating)
    for i in range(0, len(boards), 1024):
        chunk = boards[i : i + 1024]
        planes = np.stack([encode_board(b) for b in chunk]).astype(np.float32)
        (logits,) = sess.run(["logits"], {"planes": planes, "rating": np.repeat(r[None, :], len(chunk), axis=0)})
        out += [row[[move_index(m, b.turn) for m in b.legal_moves]] for b, row in zip(chunk, logits, strict=True)]
    return out


@dataclass
class _Data:
    base: np.ndarray  # (n, L) base scores of each legal move, -inf padding
    feats: np.ndarray  # (n, L, traits)
    target: np.ndarray  # (n,) column of the move played
    moves: list[list[chess.Move]]
    keys: list[str]
    game_ids: list[int] = field(default_factory=list)
    plies: list[int] = field(default_factory=list)
    fens: list[str] = field(default_factory=list)
    sans: list[str] = field(default_factory=list)


def _pack(boards: list[chess.Board], played: list[chess.Move | None], logits: list[np.ndarray]) -> _Data:
    moves = [list(b.legal_moves) for b in boards]
    width = max(len(m) for m in moves)
    n = len(boards)
    base = np.full((n, width), -np.inf, dtype=np.float32)
    feats = np.zeros((n, width, N_TRAITS), dtype=np.float32)
    target = np.zeros(n, dtype=np.int64)
    for i, (b, ms) in enumerate(zip(boards, moves, strict=True)):
        ph = phase(b)
        base[i, : len(ms)] = logits[i]
        for j, m in enumerate(ms):
            feats[i, j] = move_features(b, m, ph)
        if played[i] is not None:
            target[i] = ms.index(played[i])
    return _Data(base, feats, target, moves, [position_id(b) for b in boards])


def _softmax(z: np.ndarray) -> np.ndarray:
    z = z - z.max(axis=-1, keepdims=True)
    p = np.exp(z)
    return p / p.sum(axis=-1, keepdims=True)


def _layer_probs(d: _Data, w: np.ndarray | None, rows: np.ndarray) -> np.ndarray:
    z = d.base[rows]
    if w is not None:
        z = z + d.feats[rows] @ w
    return _softmax(z)


def _memory(d: _Data, rows: np.ndarray) -> dict[str, Counter]:
    book: dict[str, Counter] = defaultdict(Counter)
    for i in rows:
        book[d.keys[i]][d.moves[i][d.target[i]].uci()] += 1
    return book


def _blend(p: np.ndarray, d: _Data, rows: np.ndarray, book: dict[str, Counter] | None) -> np.ndarray:
    if not book:
        return p
    p = p.copy()
    for j, i in enumerate(rows):
        c = book.get(d.keys[i])
        if not c:
            continue
        n = sum(c.values())
        lam = n / (n + MEMORY_K)
        mem = np.array([c.get(m.uci(), 0) for m in d.moves[i]], dtype=np.float64) / n
        k = len(d.moves[i])
        p[j, :k] = (1 - lam) * p[j, :k] + lam * mem
    return p


def _fit(d: _Data, rows: np.ndarray, epochs: int = EPOCHS, seed: int = 0) -> tuple[np.ndarray, list[float]]:
    """Adam on softmax cross-entropy over legal moves; L2 keeps the weights near the typical player."""
    rng = np.random.default_rng(seed)
    w = np.zeros(N_TRAITS, dtype=np.float32)
    m, v = np.zeros_like(w), np.zeros_like(w)
    t = 0
    losses = []
    for _ in range(epochs):
        rows = rng.permutation(rows)
        total = 0.0
        for s in range(0, len(rows), 512):
            r = rows[s : s + 512]
            p = _layer_probs(d, w, r)
            total += float(-np.log(p[np.arange(len(r)), d.target[r]] + 1e-9).sum())
            g = p
            g[np.arange(len(r)), d.target[r]] -= 1
            gw = np.einsum("nl,nlk->k", g, d.feats[r]) / len(r) + L2 * w
            t += 1
            m = 0.9 * m + 0.1 * gw
            v = 0.999 * v + 0.001 * gw * gw
            w -= LR * (m / (1 - 0.9**t)) / (np.sqrt(v / (1 - 0.999**t)) + 1e-8)
        losses.append(round(total / len(rows), 4))
    return w, losses


def _top1(p: np.ndarray, d: _Data, rows: np.ndarray) -> float:
    return float((p.argmax(axis=1) == d.target[rows]).mean()) if len(rows) else 0.0


def player_rating(session: Session, player: Player) -> int:
    r = session.scalars(
        select(Game.player_rating).where(Game.player_id == player.id, Game.player_rating.is_not(None)).order_by(Game.played_at.desc()).limit(20)
    ).all()
    return int(np.median(r)) if r else 1500


# ------------------------------------------------------------------------------------------ training
_status: dict[int, dict] = {}
_train_lock = threading.Lock()
_lock = threading.Lock()


def status(player: Player) -> dict:
    return _status.get(player.id, {"state": "idle"})


def _pack_book(book: dict[str, Counter]) -> bytes:
    return zlib.compress(json.dumps({k: dict(v) for k, v in book.items()}).encode())


# Material safety. The network can't calculate, so it overrates moves that simply hang material (in tests it
# put ~10% of its probability on them, for a 2386 player who makes one in 0.65% of moves). Each twin learns,
# on held-out games, how often its player really gives material away, and scales those moves to match.
DEFAULT_SAFETY = {"f1": 0.6, "f3": 0.1}  # for twins trained before this existed, and for the generic player
SAFETY_SAMPLE = 700


def _safety_scale(loss: np.ndarray, safety: dict) -> np.ndarray:
    return np.where(loss >= 3, safety["f3"], np.where(loss >= 1, safety["f1"], 1.0))


def _calibrate_safety(boards: list[chess.Board], d: _Data, rows: np.ndarray, probs: np.ndarray) -> dict:
    """How much to scale material-losing moves so the twin loses material as often as the player does."""
    rng = np.random.default_rng(0)
    pick = np.sort(rng.choice(len(rows), size=min(SAFETY_SAMPLE, len(rows)), replace=False)) if len(rows) else np.array([], dtype=int)
    played = {"f1": 0, "f3": 0}
    expected = {"f1": 0.0, "f3": 0.0}
    for k in pick:
        i = rows[k]
        n = len(d.moves[i])
        loss = np.array(blunder.losses(boards[i], d.moves[i]))
        p = probs[k, :n]
        band3, band1 = loss >= 3, (loss >= 1) & (loss < 3)
        expected["f3"] += float(p[band3].sum())
        expected["f1"] += float(p[band1].sum())
        t = loss[d.target[i]]
        played["f3"] += int(t >= 3)
        played["f1"] += int(1 <= t < 3)
    # Observed / predicted, shrunk toward the default when there are few examples.
    out = {key: round(float(np.clip((played[key] + 3 * DEFAULT_SAFETY[key]) / (expected[key] + 3), 0.02, 1.0)), 3) for key in ("f1", "f3")}
    n = max(1, len(pick))
    out["played_pct"] = round(100 * played["f3"] / n, 2)
    out["network_pct"] = round(100 * expected["f3"] / n, 2)
    return out


def _calibrate_engine(boards: list[chess.Board], d: _Data, rows: np.ndarray, probs: np.ndarray, safety: dict) -> dict | None:
    """Learn the engine check's factors on held-out games (see twin_check). None without Stockfish."""
    from .engine import EngineUnavailable, open_engine

    if not settings.twin_engine_check:
        return None
    rng = np.random.default_rng(1)
    pick = np.sort(rng.choice(len(rows), size=min(twin_check.CALIBRATION_POSITIONS, len(rows)), replace=False)) if len(rows) else []
    samples, true_blunders = [], 0
    try:
        with open_engine() as eng:
            eng.configure({"Hash": 32})
            for k in pick:
                i = rows[k]
                moves, target = d.moves[i], int(d.target[i])
                p = probs[k, : len(moves)] * _safety_scale(np.array(blunder.losses(boards[i], moves)), safety)
                p = p / p.sum()
                cands = twin_check.candidates(p)
                found = twin_check.losses(eng, boards[i], moves, list(dict.fromkeys([*cands, target])))
                if target not in found:
                    continue
                true_blunders += twin_check.band(found[target]) == "blunder"
                checked = {j: found[j] for j in cands if j in found}
                samples.append((p, twin_check.bands_of(len(moves), checked), twin_check.band(found[target]) if target in checked else "unchecked"))
    except (EngineUnavailable, OSError, chess.engine.EngineError) as exc:
        log.info("twin engine check not calibrated: %s", exc)
        return None
    if len(samples) < 30:
        return None
    out = twin_check.calibrate(samples)
    out["player_any_blunder_pct"] = round(100 * true_blunders / len(samples), 2)
    out["nodes"] = twin_check.NODES
    return out


def train(session: Session, player: Player) -> TwinModel:
    with _train_lock:  # training takes several hundred MB: one at a time, others wait their turn
        return _train(session, player)


def _train(session: Session, player: Player) -> TwinModel:
    """Fit the player's twin and store it. Seconds to a minute for a few hundred games."""
    if not policy_available():
        raise RuntimeError("The base move-prediction network isn't configured (CHESSAPP_POLICY_PATH).")
    _status[player.id] = {"state": "running", "step": "Reading your games"}
    # The newest moves, oldest first: enough to learn a style, and a limit on memory.
    rows_db = session.scalars(
        select(Move)
        .join(Game)
        .where(Game.player_id == player.id, Move.by_player.is_(True))
        .order_by(Game.played_at.desc(), Move.game_id.desc(), Move.ply.desc())
        .limit(MAX_POSITIONS)
    ).all()[::-1]
    used = {m.game_id for m in rows_db}
    games = [g for g in session.scalars(select(Game).where(Game.player_id == player.id).order_by(Game.played_at, Game.id)) if g.id in used]
    if len(rows_db) < MIN_POSITIONS:
        raise ValueError(f"Your twin needs at least {MIN_POSITIONS} of your moves; there are {len(rows_db)}.")
    rating = player_rating(session, player)
    boards, played, keep = [], [], []
    for m in rows_db:
        try:
            board = chess.Board(m.fen_before)
            mv = chess.Move.from_uci(m.uci)
        except ValueError:
            continue
        if mv in board.legal_moves:
            boards.append(board)
            played.append(mv)
            keep.append(m)
    _status[player.id] = {"state": "running", "step": f"Running the network on {len(boards):,} of your positions"}
    d = _pack(boards, played, _forward(boards, rating))
    d.game_ids = [m.game_id for m in keep]
    d.plies = [m.ply for m in keep]
    d.fens = [m.fen_before for m in keep]
    d.sans = [m.san for m in keep]

    cut = int(len(games) * (1 - HOLDOUT))
    test_games = {g.id for g in games[cut:]}
    rows = np.arange(len(boards))
    in_test = np.array([gid in test_games for gid in d.game_ids])
    test, train_rows = rows[in_test], rows[~in_test]

    _status[player.id] = {"state": "running", "step": "Learning your style (checking on your newest games)"}
    w, _ = _fit(d, train_rows)
    book = _memory(d, train_rows)
    p_generic = _layer_probs(d, None, test)
    p_layer = _layer_probs(d, w, test)
    p_twin = _blend(p_layer, d, test, book)
    covered = sum(1 for i in test if d.keys[i] in book)
    _status[player.id] = {"state": "running", "step": "Learning how often you give material away"}
    safety = _calibrate_safety(boards, d, test, p_twin) if len(test) else dict(DEFAULT_SAFETY)
    _status[player.id] = {"state": "running", "step": "Checking your twin's mistakes against Stockfish"}
    engine_check = _calibrate_engine(boards, d, test, p_twin, safety) if len(test) else None

    def avg_prob(p: np.ndarray) -> float:
        return round(100 * math.exp(float(np.log(p[np.arange(len(test)), d.target[test]] + 1e-9).mean())), 1) if len(test) else 0.0

    _status[player.id] = {"state": "running", "step": "Training the final twin on all your games"}
    w, losses = _fit(d, rows, seed=1)
    book = _memory(d, rows)

    # Signature moves: choices the player keeps making where a typical player of their rating rarely would.
    pg = _layer_probs(d, None, rows)[rows, d.target]
    pt = _blend(_layer_probs(d, w, rows), d, rows, book)[rows, d.target]
    signature, seen = [], set()
    for i in np.argsort(-(np.log(pt + 1e-9) - np.log(pg + 1e-9))):
        mv = d.moves[i][d.target[i]]
        if pt[i] < 0.4 or pg[i] > 0.15 or book[d.keys[i]][mv.uci()] < 2:
            continue
        if (d.keys[i], d.sans[i]) in seen or d.sans[i] in {s["san"] for s in signature}:
            continue
        seen.add((d.keys[i], d.sans[i]))
        board = chess.Board(d.fens[i])
        generic = d.moves[i][int(np.argmax(d.base[i][: len(d.moves[i])]))]
        signature.append(
            {
                "game_id": d.game_ids[i],
                "ply": d.plies[i],
                "fen": d.fens[i],
                "san": d.sans[i],
                "times": book[d.keys[i]][mv.uci()],
                "twin_pct": round(100 * float(pt[i])),
                "generic_pct": round(100 * float(pg[i])),
                "generic_choice": board.san(generic),
            }
        )
        if len(signature) >= 6:
            break

    # Style over time: the personal layer fitted separately on the older and newer half of the games.
    evolution = None
    if len(games) >= 60:
        order = {g.id: i for i, g in enumerate(games)}
        older = rows[np.array([order[gid] < len(games) // 2 for gid in d.game_ids])]
        newer = rows[np.array([order[gid] >= len(games) // 2 for gid in d.game_ids])]
        if len(older) >= MIN_POSITIONS and len(newer) >= MIN_POSITIONS:
            w_old, _ = _fit(d, older, epochs=EPOCHS // 2, seed=2)
            w_new, _ = _fit(d, newer, epochs=EPOCHS // 2, seed=3)
            changes = sorted(range(N_TRAITS), key=lambda k: -abs(float(w_new[k] - w_old[k])))
            evolution = {
                "older": {"from": games[0].played_at.date().isoformat(), "to": games[len(games) // 2 - 1].played_at.date().isoformat()},
                "newer": {"from": games[len(games) // 2].played_at.date().isoformat(), "to": games[-1].played_at.date().isoformat()},
                "changes": [
                    {"trait": TRAITS[k][0], "label": TRAITS[k][1], "then": round(math.exp(float(w_old[k])), 2), "now": round(math.exp(float(w_new[k])), 2)}
                    for k in changes[:5]
                    if abs(float(w_new[k] - w_old[k])) >= 0.15
                ],
            }

    traits = [
        {"trait": key, "label": label, "weight": round(float(x), 3), "factor": round(math.exp(float(x)), 2)}
        for (key, label), x in sorted(zip(TRAITS, w, strict=True), key=lambda kv: -abs(kv[1]))
        if abs(x) >= 0.1
    ][:8]

    buf = io.BytesIO()
    np.savez_compressed(buf, w=w.astype(np.float32), book=np.frombuffer(_pack_book(book), dtype=np.uint8))
    metrics = {
        "holdout_games": len(test_games),
        "holdout_positions": len(test),
        "generic_top1_pct": round(100 * _top1(p_generic, d, test), 1),
        "layer_top1_pct": round(100 * _top1(p_layer, d, test), 1),
        "twin_top1_pct": round(100 * _top1(p_twin, d, test), 1),
        "generic_avg_prob_pct": avg_prob(p_generic),
        "twin_avg_prob_pct": avg_prob(p_twin),
        "memory_coverage_pct": round(100 * covered / max(1, len(test)), 1),
        "memory_positions": len(book),
        "train_loss": losses[:: max(1, len(losses) // 10)],
        "traits": traits,
        "evolution": evolution,
        "signature": signature,
        "safety": safety,
        "engine_check": engine_check,
    }
    with _lock:
        row = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
        if row is None:
            row = TwinModel(player_id=player.id)
            session.add(row)
        row.trained_at = datetime.now(UTC).replace(tzinfo=None)
        row.base_model = base_name()
        row.games = len(games)
        row.positions = len(boards)
        row.rating = rating
        row.weights = buf.getvalue()
        row.metrics = metrics
        session.commit()
    _status[player.id] = {"state": "done"}
    return row


_jobs: "queue.Queue[int]" = queue.Queue()
_waiting: set[int] = set()
_worker: threading.Thread | None = None


def enqueue(player_id: int) -> None:
    """Train this player's twin in the background. One worker: training takes memory, and waiting jobs must not
    hold the server's threads or database connections."""
    global _worker
    with _lock:
        if player_id in _waiting:
            return
        _waiting.add(player_id)
        _status[player_id] = {"state": "running", "step": "Waiting for its turn" if len(_waiting) > 1 else "Starting"}
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="twin-training", daemon=True)
            _worker.start()
    _jobs.put(player_id)


def _work() -> None:
    while True:
        player_id = _jobs.get()
        with _lock:
            _waiting.discard(player_id)  # new games that arrive from now on get another turn
        try:
            run_training(player_id)
        except Exception:
            log.exception("twin worker")
            _status[player_id] = {"state": "idle"}
        finally:
            _jobs.task_done()


def run_training(player_id: int) -> None:
    """Train with a session of its own."""
    from ..db import SessionLocal

    with SessionLocal() as session:
        player = session.get(Player, player_id)
        if player is None:
            _status.pop(player_id, None)
            return
        try:
            train(session, player)
        except Exception as exc:  # report to the app instead of failing silently
            log.exception("twin training failed")
            _status[player_id] = {"state": "error", "error": str(exc)}


# ------------------------------------------------------------------------------------------ playing
@lru_cache(maxsize=16)
def _personal(player_id: int, trained_at: str, blob: bytes) -> tuple[np.ndarray, dict[str, Counter]]:
    z = np.load(io.BytesIO(blob))
    if "w" not in z:  # a twin stored in an older format: behave like the generic network
        return np.zeros(N_TRAITS, dtype=np.float32), {}
    book = json.loads(zlib.decompress(z["book"].tobytes()).decode())
    return z["w"].astype(np.float32), {k: Counter(v) for k, v in book.items()}


def personal(model: TwinModel | None) -> tuple[np.ndarray | None, dict[str, Counter] | None]:
    if model is None:
        return None, None
    return _personal(model.player_id, model.trained_at.isoformat(), model.weights)


def _distributions(boards: list[chess.Board], model: TwinModel | None, rating: int) -> list[tuple[list[chess.Move], np.ndarray, np.ndarray]]:
    """For each board: legal moves, twin probabilities, generic probabilities."""
    w, book = personal(model)
    d = _pack(boards, [None] * len(boards), _forward(boards, rating))
    rows = np.arange(len(boards))
    generic = _layer_probs(d, None, rows)
    twin = _blend(_layer_probs(d, w, rows), d, rows, book) if model is not None else generic
    return [(d.moves[i], twin[i, : len(d.moves[i])], generic[i, : len(d.moves[i])]) for i in rows]


def predict(model: TwinModel | None, fen: str, rating: int) -> dict:
    """Probabilities of each legal move for the twin, and for a typical player of the same rating."""
    board = chess.Board(fen)
    if board.is_game_over():
        return {"game_over": True, "result": board.result(), "moves": []}
    moves, p, pg = _distributions([board], model, rating)[0]
    loss = np.array(blunder.losses(board, moves))
    safety = ((model.metrics or {}).get("safety") if model is not None else None) or DEFAULT_SAFETY
    p = p * _safety_scale(loss, safety)
    p = p / p.sum()
    pg = pg * _safety_scale(loss, DEFAULT_SAFETY)
    pg = pg / pg.sum()
    order = np.argsort(-p)
    _, book = personal(model)
    seen = sum((book or {}).get(position_id(board), Counter()).values())
    return {
        "game_over": False,
        "memory_visits": seen,
        "moves": [
            {"uci": moves[i].uci(), "san": board.san(moves[i]), "pct": round(100 * float(p[i]), 1), "generic_pct": round(100 * float(pg[i]), 1)}
            for i in order
        ],
    }


def choose(
    model: TwinModel | None, fen: str, rating: int, temperature: float = 1.0, seed: int | None = None, engine: bool = True, clock_ms: int | None = None
) -> dict:
    """Sample the twin's move: likely moves most often, unusual ones sometimes, the way people play.

    With Stockfish available, the likely candidates are checked first, so the twin makes mistakes as often and as
    big as the player does instead of losing its queen to a tactic the network can't see (twin_check)."""
    pred = predict(model, fen, rating)
    if pred["game_over"]:
        return pred
    moves = pred["moves"]
    checked = False
    if engine and settings.twin_engine_check and len(moves) > 1:
        board = chess.Board(fen)
        legal = [chess.Move.from_uci(m["uci"]) for m in moves]
        p = np.array([m["pct"] for m in moves], dtype=np.float64) + 1e-9
        factors = (((model.metrics or {}).get("engine_check") or {}).get("factors") if model is not None else None)
        nodes = twin_check.LOW_CLOCK_NODES if clock_ms is not None and clock_ms < twin_check.LOW_CLOCK_MS else None
        result = twin_check.check(board, legal, p / p.sum(), factors, nodes)
        if result is not None:
            q, _ = result
            moves = [{**m, "pct": round(100 * float(x), 1)} for m, x in zip(moves, q, strict=True)]
            moves.sort(key=lambda m: -m["pct"])
            checked = True
    if temperature <= 0.05:
        pick = 0
    else:
        p = (np.array([m["pct"] for m in moves], dtype=np.float64) + 1e-9) ** (1 / temperature)
        pick = int(np.random.default_rng(seed).choice(len(moves), p=p / p.sum()))
    board = chess.Board(fen)
    chosen = moves[pick]
    board.push_uci(chosen["uci"])
    return {
        "game_over": False,
        "move": chosen,
        "top": moves[:5],
        "engine_checked": checked,
        "fen_after": board.fen(),
        "game_over_after": board.is_game_over(),
        "result": board.result() if board.is_game_over() else None,
    }


# ------------------------------------------------------------------------------------------ forecast
def forecast(me: TwinModel, opp: TwinModel, my_color: str, n: int = 200, plies: int = 16, seed: int = 0) -> list[dict]:
    """Simulate the opening between two twins `n` times; return the openings reached, most likely first."""
    from .chessmath import position_key
    from .openings import name_opening

    rng = np.random.default_rng(seed)
    boards = [chess.Board() for _ in range(n)]
    sans: list[list[str]] = [[] for _ in range(n)]
    keys: list[list[str]] = [[position_key(b)] for b in boards]
    cache: dict[tuple[str, bool], tuple[list[chess.Move], np.ndarray]] = {}
    for ply in range(plies):
        mine = (ply % 2 == 0) == (my_color == "white")
        model = me if mine else opp
        live = [i for i in range(n) if not boards[i].is_game_over()]
        # Many simulations share positions early on: evaluate each distinct position once.
        todo: dict[tuple[str, bool], chess.Board] = {}
        for i in live:
            k = (boards[i].fen(), mine)
            if k not in cache and k not in todo:
                todo[k] = boards[i]
        if todo:
            for k, (moves, p, _) in zip(todo, _distributions(list(todo.values()), model, model.rating), strict=True):
                cache[k] = (moves, p)
        for i in live:
            moves, p = cache[(boards[i].fen(), mine)]
            m = moves[int(rng.choice(len(moves), p=p / p.sum()))]
            sans[i].append(boards[i].san(m))
            boards[i].push(m)
            keys[i].append(position_key(boards[i]))
    groups: dict[str, list[int]] = defaultdict(list)
    for i in range(n):
        _, name, _ = name_opening(keys[i])
        groups[name or "Unnamed opening"].append(i)
    out = []
    for name, members in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        line = Counter(" ".join(sans[i][:10]) for i in members).most_common(1)[0][0].split()
        movetext = " ".join(f"{j // 2 + 1}. {s}" if j % 2 == 0 else s for j, s in enumerate(line))
        out.append({"opening": name, "family": name.split(":")[0], "pct": round(100 * len(members) / n, 1), "line": movetext})
    return out[:6]
