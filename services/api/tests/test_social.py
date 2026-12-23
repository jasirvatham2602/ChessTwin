import json
import re
from datetime import timedelta
from types import SimpleNamespace as NS

import chess
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import db as db_module
from app.config import settings
from app.db import make_engine, run_migrations
from app.gate import AccountGate
from app.models import AlertSettings, Friendship, Game, GameDebrief, GuestGame, GuessAnswer, Move, Player, PushDevice, QuickCode, Share, TwinModel, TwinReport
from app.routers import account, demo, extras, players, social, twin_games
from app.services import alerts, background, guess, push, reports, shares, twin
from app.services.background import CannotDo
from app.services.study import _now

from .test_accounts import PW, sign_up
from .test_twin import with_policy  # noqa: F401  (a fixture)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    for x in vars(social).values():
        if isinstance(x, account.Limiter):
            x.tries.clear()
    monkeypatch.setattr(social, "start_limit", None)
    monkeypatch.setattr(shares, "_seats", None)
    background._state.clear()


@pytest.fixture()
def site(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'soc.db'}"
    run_migrations(url)
    factory = sessionmaker(bind=make_engine(url), expire_on_commit=False)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "accounts", True)
    monkeypatch.setattr(settings, "session_secret", "s" * 40)
    for limiter in (account.sign_in_limit, account.sign_up_limit, account.user_limit):
        limiter.tries.clear()
    monkeypatch.setattr(account, "daily_limit", None)
    app = FastAPI()
    for r in (players.router, extras.router, social.router, social.mine, social.open_, twin_games.router, demo.router, account.router):
        app.include_router(r)
    app.add_middleware(AccountGate, session_factory=lambda: factory())

    def browser():
        return TestClient(app, base_url="https://site.test", follow_redirects=False)

    browser.factory = factory
    return browser


def give_twin(session, player):
    """A stored twin without training one (the moves are replaced in these tests)."""
    session.add(TwinModel(player_id=player.id, trained_at=_now() - timedelta(days=1), base_model="x", games=9, positions=900, rating=1480, weights=b"w", metrics={"speed": "all", "traits": ["private"]}))
    session.commit()


@pytest.fixture()
def first_move(monkeypatch):
    """The twin always plays the first legal move in alphabetical order."""
    def choose(model, fen, rating, temperature=1.0, seed=None, **kw):
        return {"move": {"uci": min(m.uci() for m in chess.Board(fen).legal_moves)}}

    monkeypatch.setattr(twin, "choose", choose)


@pytest.fixture()
def ann(site, first_move):
    """Ann, whose player is proved hers and whose twin is shared."""
    c = site()
    sign_up(c, "ann")
    assert c.post("/demo").status_code == 200
    with site.factory() as s:
        p = s.scalar(select(Player))
        give_twin(s, p)
        p.proved_at = _now()
        s.commit()
    r = c.put("/players/testplayer/share", json={"nickname": "Annie"})
    assert r.status_code == 200, r.text
    c.code = r.json()["share"]["code"]
    return c


# ------------------------------------------------------------------------------------------ sharing
def test_only_a_proved_account_can_be_shared(site, first_move, monkeypatch):
    c = site()
    sign_up(c, "ann")
    c.post("/demo")
    with site.factory() as s:
        p = s.scalar(select(Player))
        give_twin(s, p)
    code = c.get("/players/testplayer/share").json()["proof"]["code"]
    assert c.put("/players/testplayer/share", json={}).status_code == 422
    seen = []

    def site_says(bio):
        def answer(req):
            seen.append(str(req.url))
            return httpx.Response(200, json={"id": "testplayer", "profile": {"bio": bio}, "note": code})
        return httpx.Client(transport=httpx.MockTransport(answer))

    with site.factory() as s:
        p = s.scalar(select(Player))
        assert not shares.check_proof(s, p, site_says("hello"))  # only profile fields count
        assert p.proved_at is None
        assert shares.check_proof(s, p, site_says(f"hi {code.lower()}"))
    assert seen[0] == "https://lichess.org/api/user/testplayer"
    assert c.put("/players/testplayer/share", json={}).status_code == 200


def test_the_public_page_shows_nothing_else(site, ann):
    r = site().get(f"/public/twins/{ann.code}")
    assert r.json() == {"name": "Annie", "print": None, "rating": 1500, "learned": 9, "score": None, "friend": "can", "adds_at_once": False}
    assert "testplayer" not in r.text.lower() and "ann\"" not in r.text
    for path in ("/players", "/players/testplayer", "/players/testplayer/share", "/me/friends"):
        assert site().get(path).status_code == 401


