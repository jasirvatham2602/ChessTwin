"""How many people use the server (services/usage.py): what is counted, what isn't, and who may see it."""

from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import delete, func, select

from app.config import settings
from app.models import ActivityDay, DailyCount, Game, Player, TwinGame, TwinModel, User
from app.routers import account
from app.services import accounts, usage

from .test_accounts import PW, sign_up, site, with_google  # noqa: F401  (fixtures)

TODAY = date(2027, 3, 3)  # a Wednesday
TWIN_GAME = {
    "client_id": "g", "color": "white", "opp_name": "twin", "opp_kind": "twin", "mode": "like", "result": "win",
    "termination": "checkmate", "source": "play", "moves": [], "plies": 0,
}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(usage, "_tidied", None)
    account.open_limit.tries.clear()


@pytest.fixture()
def on(monkeypatch):
    """Sets the day it is."""

    def set_day(d):
        monkeypatch.setattr(usage, "today", lambda: d)

    return set_day


def own(site, monkeypatch, name="boss"):
    monkeypatch.setattr(settings, "owner", name)
    with site.factory() as s:
        usage.remember_owner(s)


def add_user(s, name, signed_up: date, days=()):
    u = User(username=name, created_at=datetime.combine(signed_up, datetime.min.time()) + timedelta(hours=17), password_hash="x")
    s.add(u)
    s.flush()
    s.add_all(ActivityDay(user_id=u.id, day=signed_up + timedelta(days=n)) for n in days)
    return u


def begin_counting(s, day):
    s.add(DailyCount(day=day, name=usage.STARTED, count=1))


def counts(s):
    return {r.name: r.count for r in s.scalars(select(DailyCount)) if r.name != usage.STARTED}


# --- days of use
def test_many_visits_in_a_day_are_one_day(site):
    ann = site()
    sign_up(ann, "ann")
    for _ in range(10):
        assert ann.post("/me/active").status_code == 200
    with site.factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityDay)) == 1


def test_loading_data_is_not_use(site):
    """A forgotten tab keeps asking for new games."""
    ann = site()
    sign_up(ann, "ann")
    with site.factory() as s:
        s.execute(delete(ActivityDay))  # signing up was use
        s.commit()
    for path in ("/players", "/players/-/twins", "/chat/status"):
        assert ann.get(path).status_code == 200
    with site.factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityDay)) == 0


def test_signing_up_and_in_is_use(site):
    sign_up(site(), "ann")
    with site.factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityDay)) == 1
        s.execute(delete(ActivityDay))
        s.commit()
    assert site().post("/auth/login", json={"username": "ann", "password": PW}).status_code == 200
    with site.factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityDay)) == 1


def test_days_change_at_midnight_eastern(monkeypatch):
    class Clock(datetime):
        at = None

        @classmethod
        def now(cls, tz=None):
            return cls.at.astimezone(tz)

    monkeypatch.setattr(usage, "datetime", Clock)
    Clock.at = datetime(2027, 1, 6, 4, 59, tzinfo=UTC)  # 11:59 pm on the 5th
    assert usage.today() == date(2027, 1, 5)
    Clock.at = datetime(2027, 1, 6, 5, 1, tzinfo=UTC)
    assert usage.today() == date(2027, 1, 6)
    Clock.at = datetime(2027, 7, 6, 4, 1, tzinfo=UTC)  # summer time
    assert usage.today() == date(2027, 7, 6)


def test_the_app_is_told_when_the_day_ends(site):
    ann = site()
    sign_up(ann, "ann")
    left = ann.post("/me/active").json()["until"] / 1000 - datetime.now(UTC).timestamp()
    assert 0 < left <= 25 * 3600


def test_deleting_an_account_deletes_its_days(site):
    ann = site()
    sign_up(ann, "ann")
    ann.post("/me/active")
    assert ann.request("DELETE", "/me", json={"username": "ann", "password": PW}).status_code == 204
    with site.factory() as s:
        assert s.scalar(select(func.count()).select_from(ActivityDay)) == 0


def test_old_days_go_and_their_total_stays(site, on):
    on(TODAY)
    with site.factory() as s:
        add_user(s, "ann", TODAY - timedelta(days=400), [0, 35, 36])  # 400, 365 and 364 days ago
        s.commit()
        usage.tidy(s)
        assert set(s.scalars(select(ActivityDay.day))) == {TODAY - timedelta(days=365), TODAY - timedelta(days=364)}
        assert s.get(DailyCount, (TODAY - timedelta(days=400), usage.ACTIVE)).count == 1


# --- who may look
def test_only_the_owner_sees_the_numbers(site, monkeypatch):
    boss, ann = site(), site()
    sign_up(boss, "boss")
    sign_up(ann, "ann")
    assert boss.get("/me/stats").status_code == 404  # nobody is, unless the server says so
    own(site, monkeypatch, "Boss")
    assert boss.get("/me/stats").status_code == 200
    assert ann.get("/me/stats").status_code == 404
    assert site().get("/me/stats").status_code == 401
    assert "ann" not in boss.get("/me/stats").text


def test_whoever_takes_the_owners_old_name_is_not_the_owner(site, monkeypatch):
    boss = site()
    sign_up(boss, "boss")
    own(site, monkeypatch)
    boss.request("DELETE", "/me", json={"username": "boss", "password": PW})
    other = site()
    sign_up(other, "boss")
    own(site, monkeypatch)  # also after a restart
    assert other.get("/me/stats").status_code == 404


