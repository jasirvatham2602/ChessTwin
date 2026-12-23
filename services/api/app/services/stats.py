"""Results statistics: always relative to Elo expectation, always with a sample size and confidence range."""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from ..models import Game, Move, Player
from .chessmath import START_KEY

MIN_GAMES = 10  # below this we say "not enough games" instead of a verdict

Confidence = Literal["insufficient", "inconclusive", "significant"]


@dataclass
class Filters:
    color: str | None = None  # white|black
    speeds: list[str] = field(default_factory=list)
    rated_only: bool = False
    since: datetime | None = None  # only games played at or after this time


def filtered_games(player_id: int, f: Filters) -> Select:
    q = select(Game).where(Game.player_id == player_id)
    if f.color:
        q = q.where(Game.color == f.color)
    if f.speeds:
        q = q.where(Game.speed.in_(f.speeds))
    if f.rated_only:
        q = q.where(Game.rated.is_(True))
    if f.since is not None:
        q = q.where(Game.played_at >= f.since)
    return q


@dataclass
class ResultStats:
    games: int
    wins: int
    draws: int
    losses: int
    score_pct: float | None
    expected_pct: float | None
    # Mean of (score - expected) per game, in percentage points, with a 95% interval.
    delta_pct: float | None
    delta_ci95: tuple[float, float] | None
    confidence: Confidence
    # Mean of (your rating - opponent's rating) over games with both ratings: where "expected" comes from.
    avg_rating_gap: float | None = None

    @classmethod
    def from_games(cls, games: list[Game]) -> "ResultStats":
        n = len(games)
        wins = sum(g.result == "win" for g in games)
        draws = sum(g.result == "draw" for g in games)
        losses = n - wins - draws
        score_pct = 100 * sum(g.score for g in games) / n if n else None

        diffs = [g.score - g.expected_score for g in games if g.expected_score is not None]
        expected_pct = delta = ci = None
        if diffs:
            rated = [g for g in games if g.expected_score is not None]
            expected_pct = 100 * sum(g.expected_score for g in rated) / len(rated)
            mean = sum(diffs) / len(diffs)
            delta = 100 * mean
            if len(diffs) >= 2:
                var = sum((d - mean) ** 2 for d in diffs) / (len(diffs) - 1)
                half = 1.96 * math.sqrt(var / len(diffs)) * 100
                ci = (round(delta - half, 1), round(delta + half, 1))

        if n < MIN_GAMES or ci is None:
            conf: Confidence = "insufficient"
        elif ci[0] > 0 or ci[1] < 0:
            conf = "significant"
        else:
            conf = "inconclusive"
        gaps = [g.player_rating - g.opp_rating for g in games if g.player_rating is not None and g.opp_rating is not None]
        return cls(
            avg_rating_gap=round(sum(gaps) / len(gaps)) if gaps else None,
            games=n,
            wins=wins,
            draws=draws,
            losses=losses,
            score_pct=_r(score_pct),
            expected_pct=_r(expected_pct),
            delta_pct=_r(delta),
            delta_ci95=ci,
            confidence=conf,
        )


EXIT_MARGIN_CP = 50  # half a pawn: "better" or "worse" when leaving the opening