def test_a_guest_plays_a_whole_game_on_the_servers_board(site, ann):
    g = site()
    r = g.post(f"/public/twins/{ann.code}/games", json={"name": "Leo\n<b>", "color": "white"}).json()
    token, moves = r["token"], r["moves"]
    assert moves == []
    send = lambda uci, ply: g.post("/public/games/move", json={"token": token, "ply": ply, "uci": uci})  # noqa: E731
    assert send("e2e5", 0).status_code == 422 and send("e7e5", 0).status_code == 422
    one = send("e2e4", 0).json()
    assert len(one["moves"]) == 2 and one["moves"][1] == "a7a5"
    assert send("e2e4", 0).json()["moves"] == one["moves"]  # sent twice: nothing happens
    assert send("d2d4", 0).status_code == 422
    # Mate in the corner the twin's silly moves allow.
    ply = 2
    for uci in ("d1h5", "f1c4", "h5f7"):
        state = send(uci, ply).json()
        ply = len(state["moves"])
    assert (state["result"], state["ending"]) == ("win", "checkmate")
    assert send("a2a3", ply).status_code == 422
    mine = ann.get("/players/testplayer/share").json()
    assert mine["games"][0]["text"] == "Leo <b> beat your twin by checkmate on move 4." and mine["score"] == {"twin": 0, "drawn": 0, "guests": 1}
    assert mine["games"][0]["seen"] is False
    assert ann.post("/players/testplayer/share/seen").status_code == 204
    assert ann.get("/players/testplayer/share").json()["games"][0]["seen"] is True


def test_black_guests_get_the_first_move_and_resigning_counts(site, ann):
    g = site()
    r = g.post(f"/public/twins/{ann.code}/games", json={"color": "black"}).json()
    assert len(r["moves"]) == 1 and r["color"] == "black"
    end = g.post("/public/games/resign", json={"token": r["token"]}).json()
    assert end["result"] == "loss" and end["ending"] == "resign"
    assert "A guest" in ann.get("/players/testplayer/share").json()["games"][0]["text"]


def test_turning_the_link_off_stops_everything_at_once(site, ann):
    g = site()
    token = g.post(f"/public/twins/{ann.code}/games", json={}).json()["token"]
    quick = ann.post("/players/testplayer/share/quick", json={}).json()["code"]
    assert g.get(f"/public/twins/{quick}").status_code == 200
    assert ann.delete("/players/testplayer/share").json()["share"]["active"] is False
    assert g.get(f"/public/twins/{ann.code}").status_code == 404 and g.get(f"/public/twins/{quick}").status_code == 404
    assert g.post("/public/games/move", json={"token": token, "ply": 0, "uci": "e2e4"}).status_code == 404
    assert ann.post("/players/testplayer/share/quick", json={}).status_code == 422
    assert ann.put("/players/testplayer/share", json={}).json()["share"]["code"] == ann.code  # on again: the same link


def test_quick_codes_run_out(site, ann):
    q = ann.post("/players/testplayer/share/quick", json={}).json()
    assert len(q["code"]) == 8 and q["seconds"] == 600
    assert site().get(f"/public/twins/{q['code'][:4].lower()}-{q['code'][4:]}").status_code == 200
    with site.factory() as s:
        s.get(QuickCode, q["code"]).expires_at = _now() - timedelta(seconds=1)
        s.commit()
    assert site().get(f"/public/twins/{q['code']}").status_code == 404


def test_guests_have_a_daily_limit_and_wait_when_it_is_busy(site, ann, monkeypatch):
    monkeypatch.setattr(settings, "guest_games_per_day", 2)
    g = site()
    token = [g.post(f"/public/twins/{ann.code}/games", json={}) for _ in range(3)]
    assert [r.status_code for r in token] == [201, 201, 429]
    monkeypatch.setattr(shares, "_seats", NS(acquire=lambda timeout: False, release=lambda: None))
    r = g.post("/public/games/move", json={"token": token[0].json()["token"], "ply": 0, "uci": "e2e4"})
    assert r.status_code == 503 and "Annie’s twin is thinking about someone else" in r.json()["detail"]
    assert g.post("/public/games/state", json={"token": token[0].json()["token"]}).json()["moves"] == []  # try the same move again


