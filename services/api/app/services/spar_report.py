"""What a practice game says: how accurate it was, the costliest moves, how the positions the Anti-Twin aimed for
went, and where a past self would have chosen differently."""

import chess
import chess.engine
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player
from . import look, mistakes, twin
from .chessmath import phase_of
from .engine import open_engine
from .features import position_features

MAX_DECISIONS = 60
PER_MOVE_S = 0.12
MIN_IN_AIM = 4  # decisions in the aimed-at positions before saying how they went
CLEARLY = 30.0  # percent: the past self has a real favorite


def usual_loss(session: Session, player: Player, dim: str, value: str) -> float | None:
    """Win-chance points per move the player gives away in this kind of position in their real games."""
    n, mean = session.execute(
        select(func.count(Move.id), func.avg(Move.win_pct_loss)).join(Game, Game.id == Move.game_id)
        .where(Game.player_id == player.id, Move.by_player.is_(True), getattr(Move, dim) == value, Move.win_pct_loss.is_not(None))
    ).one()
    return round(float(mean), 1) if n >= 50 else None


def report(session: Session, player: Player, moves: list[str], offset: int, black: bool, version: int | None, aim: list[str]) -> dict:
    from .spar import version_model
    from .style import STRUCT_LABEL, TENSION_LABEL

    me = chess.BLACK if black else chess.WHITE
    board, phase, mine = chess.Board(), "opening", []
    for i, uci in enumerate(moves):
        if board.is_game_over():
            raise ValueError("Moves after the end of the game")
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError(f"Illegal move {uci}")
        phase = phase_of(board, i + 1, phase)
        if i >= offset and board.turn == me:
            f = position_features(board, phase)
            mine.append({"ply": i + 1, "board": board.copy(stack=False), "move": move, "phase": phase, "structure": f.structure, "tension": f.tension})
        board.push(move)
    if not mine:
        raise ValueError("Play a move first.")
    mine = mine[:MAX_DECISIONS]
    old = version_model(session, player, version) if version else None
    if old is not None:
        for d, (legal, p, _) in zip(mine, twin._distributions([d["board"] for d in mine], old, old.rating), strict=True):
            k = int(p.argmax())
            d["past"], d["past_pct"] = legal[k], 100 * float(p[k])
    usual = {}
    for v in aim:
        dim = "structure" if v in STRUCT_LABEL else "tension" if v in TENSION_LABEL else None
        if dim:
            usual[v] = (dim, {**STRUCT_LABEL, **TENSION_LABEL}[v], usual_loss(session, player, dim, v))
    session.commit()  # nothing open while the engine thinks
    with look._lock, open_engine() as engine:
        limit = chess.engine.Limit(time=PER_MOVE_S, depth=16)
        for d in mine:
            b = d["board"]
            infos = {i["pv"][0]: i for i in engine.analyse(b, limit, multipv=min(3, b.legal_moves.count())) if i.get("pv")}
            for m in (d["move"], d.get("past")):
                if m is not None and m not in infos:
                    infos[m] = engine.analyse(b, limit, root_moves=[m])
            win = {m: look._win(i["score"], b.turn) for m, i in infos.items()}
            top = max(win.values())
            d["best"] = max(win, key=win.get)
            d["loss"] = top - win[d["move"]]
            d["reply"] = (infos[d["move"]].get("pv") or [None, None])[1:2]
            d["mated"] = (infos[d["move"]]["score"].pov(b.turn).mate() or 0) < 0
            if d.get("past") is not None:
                d["past_loss"] = top - win[d["past"]]
    costly = sorted((d for d in mine if d["loss"] >= mistakes.MISTAKE), key=lambda d: -d["loss"])[:3]
    out: dict = {
        "decisions": len(mine), "loss_per_move": round(sum(d["loss"] for d in mine) / len(mine), 1),
        "good": sum(d["loss"] <= look.GOOD for d in mine), "mistakes": sum(d["loss"] >= mistakes.MISTAKE for d in mine),
        "costly": [
            {"ply": d["ply"], "fen": d["board"].fen(), "san": d["board"].san(d["move"]), "uci": d["move"].uci(), "best_uci": d["best"].uci(), "best_san": d["board"].san(d["best"]), "loss": round(d["loss"], 1),
             **{k: v for k, v in mistakes.describe(d["board"].fen(), d["move"].uci(), d["best"].uci(), d["reply"][0].uci() if d["reply"] and d["reply"][0] else None, phase=d["phase"], gets_mated=d["mated"]).items() if k in ("title", "text")}}
            for d in costly
        ],
        "aim": [], "past": None,
    }
    for v, (dim, label, normal) in usual.items():
        there = [d for d in mine if d[dim] == v]
        out["aim"].append({
            "key": v, "label": label, "moves": len(there), "of": len(mine), "usual": normal,
            "loss": round(sum(d["loss"] for d in there) / len(there), 1) if len(there) >= MIN_IN_AIM else None,
        })
    if old is not None:
        other = [d for d in mine if d["past"] != d["move"] and d["past_pct"] >= CLEARLY]
        gain = lambda d: d["past_loss"] - d["loss"]  # noqa: E731
        shown = sorted((d for d in other if abs(gain(d)) >= 5), key=lambda d: -abs(gain(d)))[:4]
        out["past"] = {
            "same": sum(d["past"] == d["move"] for d in mine), "different": len(other), "better": sum(gain(d) >= 5 for d in other), "worse": sum(gain(d) <= -5 for d in other),
            "examples": [
                {"ply": d["ply"], "fen": d["board"].fen(), "you": d["board"].san(d["move"]), "you_uci": d["move"].uci(), "past": d["board"].san(d["past"]), "past_uci": d["past"].uci(),
                 "past_pct": round(d["past_pct"]), "gain": round(gain(d), 1)}
                for d in shown
            ],
        }
    return out
