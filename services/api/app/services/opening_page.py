"""One opening in depth, and which openings to suggest: to lean on strengths, to train weak spots, or for something new."""

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Game, Player
from . import style
from .opening_notes import NOTES
from .stats import Filters, openings

BY_NAME = {o["name"]: o for o in style.CATALOG}
STRUCT_WORD = {"closed": "a closed center", "semi_open": "a half-open center", "open": "an open center", "opposite_castling": "castling on opposite sides"}


def _sans(moves: str) -> list[str]:
    return [t for t in moves.replace(".", ". ").split() if not t.endswith(".")]


def _fen(sans: list[str]) -> str:
    b = chess.Board()
    for s in sans:
        b.push_san(s)
    return b.fen()


def _plays(o: dict, names) -> list[str]:
    return [n for n in names if any(m.lower() in n.lower() for m in o["matches"])]


def _card(o: dict) -> dict:
    return {k: o[k] for k in ("name", "side", "moves", "structure", "tension", "why")}


def library(session: Session, player: Player) -> dict:
    """Every opening in the catalog, marked with the player's own games, and three kinds of suggestions."""
    plan = style.plan(session, player, style.facts(session, player))
    mine = {}
    for side in ("white", "black"):
        rows = openings(session, player.id, Filters(color=side), group_by="variation", min_games=1)
        mine[side] = {r["name"]: r["stats"].games for r in rows}
    out, usual = [], []
    for o in style.CATALOG:
        games = sum(mine[o["side"]][n] for n in _plays(o, mine[o["side"]]))
        out.append({**_card(o), "games": games, "chosen": o["name"] in (player.repertoire or [])})
        if games >= 5:
            usual.append((games, o))
    # Something new: same kind of center or same sharpness as what they already choose a lot, not played yet.
    new = []
    for o in style.CATALOG:
        if next(x["games"] for x in out if x["name"] == o["name"]):
            continue
        like = [(g, u) for g, u in usual if u["structure"] == o["structure"] and u["tension"] == o["tension"]] or [(g, u) for g, u in usual if u["structure"] == o["structure"]]
        if like:
            g, u = max(like, key=lambda x: x[0])
            same = "the same kind of center and the same pace" if u["tension"] == o["tension"] else "the same kind of center"
            new.append((u["tension"] == o["tension"], g, {**_card(o), "reasons": [f"it has {same} as the {u['name']}, which you’ve had in {g} games"]}))
    new.sort(key=lambda x: (-x[0], -x[1]))
    picked: list[dict] = []
    for side in ("white", "black"):
        picked += [c for _, _, c in new if c["side"] == side][:2]
    return {"openings": out, "strengths": plan["lean_into_strengths"], "stretch": plan["train_weaknesses"], "discover": picked, "tested": plan["tested"]}


def choose(session: Session, player: Player, name: str, chosen: bool) -> list[str] | None:
    """Put an opening in the player's repertoire, or take it out. None if there is no such opening."""
    if name not in BY_NAME:
        return None
    mine = set(player.repertoire or [])
    mine = mine | {name} if chosen else mine - {name}
    player.repertoire = [o["name"] for o in style.CATALOG if o["name"] in mine] or None
    session.commit()
    return player.repertoire or []


def page(session: Session, player: Player, name: str) -> dict | None:
    o, n = BY_NAME.get(name), NOTES.get(name)
    if o is None or n is None:
        return None
    verdicts = style._verdicts(session, player)
    fit = []
    for dim, label in (("structure", style.STRUCT_LABEL), ("tension", style.TENSION_LABEL)):
        kind = verdicts.get(dim, {}).get(o[dim])
        if kind:
            fit.append({"kind": kind, "text": f"It leads to {label[o[dim]]}, {'a tested strength of yours' if kind == 'strength' else 'where you lose more than players at your rating'}."})
    games = [g for g in session.scalars(select(Game).where(Game.player_id == player.id, Game.color == o["side"], Game.opening_name.is_not(None)).order_by(Game.played_at.desc()))
             if _plays(o, [g.opening_name])]
    rated = [g for g in games if g.expected_score is not None]
    record = {
        "games": len(games), "score_pct": round(100 * sum(g.score for g in games) / len(games)) if games else None,
        "expected_pct": round(100 * sum(g.expected_score for g in rated) / len(rated)) if rated else None,
    }
    line, opening = n["line"].split(), _sans(o["moves"])
    quiz = {"fen": _fen(line), "line": line, "options": [{"plan": p, "san": s, "why": w, "best": i == 0} for i, (p, s, w) in enumerate(n["options"])]}
    similar = [c["name"] for c in style.CATALOG if c["side"] == o["side"] and c["name"] != name and c["structure"] == o["structure"]][:3]
    # Games by stronger players they have imported, as models to play through.
    models = session.execute(
        select(Game, Player).join(Player, Player.id == Game.player_id)
        .where(Player.user_id == player.user_id, Player.id != player.id, Game.color == o["side"], Game.result == "win", Game.player_rating >= 2300, Game.opening_name.is_not(None))
        .order_by(Game.player_rating.desc()).limit(3000)
    ).all()
    models = [(g, p) for g, p in models if _plays(o, [g.opening_name])][:3]
    return {
        **_card(o), "chosen": name in (player.repertoire or []), "center": STRUCT_WORD[o["structure"]], "opening": opening, "fen": _fen(opening), **{k: n[k] for k in ("structure", "plans", "theirs", "breaks", "end")},
        "kind": {"structure": o["structure"], "tension": o["tension"]}, "fit": fit, "record": record, "quiz": quiz, "similar": similar,
        "examples": [{"id": g.id, "opponent": g.opp_name, "result": g.result, "date": g.played_at.date().isoformat(), "name": g.opening_name} for g in games[:5]],
        "models": [{"id": g.id, "handle": p.handle, "player": p.display_name, "rating": g.player_rating, "opponent": g.opp_name, "date": g.played_at.date().isoformat(), "url": g.url} for g, p in models],
    }
