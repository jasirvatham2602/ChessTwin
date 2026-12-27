"""Who uses this server and for what: the owner's list of accounts and the page about one of them.

Built from what the app saves anyway (finished games against twins, drills, coach questions...) and the days of use kept
by usage.py. It says what was used, how much and on which day. It never says what someone wrote, and there is no record of
pages that were only looked at.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import ActivityDay, ArenaEvent, Conversation, ConversationMessage, DrillAttempt, EndgameAttempt, Game, GuestGame, Player, SelfPrediction, TwinGame, User
from . import twin, usage
from .usage import _local, _utc, ignored, tidy

DAYS = 90
VARIANTS = ("Future Twin", "Past Twin", "Anti-Twin", "Custom Twin")  # how play.tsx starts the opponent's name
OWN, OTHERS, FRIENDS, TYPICAL = "Their twin", "Other players’ twins", "Friends’ twins", "Second Chance"
DRILLS, ENDGAMES, COACH, PREDICT, ARENA = "Drills", "Endgame trainer", "Coach", "Predict yourself", "Twin Arena"
UNITS = {DRILLS: "drill", ENDGAMES: "position", COACH: "question", PREDICT: "position", ARENA: "event"}  # the rest: games
MIXED, LOOKED, NOTHING = "A bit of everything", "Only looked around", "Not used yet"

Used = dict[int, dict[date, Counter]]  # account -> day -> what -> how often


def _opponent(name: str, kind: str, theirs: bool) -> str:
    if kind == "rating":
        return TYPICAL
    return next((v for v in VARIANTS if name.startswith(v)), OWN if theirs else OTHERS)


def _is_demo(p) -> bool:
    return p.platform == "lichess" and p.username == "testplayer"


def used(session: Session, only: int | None = None) -> Used:
    """What each account did on each of the last DAYS days. A day without anything saved has an empty entry."""
    now = usage.today()
    since = _utc(now - timedelta(days=DAYS - 1))
    out: Used = defaultdict(lambda: defaultdict(Counter))

    def mine(q):
        return q if only is None else q.where(Player.user_id == only)

    def note(user_id: int | None, at: datetime, what: str) -> None:
        if user_id is not None:
            out[user_id][_local(at)][what] += 1

    q = mine(select(Player.user_id, Player.platform, Player.username, TwinGame.created_at, TwinGame.opp_name, TwinGame.opp_kind, TwinGame.opp_handle).join(TwinGame, TwinGame.player_id == Player.id))
    for u, platform, username, at, name, kind, handle in session.execute(q.where(TwinGame.created_at >= since)):
        own = username if platform == "lichess" else f"{platform}:{username}"
        note(u, at, _opponent(name, kind, (handle or "").lower() == own))
    for table, at, what in ((DrillAttempt, DrillAttempt.attempted_at, DRILLS), (EndgameAttempt, EndgameAttempt.created_at, ENDGAMES), (SelfPrediction, SelfPrediction.created_at, PREDICT), (ArenaEvent, ArenaEvent.created_at, ARENA)):
        for u, when in session.execute(mine(select(Player.user_id, at).join(table, table.player_id == Player.id)).where(at >= since)):
            note(u, when, what)
    q = mine(select(Player.user_id, ConversationMessage.created_at).join(Conversation, Conversation.player_id == Player.id).join(ConversationMessage, ConversationMessage.conversation_id == Conversation.id))
    for u, when in session.execute(q.where(ConversationMessage.role == "user", ConversationMessage.created_at >= since)):
        note(u, when, COACH)
    q = select(GuestGame.user_id, GuestGame.created_at).where(GuestGame.user_id.is_not(None), GuestGame.created_at >= since)
    for u, when in session.execute(q if only is None else q.where(GuestGame.user_id == only)):
        note(u, when, FRIENDS)
    q = select(ActivityDay.user_id, ActivityDay.day).where(ActivityDay.day > now - timedelta(days=DAYS))
    for u, day in session.execute(q if only is None else q.where(ActivityDay.user_id == only)):
        out[u][day]  # noqa: B018  (makes the day exist)
    return out


def _parts(days: dict[date, Counter]) -> list[dict]:
    """Each thing used, by the number of days. Days are fairer than amounts: twenty drills take less than one game."""
    on, times = Counter(), Counter()
    for did in days.values():
        on.update(did.keys())
        times.update(did)
    return [{"name": k, "days": on[k], "times": times[k], "unit": UNITS.get(k, "game")} for k in sorted(on, key=lambda k: (-on[k], -times[k], k))]


def mostly(days: dict[date, Counter]) -> str:
    """One thing, if it was used on at least half of the days with anything saved, and on more days than any other."""
    parts, busy = _parts(days), sum(bool(d) for d in days.values())
    if not parts:
        return LOOKED if days else NOTHING
    if parts[0]["days"] * 2 >= busy and (len(parts) == 1 or parts[0]["days"] > parts[1]["days"]):
        return parts[0]["name"]
    return MIXED


def _players(session: Session, only: int | None = None) -> dict[int, list[Player]]:
    """Each account's players without the demo: the one proven to be theirs first, then in the order of importing."""
    out = defaultdict(list)
    q = select(Player).where(Player.user_id.is_not(None))
    for p in session.scalars(q if only is None else q.where(Player.user_id == only)):
        if not _is_demo(p):
            out[p.user_id].append(p)
    for ps in out.values():
        ps.sort(key=lambda p: (p.proved_at is None, p.id))
    return out


