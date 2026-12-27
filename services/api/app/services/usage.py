"""How many people use this server and come back (for its owner's page, /stats; who they are is in people.py).

What is kept: the dates on which an account was used, for a year, and daily totals that belong to nobody. No times,
addresses, pages or devices.

A day counts when someone signs in, taps or types, not when the app loads something: with debriefs on it asks for new
games every minute, also in a forgotten tab. Days are US Eastern, so that an evening there isn't split in two.
"""

import logging
import threading
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..config import settings
from ..models import (
    ActivityDay, Conversation, ConversationMessage, DailyCount, DrillAttempt, EndgameAttempt, Game, Player, ServerKey, TwinGame, TwinModel, User,
)

log = logging.getLogger(__name__)

ZONE = ZoneInfo("America/New_York")
KEEP_DAYS = 365
WEEKS = 8  # sign-up weeks on the page
CHART_DAYS = 30
SOURCES = {"reddit", "portfolio"}  # ?from=...; anything else isn't counted
STARTED = "started"  # the day counting began: the only row with this name
ACTIVE = "active"

_lock = threading.Lock()
_tidied: date | None = None


def today() -> date:
    return datetime.now(ZONE).date()


def day_ends() -> datetime:
    return datetime.combine(today() + timedelta(days=1), time(), ZONE)


def _local(utc: datetime) -> date:
    """The database keeps UTC without saying so."""
    return utc.replace(tzinfo=UTC).astimezone(ZONE).date()


def _utc(day: date) -> datetime:
    return datetime.combine(day, time(), ZONE).astimezone(UTC).replace(tzinfo=None)


def _insert(session: Session, table):
    return (postgresql if session.get_bind().dialect.name == "postgresql" else sqlite).insert(table)


# --- counting
def used(session: Session, user_id: int) -> None:
    tidy(session)
    session.execute(_insert(session, ActivityDay).values(user_id=user_id, day=today()).on_conflict_do_nothing())
    session.commit()


def signed_in(session: Session, user_id: int) -> None:
    """Signing up or in is use too. If counting fails, they get in all the same."""
    try:
        used(session, user_id)
    except SQLAlchemyError:
        session.rollback()
        log.exception("Couldn't count a day of use")


def add(session: Session, name: str, source: str | None = None) -> None:
    """Counting must never stand in the way of what is being counted."""
    try:
        for key in [name, f"{name}:{source}"] if source in SOURCES else [name]:
            q = _insert(session, DailyCount).values(day=today(), name=key, count=1)
            session.execute(q.on_conflict_do_update(index_elements=["day", "name"], set_={"count": DailyCount.count + 1}))
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        log.exception("Couldn't count %s", name)


def tidy(session: Session, force: bool = False) -> None:
    """Once a day: note how many accounts were used on finished days, then delete dates older than a year."""
    global _tidied
    now = today()
    with _lock:
        if _tidied == now and not force:
            return
        if started(session) is None:
            session.add(DailyCount(day=now, name=STARTED, count=1))
        noted = set(session.scalars(select(DailyCount.day).where(DailyCount.name == ACTIVE)))
        left_out = ignored(session)
        q = select(ActivityDay.day, func.count()).where(ActivityDay.day < now, ActivityDay.user_id.not_in(left_out)).group_by(ActivityDay.day)
        for day, n in session.execute(q).all():
            if day not in noted:
                session.add(DailyCount(day=day, name=ACTIVE, count=n))
        session.execute(delete(ActivityDay).where(ActivityDay.day < now - timedelta(days=KEEP_DAYS)))
        session.commit()
        _tidied = now


def started(session: Session) -> date | None:
    return session.scalar(select(func.min(DailyCount.day)).where(DailyCount.name == STARTED))


# --- the owner
def _owner_key() -> str:
    return "owner:" + (settings.owner or "").strip().lower()[:26]


def remember_owner(session: Session) -> None:
    """At startup: ties CHESSAPP_OWNER to the account that has the name now. If it is ever deleted, whoever takes the
    name afterwards isn't the owner."""
    if not settings.owner or session.get(ServerKey, _owner_key()):
        return
    user_id = session.scalar(select(User.id).where(User.username == settings.owner.strip().lower()))
    if user_id is None:
        log.warning("CHESSAPP_OWNER is set, but there is no such account. Create it, then restart.")
        return
    session.add(ServerKey(name=_owner_key(), value=str(user_id)))
    session.commit()


def owner_id(session: Session) -> int | None:
    if not settings.owner:
        return None
    row = session.get(ServerKey, _owner_key())
    return int(row.value) if row else None


def ignored(session: Session) -> set[int]:
    names = [n.strip().lower() for n in settings.stats_ignore.split(",") if n.strip()]
    ids = set(session.scalars(select(User.id).where(User.username.in_(names)))) if names else set()
    return ids | {i for i in [owner_id(session)] if i is not None}


# --- the numbers
def _rate(came_back: int, of: int) -> dict:
    return {"returned": came_back, "of": of, "pct": round(100 * came_back / of) if of else None}


