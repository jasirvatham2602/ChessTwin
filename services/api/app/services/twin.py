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

Speeds are kept apart. A move is compared with players of the rating the player had in that game, and each speed with
enough games has its own rating, style and test (`metrics["speeds"]`). "all" is every speed together, at the average of
the ratings weighted by moves, and is what the twin stands for until the player chooses a speed.

Honest evaluation: the newest 15% of games at each speed are held out; we report how often the generic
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
from . import blunder, calm, twin_check
from .peer import encode_board, encode_rating
from .twin_features import N_TRAITS, TRAITS, move_features, phase

log = logging.getLogger(__name__)

HOLDOUT = 0.15
MIN_SPEED_GAMES, MIN_SPEED_MOVES = 20, 500  # before a speed gets its own rating, style and test
OWN_STYLE_MOVES = 1000  # fewer, and it uses the style learned from all speeds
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


def _forward(boards: list[chess.Board], rating: float | np.ndarray) -> list[np.ndarray]:
    """`rating` is one rating, or one for each board.
    Base network scores of each board's legal moves. The full 4096 scores per board would take 16 KB each, which
    adds up to gigabytes over a few thousand games, so only the legal ones are kept."""
    sess = _session(policy_path())
    out = []
    each = np.broadcast_to(np.asarray(rating, dtype=float), (len(boards),))
    for i in range(0, len(boards), 128):  # small pieces, so that training can step aside for a game
        calm.pause()
        chunk = boards[i : i + 128]
        planes = np.stack([encode_board(b) for b in chunk]).astype(np.float32)
        (logits,) = sess.run(["logits"], {"planes": planes, "rating": np.stack([encode_rating(r) for r in each[i : i + 128]])})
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
        if i % 64 == 63:
            calm.pause()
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
            calm.pause()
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