def test_deleting_the_player_deletes_the_share(site, ann):
    g = site()
    g.post(f"/public/twins/{ann.code}/games", json={})
    assert ann.delete("/players/testplayer").status_code == 204
    with site.factory() as s:
        assert s.query(Share).count() == 0 and s.query(GuestGame).count() == 0


# ------------------------------------------------------------------------------------------ friends
def test_a_link_asks_and_a_face_to_face_code_adds(site, ann):
    bob, cat = site(), site()
    sign_up(bob, "bob")
    sign_up(cat, "cat")
    assert site().post("/me/friends/code", json={"code": ann.code}).status_code == 401
    assert bob.post("/me/friends/code", json={"code": ann.code}).json() == {"state": "sent", "name": "Annie"}
    assert ann.post("/me/friends/code", json={"code": ann.code}).status_code == 422
    asked = ann.get("/me/friends").json()["requests"]
    assert [r["username"] for r in asked] == ["bob"] and bob.get("/me/friends").json()["friends"] == []
    out = ann.post(f"/me/friends/{asked[0]['id']}", json={"what": "accept"}).json()
    assert [f["username"] for f in out["friends"]] == ["bob"]
    q = ann.post("/players/testplayer/share/quick", json={"adds_friend": True}).json()
    assert cat.post("/me/friends/code", json={"code": q["code"]}).json()["state"] == "friends"
    assert cat.get(f"/public/twins/{ann.code}").json()["friend"] == "friends"


def test_both_sides_see_the_same_score_and_a_reaction(site, ann):
    bob = site()
    sign_up(bob, "bob")
    q = ann.post("/players/testplayer/share/quick", json={"adds_friend": True}).json()
    bob.post("/me/friends/code", json={"code": q["code"]})
    token = bob.post(f"/public/twins/{ann.code}/games", json={"name": "not bob"}).json()["token"]
    for ply, uci in ((0, "e2e4"), (2, "d1h5"), (4, "f1c4"), (6, "h5f7")):
        bob.post("/public/games/move", json={"token": token, "ply": ply, "uci": uci})
    a, b = ann.get("/me/friends").json()["friends"][0], bob.get("/me/friends").json()["friends"][0]
    assert a["them"] == b["you"] == {"won": 1, "drawn": 0, "lost": 0}
    assert b["twin"]["code"] == ann.code and a["twin"] is None and a["rematch"] is False
    game = ann.get("/players/testplayer/share").json()["games"][0]
    assert game["name"] == "bob" and game["friend"]
    assert ann.post(f"/players/testplayer/share/games/{game['id']}/react", json={"reaction": "king"}).status_code == 204
    assert ann.post(f"/players/testplayer/share/games/{game['id']}/react", json={"reaction": "rude words"}).status_code == 422
    assert bob.get("/me/friends").json()["friends"][0]["reaction"] == "king"
    assert bob.get(f"/me/friends/{b['id']}/match").json() == {"state": "missing", "who": "you"}
    assert bob.get("/me/friends/999/match").status_code == 404


def test_asking_by_name_never_says_whether_someone_exists(site, ann):
    bob = site()
    sign_up(bob, "bob")
    ask = lambda n: bob.post("/me/friends/name", json={"username": n}).json()  # noqa: E731
    assert ask("ann") == ask("nobody") == {"state": "sent"}
    assert ann.get("/me/friends").json()["requests"] == []  # she can't be found unless she turns that on
    ann.put("/me/friends/findable", json={"findable": True})
    assert ask("ann") == {"state": "sent"}
    them = ann.get("/me/friends").json()["requests"][0]["id"]
    out = ann.post(f"/me/friends/{them}", json={"what": "ignore"}).json()
    assert out["requests"] == [] and len(bob.get("/me/friends").json()["sent"]) == 1  # not told
    out = ann.post(f"/me/friends/{them}", json={"what": "block"}).json()
    assert out["blocked"][0]["username"] == "bob"
    assert ask("ann") == {"state": "sent"} and ann.get("/me/friends").json()["requests"] == []
    assert bob.post("/me/friends/code", json={"code": ann.code}).json()["state"] == "sent"
    with site.factory() as s:
        assert s.query(Friendship).count() == 0
    assert ann.post(f"/me/friends/{them}", json={"what": "unblock"}).json()["blocked"] == []


def test_nobody_can_accept_their_own_request(site, ann):
    bob = site()
    sign_up(bob, "bob")
    bob.post("/me/friends/code", json={"code": ann.code})
    them = bob.get("/me/friends").json()["sent"][0]["id"]
    assert bob.post(f"/me/friends/{them}", json={"what": "accept"}).status_code == 404
    assert bob.get("/me/friends").json()["friends"] == []


