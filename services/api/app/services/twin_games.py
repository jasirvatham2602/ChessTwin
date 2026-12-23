"""Games played here against a twin: checking and storing them, engine analysis, PGN, and "second chances".

They are kept apart from the player's real games and never reach statistics, insights or twin training.
"""

from __future__ import annotations

import io
import logging
import queue
import threading
import time
from datetime import UTC, datetime

import chess
import chess.engine
import chess.pgn
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from ..config import settings
from ..models import Game, Move, Player, TwinGame
from ..schemas import TwinGameIn
from . import engine as engine_svc
from .chessmath import START_CP_LICHESS, game_accuracy, mate_to_cp, win_pct
from .handles import make_handle
from .pgn_convert import speed_from_time_control
from .study import MISTAKE

log = logging.getLogger(__name__)

MAX_GAMES = 500  # per player
LIST_LIMIT = 100
MAX_WAITING = 3  # analyses one account can have in line (with accounts on)
ENGINE_TIME_S = 1.0  # per position at most, and GAME_TIME_S per game, so nobody can block the line
GAME_TIME_S = 120.0
MAX_GAMES_PER_USER = 1000
PROGRESS_EVERY_S = 0.7
# Win-chance points lost, as in the app's move labels.
BLUNDER, MISTAKE_LOSS, INACCURACY = 15.0, 10.0, 5.0
EQUAL = 45.0  # win chance of "about equal", for second chances


class GameError(ValueError):
    """The game as sent can't have happened."""


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _clean(text: str) -> str:
    """One line of printable text that is safe inside a PGN header."""
    text = "".join(c if c.isprintable() else " " for c in text)
    return " ".join(text.replace('"', "'").replace("\\", "/").split())


# ------------------------------------------------------------------------------------------- saving
def _start(fen: str | None) -> chess.Board:
    if not fen:
        return chess.Board()
    try:
        board = chess.Board(fen)
    except ValueError as exc:
        raise GameError(f"Invalid start position: {exc}") from exc
    if not board.is_valid():
        raise GameError("Invalid start position.")
    if board.is_game_over():
        raise GameError("The game is already over in the start position.")
    return board


def replay(start_fen: str | None, sans: list[str]) -> tuple[chess.Board, list[tuple[str, str]]]:
    """Plays the moves from the start position. Returns the final board (with its history) and each (san, uci)."""
    board = _start(start_fen)
    out = []
    for i, san in enumerate(sans):
        if i and board.is_game_over():
            raise GameError(f"The game was already over before move {i + 1}.")
        try:
            move = board.parse_san(san)
        except ValueError as exc:
            raise GameError(f"Illegal move {san[:10]!r} at ply {i + 1}.") from exc
        if not move:  # "--" parses as a null move
            raise GameError(f"Illegal move {san[:10]!r} at ply {i + 1}.")
        out.append((board.san(move), move.uci()))
        board.push(move)
    return board, out


def can_win_on_time(board: chess.Board, color: chess.Color) -> bool | None:
    """Whether `color` wins when the other side runs out of time. None where the big sites' rules differ
    (a single minor piece, knights against a bare king, or bishops of one colour)."""
    if not board.occupied_co[color] & ~board.kings:
        return False
    lone = chess.popcount(board.occupied_co[color]) == 2 and bool(board.occupied_co[color] & (board.knights | board.bishops))
    knights = not board.occupied_co[color] & ~board.kings & ~board.knights and not board.occupied_co[not color] & ~board.kings
    if lone or knights or board.has_insufficient_material(color):
        return None
    return True


