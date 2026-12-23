"""Predict Yourself: a position from the player's own games, not saying which one or what happened.

They choose a move today, guess what they played back then, and guess what their twin would play. Then everything is
shown at once, with a short explanation of what has (or hasn't) changed.
"""

import hashlib

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player, SelfPrediction, TwinModel
from . import look, mistakes, twin
from .engine import EngineUnavailable
from .study import _now

FIRST_PLY = 17  # after the opening moves everyone knows by heart
BETTER = 5.0  # win-chance points between two moves before one is called better


def _order(player: Player, game_id: int, ply: int) -> str:
    return hashlib.sha256(f"{player.id}|{game_id}|{ply}".encode()).hexdigest()


def _real_choice(m: Move, last: str | None) -> bool:
    """Not a forced answer: no check to parry, no obvious recapture, plenty of legal moves."""
    board = chess.Board(f"{m.fen_before} 0 1")
    return not board.is_check() and not (last and last[2:4] == m.uci[2:4]) and board.legal_moves.count() >= 15


def positions(session: Session, player: Player, limit: int) -> list[dict]:
    """Half were mistakes and half were good moves, so being asked doesn't give away which it was."""
    seen = set(session.execute(select(SelfPrediction.game_id, SelfPrediction.ply).where(SelfPrediction.player_id == player.id)).all())
    used = {g for g, _ in seen}
    rows = session.execute(
        select(Move, Game)
        .join(Game, Move.game_id == Game.id)
        .where(
            Game.player_id == player.id, Move.by_player.is_(True), Move.ply >= FIRST_PLY, Move.win_pct_before.between(20, 80),
            Move.win_pct_loss.is_not(None), (Move.time_pressure.is_(None)) | (Move.time_pressure.is_(False)),
        )
    ).all()
    slips = [r for r in rows if r[0].win_pct_loss >= mistakes.MISTAKE and r[0].best_uci]
    good = [r for r in rows if r[0].win_pct_loss < 3]
    out: list[dict] = []
    pools = []
    for pool in (slips, good):
        pool.sort(key=lambda r: (r[1].id in used, _order(player, r[1].id, r[0].ply)))
        pools.append(iter(pool))
    games: set[int] = set()
    turn, dry = 0, 0
    while len(out) < limit and dry < 2:
        for m, g in pools[turn % 2]:
            if g.id in games or (g.id, m.ply) in seen:
                continue
            last = session.scalar(select(Move.uci).where(Move.game_id == g.id, Move.ply == m.ply - 1))
            if not _real_choice(m, last):
                continue
            games.add(g.id)
            out.append({"game_id": g.id, "ply": m.ply, "fen": f"{m.fen_before} 0 {(m.ply + 1) // 2}", "color": g.color, "last": last})
            dry = 0
            break
        else:
            dry += 1
        turn += 1
    out.sort(key=lambda p: _order(player, p["ply"], p["game_id"]))  # so the order doesn't alternate either
    return out


def record(session: Session, player: Player) -> dict:
    rows = list(session.scalars(select(SelfPrediction).where(SelfPrediction.player_id == player.id)))
    judged = [r for r in rows if r.today_loss is not None and r.original_loss is not None]
    twins = [r for r in rows if r.twin_right is not None]
    return {
        "answered": len(rows), "recalled": sum(r.recalled for r in rows), "twin_asked": len(twins), "twin_right": sum(r.twin_right for r in twins),
        "judged": len(judged), "better": sum(r.original_loss - r.today_loss >= BETTER for r in judged), "worse": sum(r.today_loss - r.original_loss >= BETTER for r in judged),
    }


def _model(session: Session, player: Player) -> TwinModel | None:
    return session.scalar(select(TwinModel).where(TwinModel.player_id == player.id)) if twin.policy_available() else None


def session_for_player(session: Session, player: Player, limit: int) -> dict:
    return {"twin": _model(session, player) is not None, "positions": positions(session, player, limit), "record": record(session, player)}


