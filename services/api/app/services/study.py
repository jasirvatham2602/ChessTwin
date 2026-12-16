"""The study plan (Phase 6): turn verified findings into what to keep, review and train.

- keep: openings and kinds of positions where the player clearly does well;
- review: openings that clearly underperform, with the line inside them where results drop most
  and whether the problem starts in the opening (bad eval on leaving it) or later;
- train: kinds of positions and time-trouble habits that are clear weaknesses, each with drills.

Drills are the player's own costly moves where the engine's better move is known: the position
before the mistake, to solve again.
"""

from collections import defaultdict
from datetime import UTC, datetime, timedelta

import chess
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DrillAttempt, Game, Move, Player
from . import mistakes
from .chessmath import START_KEY
from .insights import get_insights
from .stats import exit_eval_summary

MISTAKE = 10.0
# Days until the next review after 0, 1, 2, … correct answers in a row (a miss resets to 0).
INTERVALS = [0, 1, 3, 7, 21, 60]
MASTERED_BOX = 3


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def drill_progress(session: Session, player: Player) -> dict[tuple[int, int], dict]:
    """(game_id, ply) -> {box, last, due, attempts} from the attempt history."""
    rows = session.scalars(
        select(DrillAttempt).where(DrillAttempt.player_id == player.id).order_by(DrillAttempt.attempted_at, DrillAttempt.id)
    )
    out: dict[tuple[int, int], dict] = {}
    for a in rows:
        st = out.setdefault((a.game_id, a.ply), {"box": 0, "attempts": 0, "last": None})
        st["box"] = st["box"] + 1 if a.correct else 0
        st["attempts"] += 1
        st["last"] = a.attempted_at
    for st in out.values():
        st["due"] = st["last"] + timedelta(days=INTERVALS[min(st["box"], len(INTERVALS) - 1)])
    return out


def record_attempt(session: Session, player: Player, game_id: int, ply: int, correct: bool, when: datetime | None = None) -> dict:
    session.add(DrillAttempt(player_id=player.id, game_id=game_id, ply=ply, correct=correct, attempted_at=when or _now()))
    session.commit()
    st = drill_progress(session, player)[(game_id, ply)]
    return {"box": st["box"], "next_review": st["due"].isoformat(), "mastered": st["box"] >= MASTERED_BOX}
MIN_LINE_GAMES = 6


def _line_to_review(session: Session, player: Player, color: str, family: str) -> dict | None:
    """The position inside this opening where the player's results drop the most."""
    games = {
        g.id: g
        for g in session.scalars(
            select(Game).where(Game.player_id == player.id, Game.color == color, Game.opening_family == family)
        )
    }
    if len(games) < MIN_LINE_GAMES:
        return None
    moves = session.execute(
        select(Move.game_id, Move.ply, Move.san, Move.fen_after)
        .where(Move.game_id.in_(games), Move.ply <= 20)
        .order_by(Move.game_id, Move.ply)
    ).all()
    reach: dict[str, set[int]] = defaultdict(set)
    path: dict[str, list[str]] = {}
    depth: dict[str, int] = {}
    current: list[str] = []
    last_game = None
    for gid, ply, san, fen_after in moves:
        if gid != last_game:
            current, last_game = [], gid
        current.append(san)
        reach[fen_after].add(gid)
        if fen_after not in path:
            path[fen_after] = list(current)
            depth[fen_after] = ply
    overall = sum(g.score - (g.expected_score or 0.5) for g in games.values()) / len(games)
    best = None
    for fen, ids in reach.items():
        if len(ids) < MIN_LINE_GAMES or fen == START_KEY:
            continue
        delta = sum(games[i].score - (games[i].expected_score or 0.5) for i in ids) / len(ids)
        # Prefer deeper positions that are clearly worse than the opening overall.
        key = (delta - overall) - 0.002 * depth[fen]
        if delta < overall and (best is None or key < best[0]):
            best = (key, fen, ids, delta)
    if best is None:
        return None
    _, fen, ids, delta = best
    sans = path[fen]
    movetext = " ".join(f"{i // 2 + 1}. {s}" if i % 2 == 0 else s for i, s in enumerate(sans))
    return {
        "fen": f"{fen} 0 1",
        "moves": movetext,
        "games": len(ids),
        "delta_pct": round(100 * delta, 1),
        "exit_eval": exit_eval_summary([games[i].exit_eval_cp for i in ids if games[i].exit_eval_cp is not None]),
    }