def test_other_accounts_cannot_touch_a_share(site, ann):
    bob = site()
    sign_up(bob, "bob")
    for r in social.router.routes:
        for m in r.methods - {"HEAD", "OPTIONS"}:
            url = r.path.replace("{username}", "testplayer").replace("{month}", "2025-01")
            res = bob.request(m, re.sub(r"\{[^}]+\}", "1", url), json={"picks": [0], "reaction": "gg", "email": "a@b.co", "endpoint": "https://x", "p256dh": "x", "auth": "x", "round": 0, "pick": 0, "chesstwin": 1, "platform": "lichess", "username": "x"})
            assert res.status_code == 404, (m, r.path, res.status_code)
            assert site().request(m, re.sub(r"\{[^}]+\}", "1", url), json={}).status_code == 401


# ------------------------------------------------------------------------------------------ alerts
def test_push_encryption_matches_the_standards_example():
    """RFC 8291, section 5."""
    from cryptography.hazmat.primitives.asymmetric import ec

    own = ec.derive_private_key(int.from_bytes(push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), ec.SECP256R1())
    out = push.encrypt(b"When I grow up, I want to be a watermelon", "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg", push.unb64("DGv6ra1nlYgDCS1FRnbzlw"), own)
    assert push.b64(out) == "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"


@pytest.mark.parametrize("url", ["http://fcm.googleapis.com/x", "https://localhost/x", "https://169.254.169.254/x", "https://fcm.googleapis.com.evil.com/x", "https://evil.com/push.apple.com", "https://a@fcm.googleapis.com/", "https://fcm.googleapis.com:8080/", "https://push.apple.com.evil.io/"])
def test_only_real_push_services_are_contacted(url):
    assert not push.allowed(url)


def test_the_real_push_services_are_allowed():
    for h in ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com", "wns2-by3p.notify.windows.com"):
        assert push.allowed(f"https://{h}/abc")


KEYS = ("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4", "BTBZMqHH6r4Tts7J_aSIgg")


@pytest.fixture()
def phone(session, loaded):
    alerts.add_device(session, loaded, "https://web.push.apple.com/one", *KEYS, "America/Detroit")
    s = session.get(AlertSettings, loaded.id)
    s.quiet_from = s.quiet_to = 0
    s.told_until = _now() - timedelta(days=1)
    session.commit()
    calls = []

    def answer(req):
        calls.append(req)
        return httpx.Response(answer.status)

    answer.status = 201
    return NS(calls=calls, client=httpx.Client(transport=httpx.MockTransport(answer)), answer=answer, settings=s)


def add_debriefs(session, player, minutes, results):
    games = list(session.scalars(select(Game).where(Game.player_id == player.id, Game.id.not_in(select(GameDebrief.game_id))).order_by(Game.played_at.desc()).limit(len(results))))
    for g, r in zip(games, results, strict=True):
        g.result = r
        session.add(GameDebrief(game_id=g.id, player_id=player.id, created_at=_now() - timedelta(minutes=minutes), seen=False, data={"title": "You lost this at move 23.", "text": "t", "ply": 45, "decisive": True}))
    session.commit()
    return games


def test_one_alert_for_a_session_and_only_once_it_is_over(session, loaded, phone):
    add_debriefs(session, loaded, 5, ["win", "loss", "loss"])
    assert not alerts.tell(session, loaded, client=phone.client)  # may still be playing
    later = _now() + timedelta(minutes=11)
    assert alerts.tell(session, loaded, later, phone.client)
    assert not alerts.tell(session, loaded, later, phone.client)
    assert len(phone.calls) == 1
    r = phone.calls[0]
    assert r.headers["content-encoding"] == "aes128gcm" and r.headers["authorization"].startswith("vapid t=") and b"move" not in r.content


def test_quiet_hours_and_the_daily_limit_hold_alerts_back(session, loaded, phone):
    add_debriefs(session, loaded, 30, ["loss"])
    s, now = phone.settings, _now()
    from datetime import UTC
    from zoneinfo import ZoneInfo

    hour = now.replace(tzinfo=UTC).astimezone(ZoneInfo("America/Detroit")).hour
    s.quiet_from, s.quiet_to = hour, (hour + 1) % 24
    assert not alerts.tell(session, loaded, now, phone.client)
    assert alerts.tell(session, loaded, now + timedelta(hours=1), phone.client)  # not lost, only later
    s.quiet_from = s.quiet_to = 0
    s.per_day = 1
    add_debriefs(session, loaded, 20, ["win"])
    s.told_until = now - timedelta(days=1)
    assert not alerts.tell(session, loaded, now + timedelta(hours=2), phone.client)