def check_ending(board: chess.Board, color: str, result: str, termination: str) -> None:
    """Raises GameError if the result can't follow from the final position."""

    def need(ok: bool, why: str) -> None:
        if not ok:
            raise GameError(why)

    me = chess.WHITE if color == "white" else chess.BLACK
    # How the rules end the game here, if they do.
    if board.is_checkmate():
        forced, outcome = "checkmate", "loss" if board.turn == me else "win"
    elif board.is_stalemate():
        forced, outcome = "stalemate", "draw"
    elif board.is_insufficient_material():
        forced, outcome = "insufficient", "draw"
    elif board.is_fivefold_repetition():
        forced, outcome = "repetition", "draw"
    elif board.is_seventyfive_moves():
        forced, outcome = "fifty_move", "draw"
    else:
        forced = outcome = None
    if forced:
        allowed = {forced}
        if forced != "checkmate":  # several draws can apply at once
            allowed |= {"repetition"} if board.is_repetition(3) else set()
            allowed |= {"fifty_move"} if board.halfmove_clock >= 100 else set()
        need(termination in allowed, f"The final position is {forced}, not {termination}.")
        need(result == outcome, f"The final position makes the result a {outcome}.")
        return
    if termination in ("checkmate", "stalemate", "insufficient"):
        raise GameError(f"The final position isn't {termination}.")
    if termination == "repetition":
        need(result == "draw" and board.is_repetition(3), "The final position wasn't repeated three times.")
    elif termination == "fifty_move":
        need(result == "draw" and board.is_fifty_moves(), "Fifty moves without a capture or pawn move haven't been played.")
    elif termination == "agreement":
        need(result == "draw", "An agreement is a draw.")
    elif termination == "resign":
        need(result != "draw", "Resigning isn't a draw.")
    elif termination == "timeout":
        winner = not board.turn  # only the side to move can run out of time
        wins = can_win_on_time(board, winner)
        allowed = set()
        if wins is not False:
            allowed.add("win" if winner == me else "loss")
        if wins is not True:
            allowed.add("draw")
        need(result in allowed, f"On time here the result is {' or '.join(sorted(allowed))}.")


def find_by_client(session: Session, player: Player, client_id: str) -> TwinGame | None:
    return session.scalar(select(TwinGame).where(TwinGame.player_id == player.id, TwinGame.client_id == client_id))


def create(session: Session, player: Player, body: TwinGameIn) -> tuple[TwinGame, bool]:
    """Checks and stores a finished game. Returns it and whether it is new (a retry gets the stored one)."""
    if existing := find_by_client(session, player, body.client_id):
        return existing, False
    if (session.scalar(select(func.count(TwinGame.id)).where(TwinGame.player_id == player.id)) or 0) >= MAX_GAMES:
        raise GameError(f"You have {MAX_GAMES} saved games against twins, the most a player can hold. Delete some first.")
    if player.user_id is not None:
        owned = session.scalar(select(func.count(TwinGame.id)).join(Player, Player.id == TwinGame.player_id).where(Player.user_id == player.user_id))
        if owned >= MAX_GAMES_PER_USER:
            raise GameError(f"Your account has {MAX_GAMES_PER_USER} saved games against twins, the most it can hold. Delete some first.")
    if body.clocks_ms and len(body.clocks_ms) != len(body.moves):
        raise GameError("There must be one clock per move, or none at all.")
    if body.termination == "timeout" and body.time_control is None:
        raise GameError("A game without a clock can't be lost on time.")
    name = _clean(body.opponent.name)
    if not name:
        raise GameError("The opponent needs a name.")
    start = _start(body.start_fen).fen()
    start_fen = None if start == chess.STARTING_FEN else start
    board, played = replay(start_fen, body.moves)
    check_ending(board, body.color, body.result, body.termination)
    clocks = body.clocks_ms or [None] * len(played)
    game = TwinGame(
        player_id=player.id,
        client_id=body.client_id,
        created_at=_now(),
        color=body.color,
        opp_handle=_clean(body.opponent.handle or "") or None,
        opp_name=name,
        opp_kind=body.opponent.kind,
        opp_rating=body.opponent.rating,
        mode=body.mode,
        time_control=body.time_control,
        speed=speed_of(body.time_control),
        start_fen=start_fen,
        result=body.result,
        termination=body.termination,
        source=body.source,
        source_game_id=body.source_game_id,
        plies=len(played),
        moves=[[san, uci, clock] for (san, uci), clock in zip(played, clocks, strict=True)],
        analysis_status="none",
        analysis_done=0,
        analysis_total=0,
    )
    session.add(game)
    try:
        session.commit()
    except IntegrityError:  # the same game arriving twice at the same moment
        session.rollback()
        if existing := find_by_client(session, player, body.client_id):
            return existing, False
        raise
    return game, True


