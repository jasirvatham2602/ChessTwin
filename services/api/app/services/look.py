"""A quick engine look at one position, for judging a move someone just made or a line the coach wants to show."""

import threading
from functools import lru_cache

import chess
import chess.engine

from . import mistakes
from .chessmath import win_pct
from .engine import EngineUnavailable, open_engine  # noqa: F401  (re-exported)

GOOD = 3.0  # win-chance points: the move is as good as the best one
TIME_S = 0.6
_lock = threading.Lock()  # one at a time, apart from the long analysis jobs, which must not block an answer


def board_from(fen: str) -> chess.Board:
    parts = fen.split()
    board = chess.Board(" ".join(parts + ["0", "1"][: max(0, 6 - len(parts))]) if len(parts) in (4, 5) else fen)
    if not board.is_valid():
        raise ValueError("not a legal position")
    return board


def number_line(board: chess.Board, moves: list[chess.Move]) -> str:
    """'14. Nf3 Bg4 15. h3'"""
    return board.variation_san(moves) if moves else ""


def _win(score: chess.engine.PovScore, turn: bool) -> float:
    return win_pct(score.pov(turn).score(mate_score=10_000))


def _eval(score: chess.engine.PovScore) -> str:
    white = score.white()
    if white.is_mate():
        return f"mate in {abs(white.mate())} for {'White' if white.mate() > 0 else 'Black'}" if white.mate() else "checkmate"
    return f"{white.score() / 100:+.1f}"


def look(fen: str, moves: list[str] = (), lines: int = 1) -> dict:
    """The engine's best lines here, and how much each of `moves` (UCI) gives away against the best."""
    board = board_from(fen)
    wanted = []
    for uci in moves:
        m = chess.Move.from_uci(uci)
        if m not in board.legal_moves:
            raise ValueError(f"{uci} is not legal here")
        wanted.append(m)
    if board.is_game_over():
        return {"fen": board.fen(), "game_over": board.result(), "lines": [], "moves": {}}
    limit = chess.engine.Limit(depth=18, time=TIME_S)
    with _lock, open_engine() as engine:
        infos = engine.analyse(board, limit, multipv=min(lines, board.legal_moves.count()))
        infos = [i for i in (infos if isinstance(infos, list) else [infos]) if i.get("pv")]
        by_move = {i["pv"][0]: i for i in infos}
        for m in wanted:
            if m not in by_move:
                by_move[m] = engine.analyse(board, limit, root_moves=[m])
    top = max(_win(i["score"], board.turn) for i in by_move.values())
    best = max(by_move, key=lambda m: _win(by_move[m]["score"], board.turn))
    out_lines = [
        {"uci": i["pv"][0].uci(), "san": board.san(i["pv"][0]), "eval": _eval(i["score"]), "line": number_line(board, i["pv"][:6])}
        for i in sorted((by_move[m] for m in {i["pv"][0] for i in infos}), key=lambda i: -_win(i["score"], board.turn))
    ]
    judged = {}
    for m in wanted:
        i = by_move[m]
        pv = i.get("pv") or [m]
        judged[m.uci()] = {
            "uci": m.uci(), "san": board.san(m), "eval": _eval(i["score"]), "loss": round(max(0.0, top - _win(i["score"], board.turn)), 1),
            "reply": pv[1].uci() if len(pv) > 1 else None, "mated": (i["score"].pov(board.turn).mate() or 0) < 0, "line": number_line(board, pv[:6]),
        }
    return {"fen": board.fen(), "game_over": None, "best": {"uci": best.uci(), "san": board.san(best)}, "lines": out_lines, "moves": judged}


def _short(score: chess.engine.PovScore) -> str:
    """'+1.3', or 'M3' when White mates in three and '-M3' when Black does."""
    mate = score.white().mate()
    return _eval(score) if mate is None else f"{'-' if mate < 0 else ''}M{abs(mate)}"


@lru_cache(maxsize=2000)
def explore(fen: str, played: str | None = None, lines: int = 4) -> dict:
    """A position with the engine's top moves side by side, and the move from the game among them if one is given."""
    board = board_from(fen)
    move = chess.Move.from_uci(played) if played else None
    if move and move not in board.legal_moves:
        raise ValueError(f"{played} is not legal here")
    if board.is_game_over():
        won = {"1-0": 100.0, "0-1": 0.0}.get(board.result(), 50.0)
        why = "Checkmate" if board.is_checkmate() else "Stalemate" if board.is_stalemate() else "Draw"
        return {"eval": board.result(), "white_win": won, "game_over": why, "lines": [], "played": None}
    limit = chess.engine.Limit(depth=20, time=1.0)
    with _lock, open_engine() as engine:
        infos = engine.analyse(board, limit, multipv=min(lines, board.legal_moves.count()))
        infos = [i for i in infos if i.get("pv")]
        if move and all(i["pv"][0] != move for i in infos):
            extra = engine.analyse(board, limit, root_moves=[move])
            infos.append({**extra, "pv": extra.get("pv") or [move]})
    infos.sort(key=lambda i: -i["score"].pov(board.turn).score(mate_score=100_000))
    top = _win(infos[0]["score"], board.turn)
    rows = [
        {"uci": i["pv"][0].uci(), "san": board.san(i["pv"][0]), "eval": _short(i["score"]), "white_win": round(_win(i["score"], chess.WHITE), 1),
         "loss": round(max(0.0, top - _win(i["score"], board.turn)), 1), "line": number_line(board, i["pv"][:8])}
        for i in infos
    ]
    mine = next((r for r in rows if r["uci"] == played), None)
    # The game's move is listed apart only when it isn't one of the top moves.
    return {"eval": rows[0]["eval"], "white_win": rows[0]["white_win"], "game_over": None, "lines": rows[:lines], "played": mine}


def verdict(loss: float, is_best: bool) -> str:
    return "best" if is_best else "good" if loss <= GOOD else "fine" if loss < mistakes.MISTAKE else "mistake" if loss < 25 else "blunder"


def check(fen: str, uci: str) -> dict:
    r = look(fen, [uci])
    if r["game_over"]:
        raise ValueError("the game is over")
    m, best = r["moves"][uci], r["best"]
    v = verdict(m["loss"], best["uci"] == uci)
    board = board_from(fen)
    why = None
    if v in ("mistake", "blunder"):
        why = mistakes.describe(fen, uci, best["uci"], m["reply"], phase=_phase(board), gets_mated=m["mated"])["text"]
    return {"verdict": v, "san": m["san"], "loss": m["loss"], "best_uci": best["uci"], "best_san": best["san"], "line": m["line"], "best_line": r["lines"][0]["line"], "why": why}


def _phase(board: chess.Board) -> str:
    from .chessmath import phase_of

    return phase_of(board, board.ply(), "opening")