def study_plan(session: Session, player: Player) -> dict:
    cards = get_insights(session, player)
    # When the rating-peer model has an opinion about a kind of position, use that card.
    peer_keys = {c.key.removeprefix("peer_") for c in cards if c.dimension.startswith("peer_")}
    keep, review, train = [], [], []
    for c in cards:
        d = c.data or {}
        if c.dimension == "opening":
            if c.kind == "strength":
                keep.append(
                    {
                        "key": c.key,
                        "title": c.label,
                        "why": c.claim,
                        "action": "Keep it in your repertoire. Your results here are clearly above what your ratings predict.",
                        "opening": {"name": d.get("name"), "color": d.get("color")},
                    }
                )
            elif c.kind == "weakness":
                line = _line_to_review(session, player, d.get("color"), d.get("name"))
                exit_cp = (d.get("exit_eval") or {}).get("median_cp")
                if exit_cp is not None and exit_cp <= -30:
                    action = "You tend to leave the opening worse. Study the main line and the key ideas behind it, or try a different line."
                elif exit_cp is not None:
                    action = "You leave the opening about level, so results drop later. Review the middlegames that arise from it rather than the moves."
                else:
                    action = "Review your games in this opening to see where they go wrong."
                review.append(
                    {"key": c.key, "title": c.label, "why": c.claim, "action": action, "line": line,
                     "opening": {"name": d.get("name"), "color": d.get("color")}}
                )
            continue
        if c.dimension in ("phase", "structure", "tension", "time_pressure", "cluster") and c.key in peer_keys:
            continue  # superseded by its rating-peer version below
        base = c.dimension.removeprefix("peer_")
        if base not in ("phase", "structure", "tension", "time_pressure", "cluster") and c.dimension != "peer":
            continue
        if c.dimension == "peer":
            continue  # the overall comparison is context, not a study item
        value = d.get("value")
        if c.kind == "weakness":
            if base == "time_pressure":
                action = "Practice faster play: keep more time for the late middlegame, and use increment games for a while."
            else:
                action = "Solve the drills below, taken from your own games in these positions, then play training games aiming for them."
            train.append(
                {"key": c.key, "title": c.label, "why": c.claim, "action": action,
                 "drills": {"dimension": base, "value": str(value).lower() if isinstance(value, bool) else value}}
            )
        elif c.kind == "strength":
            keep.append({"key": c.key, "title": c.label, "why": c.claim,
                         "action": "Steer toward these positions when you have the choice."})
    train.sort(key=lambda t: -abs((next((c.data for c in cards if c.key == t["key"]), {}) or {}).get("diff") or 0))
    summary = drill_summary(session, player)
    return {"keep": keep, "review": review, "train": train, "drills_available": summary["total"], "drill_progress": summary}


def _drill_query(player: Player):
    return (
        select(Move, Game)
        .join(Game, Move.game_id == Game.id)
        .where(
            Game.player_id == player.id,
            Move.by_player.is_(True),
            Move.best_uci.is_not(None),
            Move.win_pct_loss >= MISTAKE,
        )
    )


def count_drills(session: Session, player: Player) -> int:
    return len(session.execute(_drill_query(player)).all())