def seconds(time_control: str) -> tuple[int, int]:
    base, _, inc = time_control.partition("+")
    return int(base) * 60, int(inc)


def speed_of(time_control: str | None) -> str | None:
    if time_control is None:
        return None
    base, inc = seconds(time_control)
    return speed_from_time_control(f"{base}+{inc}")


# ------------------------------------------------------------------------------------------- reading
def _white_cp(entry: dict) -> int | None:
    if entry.get("mate") is not None:
        return mate_to_cp(entry["mate"])
    return entry.get("eval")


def _start_cp(game: TwinGame) -> int | None:
    # At the normal start, Lichess's fixed value, so accuracy compares with theirs.
    return _white_cp(game.evals[0]) if game.start_fen else START_CP_LICHESS


def _white_first(game: TwinGame) -> bool:
    return game.start_fen is None or game.start_fen.split()[1] == "w"


def judge(game: TwinGame) -> list[dict]:
    """Per move: eval, engine's choice, win chance lost and label. Empty without an analysis."""
    if not game.evals or len(game.evals) != len(game.moves) + 1:
        return []
    out = []
    before = _start_cp(game)
    for i, ((san, uci, _), entry) in enumerate(zip(game.moves, game.evals[1:], strict=True)):
        after = _white_cp(entry)
        best = entry.get("best")
        loss = label = None
        sign = 1 if (i % 2 == 0) == _white_first(game) else -1
        if san.endswith("#"):  # SAN was generated from the validated legal move.
            entry = {"mate": sign}
            after = mate_to_cp(sign)
            best, loss, label = uci, 0.0, "best"
        elif before is not None and after is not None:
            # Playing the engine's own choice loses nothing: a drop there is the engine changing its mind.
            loss = 0.0 if uci == best else round(max(0.0, win_pct(sign * before) - win_pct(sign * after)), 1)
            label = (
                "best" if uci == best
                else "blunder" if loss >= BLUNDER
                else "mistake" if loss >= MISTAKE_LOSS
                else "inaccuracy" if loss >= INACCURACY
                else "good"
            )
        out.append({"eval_cp": after, "mate": entry.get("mate"), "best_uci": best, "win_pct_loss": loss, "label": label})
        before = after
    return out


def make_report(game: TwinGame) -> dict:
    judged = judge(game)
    mine = [(i % 2 == 0) == (_white_first(game) == (game.color == "white")) for i in range(len(judged))]
    counts = {
        who: {k: sum(1 for m, j in zip(mine, judged, strict=True) if m == flag and j["label"] == k) for k in ("inaccuracy", "mistake", "blunder")}
        for who, flag in (("player", True), ("opponent", False))
    }
    cps = [j["eval_cp"] for j in judged]
    complete = bool(cps) and None not in cps and _start_cp(game) is not None
    accuracy = game_accuracy(cps, _start_cp(game), _white_first(game)) if complete else {"white": None, "black": None}
    other = "black" if game.color == "white" else "white"
    turning = None
    if complete and game.result != "draw":
        loser_white = (game.color == "white") == (game.result == "loss")
        wins = [win_pct(c if loser_white else -c) for c in [_start_cp(game), *cps]]
        drops = [wins[i] - wins[i + 1] for i in range(len(cps))]
        worst = max(range(len(drops)), key=lambda i: drops[i])
        if drops[worst] >= INACCURACY:  # otherwise no single move decided it
            turning = worst + 1
    return {"accuracy": {"player": accuracy[game.color], "opponent": accuracy[other]}, "counts": counts, "turning_point_ply": turning}


def _empty_report() -> dict:
    zero = {"inaccuracy": 0, "mistake": 0, "blunder": 0}
    return {"accuracy": {"player": None, "opponent": None}, "counts": {"player": dict(zero), "opponent": dict(zero)}, "turning_point_ply": None}


