"""Whether a lesson stuck, in three steps for each kind of mistake.

* recognized: the player solved one of their own positions of this kind;
* applied: later they solved a different one at the first try, so it isn't just the remembered answer;
* demonstrated: in real games played since, they make this mistake clearly less often than before.

The last step is a test, not an impression: at least MIN_GAMES analyzed games since, and fewer mistakes than chance
would explain at their earlier rate (a Poisson probability under 5%).
"""

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DrillAttempt, Game, Player
from . import mistakes

MIN_GAMES = 15
STEPS = ("recognized", "applied", "demonstrated")


def at_most(k: int, expected: float) -> float:
    """The chance of k or fewer when `expected` are expected."""
    term = total = math.exp(-expected)
    for i in range(1, k + 1):
        term *= expected / i
        total += term
    return min(1.0, total)


def stages(session: Session, player: Player) -> list[dict]:
    """Every kind of mistake the player has practiced, with how far they got. Furthest first."""
    names = mistakes.named(session, player)
    first_try: dict[tuple[int, int], bool] = {}
    solved_at: dict[str, tuple] = {}  # kind -> (when, which position) of the first one solved
    applied: dict[str, object] = {}
    tries: dict[str, int] = {}
    for a in session.scalars(select(DrillAttempt).where(DrillAttempt.player_id == player.id).order_by(DrillAttempt.attempted_at, DrillAttempt.id)):
        pos = (a.game_id, a.ply)
        if pos not in names:
            continue
        kind, fresh = names[pos][0], pos not in first_try
        first_try.setdefault(pos, a.correct)
        tries[kind] = tries.get(kind, 0) + 1
        if not a.correct:
            continue
        if kind in solved_at and kind not in applied and fresh and pos != solved_at[kind][1]:
            applied[kind] = a.attempted_at
        solved_at.setdefault(kind, (a.attempted_at, pos))
    if not tries:
        return []
    games = session.execute(select(Game.id, Game.played_at, Game.num_plies).where(Game.player_id == player.id, Game.has_evals.is_(True))).all()
    when = {g.id: g.played_at for g in games}
    out = []
    for kind, n in tries.items():
        row = {"key": kind, "title": mistakes.CONCEPTS[kind][1], "tries": n, "stage": None, "games_since": 0, "since": None, "before_per_100": None, "since_per_100": None}
        if kind in solved_at:
            row["stage"] = "recognized"
        if kind in applied:
            row["stage"] = "applied"
            start = applied[kind]
            ids = [g for (g, _), (k, _why) in names.items() if k == kind and g in when]
            moves = [0, 0]
            for g in games:
                moves[g.played_at > start] += max(1, g.num_plies // 2)
            since, before = sum(when[g] > start for g in ids), sum(when[g] <= start for g in ids)
            row["games_since"] = sum(g.played_at > start for g in games)
            row["since"] = start.date().isoformat()
            if moves[0] and moves[1]:
                row |= {"before_per_100": round(100 * before / moves[0], 2), "since_per_100": round(100 * since / moves[1], 2)}
                if row["games_since"] >= MIN_GAMES and at_most(since, before / moves[0] * moves[1]) < 0.05:
                    row["stage"] = "demonstrated"
        row["text"] = _text(row)
        out.append(row)
    order = {None: 0, **{s: i + 1 for i, s in enumerate(STEPS)}}
    return sorted(out, key=lambda r: (-order[r["stage"]], -r["tries"]))


def _text(r: dict) -> str:
    if r["stage"] is None:
        return "Not solved yet. Try one again."
    if r["stage"] == "recognized":
        return "You solved one from your own games. Next: solve a different one at the first try."
    if r["stage"] == "demonstrated":
        return f"In {r['games_since']} games since then you made this mistake {r['since_per_100']} times per 100 moves, down from {r['before_per_100']}."
    left = MIN_GAMES - r["games_since"]
    if left > 0:
        return f"You found the idea in a new position. {left} more analyzed {'game' if left == 1 else 'games'} will show whether it carries over."
    return f"You found the idea in a new position. In {r['games_since']} games since, the difference could still be chance."