def test_a_loss_is_told_kindly():
    g = lambda r, i: NS(result=r, opp_name="Maya", id=i, played_at=_now())  # noqa: E731
    d = lambda **k: NS(data={"title": "x", "text": "All fine.", "ply": None, "decisive": False, **k})  # noqa: E731
    assert alerts.compose([(d(ply=27, decisive=True), g("loss", 4))]) == ("Your debrief is ready.", "You were in it until move 14 against Maya. Here’s the one idea to fix.", 4)
    title, _, opens = alerts.compose([(d(), g("win", 1)), (d(ply=9, decisive=True), g("loss", 2)), (d(ply=9), g("win", 3))])
    assert title == "3 games: 2 won, 1 lost" and opens == 2


def test_a_device_that_unsubscribed_is_forgotten(session, loaded, phone):
    phone.answer.status = 410
    add_debriefs(session, loaded, 30, ["loss"])
    alerts.tell(session, loaded, client=phone.client)
    assert session.query(PushDevice).count() == 0


def test_email_needs_confirming_and_has_a_way_out(session, loaded, client, monkeypatch, session_factory):
    from app.db import get_open_session
    from app.main import app

    sent = []
    monkeypatch.setattr(alerts, "deliver", lambda to, subject, text, token: sent.append((to, subject, text)))
    assert client.put("/players/testplayer/alerts/email", json={"email": "josh@example.com"}).status_code == 422  # not set up
    for k, v in {"smtp_host": "h", "mail_from": "ChessTwin <a@b.co>", "public_url": "https://site.test"}.items():
        monkeypatch.setattr(settings, k, v)
    app.dependency_overrides[get_open_session] = lambda: session
    for bad in ("nope", "a@b", "a@b.co\nBcc: x@y.zz", "a b@c.co"):
        social.mail_limit.tries.clear()
        assert client.put("/players/testplayer/alerts/email", json={"email": bad}).status_code == 422
    r = client.put("/players/testplayer/alerts/email", json={"email": "josh@example.com", "every": "day"}).json()
    assert r["email"] == "josh@example.com" and r["email_confirmed"] is False
    token = re.search(r"on\?token=(\S+)", sent[0][2]).group(1)
    add_debriefs(session, loaded, 0, ["loss"])
    session.expire_all()
    assert not alerts.digest(session, loaded, _now() + timedelta(days=9))
    assert "<form method=post>" in client.get(f"/public/mail/on?token={token}").text
    session.expire_all()
    assert session.get(AlertSettings, loaded.id).email_confirmed is False  # opening the link isn't pressing the button
    assert "set" in client.post(f"/public/mail/on?token={token}").text
    s = session.get(AlertSettings, loaded.id)
    s.quiet_from = s.quiet_to = 0
    s.emailed_until = _now() - timedelta(days=2)
    session.commit()
    assert alerts.digest(session, loaded) and "/debrief?id=" in sent[-1][2]
    assert not alerts.digest(session, loaded)
    client.post(f"/public/mail/off?token={token}")
    session.expire_all()
    assert session.get(AlertSettings, loaded.id).email is None


def test_the_email_itself(monkeypatch):
    got = {}

    class Server:
        def __init__(self, host, port, timeout): got["to"] = (host, port)
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self, context): got["tls"] = context.check_hostname
        def login(self, u, p): got["login"] = u
        def send_message(self, m): got["m"] = m

    monkeypatch.setattr(alerts.smtplib, "SMTP", Server)
    for k, v in {"smtp_host": "mail.test", "smtp_user": "u", "mail_from": "ChessTwin <a@b.co>", "public_url": "https://site.test/"}.items():
        monkeypatch.setattr(settings, k, v)
    alerts.deliver("j@x.co", "Hi", "Body", "tok")
    assert got["tls"] is True and got["login"] == "u"
    assert got["m"]["List-Unsubscribe"] == "<https://site.test/public/mail/off?token=tok>" and "Body" in got["m"].get_content()


