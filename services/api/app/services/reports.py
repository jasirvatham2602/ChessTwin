"""The Twin Report: one month as a short story, from findings that already pass the app's own checks.

Written once, in the background, after the month is over. Most players don't change measurably in a month, so "steady" is
an ordinary answer: a habit or a style only "changed" when the difference is larger than chance would explain. The older
twin is trained here on the games from before the month, so it needs no copy saved in advance.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import datetime

import chess
import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player, TwinReport
from . import chessprint, mistakes, twin
from .background import CannotDo
from .study import _now

MIN_GAMES = 20
BEFORE = 100  # games before the month to compare with
COMEBACK = 25.0  # win chance that counts as lost
TWIN_GAMES = 400
MIN_MOVES = 100


def bounds(month: str) -> tuple[datetime, datetime]:
    try:
        a = datetime.strptime(month, "%Y-%m")
    except ValueError as exc:
        raise ValueError("Months look like 2026-12.") from exc
    return a, datetime(a.year + a.month // 12, a.month % 12 + 1, 1)


def months(session: Session, player: Player) -> list[dict]:
    """Finished months with enough games, newest first, and whether their report exists."""
    n: Counter = Counter(d.strftime("%Y-%m") for d in session.scalars(select(Game.played_at).where(Game.player_id == player.id)))
    have = set(session.scalars(select(TwinReport.month).where(TwinReport.player_id == player.id)))
    now = _now().strftime("%Y-%m")
    return [{"month": m, "games": k, "ready": m in have} for m, k in sorted(n.items(), reverse=True) if k >= MIN_GAMES and m < now][:12]


def get(session: Session, player: Player, month: str) -> TwinReport | None:
    return session.scalar(select(TwinReport).where(TwinReport.player_id == player.id, TwinReport.month == month))


def _games(session: Session, player: Player, *where, limit: int | None = None) -> list:
    return session.execute(
        select(Game.id, Game.played_at, Game.player_rating, Game.opp_rating, Game.color, Game.opening_family, Game.opp_name, Game.speed, Game.result, Game.score, Game.expected_score, Game.has_evals, Game.num_plies, Game.source_id)
        .where(Game.player_id == player.id, *where).order_by(Game.played_at.desc(), Game.id.desc()).limit(limit)
    ).all()


def _summary(session: Session, player: Player, games: list) -> dict:
    count = Counter(g.result for g in games)
    rated = [g for g in games if g.expected_score is not None]
    diff = sum(g.score - g.expected_score for g in rated)
    # The spread of a sum of results around their expectations.
    spread = math.sqrt(sum(max(g.expected_score * (1 - g.expected_score), 0.02) for g in rated)) if rated else 0
    speed = Counter(g.speed for g in games if g.player_rating).most_common(1)
    main = [g.player_rating for g in reversed(games) if speed and g.speed == speed[0][0] and g.player_rating]
    verdict = "steady" if not rated or abs(diff) < 1.96 * spread else "above" if diff > 0 else "below"
    line = {
        "steady": "A steady month: you scored about what your ratings predict.",
        "above": f"A strong month: {diff:.1f} points more than your ratings predict.",
        "below": f"A hard month: {-diff:.1f} points fewer than your ratings predict.",
    }[verdict]
    return {"games": len(games), "wins": count["win"], "draws": count["draw"], "losses": count["loss"], "line": line, "verdict": verdict,
            "rating": {"speed": speed[0][0], "from": main[0], "to": main[-1], "games": len(main)} if len(main) >= 5 else None}


def _best(session: Session, player: Player, games: list) -> dict | None:
    """A game won from a lost position, or else the highest-rated opponent beaten."""
    won = {g.id: g for g in games if g.result == "win"}
    if not won:
        return None
    low = session.execute(
        select(Move.game_id, Move.ply, Move.fen_before, Move.win_pct_before, Move.uci, Move.san).where(Move.game_id.in_(won), Move.by_player.is_(True), Move.win_pct_before.is_not(None))
        .order_by(Move.win_pct_before, Move.ply).limit(1)
    ).first()
    if low and low.win_pct_before <= COMEBACK:
        g = won[low.game_id]
        n = (low.ply + 1) // 2
        return {"kind": "comeback", "title": "You won this one from here.", "text": f"Against {g.opp_name}, your winning chances were down to {round(low.win_pct_before)}% at move {n}. You kept going and won.",
                "fen": f"{low.fen_before} 0 {n}", "uci": low.uci, "color": g.color, "game_id": g.id, "ply": low.ply}
    rated = [g for g in won.values() if g.opp_rating and g.player_rating]
    if not rated:
        return None
    g = max(rated, key=lambda g: g.opp_rating - g.player_rating)
    last = session.execute(select(Move.ply, Move.fen_after, Move.uci).where(Move.game_id == g.id).order_by(Move.ply.desc()).limit(1)).first()
    if last is None:
        return None
    gap = g.opp_rating - g.player_rating
    return {"kind": "win", "title": "Your best win.", "text": f"You beat {g.opp_name}, rated {g.opp_rating}" + (f", {gap} points above you." if gap > 0 else "."),
            "fen": f"{last.fen_after} 0 {last.ply // 2 + 1}", "uci": last.uci, "color": g.color, "game_id": g.id, "ply": last.ply}


def _rate_changed(k1: int, n1: int, k2: int, n2: int) -> str:
    """Whether k1 in n1 games differs from k2 in n2 (counts of mistakes, so compared as rates)."""
    if not n1 or not n2 or k1 + k2 < 10:
        return "steady"
    share = n1 / (n1 + n2)
    z = (k1 - (k1 + k2) * share) / math.sqrt((k1 + k2) * share * (1 - share))
    return "more" if z > 1.96 else "less" if z < -1.96 else "steady"


def _habit(session: Session, player: Player, now: list, before: list) -> dict | None:
    a, b = {g.id for g in now if g.has_evals}, {g.id for g in before if g.has_evals}
    if len(a) < 10:
        return None
    names = mistakes.named(session, player)
    loss = {(g, p): x for g, p, x in session.execute(select(Move.game_id, Move.ply, Move.win_pct_loss).where(Move.game_id.in_(a), Move.by_player.is_(True), Move.win_pct_loss >= mistakes.MISTAKE)).all()}
    cost: dict[str, float] = defaultdict(float)
    k1, k2 = Counter(), Counter()
    worst: dict[str, tuple[float, int, int, str]] = {}
    for (g, ply), (key, why) in names.items():
        if key in mistakes.CATCH_ALL:
            continue
        if g in a:
            x = loss.get((g, ply), 0.0)
            cost[key] += x
            k1[key] += 1
            worst[key] = max(worst.get(key, (0.0, 0, 0, "")), (x, g, ply, why))
        elif g in b:
            k2[key] += 1
    if not cost:
        return None
    key = max(cost, key=cost.get)
    if k1[key] < 2:
        return None
    verdict = _rate_changed(k1[key], len(a), k2[key], len(b))
    _, g, ply, why = worst[key]
    said = {"more": "That is more often than before.", "less": "That is less often than before: it’s fading.", "steady": "That is about as often as before."}[verdict] if len(b) >= 10 else ""
    return {"key": key, "title": mistakes.CONCEPTS[key][1], "count": k1[key], "games": len(a), "before": k2[key], "games_before": len(b), "verdict": verdict,
            "text": f"{k1[key]} times in {len(a)} analyzed games. {said}".strip(), "advice": mistakes.CONCEPTS[key][3], "example": {"game_id": g, "ply": ply, "text": why}}


def _style(session: Session, player: Player, now: list, before: list) -> dict | None:
    if min(len(now), len(before)) < chessprint.MIN_PERIOD:
        return None
    todo = chessprint._missing(session, [*now, *before])
    if todo:
        chessprint.measure_games(session, todo)
    e = chessprint.between(session, player, before, now)
    changes = [c for c in e["changes"]][:2]
    return {**{k: e[k] for k in ("then_visual", "now_visual", "then_preference", "now_preference")}, "changes": changes,
            "text": " ".join(c["text"] for c in changes) if changes else "Your style held steady. Nothing moved more than chance would explain."}


def _old_twin(session: Session, player: Player, now: list, first: datetime) -> dict | None:
    """How well a twin that knows only the games from before this month predicts it."""
    from .spar import fit_games

    old = _games(session, player, Game.played_at < first, limit=TWIN_GAMES)[::-1]
    if len(old) < MIN_GAMES:
        return None
    try:
        with twin._train_lock:
            model = fit_games(session, player, old)
    except ValueError:
        return None
    ids = {g.id: g for g in now}
    moves = session.execute(
        select(Move.game_id, Move.ply, Move.fen_before, Move.uci, Move.san, Move.best_uci, Move.win_pct_loss).where(Move.game_id.in_(ids), Move.by_player.is_(True), Move.ply > 16).order_by(Move.game_id, Move.ply).limit(3000)
    ).all()
    boards = [chess.Board(f"{m.fen_before} 0 1") for m in moves]
    if len(boards) < MIN_MOVES:
        return None
    hit = usual = 0
    grown = None
    for i in range(0, len(boards), 256):
        for m, b, (legal, p, g) in zip(moves[i : i + 256], boards[i : i + 256], twin._distributions(boards[i : i + 256], model, model.rating), strict=True):
            top, typical = int(np.argmax(p)), int(np.argmax(g))
            hit += legal[top].uci() == m.uci
            usual += legal[typical].uci() == m.uci
            # The older you had a clear favorite, and this time you found the engine's move instead.
            if m.best_uci == m.uci and legal[top].uci() != m.uci and p[top] >= 0.45 and (grown is None or p[top] > grown[0]):
                grown = (float(p[top]), m, b.san(legal[top]), legal[top].uci())
    out = {"moves": len(boards), "same_pct": round(100 * hit / len(boards)), "typical_pct": round(100 * usual / len(boards)), "games_before": len(old), "example": None}
    gap = out["same_pct"] - out["typical_pct"]
    said = "So this month you still played like the earlier you." if gap >= 3 else "So this month, knowing your old habits didn’t help it predict you."
    out["text"] = f"A twin trained only on your earlier games guessed {out['same_pct']}% of your moves exactly. For a typical player of your rating it would be {out['typical_pct']}%. " + said
    if grown:
        _, m, san, uci = grown
        n = (m.ply + 1) // 2
        out["example"] = {"text": f"The earlier you would most likely have played {san}. You played {m.san}, the engine’s move.", "fen": f"{m.fen_before} 0 {n}", "old_uci": uci, "uci": m.uci, "color": ids[m.game_id].color, "game_id": m.game_id, "ply": m.ply}
    return out


def build(session: Session, player: Player, month: str) -> TwinReport:
    first, end = bounds(month)
    if end > _now():
        raise CannotDo("That month isn’t over yet.")
    done = get(session, player, month)
    if done:
        return done
    now = _games(session, player, Game.played_at >= first, Game.played_at < end)
    if len(now) < MIN_GAMES:
        raise CannotDo(f"A report needs {MIN_GAMES} games in the month. There are {len(now)}.")
    before = _games(session, player, Game.played_at < first, limit=BEFORE)
    habit = _habit(session, player, now, before)
    data = {"summary": _summary(session, player, now), "best": _best(session, player, now), "habit": habit, "style": None, "twin": None}
    if twin.policy_available():
        data["style"] = _style(session, player, now[: chessprint.MAX_GAMES], before)
        data["twin"] = _old_twin(session, player, now, first)
    data["goal"] = {"text": habit["advice"], "concept": habit["key"], "title": habit["title"]} if habit else None
    row = TwinReport(player_id=player.id, month=month, created_at=_now(), data=data)
    session.add(row)
    session.commit()
    return row


def due(session: Session, player: Player) -> str | None:
    """Last month, if it has enough games and no report yet."""
    now = _now()
    last = f"{now.year - (now.month == 1)}-{(now.month - 2) % 12 + 1:02d}"
    first, end = bounds(last)
    if get(session, player, last):
        return None
    n = session.scalar(select(func.count(Game.id)).where(Game.player_id == player.id, Game.played_at >= first, Game.played_at < end))
    return last if n >= MIN_GAMES else None