# --- daily totals
def test_visits_and_sign_ups_by_source(site):
    c = site()
    assert c.post("/public/opened", json={"source": "reddit"}).status_code == 204
    assert c.post("/public/opened", json={"source": "<made up>"}).status_code == 204
    assert c.post("/public/opened", json={}).status_code == 204
    sign_up(c, "ann", source="reddit")
    sign_up(site(), "bob")
    with site.factory() as s:
        assert counts(s) == {"open": 3, "open:reddit": 1, "sign_up": 2, "sign_up:reddit": 1}


def test_one_address_cannot_blow_up_the_visits(site):
    c = site()
    for _ in range(40):
        assert c.post("/public/opened", json={}).status_code == 204
    with site.factory() as s:
        assert counts(s)["open"] == 20


def test_other_sites_cannot_add_visits(site):
    assert site().post("/public/opened", json={}, headers={"origin": "https://evil.test"}).status_code == 403


def test_sign_ups_turned_away_are_counted(site, monkeypatch):
    monkeypatch.setattr(settings, "max_sign_ups_per_day", 1)
    sign_up(site(), "ann")
    assert site().post("/auth/signup", json={"username": "bob", "password": PW}).status_code == 429
    monkeypatch.setattr(settings, "max_accounts", 1)
    assert site().post("/auth/signup", json={"username": "bob", "password": PW}).status_code == 503
    with site.factory() as s:
        assert counts(s) == {"sign_up": 1, "turned_away:day": 1, "turned_away:full": 1}


def test_google_sign_ups_are_counted_once(site, with_google):  # noqa: F811
    with_google(site(), start={"source": "reddit"})
    with_google(site(), start={"source": "reddit"})  # signing in again isn't signing up
    with site.factory() as s:
        assert counts(s) == {"sign_up": 1, "sign_up:reddit": 1}


def test_a_failed_count_does_not_stop_a_sign_up(site, monkeypatch):
    from sqlalchemy.exc import OperationalError

    def broken(*_):
        raise OperationalError("locked", {}, Exception())

    monkeypatch.setattr(usage, "_insert", broken)
    sign_up(site(), "ann")


# --- the numbers, against an example worked out by hand
def test_report(site, on, monkeypatch):
    on(TODAY)
    ago = lambda n: TODAY - timedelta(days=n)  # noqa: E731
    with site.factory() as s:
        begin_counting(s, ago(60))
        boss = add_user(s, "boss", ago(50), range(51))  # the owner: in no number
        add_user(s, "tester", ago(3), [0, 1])
        add_user(s, "early", ago(70), [69, 70])  # signed up before counting began: active, but in no return rate
        a = add_user(s, "a", ago(40), [0, 3, 20])  # back in both windows
        add_user(s, "b", ago(40), [0])  # never back
        add_user(s, "c", ago(31), [0, 7, 8])  # on the edge of both windows
        add_user(s, "d", ago(30), [0, 1])  # day 30 is today, so not over yet: only in the 7-day rate
        add_user(s, "e", ago(7), [0, 7])  # day 7 is today: too early for either
        add_user(s, "f", ago(1), [0, 1])
        s.commit()
        monkeypatch.setattr(settings, "owner", "boss")
        monkeypatch.setattr(settings, "stats_ignore", "tester, nobody")
        usage.remember_owner(s)
        assert usage.owner_id(s) == boss.id
        r = usage.report(s)

    assert r["accounts"] == 7 and r["new_7"] == 1  # f; e signed up 7 days ago, outside today and the six before
    assert r["active"] == {"day": 3, "week": 3, "month": 6}  # early, e and f; also a, c and d in the month
    assert r["week1"] == {"returned": 3, "of": 4, "pct": 75}  # a, c, d of a, b, c, d
    assert r["month1"] == {"returned": 2, "of": 3, "pct": 67}  # a, c of a, b, c
    assert r["days_per_week"] == {"one": 1, "few": 2, "most": 0}  # e; early and f
    assert r["daily"][-1] == {"day": TODAY.isoformat(), "active": 3, "sign_ups": 0}
    assert r["daily"][-2] == {"day": ago(1).isoformat(), "active": 2, "sign_ups": 1}
    assert len(r["daily"]) == 30
    assert sum(w["accounts"] for w in r["weeks"]) == 6  # "early" is more than 8 weeks back


def test_steps_leave_out_the_demo(site, on):
    on(TODAY)
    with site.factory() as s:
        ids = {}
        for name, site_ in (("demo", "lichess"), ("one", "chesscom"), ("two", "chesscom"), ("three", "chesscom")):
            u = add_user(s, name, TODAY)
            p = Player(user_id=u.id, platform=site_, username="testplayer", display_name="TestPlayer")
            s.add(p)
            s.flush()
            ids[name] = p.id
        from app.services.importer import import_games

        from .conftest import load_fixture

        for pid in ids.values():
            import_games(s, s.get(Player, pid), load_fixture()[:2])
        now = accounts.now()
        for n in ("demo", "two", "three"):
            s.add(TwinModel(player_id=ids[n], trained_at=now, base_model="x", games=1, positions=1, rating=1500, weights=b"", metrics={}))
        for n in ("demo", "three"):
            s.add(TwinGame(player_id=ids[n], created_at=now, **TWIN_GAME))
        s.commit()
        w = usage.report(s)["weeks"][0]
        games = s.scalar(select(func.count()).select_from(Game))
    assert games and (w["accounts"], w["imported"], w["twin"], w["played"]) == (4, 3, 2, 1)


def test_days_before_counting_are_unknown_not_zero(site, on):
    on(TODAY)
    with site.factory() as s:
        r = usage.report(s)
    assert r["daily"][0]["active"] is None and r["daily"][-1]["active"] == 0
    assert r["week1"]["pct"] is None