# ------------------------------------------------------------------------------------------ guess the human
@pytest.fixture()
def guess_set(session, loaded, with_policy, monkeypatch):  # noqa: F811
    trained = []
    from app.services import spar

    real = spar.fit_games
    monkeypatch.setattr(spar, "fit_games", lambda s, p, games: trained.append({g.id for g in games}) or real(s, p, games))
    row = guess.build(session, loaded, seed=3)
    row.trained = trained[0]
    return row


def test_clips_come_from_games_the_twin_never_saw(session, guess_set):
    rounds = guess_set.data["rounds"]
    assert len(rounds) == guess.ROUNDS and len({r["game_id"] for r in rounds}) == guess.ROUNDS
    for r in rounds:
        assert r["game_id"] not in guess_set.trained
        assert len(r["real"]) == len(r["twin"]) == guess.PLIES and r["real"] != r["twin"]
        for clip in (r["real"], r["twin"]):
            b = chess.Board(r["fen"])
            for u in clip:
                b.push_uci(u)
        assert r["ply"] >= guess.FIRST


def test_answers_stay_secret_until_all_are_in(client, session, loaded, guess_set):
    from app.db import get_open_session
    from app.main import app

    app.dependency_overrides[get_open_session] = lambda: session
    d = client.get("/players/testplayer/guess").json()
    assert set(d["set"]["rounds"][0]) == {"fen", "color", "clips"} and "human" not in json.dumps(d["set"])
    human = [r["human"] for r in guess_set.data["rounds"]]
    for q, r in zip(d["set"]["rounds"], guess_set.data["rounds"], strict=True):
        assert q["clips"][r["human"]] == r["real"]
    url = f"/players/testplayer/guess/{guess_set.id}"
    assert client.post(f"{url}/answer", json={"picks": human[:2]}).status_code == 422
    assert client.post(f"{url}/check", json={"round": 0, "pick": human[0]}).json() == {"right": True, "human": human[0]}
    assert client.post(f"{url}/check", json={"round": 5, "pick": 0}).status_code == 422
    assert client.get("/players/testplayer/guess").json()["you"]["guesses"] == 0  # one round at a time isn't counted yet
    out = client.post(f"{url}/answer", json={"picks": [1 - human[0], *human[1:]]}).json()
    assert out["fooled"] == 1 and out["human"] == human
    client.post(f"{url}/answer", json={"picks": human})  # knowing the answers now, it isn't counted again
    assert client.get("/players/testplayer/guess").json()["you"] == {"guesses": 5, "fooled": 1}
    assert client.get(f"/public/guess/{guess_set.code}").status_code == 404  # not shared yet
    client.put(f"{url}/share", json={"nickname": "J"})
    session.expire_all()
    shown = client.get(f"/public/guess/{guess_set.code}")
    assert shown.json()["name"] == "J" and "human" not in shown.text and "game_id" not in shown.text
    r = client.post(f"/public/guess/{guess_set.code}", json={"picks": [1 - h for h in human]}).json()
    assert r["everyone"] == {"guesses": 5, "fooled": 5}
    assert session.query(GuessAnswer).count() == 10
    client.delete(f"{url}/share")
    session.expire_all()
    assert client.get(f"/public/guess/{guess_set.code}").status_code == 404


def test_too_few_games_is_said_plainly(session, with_policy):  # noqa: F811
    p = Player(platform="lichess", username="new", display_name="New")
    session.add(p)
    session.commit()
    with pytest.raises(CannotDo, match="needs 40"):
        guess.build(session, p)


# ------------------------------------------------------------------------------------------ the report
def busiest(session, player):
    return max(reports.months(session, player), key=lambda m: m["games"])["month"]


def test_a_report_from_real_games(session, loaded, with_policy):  # noqa: F811
    month = busiest(session, loaded)
    d = reports.build(session, loaded, month).data
    first, end = reports.bounds(month)
    games = [g for g in session.scalars(select(Game).where(Game.player_id == loaded.id)) if first <= g.played_at < end]
    s = d["summary"]
    assert s["games"] == len(games) and s["wins"] == sum(g.result == "win" for g in games) and s["wins"] + s["draws"] + s["losses"] == s["games"]
    if d["best"]:
        chess.Board(d["best"]["fen"])
        assert d["best"]["game_id"] in {g.id for g in games if g.result == "win"}
    if d["habit"]:
        assert d["habit"]["count"] >= 2 and d["goal"]["text"] == d["habit"]["advice"]
    assert reports.build(session, loaded, month).id and session.query(TwinReport).count() == 1
    json.dumps(d)