def report(session: Session) -> dict:
    tidy(session)
    now = today()
    since = started(session) or now
    left_out = ignored(session)
    users = {i: _local(at) for i, at in session.execute(select(User.id, User.created_at)) if i not in left_out}
    days: dict[int, set[date]] = defaultdict(set)
    for user_id, day in session.execute(select(ActivityDay.user_id, ActivityDay.day)):
        if user_id in users:
            days[user_id].add(day)

    def active(last: int) -> int:
        return sum(any(now - timedelta(days=last) < d <= now for d in ds) for ds in days.values())

    def back(ids: list[int], first: int, last: int) -> dict:
        """Of these accounts, how many were used `first` to `last` days after signing up. Only accounts whose last
        such day is over, and that signed up since counting began."""
        old_enough = [i for i in ids if users[i] >= since and users[i] + timedelta(days=last) < now]
        return _rate(sum(any(first <= (d - users[i]).days <= last for d in days[i]) for i in old_enough), len(old_enough))

    steps = _steps(session, users)
    weeks = []
    monday = now - timedelta(days=now.weekday())
    for k in range(WEEKS):
        start = monday - timedelta(weeks=k)
        ids = [i for i, d in users.items() if start <= d < start + timedelta(weeks=1)]
        if ids:
            weeks.append({
                "week": start.isoformat(), "accounts": len(ids), **{name: sum(i in done for i in ids) for name, done in steps.items()},
                "week1": back(ids, 1, 7), "month1": back(ids, 8, 30),
            })

    counts: dict[str, dict[date, int]] = defaultdict(dict)
    first_day = now - timedelta(days=CHART_DAYS - 1)
    for row in session.scalars(select(DailyCount).where(DailyCount.day >= first_day)):
        counts[row.name][row.day] = row.count
    chart = [first_day + timedelta(days=i) for i in range(CHART_DAYS)]
    signed_up = defaultdict(int)
    for d in users.values():
        signed_up[d] += 1
    this_week = [sum(now - timedelta(days=7) < d <= now for d in ds) for ds in days.values()]

    def total(name: str) -> int:
        return sum(counts[name].values())

    return {
        "since": since.isoformat(),
        "today": now.isoformat(),
        "accounts": len(users),
        "new_7": sum(now - timedelta(days=7) < d for d in users.values()),
        "active": {"day": active(1), "week": active(7), "month": active(30)},
        "week1": back(list(users), 1, 7),
        "month1": back(list(users), 8, 30),
        "days_per_week": {"one": sum(n == 1 for n in this_week), "few": sum(2 <= n <= 3 for n in this_week), "most": sum(n >= 4 for n in this_week)},
        "daily": [
            {
                "day": d.isoformat(),
                # null before counting began: nothing is known about those days
                "active": None if d < since else counts[ACTIVE].get(d, 0) if d < now else active(1),
                "sign_ups": signed_up[d],
            }
            for d in chart
        ],
        "weeks": weeks,
        "features": _features(session, users, now),
        "visits": {
            "opens": total("open"),
            "sign_ups": total("sign_up"),
            "turned_away_day": total("turned_away:day"),
            "turned_away_full": total("turned_away:full"),
            "sources": [{"name": s, "opens": total(f"open:{s}"), "sign_ups": total(f"sign_up:{s}")} for s in sorted(SOURCES)],
        },
    }


def _real_player():
    """Not the demo player everyone can load."""
    return ~((Player.platform == "lichess") & (Player.username == "testplayer"))


def _steps(session: Session, users: dict[int, date]) -> dict[str, set[int]]:
    """Which accounts imported games, have a trained twin, and played a twin. Each step includes the ones before it."""
    imported = set(session.scalars(select(Player.user_id).distinct().join(Game, Game.player_id == Player.id).where(_real_player()))) & users.keys()
    twin = imported & set(session.scalars(select(Player.user_id).distinct().join(TwinModel, TwinModel.player_id == Player.id).where(_real_player())))
    played = twin & set(session.scalars(select(Player.user_id).distinct().join(TwinGame, TwinGame.player_id == Player.id).where(_real_player())))
    return {"imported": imported, "twin": twin, "played": played}


def _features(session: Session, users: dict[int, date], now: date) -> list[dict]:
    """How many accounts used each part in the last 7 and 30 days, from dates the app keeps anyway."""
    chat = select(Player.user_id, ConversationMessage.created_at).join(Conversation, Conversation.player_id == Player.id).join(ConversationMessage, ConversationMessage.conversation_id == Conversation.id).where(ConversationMessage.role == "user")
    parts = [
        ("Games against a twin", select(Player.user_id, TwinGame.created_at).join(TwinGame, TwinGame.player_id == Player.id), TwinGame.created_at),
        ("Drills", select(Player.user_id, DrillAttempt.attempted_at).join(DrillAttempt, DrillAttempt.player_id == Player.id), DrillAttempt.attempted_at),
        ("Endgame trainer", select(Player.user_id, EndgameAttempt.created_at).join(EndgameAttempt, EndgameAttempt.player_id == Player.id), EndgameAttempt.created_at),
        ("Coach", chat, ConversationMessage.created_at),
    ]
    out = []
    week, month = _utc(now - timedelta(days=6)), _utc(now - timedelta(days=29))
    for name, q, at in parts:
        rows = [(u, t) for u, t in session.execute(q.where(at >= month)) if u in users]
        out.append({"name": name, "week": len({u for u, t in rows if t >= week}), "month": len({u for u, _ in rows})})
    return out