def ratings_by_speed(session: Session, player: Player) -> dict[str, dict]:
    """The player's level at each speed: the middle of their ten newest rated games there. A rapid rating says little
    about someone's bullet, so the speeds are never mixed."""
    rows = session.execute(
        select(Game.speed, Game.player_rating, Game.rated, Game.num_plies).where(Game.player_id == player.id).order_by(Game.played_at.desc(), Game.id.desc())
    ).all()
    out: dict[str, dict] = {}
    for speed in dict.fromkeys(r.speed for r in rows):
        mine = [r for r in rows if r.speed == speed]
        known = [r.player_rating for r in mine if r.player_rating and r.rated] or [r.player_rating for r in mine if r.player_rating]
        if known:
            out[speed] = {"rating": int(np.median(known[:10])), "games": len(mine), "moves": sum(r.num_plies for r in mine) // 2}
    return out


def headline_speed(speeds: dict[str, dict]) -> str | None:
    """Which speed stands for the player unless they choose: where they're strongest with time to think, if they've
    played enough of it, and otherwise the one they play most."""
    enough = {k: v for k, v in speeds.items() if v["games"] >= MIN_SPEED_GAMES and v["moves"] >= MIN_SPEED_MOVES}
    slow = {k: v for k, v in enough.items() if k in ("blitz", "rapid", "classical")}
    if slow:
        return max(slow, key=lambda k: slow[k]["rating"])
    pool = enough or speeds
    return max(pool, key=lambda k: pool[k]["moves"]) if pool else None


def weighted_rating(speeds: dict[str, dict]) -> int:
    """One rating for games at several speeds: the average of the ratings, weighted by how many moves each speed has."""
    total = sum(v["moves"] for v in speeds.values())
    return round(sum(v["rating"] * v["moves"] for v in speeds.values()) / total) if total else 1500


def player_rating(session: Session, player: Player) -> int:
    return weighted_rating(ratings_by_speed(session, player))


def _default_speed(player: Player, speeds: dict) -> str | None:
    """The twin stands for all the games it was given, unless there is only one speed to stand for."""
    if len(player.speeds or []) == 1 and player.speeds[0] in speeds:
        return player.speeds[0]
    return "all" if len(speeds) > 1 else next(iter(speeds), None)


def main_speed(session: Session, player: Player) -> str | None:
    """The speed the player's twin stands for, or would if it were trained now."""
    row = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
    return (row.metrics or {}).get("speed") if row is not None and (row.metrics or {}).get("speed") else _default_speed(player, ratings_by_speed(session, player))


def at_speed(model: TwinModel | None, speed: str | None) -> TwinModel | None:
    """The twin as it plays at one speed. The model itself if it doesn't know that speed."""
    part = ((model.metrics or {}).get("speeds") or {}).get(speed) if model is not None else None
    if part is None or model.metrics.get("speed") == speed:
        return model
    return TwinModel(
        player_id=model.player_id, trained_at=model.trained_at, base_model=model.base_model, games=model.games, positions=model.positions,
        rating=part["rating"], weights=model.weights, metrics={**model.metrics, **part, "speed": speed},
    )


def set_speed(session: Session, model: TwinModel, speed: str) -> None:
    """Which speed the twin stands for from now on; kept when it is trained again."""
    part = ((model.metrics or {}).get("speeds") or {}).get(speed)
    if part is None:
        raise ValueError("Your twin doesn't have enough of your games at that speed. Retrain it after more games.")
    model.rating = part["rating"]
    model.metrics = {**model.metrics, **part, "speed": speed, "speed_chosen": speed}
    session.commit()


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
    for done, k in enumerate(pick):
        if done % 32 == 31:
            calm.pause()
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


def train(session: Session, player: Player) -> TwinModel:
    with _train_lock, calm.background():  # training takes several hundred MB: one at a time, others wait their turn
        return _train(session, player)


def _newest_moves(session: Session, player: Player) -> list[Move]:
    """Up to MAX_POSITIONS of the player's moves, newest games first at every speed, so that a few hundred bullet
    games can't push the rapid ones out. Returned oldest first."""
    games = session.execute(
        select(Game.id, Game.speed, Game.num_plies).where(Game.player_id == player.id).order_by(Game.played_at.desc(), Game.id.desc())
    ).all()
    by_speed: dict[str, list] = defaultdict(list)
    for g in games:
        by_speed[g.speed].append(g)
    take: list[int] = []
    left = MAX_POSITIONS
    order = sorted(by_speed.values(), key=lambda gs: sum(g.num_plies for g in gs))
    for k, gs in enumerate(order):  # the smallest first: what it doesn't use goes to the others
        share, used = left // (len(order) - k), 0
        for g in gs:
            if used + g.num_plies // 2 > share:
                break
            take.append(g.id)
            used += g.num_plies // 2
        left -= used
    rows: list[Move] = []
    for k in range(0, len(take), 500):
        rows += session.scalars(select(Move).where(Move.game_id.in_(take[k : k + 500]), Move.by_player.is_(True)))
    age = {g.id: -n for n, g in enumerate(games)}
    return sorted(rows, key=lambda m: (age[m.game_id], m.ply))


def _signature(d: _Data, boards_rows: np.ndarray, w: np.ndarray, book: dict[str, Counter]) -> list[dict]:
    """Choices the player keeps making where a typical player of their rating rarely would."""
    rows = boards_rows
    pg = _layer_probs(d, None, rows)[np.arange(len(rows)), d.target[rows]]
    pt = _blend(_layer_probs(d, w, rows), d, rows, book)[np.arange(len(rows)), d.target[rows]]
    out, seen = [], set()
    for k in np.argsort(-(np.log(pt + 1e-9) - np.log(pg + 1e-9))):
        i = rows[k]
        mv = d.moves[i][d.target[i]]
        if pt[k] < 0.4 or pg[k] > 0.15 or book[d.keys[i]][mv.uci()] < 2:
            continue
        if (d.keys[i], d.sans[i]) in seen or d.sans[i] in {s["san"] for s in out}:
            continue
        seen.add((d.keys[i], d.sans[i]))
        generic = d.moves[i][int(np.argmax(d.base[i][: len(d.moves[i])]))]
        out.append(
            {
                "game_id": d.game_ids[i], "ply": d.plies[i], "fen": d.fens[i], "san": d.sans[i], "times": book[d.keys[i]][mv.uci()],
                "twin_pct": round(100 * float(pt[k])), "generic_pct": round(100 * float(pg[k])), "generic_choice": chess.Board(d.fens[i]).san(generic),
            }
        )
        if len(out) >= 6:
            break
    return out


MIN_KIND = 40  # held-out moves of one kind before a percentage means anything


def _by_kind(d: _Data, test: np.ndarray, p_generic: np.ndarray, p_twin: np.ndarray, moves: list, book: dict) -> list[dict]:
    """How often the twin and a typical player's model guess right, in different kinds of held-out positions."""
    hit = {name: p.argmax(1) == d.target[test] if len(test) else np.zeros(0, bool) for name, p in (("typical", p_generic), ("twin", p_twin))}
    known = np.array([d.keys[i] in book for i in test], dtype=bool)

    def uneven(m) -> bool:
        return m.win_pct_before is not None and not 25 < m.win_pct_before < 75

    kinds = [
        ("known_openings", "Openings you know", lambda m, k: m.phase == "opening" and k),
        ("new_openings", "Openings new to it", lambda m, k: m.phase == "opening" and not k),
        ("tactical", "Sharp middlegames", lambda m, k: m.phase == "middlegame" and m.tension == "sharp"),
        ("quiet", "Quiet middlegames", lambda m, k: m.phase == "middlegame" and m.tension == "calm"),
        ("endgames", "Endgames", lambda m, k: m.phase == "endgame"),
        ("time", "Short of time", lambda m, k: bool(m.time_pressure)),
        ("uneven", "When someone is winning", lambda m, k: uneven(m)),
        ("unseen", "Positions it has never seen", lambda m, k: not k),
    ]
    out = []
    for key, label, test_fn in kinds:
        at = np.array([bool(test_fn(m, k)) for m, k in zip(moves, known, strict=True)], dtype=bool)
        n = int(at.sum())
        row = {"key": key, "label": label, "moves": n}
        if n >= MIN_KIND:
            row |= {"twin_pct": round(100 * float(hit["twin"][at].mean()), 1), "typical_pct": round(100 * float(hit["typical"][at].mean()), 1)}
        out.append(row)
    return out


def _style_change(d: _Data, rows: np.ndarray, games: list[Game]) -> dict | None:
    """The personal layer fitted separately on the older and newer half of these games."""
    if len(games) < 60:
        return None
    order = {g.id: i for i, g in enumerate(games)}
    half = len(games) // 2
    at = np.array([order[d.game_ids[i]] for i in rows])
    older, newer = rows[at < half], rows[at >= half]
    if min(len(older), len(newer)) < MIN_POSITIONS:
        return None
    w_old, _ = _fit(d, older, epochs=EPOCHS // 2, seed=2)
    w_new, _ = _fit(d, newer, epochs=EPOCHS // 2, seed=3)
    changes = sorted(range(N_TRAITS), key=lambda k: -abs(float(w_new[k] - w_old[k])))
    return {
        "older": {"from": games[0].played_at.date().isoformat(), "to": games[half - 1].played_at.date().isoformat()},
        "newer": {"from": games[half].played_at.date().isoformat(), "to": games[-1].played_at.date().isoformat()},
        "changes": [
            {"trait": TRAITS[k][0], "label": TRAITS[k][1], "then": round(math.exp(float(w_old[k])), 2), "now": round(math.exp(float(w_new[k])), 2)}
            for k in changes[:5]
            if abs(float(w_new[k] - w_old[k])) >= 0.15
        ],
    }


def _train(session: Session, player: Player) -> TwinModel:
    """Fit the player's twin and store it. Seconds to a minute or two for a few hundred games.

    Every move is compared with players of the rating the player had in that game, at that speed. Speeds with enough
    games get their own rating, style and test; the opening memory is shared."""
    if not policy_available():
        raise RuntimeError("The base move-prediction network isn't configured (CHESSAPP_POLICY_PATH).")
    _status[player.id] = {"state": "running", "step": "Reading your games"}
    rows_db = _newest_moves(session, player)
    used = {m.game_id for m in rows_db}
    games = [g for g in session.scalars(select(Game).where(Game.player_id == player.id).order_by(Game.played_at, Game.id)) if g.id in used]
    if len(rows_db) < MIN_POSITIONS:
        raise ValueError(f"Your twin needs at least {MIN_POSITIONS} of your moves; there are {len(rows_db)}.")
    levels = ratings_by_speed(session, player)
    by_id = {g.id: g for g in games}
    boards, played, keep, ratings = [], [], [], []
    for done, m in enumerate(rows_db):
        if done % 256 == 255:
            calm.pause()
        try:
            board = chess.Board(m.fen_before)
            mv = chess.Move.from_uci(m.uci)
        except ValueError:
            continue
        if mv in board.legal_moves:
            boards.append(board)
            played.append(mv)
            keep.append(m)
            g = by_id[m.game_id]
            ratings.append(g.player_rating or levels.get(g.speed, {}).get("rating") or 1500)
    _status[player.id] = {"state": "running", "step": f"Running the network on {len(boards):,} of your positions"}
    d = _pack(boards, played, _forward(boards, np.array(ratings, dtype=float)))
    d.game_ids = [m.game_id for m in keep]
    d.plies = [m.ply for m in keep]
    d.fens = [m.fen_before for m in keep]
    d.sans = [m.san for m in keep]
    rows = np.arange(len(boards))
    speed_of = np.array([by_id[gid].speed for gid in d.game_ids])

    # What the twin can stand for: each speed with enough games, and all of them together at a weighted rating.
    groups: dict[str, tuple[np.ndarray, list[Game]]] = {}
    for speed in levels:
        mine, its = rows[speed_of == speed], [g for g in games if g.speed == speed]
        if len(its) >= MIN_SPEED_GAMES and len(mine) >= MIN_SPEED_MOVES:
            groups[speed] = (mine, its)
    if not groups and len(levels) < 2:
        groups[games[-1].speed] = (rows, games)
    elif len(levels) > 1:
        groups["all"] = (rows, games)
    moves_at = {s: {"rating": v["rating"], "moves": int((speed_of == s).sum())} for s, v in levels.items()}

    # Held out: the newest games of each speed.
    test_games = {g.id for _, its in groups.values() for g in its[int(len(its) * (1 - HOLDOUT)) :]}
    in_test = np.array([gid in test_games for gid in d.game_ids])
    _status[player.id] = {"state": "running", "step": "Learning your style (checking on your newest games)"}
    w_train, _ = _fit(d, rows[~in_test])
    w_all, losses = _fit(d, rows, seed=1)
    book_train, book = _memory(d, rows[~in_test]), _memory(d, rows)
    weights: dict[str, np.ndarray] = {}
    speeds: dict[str, dict] = {}
    for speed, (mine, its) in groups.items():
        label = speed if len(groups) > 1 else "held-out"
        test, train_rows = mine[in_test[mine]], mine[~in_test[mine]]
        own = speed != "all" and len(groups) > 1 and len(train_rows) >= OWN_STYLE_MOVES
        w_check = _fit(d, train_rows)[0] if own else w_train
        w = weights[speed] = _fit(d, mine, seed=1)[0] if own else w_all
        p_generic, p_layer = _layer_probs(d, None, test), _layer_probs(d, w_check, test)
        p_twin = _blend(p_layer, d, test, book_train)
        _status[player.id] = {"state": "running", "step": f"Learning how often you give material away ({label} games)"}
        safety = _calibrate_safety(boards, d, test, p_twin) if len(test) else dict(DEFAULT_SAFETY)

        by_kind = _by_kind(d, test, p_generic, p_twin, [keep[i] for i in test], book_train)

        def avg_prob(p: np.ndarray, test: np.ndarray = test) -> float:
            return round(100 * math.exp(float(np.log(p[np.arange(len(test)), d.target[test]] + 1e-9).mean())), 1) if len(test) else 0.0

        speeds[speed] = {
            "rating": weighted_rating(moves_at) if speed == "all" else levels[speed]["rating"] if speed in levels else 1500,
            "speed_games": len(its),
            "speed_positions": len(mine),
            "holdout_games": sum(g.id in test_games for g in its),
            "holdout_positions": len(test),
            "generic_top1_pct": round(100 * _top1(p_generic, d, test), 1),
            "layer_top1_pct": round(100 * _top1(p_layer, d, test), 1),
            "twin_top1_pct": round(100 * _top1(p_twin, d, test), 1),
            "by_kind": by_kind,
            "generic_avg_prob_pct": avg_prob(p_generic),
            "twin_avg_prob_pct": avg_prob(p_twin),
            "memory_coverage_pct": round(100 * sum(1 for i in test if d.keys[i] in book_train) / max(1, len(test)), 1),
            "traits": [
                {"trait": key, "label": name, "weight": round(float(x), 3), "factor": round(math.exp(float(x)), 2)}
                for (key, name), x in sorted(zip(TRAITS, w, strict=True), key=lambda kv: -abs(kv[1]))
                if abs(x) >= 0.1
            ][:8],
            "evolution": _style_change(d, mine, its),
            "signature": _signature(d, mine, w, book),
            "safety": safety,
        }
    common = {"memory_positions": len(book), "train_loss": losses[:: max(1, len(losses) // 10)], "speeds": speeds}
    with _lock:
        row = session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))
        chosen = ((row.metrics or {}).get("speed_chosen")) if row is not None else None
        speed = chosen if chosen in speeds else _default_speed(player, speeds)
        buf = io.BytesIO()
        np.savez_compressed(
            buf, w=weights[speed].astype(np.float32), book=np.frombuffer(_pack_book(book), dtype=np.uint8),
            **{f"w_{k}": x.astype(np.float32) for k, x in weights.items()},
        )
        if row is None:
            row = TwinModel(player_id=player.id)
            session.add(row)
        row.trained_at = datetime.now(UTC).replace(tzinfo=None)
        row.base_model = base_name()
        row.games = len(games)
        row.positions = len(boards)
        row.rating = speeds[speed]["rating"]
        row.weights = buf.getvalue()
        row.metrics = {**common, **speeds[speed], "speed": speed, **({"speed_chosen": chosen} if chosen in speeds else {})}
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
def _personal(player_id: int, trained_at: str, blob: bytes, speed: str | None) -> tuple[np.ndarray, dict[str, Counter]]:
    z = np.load(io.BytesIO(blob))
    if "w" not in z:  # a twin stored in an older format: behave like the generic network
        return np.zeros(N_TRAITS, dtype=np.float32), {}
    book = json.loads(zlib.decompress(z["book"].tobytes()).decode())
    return z[f"w_{speed}" if f"w_{speed}" in z else "w"].astype(np.float32), {k: Counter(v) for k, v in book.items()}


def personal(model: TwinModel | None) -> tuple[np.ndarray | None, dict[str, Counter] | None]:
    if model is None:
        return None, None
    return _personal(model.player_id, model.trained_at.isoformat(), model.weights, (model.metrics or {}).get("speed"))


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

    With Stockfish available, the candidates are priced first and `rating` decides how often a costly one is played
    (twin_check), so that a twin set 400 points higher really plays better."""
    pred = predict(model, fen, rating)
    if pred["game_over"]:
        return pred
    moves = pred["moves"]
    checked = False
    if engine and settings.twin_engine_check and len(moves) > 1:
        board = chess.Board(fen)
        legal = [chess.Move.from_uci(m["uci"]) for m in moves]
        p = np.array([m["pct"] for m in moves], dtype=np.float64) + 1e-9
        nodes = twin_check.LOW_CLOCK_NODES if clock_ms is not None and clock_ms < twin_check.LOW_CLOCK_MS else None
        result = twin_check.check(board, legal, p / p.sum(), rating, nodes)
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