def test_steady_is_the_answer_unless_chance_is_unlikely():
    assert reports._rate_changed(6, 30, 20, 100) == "steady"
    assert reports._rate_changed(2, 30, 1, 100) == "steady"  # too few to say anything
    assert reports._rate_changed(20, 30, 20, 100) == "more"
    assert reports._rate_changed(1, 60, 40, 100) == "less"


def test_only_finished_months_with_enough_games(session, loaded):
    with pytest.raises(CannotDo, match="isn’t over"):
        reports.build(session, loaded, _now().strftime("%Y-%m"))
    with pytest.raises(CannotDo, match="needs 20"):
        reports.build(session, loaded, "2011-01")
    with pytest.raises(ValueError):
        reports.bounds("2025-13")
    assert reports.bounds("2025-12")[1].isoformat() == "2026-01-01T00:00:00"


# ------------------------------------------------------------------------------------------ link previews
def test_shared_links_carry_a_preview_that_gives_nothing_away(tmp_path):
    from app.web import WebApp

    (tmp_path / "index.html").write_text("<html><head><title>x</title></head><body></body></html>")
    app = FastAPI()
    app.mount("/", WebApp(directory=str(tmp_path), html=True))
    c = TestClient(app)
    a, b = c.get("/t/ABCDEFGH2345"), c.get("/t/NOTTHERE")
    assert "Can you beat this twin?" in a.text and a.text == b.text and "noindex" in a.text
    assert "og:title" not in c.get("/play").text


# ------------------------------------------------------------------------------------------ the guest's clock
def test_the_guests_clock_is_the_servers(site, ann):
    g = site()
    r = g.post(f"/public/twins/{ann.code}/games", json={"clock": True}).json()
    token = {"token": r["token"]}
    assert r["left_ms"] == 300_000 and r["running"] is False
    move = lambda uci, ply: g.post("/public/games/move", json={**token, "ply": ply, "uci": uci}).json()  # noqa: E731

    def wait(seconds):
        with site.factory() as s:
            s.query(GuestGame).order_by(GuestGame.id.desc()).first().moved_at -= timedelta(seconds=seconds)
            s.commit()

    wait(400)  # the first move is free
    one = move("e2e4", 0)
    assert one["result"] is None and one["left_ms"] == 303_000 and one["running"] is True
    wait(61.5)
    two = move("d2d4", 2)
    assert 243_000 <= two["left_ms"] <= 246_000
    wait(300)
    late = move("a2a3", 4)
    assert (late["result"], late["ending"], late["left_ms"]) == ("loss", "timeout", 0) and len(late["moves"]) == 4
    assert g.post("/public/games/state", json=token).json()["result"] == "loss"
    assert "on time on move 2" in ann.get("/players/testplayer/share").json()["games"][0]["text"]


def test_waiting_for_a_busy_server_costs_no_time(site, ann, monkeypatch):
    g = site()
    token = g.post(f"/public/twins/{ann.code}/games", json={"clock": True}).json()["token"]
    g.post("/public/games/move", json={"token": token, "ply": 0, "uci": "e2e4"})
    real = shares._seats
    monkeypatch.setattr(shares, "_seats", NS(acquire=lambda timeout: False, release=lambda: None))
    assert g.post("/public/games/move", json={"token": token, "ply": 2, "uci": "d2d4"}).status_code == 503
    monkeypatch.setattr(shares, "_seats", real)
    assert g.post("/public/games/move", json={"token": token, "ply": 2, "uci": "d2d4"}).json()["left_ms"] > 300_000


def test_the_score_shows_after_five_games(site, ann):
    g = site()
    for i in range(5):
        assert g.get(f"/public/twins/{ann.code}").json()["score"] is None
        t = g.post(f"/public/twins/{ann.code}/games", json={"color": "black"}).json()["token"]
        g.post("/public/games/resign", json={"token": t})
    assert g.get(f"/public/twins/{ann.code}").json()["score"] == {"twin": 5, "drawn": 0, "guests": 0}
    assert g.get(f"/public/twins/{ann.code}").json()["learned"] == 9