def summary_out(game: TwinGame) -> dict:
    return {
        "id": game.id,
        "color": game.color,
        "opponent": {"handle": game.opp_handle, "name": game.opp_name, "kind": game.opp_kind, "rating": game.opp_rating},
        "mode": game.mode,
        "time_control": game.time_control,
        "speed": game.speed,
        "start_fen": game.start_fen,
        "result": game.result,
        "termination": game.termination,
        "source": game.source,
        "source_game_id": game.source_game_id,
        "created_at": game.created_at.isoformat(),
        "plies": game.plies,
        "analysis": {
            "status": game.analysis_status,
            "error": game.analysis_error,
            "done": game.analysis_done,
            "total": game.analysis_total,
            **(game.report or _empty_report()),
        },
    }


def game_out(game: TwinGame) -> dict:
    board = chess.Board(game.start_fen) if game.start_fen else chess.Board()
    me = chess.WHITE if game.color == "white" else chess.BLACK
    judged = judge(game)
    nothing = {"eval_cp": None, "mate": None, "best_uci": None, "win_pct_loss": None, "label": None}
    moves = []
    for i, (san, uci, clock) in enumerate(game.moves):
        j = judged[i] if judged else nothing
        by_player = board.turn == me
        fen_before = board.fen()
        best_san = board.san(chess.Move.from_uci(j["best_uci"])) if j["best_uci"] else None
        board.push_uci(uci)
        moves.append(
            {"ply": i + 1, "san": san, "uci": uci, "fen_before": fen_before, "fen_after": board.fen(), "clock_ms": clock, "by_player": by_player, **j, "best_san": best_san}
        )
    summary = summary_out(game)
    if judged and moves[-1]["san"].endswith("#"):
        summary["analysis"].update(make_report(game))
    return {**summary, "moves": moves}


def get_game(session: Session, player: Player, game_id: int) -> TwinGame | None:
    return session.scalar(select(TwinGame).where(TwinGame.id == game_id, TwinGame.player_id == player.id))


def list_games(session: Session, player: Player) -> list[TwinGame]:
    return list(
        session.scalars(
            select(TwinGame)
            .where(TwinGame.player_id == player.id)
            .options(defer(TwinGame.moves), defer(TwinGame.evals))
            .order_by(TwinGame.id.desc())
            .limit(LIST_LIMIT)
        )
    )


BOARDS = 60


def boards(session: Session, player: Player) -> list[dict]:
    """Each game's moves and, if it was analyzed, White's evaluation after each of them: [centipawns, mate]."""
    rows = session.scalars(select(TwinGame).where(TwinGame.player_id == player.id).order_by(TwinGame.id.desc()).limit(BOARDS))
    out = []
    for g in rows:
        white = g.color == "white"
        evals = None
        if g.evals and len(g.evals) == len(g.moves) + 1:
            evals = [[_white_cp(e) or 0, e.get("mate")] for e in g.evals[1:]]
        won = (g.result == "win") == white
        out.append({
            "id": g.id, "white": "You" if white else g.opp_name, "black": g.opp_name if white else "You", "orientation": g.color, "startFen": g.start_fen,
            "result": "1/2-1/2" if g.result == "draw" else "1-0" if won else "0-1", "note": " · ".join([g.time_control or "no clock", g.created_at.strftime("%b %-d")]),
            "moves": [m[0] for m in g.moves], "evals": evals,
        })
    return out


def stats(session: Session, player: Player) -> dict:
    def empty() -> dict:
        return {"total": 0, "win": 0, "draw": 0, "loss": 0}

    out = {**empty(), "by_speed": {s: empty() for s in ("bullet", "blitz", "rapid")}, "streak": 0}
    rows = session.execute(select(TwinGame.result, TwinGame.speed).where(TwinGame.player_id == player.id).order_by(TwinGame.id.desc())).all()
    for result, speed in rows:
        for box in (out, out["by_speed"].get(speed)):
            if box is not None:
                box["total"] += 1
                box[result] += 1
    for result, _ in rows:  # games won in a row, up to the latest
        if result != "win":
            break
        out["streak"] += 1
    return out


