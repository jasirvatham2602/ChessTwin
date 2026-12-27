"""The owner's list of accounts (services/people.py): what it says, what it leaves out, and who may see it."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.models import ActivityDay, ArenaEvent, Conversation, ConversationMessage, EndgameAttempt, Player, TwinGame, User
from app.services import people, usage

from .test_accounts import PW, sign_up, site  # noqa: F401  (fixture)
from .test_usage import TODAY, TWIN_GAME, fresh, on, own  # noqa: F401  (fixtures)

SECRET = "my secret question about the Najdorf"


def at(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time()) + timedelta(hours=17)  # noon in the east


def account(s, name, joined=TODAY - timedelta(days=20)):
    u = User(username=name, created_at=at(joined), password_hash="x")
    s.add(u)
    s.flush()
    return u


def player(s, u, name, platform="chesscom", **kw):
    p = Player(user_id=u.id, platform=platform, username=name.lower(), display_name=name, **kw)
    s.add(p)
    s.flush()
    return p


_n = iter(range(10**6))


def game(s, p, ago, name="x's twin", kind="twin", handle=None):
    s.add(TwinGame(**{**TWIN_GAME, "client_id": str(next(_n)), "opp_name": name, "opp_kind": kind}, opp_handle=handle, player_id=p.id, created_at=at(TODAY - timedelta(days=ago))))


def ask(s, p, ago, n=1):
    when = at(TODAY - timedelta(days=ago))
    c = Conversation(player_id=p.id, title=SECRET, created_at=when, updated_at=when)
    s.add(c)
    s.flush()
    for _ in range(n):
        s.add(ConversationMessage(conversation_id=c.id, role="user", content=SECRET, created_at=when))
        s.add(ConversationMessage(conversation_id=c.id, role="assistant", content="answer", created_at=when))


@pytest.fixture()
def mira(site, on):
    on(TODAY)
    with site.factory() as s:
        u = account(s, "mira")
        p = player(s, u, "Mira_C")
        for ago in (0, 0, 1, 3):
            game(s, p, ago, "Future Twin · Mira_C", handle="chesscom:mira_c")
        game(s, p, 3, "Mira_C's twin", handle="chesscom:mira_c")
        ask(s, p, 0, 2)
        s.add(ActivityDay(user_id=u.id, day=TODAY - timedelta(days=5)))  # looked around
        s.commit()
        yield s, u, p


def test_what_someone_did_day_by_day(mira):
    s, u, _ = mira
    r = people.one(s, u.id)
    assert r["mostly"] == "Future Twin" and r["nothing_else"] == 1
    assert [(p["name"], p["days"], p["times"], p["unit"]) for p in r["parts"]] == [("Future Twin", 3, 4, "game"), ("Coach", 1, 2, "question"), ("Their twin", 1, 1, "game")]
    assert [(d["day"], [(x["name"], x["times"]) for x in d["did"]]) for d in r["daily"]] == [
        ("2027-03-03", [("Future Twin", 2), ("Coach", 2)]),
        ("2027-03-02", [("Future Twin", 1)]),
        ("2027-02-28", [("Future Twin", 1), ("Their twin", 1)]),
        ("2027-02-26", []),
    ]
    assert r["used_14"] == r["active_days"] == 4 and r["last_active"] == "2027-03-03"
    assert r["week"] == [False, True, False, True, False, True, True]


def test_kinds_of_opponents(mira):
    s, u, p = mira
    s.query(TwinGame).delete()
    for name, kind, handle in (("Past Twin · Mira_C", "twin", None), ("Anti-Twin · Mira_C", "twin", None), ("Custom Twin · Mira_C", "twin", None), ("Bob's twin", "twin", "bob"), ("Typical 1500 player", "rating", None)):
        game(s, p, 1, name, kind, handle)
    s.commit()
    assert {x["name"] for x in people.one(s, u.id)["parts"]} == {"Past Twin", "Anti-Twin", "Custom Twin", "Other players’ twins", "Second Chance", "Coach"}


def test_mostly():
    from collections import Counter

    def m(*days):
        return people.mostly({TODAY - timedelta(days=i): Counter(d) for i, d in enumerate(days)})

    assert m() == "Not used yet"
    assert m([], []) == "Only looked around"
    assert m(["Coach"], ["Coach"], ["Drills"]) == "Coach"
    assert m(["Coach"], ["Drills"]) == "A bit of everything"  # a tie
    assert m(["Drills"] * 50, ["Coach"], ["Coach"]) == "Coach"  # days count, not amounts
    assert m(["a"], ["a"], ["b"], ["c"], ["d"]) == "A bit of everything"  # most often, but on fewer than half of the days


def test_whose_chess_account(site, on):
    on(TODAY)
    with site.factory() as s:
        a, b, c = account(s, "a"), account(s, "b"), account(s, "c")
        player(s, a, "TestPlayer", "lichess")  # the demo
        player(s, b, "First")
        player(s, b, "Second", "lichess")
        player(s, c, "Rival")
        player(s, c, "Me", proved_at=at(TODAY))
        s.commit()
        rows = {r["username"]: r for r in people.everyone(s)["people"]}
        detail = people.one(s, c.id)
    assert rows["a"]["chess"] is None
    assert rows["b"]["chess"] == {"platform": "chesscom", "name": "First", "verified": False} and rows["b"]["more_players"] == 1
    assert rows["c"]["chess"] == {"platform": "chesscom", "name": "Me", "verified": True}
    assert [p["name"] for p in detail["players"]] == ["Me", "Rival"]


def test_the_newest_come_first_and_accounts_do_not_mix(mira):
    s, u, _ = mira
    v = account(s, "zed", TODAY)
    q = player(s, v, "Zed")
    s.add(ArenaEvent(player_id=q.id, name="cup", created_at=at(TODAY - timedelta(days=2)), status="done", data={}))
    account(s, "never")
    s.commit()
    assert [r["username"] for r in people.everyone(s)["people"]] == ["mira", "zed", "never"]
    assert [p["name"] for p in people.one(s, v.id)["parts"]] == ["Twin Arena"]


def test_what_people_write_is_never_sent(site, on, monkeypatch, mira):
    s, u, _ = mira
    boss = site()
    sign_up(boss, "boss")
    own(site, monkeypatch)
    for path in ("/me/stats/people", f"/me/stats/people/{u.id}"):
        r = boss.get(path)
        assert r.status_code == 200 and "mira" in r.text and "secret" not in r.text and "Najdorf" not in r.text


def test_only_the_owner(site, monkeypatch):
    boss, ann = site(), site()
    sign_up(boss, "boss")
    sign_up(ann, "ann")
    with site.factory() as s:
        ids = {u.username: u.id for u in s.scalars(select(User))}
    paths = ["/me/stats/people", f"/me/stats/people/{ids['ann']}"]
    assert [boss.get(p).status_code for p in paths] == [404, 404]  # nobody is, unless the server says so
    own(site, monkeypatch)
    assert [boss.get(p).status_code for p in paths] == [200, 200]
    assert [ann.get(p).status_code for p in paths] == [404, 404]  # not even about themselves
    assert [site().get(p).status_code for p in paths] == [401, 401]
    # The owner and ignored accounts are in neither.
    monkeypatch.setattr(settings, "stats_ignore", "ann")
    assert boss.get(paths[0]).json()["people"] == [] and boss.get(paths[1]).status_code == 404
    assert boss.get(f"/me/stats/people/{ids['boss']}").status_code == 404 and boss.get("/me/stats/people/999").status_code == 404


def test_a_deleted_account_is_gone(site, monkeypatch):
    boss, ann = site(), site()
    sign_up(boss, "boss")
    sign_up(ann, "ann")
    own(site, monkeypatch)
    assert len(boss.get("/me/stats/people").json()["people"]) == 1
    ann.request("DELETE", "/me", json={"username": "ann", "password": PW})
    assert boss.get("/me/stats/people").json()["people"] == []


def test_old_activity_is_not_listed(mira):
    s, u, p = mira
    for ago, key in ((people.DAYS, "too old"), (people.DAYS - 1, "just in time")):
        s.add(EndgameAttempt(player_id=p.id, key=key, solved=True, created_at=at(TODAY - timedelta(days=ago))))
    s.commit()
    assert {x["name"]: x["times"] for x in people.one(s, u.id)["parts"]}["Endgame trainer"] == 1