def exit_eval_summary(evals: list[int]) -> dict | None:
    """How games stood after the opening (move 12), from the player's side.

    A median and counts rather than a mean: a few games where someone blundered early (+10, or a
    mate) would otherwise drag the average far from a typical game.
    """
    if not evals:
        return None
    s = sorted(evals)
    n = len(s)
    median = s[n // 2] if n % 2 else round((s[n // 2 - 1] + s[n // 2]) / 2)
    better = sum(e >= EXIT_MARGIN_CP for e in s)
    worse = sum(e <= -EXIT_MARGIN_CP for e in s)
    return {"median_cp": median, "better": better, "equal": n - better - worse, "worse": worse, "games": n}


def describe_exit(e: dict | None) -> str:
    """'After move 12 you were better in 18 of 40 games and worse in 9 (median +0.3 pawns).'"""
    if not e:
        return ""
    return (
        f"After move 12 you were better in {e['better']} of {e['games']} games and worse in {e['worse']} "
        f"(median {e['median_cp'] / 100:+.1f} pawns)."
    )


def _r(x: float | None, nd: int = 1) -> float | None:
    return None if x is None else round(x, nd)


def summary(session: Session, player_id: int, f: Filters) -> dict:
    games = list(session.scalars(filtered_games(player_id, f)))
    by_color = {c: ResultStats.from_games([g for g in games if g.color == c]) for c in ("white", "black")}
    speeds = sorted({g.speed for g in games})
    by_speed = {s: ResultStats.from_games([g for g in games if g.speed == s]) for s in speeds}
    with_evals = [g for g in games if g.avg_win_pct_loss is not None]
    latest = max(games, key=lambda g: g.played_at, default=None)
    from .twin import headline_speed, ratings_by_speed

    ratings = ratings_by_speed(session, session.get(Player, player_id))
    speed = headline_speed(ratings)
    return {
        "overall": ResultStats.from_games(games),
        "by_color": by_color,
        "by_speed": by_speed,
        "games_with_evals": len(with_evals),
        "avg_win_pct_loss": _r(sum(g.avg_win_pct_loss for g in with_evals) / len(with_evals), 2)
        if with_evals
        else None,
        "current_rating": ratings[speed]["rating"] if speed else None,
        "ratings": ratings,
        "rating_speed": speed,
        "first_game": min((g.played_at for g in games), default=None),
        "last_game": latest.played_at if latest else None,
    }


def openings(session: Session, player_id: int, f: Filters, group_by: str = "family", min_games: int = 1) -> list[dict]:
    games = list(session.scalars(filtered_games(player_id, f)))
    groups: dict[tuple, list[Game]] = defaultdict(list)
    for g in games:
        if group_by == "family":
            key = (g.color, g.opening_family or "Unknown", None)
        else:
            key = (g.color, g.opening_name or "Unknown", g.eco)
        groups[key].append(g)

    rows = []
    for (color, name, eco), gs in groups.items():
        if len(gs) < min_games:
            continue
        ecos = sorted({g.eco for g in gs if g.eco})
        rows.append(
            {
                "color": color,
                "name": name,
                "eco": eco or (ecos[0] if len(ecos) == 1 else (f"{ecos[0]}–{ecos[-1]}" if ecos else None)),
                "stats": ResultStats.from_games(gs),
                "exit_eval": exit_eval_summary([g.exit_eval_cp for g in gs if g.exit_eval_cp is not None]),
            }
        )
    rows.sort(key=lambda r: (-r["stats"].games, r["name"]))
    return rows


def tree_children(session: Session, player_id: int, f: Filters, fen: str | None = None) -> dict:
    """Moves played from `fen` in the player's games (both sides' moves), with results per move.

    Keyed by position, so transpositions into the same position are counted together.
    """
    fen = fen or START_KEY
    q = (
        select(Move, Game)
        .join(Game, Move.game_id == Game.id)
        .where(Move.fen_before == fen, Game.player_id == player_id)
        .order_by(Move.ply)
    )
    if f.color:
        q = q.where(Game.color == f.color)
    if f.speeds:
        q = q.where(Game.speed.in_(f.speeds))
    if f.rated_only:
        q = q.where(Game.rated.is_(True))

    seen_games: set[int] = set()
    by_move: dict[tuple[str, str, str], list[Game]] = defaultdict(list)
    player_to_move: bool | None = None
    for move, game in session.execute(q):
        if game.id in seen_games:  # a position can repeat within one game; count the game once
            continue
        seen_games.add(game.id)
        by_move[(move.san, move.uci, move.fen_after)].append(game)
        player_to_move = move.by_player

    children = []
    for (san, uci, fen_after), gs in by_move.items():
        children.append(
            {
                "san": san,
                "uci": uci,
                "fen_after": fen_after,
                "share_pct": round(100 * len(gs) / len(seen_games), 1),
                "stats": ResultStats.from_games(gs),
                "exit_eval": exit_eval_summary([g.exit_eval_cp for g in gs if g.exit_eval_cp is not None]),
                "opening_name": _most_common([g.opening_name for g in gs]),
            }
        )
    children.sort(key=lambda c: -c["stats"].games)
    return {
        "fen": fen,
        "games": len(seen_games),
        "player_to_move": player_to_move,
        "children": children,
    }


def _most_common(items: list[str | None]) -> str | None:
    counts: dict[str, int] = defaultdict(int)
    for it in items:
        if it:
            counts[it] += 1
    return max(counts, key=counts.get) if counts else None


def timeline(session: Session, player_id: int, f: Filters, window: int = 3) -> list[dict]:
    """Score vs. the rating expectation over time, with a trailing average over `window` buckets.

    Buckets are months; weeks when the games span less than about four months; days when they span
    less than two weeks (otherwise a short span would be a single point). The averages are what the app draws: single buckets are noisy.
    """
    games = list(session.scalars(filtered_games(player_id, f).order_by(Game.played_at)))
    if not games:
        return []
    span = (games[-1].played_at - games[0].played_at).days
    unit = "day" if span < 14 else "week" if span < 120 else "month"

    def bucket(d: datetime) -> date:
        if unit == "day":
            return d.date()
        return (d.date() - timedelta(days=d.weekday())) if unit == "week" else d.date().replace(day=1)

    def step(b: date) -> date:
        if unit == "day":
            return b + timedelta(days=1)
        if unit == "week":
            return b + timedelta(days=7)
        return b.replace(year=b.year + 1, month=1) if b.month == 12 else b.replace(month=b.month + 1)

    by: dict[date, list[Game]] = defaultdict(list)
    for g in games:
        by[bucket(g.played_at)].append(g)
    starts: list[date] = []
    b, last = min(by), max(by)
    while b <= last:
        starts.append(b)
        b = step(b)
    out = []
    for i, b in enumerate(starts):
        gs = by.get(b, [])
        recent = [g for bb in starts[max(0, i - window + 1) : i + 1] for g in by.get(bb, [])]
        with_exp = [g for g in recent if g.expected_score is not None]
        out.append(
            {
                "start": b.isoformat(),
                "unit": unit,
                "games": len(gs),
                "score_pct": _r(100 * sum(g.score for g in gs) / len(gs)) if gs else None,
                "rolling_games": len(recent),
                "rolling_score_pct": _r(100 * sum(g.score for g in recent) / len(recent)) if recent else None,
                "rolling_expected_pct": _r(100 * sum(g.expected_score for g in with_exp) / len(with_exp)) if with_exp else None,
                "rating": next((g.player_rating for g in reversed(gs) if g.player_rating), None),
            }
        )
    return out