def _brief(p: Player) -> dict:
    return {"platform": p.platform, "name": p.display_name or p.username, "verified": p.proved_at is not None}


def _row(user: User, days: dict[date, Counter], players: list[Player], now: date) -> dict:
    week = [now - timedelta(days=n) for n in range(6, -1, -1)]
    return {
        "id": user.id,
        "username": user.username,
        "joined": _local(user.created_at).isoformat(),
        "last_active": max(days).isoformat() if days else None,
        "week": [d in days for d in week],
        "mostly": mostly(days),
        "chess": _brief(players[0]) if players else None,
        "more_players": max(0, len(players) - 1),
    }


def everyone(session: Session) -> dict:
    tidy(session)
    now, left_out = usage.today(), ignored(session)
    did, players = used(session), _players(session)
    rows = [_row(u, did.get(u.id, {}), players.get(u.id, []), now) for u in session.scalars(select(User)) if u.id not in left_out]
    rows.sort(key=lambda r: r["username"])
    rows.sort(key=lambda r: r["last_active"] or "", reverse=True)
    return {"today": now.isoformat(), "days": DAYS, "people": rows}


def one(session: Session, user_id: int) -> dict | None:
    user = session.get(User, user_id)
    if user is None or user.id in ignored(session):
        return None
    tidy(session)
    now = usage.today()
    days, players = dict(used(session, user_id).get(user_id, {})), _players(session, user_id).get(user_id, [])
    games = dict(session.execute(select(Game.player_id, func.count()).where(Game.player_id.in_([p.id for p in players])).group_by(Game.player_id)).all())
    chess = []
    for p in players:
        ratings = twin.ratings_by_speed(session, p)
        speed = twin.headline_speed(ratings)
        chess.append({**_brief(p), "games": games.get(p.id, 0), "speed": speed, "rating": ratings[speed]["rating"] if speed else None})
    parts = _parts(days)
    return {
        **_row(user, days, players, now),
        "today": now.isoformat(),
        "days": DAYS,
        "used_14": sum(d > now - timedelta(days=14) for d in days),
        "active_days": len(days),
        "players": chess,
        "parts": parts,
        # Days on which the most used thing was the only one.
        "nothing_else": sum(set(d) == {parts[0]["name"]} for d in days.values()) if parts else 0,
        "daily": [{"day": d.isoformat(), "did": [{"name": k, "times": n, "unit": UNITS.get(k, "game")} for k, n in days[d].most_common()]} for d in sorted(days, reverse=True)],
    }