def _explain(g: Game, then: dict, now: dict, best: str, why: str | None, recalled: bool, twin_san: str | None) -> list[str]:
    when = g.played_at.strftime("%B %Y")
    out = []
    old, new = then["san"], now["san"]
    a, b = then["loss"], now["loss"]
    if then["uci"] == now["uci"]:
        if a >= mistakes.MISTAKE:
            out.append(f"You would make the same mistake again. {why or best + ' was better.'}")
        elif then["san"] == best:
            out.append(f"You chose {new} again, and it’s the engine’s move too.")
        else:
            out.append(f"Same decision as in {when}. {new} holds up, so this is a steady part of how you play.")
    elif b is None:
        out.append(f"You see it differently now: {old} in {when}, {new} today." + (f" {why}" if why else ""))
    elif a - b >= BETTER:
        out.append(f"You’ve improved here. In {when}: {why or old + ' gave something away.'} Today’s {new} is {'the engine’s move' if new == best else 'clearly better'}.")
    elif b - a >= BETTER:
        out.append(f"Your first instinct was better. {old} in {when} was stronger than {new} today. {now.get('why') or ''}".strip())
    elif min(a, b) >= mistakes.MISTAKE:
        out.append(f"Different move, same trouble: both miss {best}. {why or ''}".strip())
    else:
        out.append(f"Two different moves of about the same quality: {old} in {when}, {new} today.")
    out.append("You knew what you had played." if recalled else f"You expected something else from yourself: you had played {old}.")
    if twin_san:
        out.append(f"Your twin would play {twin_san}" + (", like you did." if twin_san == then["san"] else ", like you today." if twin_san == now["san"] else "."))
    return out


def answer(session: Session, player: Player, game_id: int, ply: int, today: str, original: str, twin_guess: str | None) -> dict:
    g = session.get(Game, game_id)
    m = session.scalar(select(Move).where(Move.game_id == game_id, Move.ply == ply))
    if g is None or g.player_id != player.id or m is None or not m.by_player:
        raise LookupError("Position not found")
    board = chess.Board(f"{m.fen_before} 0 {(ply + 1) // 2}")
    for uci in filter(None, (today, original, twin_guess)):
        if chess.Move.from_uci(uci) not in board.legal_moves:
            raise ValueError(f"{uci} is not legal here")
    san = lambda uci: board.san(chess.Move.from_uci(uci))  # noqa: E731
    model = twin.at_speed(_model(session, player), g.speed)
    favorite = twin.predict(model, board.fen(), model.rating)["moves"][0] if model is not None else None
    reason = mistakes.explain(session, player, game_id, ply)
    session.commit()  # nothing open while the engine thinks
    best = m.best_uci or m.uci
    then = {"uci": m.uci, "san": m.san, "loss": round(m.win_pct_loss or 0.0, 1)}
    now: dict = {"uci": today, "san": san(today), "loss": then["loss"] if today == m.uci else 0.0 if today == best else None}
    try:
        # Both moves from one search, so they can be compared with each other.
        r = look.look(board.fen(), list(dict.fromkeys([m.uci, today, best])))
        best = r["best"]["uci"]
        then["loss"], now["loss"] = r["moves"][m.uci]["loss"], r["moves"][today]["loss"]
        if now["loss"] >= mistakes.MISTAKE:
            now["why"] = mistakes.describe(m.fen_before, today, best, r["moves"][today]["reply"], phase=m.phase, gets_mated=r["moves"][today]["mated"])["text"]
        if then["loss"] >= mistakes.MISTAKE and (reason is None or best != m.best_uci):
            reason = mistakes.describe(m.fen_before, m.uci, best, r["moves"][m.uci]["reply"], phase=m.phase, gets_mated=r["moves"][m.uci]["mated"])
    except EngineUnavailable:
        pass
    why = reason["text"] if reason and then["loss"] >= mistakes.MISTAKE else None
    recalled = original == m.uci
    twin_right = twin_guess == favorite["uci"] if favorite and twin_guess else None
    session.add(SelfPrediction(
        player_id=player.id, game_id=game_id, ply=ply, today_uci=today, original_guess=original, twin_guess=twin_guess, recalled=recalled,
        twin_right=twin_right, today_loss=now["loss"], original_loss=then["loss"], created_at=_now(),
    ))
    session.commit()
    return {
        "game": {"opponent": g.opp_name, "date": g.played_at.date().isoformat(), "opening": g.opening_name, "result": g.result},
        "original": then, "today": now, "best": {"uci": best, "san": san(best)}, "guess": {"original": san(original), "twin": san(twin_guess) if twin_guess else None},
        "twin": {"uci": favorite["uci"], "san": favorite["san"], "pct": favorite["pct"]} if favorite else None,
        "recalled": recalled, "twin_right": twin_right, "concept": {"key": reason["key"], "title": reason["title"]} if why else None,
        "explanation": _explain(g, then, now, san(best), why, recalled, favorite["san"] if favorite else None), "record": record(session, player),
    }