# ------------------------------------------------------------------------------------------- PGN
def to_pgn(game: TwinGame, player: Player) -> str:
    white = game.color == "white"
    score = {"win": "1-0" if white else "0-1", "loss": "0-1" if white else "1-0", "draw": "1/2-1/2"}[game.result]
    me = _clean(player.display_name or make_handle(player.platform, player.username)) or "?"
    opp = f"{_clean(game.opp_name)}{' (twin)' if game.opp_kind == 'twin' and 'twin' not in game.opp_name.lower() else ''}"
    g = chess.pgn.Game()
    h = g.headers
    h["Event"] = "Second chance" if game.source == "second_chance" else "Game against a twin"
    h["Site"] = "ChessTwin"
    h["Date"] = game.created_at.strftime("%Y.%m.%d")
    h["Round"] = "-"
    h["White"], h["Black"] = (me, opp) if white else (opp, me)
    h["Result"] = score
    h["UTCDate"] = game.created_at.strftime("%Y.%m.%d")
    h["UTCTime"] = game.created_at.strftime("%H:%M:%S")
    if game.opp_rating:
        h["BlackElo" if white else "WhiteElo"] = str(game.opp_rating)
    h["TimeControl"] = "{}+{}".format(*seconds(game.time_control)) if game.time_control else "-"
    h["Termination"] = "Time forfeit" if game.termination == "timeout" else "Normal"
    if game.start_fen:
        g.setup(chess.Board(game.start_fen))  # adds SetUp and FEN
    node: chess.pgn.GameNode = g
    for _, uci, clock in game.moves:
        node = node.add_variation(chess.Move.from_uci(uci))
        if clock is not None:
            s = clock // 1000
            node.comment = f"[%clk {s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}]"
    text = g.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=True, columns=80)) + "\n"
    again = chess.pgn.read_game(io.StringIO(text))
    if again is None or again.errors or [m.uci() for m in again.mainline_moves()] != [m[1] for m in game.moves]:
        raise RuntimeError(f"PGN of twin game {game.id} doesn't read back")
    return text


# ------------------------------------------------------------------------------------------- engine analysis
_jobs: "queue.Queue[int]" = queue.Queue()
_queued: set[int] = set()
_lock = threading.Lock()
_worker: threading.Thread | None = None


def waiting_for(session: Session, player: Player) -> int:
    """How many analyses this account already has in line."""
    return (
        session.scalar(
            select(func.count(TwinGame.id))
            .join(Player, TwinGame.player_id == Player.id)
            .where(Player.user_id == player.user_id, TwinGame.analysis_status == "running")
        )
        or 0
    )


def start_analysis(session: Session, game: TwinGame) -> None:
    """Puts a game in line for the engine, unless it is there already or finished."""
    claimed = session.execute(
        update(TwinGame)
        .where(TwinGame.id == game.id, TwinGame.analysis_status.in_(("none", "error")))
        .values(analysis_status="running", analysis_error=None, analysis_done=0, analysis_total=game.plies)
        .execution_options(synchronize_session=False)
    )
    session.commit()
    session.refresh(game)
    if claimed.rowcount or game.analysis_status == "running":
        enqueue(game.id)


def enqueue(game_id: int) -> None:
    """One worker for the whole server; waiting games hold no thread and no database connection."""
    global _worker
    with _lock:
        if game_id in _queued:
            return
        _queued.add(game_id)
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="twin-game-analysis", daemon=True)
            _worker.start()
    _jobs.put(game_id)


def _work() -> None:
    while True:
        game_id = _jobs.get()
        with _lock:
            _queued.discard(game_id)  # asked for again from now on: another turn (which ends at once if it isn't needed)
        try:
            run_analysis(game_id)
        except Exception:
            log.exception("twin game analysis worker")
        finally:
            _jobs.task_done()