def test_reacting_from_the_friends_page(site, ann):
    bob = site()
    sign_up(bob, "bob")
    q = ann.post("/players/testplayer/share/quick", json={"adds_friend": True}).json()
    bob.post("/me/friends/code", json={"code": q["code"]})
    f = ann.get("/me/friends").json()["friends"][0]
    assert f["news"] is None and ann.post(f"/me/friends/{f['id']}/react", json={"reaction": "gg"}).status_code == 404
    t = bob.post(f"/public/twins/{ann.code}/games", json={"color": "black"}).json()["token"]
    bob.post("/public/games/resign", json={"token": t})
    out = ann.post(f"/me/friends/{f['id']}/react", json={"reaction": "king"}).json()["friends"][0]["news"]
    assert out["reaction"] == "king" and out["result"] == "loss" and out["text"] == "By resignation on move 1" and out["color"] == "white"
    assert bob.get("/me/friends").json()["friends"][0]["reaction"] == "king"


# ------------------------------------------------------------------------------------------ drawings, and moving to an account
def test_drawings_belong_to_the_account(site, ann):
    assert ann.get("/players/testplayer/marks/12").json() == {"data": None, "at": None}
    ann.put("/players/testplayer/marks/12", json={"data": "x"})
    assert ann.get("/players/testplayer/marks/12").json()["data"] == "x"
    assert site().get("/players/testplayer/marks/12").status_code == 401
    bob = site()
    sign_up(bob, "bob")
    assert bob.get("/players/testplayer/marks/12").status_code == 404


def test_moving_everything_to_an_account(site, ann):
    from app.models import BoardMarks, CoachGoal, Conversation, ConversationMessage, DrillAttempt, EndgameAttempt, TwinGame

    game = {"color": "white", "opponent": {"handle": None, "name": "My twin", "kind": "twin", "rating": 1500}, "moves": ["f3", "e5", "g4", "Qh4#"], "result": "loss", "termination": "checkmate", "client_id": "c1"}
    with site.factory() as s:
        p = s.scalar(select(Player))
        old = s.scalar(select(Game).where(Game.player_id == p.id))
        source, t = old.source_id, _now() - timedelta(days=3)
        s.add_all([DrillAttempt(player_id=p.id, game_id=old.id, ply=9, correct=True, attempted_at=t), EndgameAttempt(player_id=p.id, key=f"game-{old.id}-61", solved=True, created_at=t), CoachGoal(player_id=p.id, text="Castle", created_at=t)])
        c = Conversation(player_id=p.id, title="Hi", created_at=t, updated_at=t)
        s.add(c)
        s.flush()
        s.add_all([ConversationMessage(conversation_id=c.id, role="user", content="q", created_at=t), ConversationMessage(conversation_id=c.id, role="assistant", content="a", reply={"mode": "llm", "citations": [{"game_id": old.id}]}, created_at=t)])
        s.commit()
        old_id = old.id
    n = ann.post("/players/testplayer/twin-games", json={**game, "source_game_id": old_id}).json()["id"]
    ann.put(f"/players/testplayer/marks/{old_id}", json={"data": "d1"})
    ann.put(f"/players/testplayer/marks/twin-{n}", json={"data": "d2"})
    file = ann.get("/players/testplayer/export").json()
    bob = site()
    sign_up(bob, "bob")
    bob.post("/demo")
    r = bob.post("/players/testplayer/restore", json=file)
    assert r.status_code == 200, r.text
    assert r.json() == {"added": {"twin_games": 1, "drills": 1, "predictions": 0, "endgames": 1, "goals": 1, "chats": 1, "folders": 0, "drawings": 2}, "missing": 0}
    assert sum(bob.post("/players/testplayer/restore", json=file).json()["added"].values()) == 0  # twice is harmless
    with site.factory() as s:
        him = s.scalar(select(Player).order_by(Player.id.desc()))
        new = s.scalar(select(Game).where(Game.player_id == him.id, Game.source_id == source))
        assert new.id != old_id
        assert s.scalar(select(DrillAttempt.game_id).where(DrillAttempt.player_id == him.id)) == new.id
        assert s.scalar(select(EndgameAttempt.key).where(EndgameAttempt.player_id == him.id)) == f"game-{new.id}-61"
        tg = s.scalar(select(TwinGame).where(TwinGame.player_id == him.id))
        assert tg.source_game_id == new.id
        assert set(s.scalars(select(BoardMarks.key).where(BoardMarks.player_id == him.id))) == {str(new.id), f"twin-{tg.id}"}
    assert bob.post("/players/testplayer/restore", json={**file, "username": "other"}).status_code == 422
    bad = {**file, "twin_games": [{**file["twin_games"][0], "game": {**game, "client_id": "c2", "moves": ["e5"]}}]}
    assert bob.post("/players/testplayer/restore", json=bad).status_code == 422