def drill_summary(session: Session, player: Player) -> dict:
    progress = drill_progress(session, player)
    now = _now()
    return {
        "total": count_drills(session, player),
        "practiced": len(progress),
        "due": sum(1 for st in progress.values() if st["due"] <= now),
        "mastered": sum(1 for st in progress.values() if st["box"] >= MASTERED_BOX),
    }


def drill_out(m: Move, g: Game, st: dict | None = None) -> dict | None:
    """One costly move as a position to solve again."""
    board = chess.Board(f"{m.fen_before} 0 1")
    try:
        best = chess.Move.from_uci(m.best_uci)
        if best not in board.legal_moves:
            return None
        best_san = board.san(best)
    except ValueError:
        return None
    return {
        "game_id": g.id,
        "ply": m.ply,
        "fen": board.fen(),
        "color": g.color,
        "played_san": m.san,
        "played_uci": m.uci,
        "best_uci": m.best_uci,
        "best_san": best_san,
        "win_pct_loss": round(m.win_pct_loss, 1),
        "opponent": g.opp_name,
        "date": g.played_at.date().isoformat(),
        "opening": g.opening_name,
        "status": "review" if st else "new",
        "box": st["box"] if st else 0,
    }


def drills(session: Session, player: Player, dimension: str | None = None, value: str | None = None, limit: int = 20) -> list[dict]:
    q = _drill_query(player)
    if dimension == "time_pressure":
        q = q.where(Move.time_pressure.is_(value in ("true", "True", "1", None)))
    elif dimension == "cluster" and value is not None:
        q = q.where(Move.position_cluster == int(value))
    elif dimension in ("phase", "structure", "tension") and value is not None:
        q = q.where(getattr(Move, dimension) == value)
    names = mistakes.named(session, player) if dimension == "concept" else {}
    progress = drill_progress(session, player)
    now = _now()
    due, new, seen = [], [], set()
    for m, g in session.execute(q.order_by(Move.win_pct_loss.desc())).all():
        if g.id in seen or (dimension == "concept" and names.get((g.id, m.ply), ("",))[0] != value):
            continue
        seen.add(g.id)
        st = progress.get((g.id, m.ply))
        if st and st["due"] > now:
            continue  # practiced recently and not due yet
        (due if st else new).append((m, g, st))
    # Reviews that are due come first (most overdue first), then new positions, costliest first.
    due.sort(key=lambda x: x[2]["due"])
    out = []
    for m, g, st in due + new:
        d = drill_out(m, g, st)
        if d:
            out.append(d)
        if len(out) >= limit:
            break
    return out


KINDS = ("tactics", "endgame", "positional", "opening")


def balanced(session: Session, player: Player, limit: int) -> list[dict]:
    """A session that mixes the parts of the game: what is due first, then one of each kind in turn."""
    names = mistakes.named(session, player)
    phases = dict(((g, p), ph) for g, p, ph in session.execute(
        select(Move.game_id, Move.ply, Move.phase).join(Game, Game.id == Move.game_id)
        .where(Game.player_id == player.id, Move.by_player.is_(True), Move.win_pct_loss >= MISTAKE)))
    pools: dict[str, list[dict]] = {k: [] for k in KINDS}
    due = []
    for d in drills(session, player, limit=10_000):
        key = (d["game_id"], d["ply"])
        group = mistakes.CONCEPTS[names[key][0]][0] if key in names else "Positional"
        # A tactic is a tactic wherever it happens; otherwise the part of the game decides.
        kind = "tactics" if group == "Tactical" else phases.get(key) if phases.get(key) in ("opening", "endgame") else "positional"
        d["kind"] = kind
        if d["status"] == "review":
            due.append(d)
        else:
            pools[kind].append(d)
    out = due[: max(1, limit // 2)] if due else []
    turn = 0
    while len(out) < limit and any(pools.values()):
        pool = pools[KINDS[turn % len(KINDS)]]
        turn += 1
        if pool:
            out.append(pool.pop(0))
    return out + due[len(out):][: limit - len(out)] if len(out) < limit else out