def _set(game_id: int, **values) -> bool:
    """One short transaction. False if the game is gone (or no longer being analyzed)."""
    from ..db import SessionLocal

    with SessionLocal() as s:
        n = s.execute(
            update(TwinGame).where(TwinGame.id == game_id, TwinGame.analysis_status == "running").values(**values)
            .execution_options(synchronize_session=False)
        ).rowcount
        s.commit()
        return bool(n)


def run_analysis(game_id: int, command: list[str] | None = None, depth: int | None = None) -> None:
    """Evaluate one game. No database connection is open while the engine thinks."""
    from ..db import SessionLocal

    with SessionLocal() as s:
        game = s.get(TwinGame, game_id)
        if game is None or game.analysis_status != "running":
            return
        s.expunge(game)
    try:
        limit = chess.engine.Limit(depth=depth or settings.engine_depth, time=min(ENGINE_TIME_S, GAME_TIME_S / max(1, game.plies)))
        evals: list[dict] = []
        told = time.monotonic()
        with engine_svc.ENGINE_LOCK, engine_svc.open_engine(command) as engine:
            for entry in engine_svc.evaluate_line(engine, [m[0] for m in game.moves], limit, game.start_fen):
                evals.append(entry)
                if time.monotonic() - told >= PROGRESS_EVERY_S:
                    told = time.monotonic()
                    if not _set(game_id, analysis_done=len(evals) - 1):
                        return  # deleted meanwhile
        if game.moves and game.termination in ("repetition", "fifty_move"):  # over by a claim the engine doesn't see
            evals[-1] = {**({"best": evals[-1]["best"]} if "best" in evals[-1] else {}), "eval": 0}
        game.evals = evals
        report = make_report(game)
        _set(game_id, analysis_status="done", analysis_done=game.plies, analysis_error=None, evals=evals, report=report)
    except Exception as exc:
        log.exception("analysis of twin game %s failed", game_id)
        _set(game_id, analysis_status="error", analysis_error=(str(exc) or type(exc).__name__)[:500])


# ------------------------------------------------------------------------------------------- second chances
def second_chances(session: Session, player: Player, limit: int = 12) -> list[dict]:
    """Real games the player stood equal or better in, then spoiled with one costly move and didn't win. One
    position per game (its costliest mistake); games not replayed yet come first, then the newest."""
    rank = func.row_number().over(partition_by=Move.game_id, order_by=(Move.win_pct_loss.desc(), Move.ply)).label("rank")
    worst = (
        select(Move.id, rank)
        .join(Game, Move.game_id == Game.id)
        .where(
            Game.player_id == player.id,
            Game.result != "win",
            Move.by_player.is_(True),
            Move.win_pct_before >= EQUAL,
            Move.win_pct_loss >= MISTAKE,
        )
        .subquery()
    )
    tried = select(TwinGame.source_game_id).where(TwinGame.player_id == player.id, TwinGame.source_game_id.is_not(None))
    rows = session.execute(
        select(Move, Game)
        .join(worst, worst.c.id == Move.id)
        .join(Game, Move.game_id == Game.id)
        .where(worst.c.rank == 1)
        .order_by(Game.id.in_(tried), Game.played_at.desc(), Game.id.desc())
        .limit(limit * 2 + 10)  # some may turn out unusable
    )
    out = []
    for m, g in rows:
        try:
            board = chess.Board(f"{m.fen_before} 0 {(m.ply + 1) // 2}")
        except ValueError:
            continue
        if not board.is_valid() or board.is_game_over() or board.turn != (g.color == "white"):
            continue
        out.append(
            {
                "game_id": g.id,
                "ply": m.ply,
                "fen": board.fen(),
                "color": g.color,
                "opponent": g.opp_name,
                "opponent_rating": g.opp_rating,
                "played_at": g.played_at.isoformat(),
                "result": g.result,
                "win_pct_before": round(m.win_pct_before, 1),
                "played_san": m.san,
                "loss": round(m.win_pct_loss, 1),
                "opening": g.opening_name,
            }
        )
        if len(out) >= limit:
            break
    return out
