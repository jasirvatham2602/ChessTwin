import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import auth
from app.auth import COOKIE, MAX_AGE, MAX_FAILURES, WINDOW_S, SignIn, check_password, hash_password, safe_next

PW = "correct horse battery"
HASH = hash_password(PW)
SECRET = "s" * 40
HTML = {"accept": "text/html"}


class Clock:
    t = 1_800_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture()
def site():
    app, clock = FastAPI(), Clock()

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/players/x")
    def player():
        return {"name": "x"}

    @app.delete("/players/x", status_code=204)
    def delete():
        return None

    app.add_middleware(SignIn, password_hash=HASH, secret=SECRET, now=clock)
    return TestClient(app, base_url="https://site.test", follow_redirects=False), clock


def sign_in(c, pw=PW, nxt="/"):
    return c.post("/login", data={"password": pw, "next": nxt})


def test_hash():
    assert "$" not in HASH and check_password(PW, HASH) and not check_password("nope", HASH)
    assert hash_password(PW) != HASH


def test_everything_is_closed_until_sign_in(site):
    c, _ = site
    assert c.get("/health").status_code == 200
    assert c.get("/players/x").status_code == 401
    assert c.delete("/players/x").status_code == 401
    assert c.get("/anything.js").status_code == 401
    assert c.get("/openapi.json").status_code == 401
    r = c.get("/twin?x=1", headers=HTML)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=%2Ftwin%3Fx%3D1"
    assert "Password" in c.get("/login", headers=HTML).text


def test_sign_in_and_out(site):
    c, _ = site
    r = sign_in(c, nxt="/twin?x=1")
    assert r.status_code == 303 and r.headers["location"] == "/twin?x=1"
    cookie = r.headers["set-cookie"]
    assert all(x in cookie for x in ("HttpOnly", "Secure", "SameSite=Lax", f"Max-Age={MAX_AGE}"))
    assert c.get("/players/x").json() == {"name": "x"}
    assert c.get("/login").status_code == 303
    assert c.post("/logout").status_code == 303
    assert c.get("/players/x").status_code == 401


def test_wrong_password_and_limit(site):
    c, clock = site
    for _ in range(MAX_FAILURES):
        assert sign_in(c, "wrong").status_code == 401
    assert sign_in(c).status_code == 429
    clock.t += WINDOW_S + 1
    assert sign_in(c).status_code == 303


def test_tampered_expired_and_old_password_cookies(site):
    c, clock = site
    app = SignIn(None, HASH, SECRET, now=clock)
    good = app.make_token()
    assert app.expiry(good)
    exp, rest = good.split(".", 1)
    assert app.expiry(f"{int(exp) + 1}.{rest}") is None
    for bad in ("", "x", "..", "é.é.é", good[:-1]):
        assert app.expiry(bad) is None
    assert SignIn(None, hash_password(PW), SECRET, now=clock).expiry(good) is None
    clock.t += MAX_AGE + 1
    assert app.expiry(good) is None
    c.cookies.set(COOKIE, "junk.junk.junk")
    assert c.get("/players/x").status_code == 401


def test_cookie_is_renewed_while_in_use(site):
    c, clock = site
    sign_in(c)
    assert "set-cookie" not in c.get("/players/x").headers
    clock.t += 8 * 24 * 3600
    r = c.get("/players/x")
    assert r.status_code == 200 and COOKIE in r.headers["set-cookie"]


@pytest.mark.parametrize("bad", ["//evil.com", "https://evil.com", "/\\evil.com", "evil", "", None, "/x\r\nSet-Cookie: a=b", "/login", "/logout"])
def test_next_stays_on_this_site(bad):
    assert safe_next(bad) == "/"


def test_page_escapes_and_rejects_big_forms(site):
    c, _ = site
    assert "<script>" not in c.get("/login", params={"next": '/"><script>alert(1)</script>'}).text
    assert c.post("/login", content=b"password=" + b"a" * 9000).status_code == 413


def test_refuses_to_run_half_configured():
    for h, s in ((None, SECRET), (HASH, None), (HASH, "short"), ("plain", SECRET)):
        with pytest.raises(RuntimeError):
            SignIn(None, h, s)


def test_ipv6_neighbours_share_a_limit():
    key = lambda ip: auth._client_key({"client": (ip, 1)})  # noqa: E731
    assert key("2001:db8::1") == key("2001:db8::ffff") != key("2001:db8:0:1::1")
    assert key("10.0.0.1") != key("10.0.0.2")


def test_server_refuses_to_start_unconfigured(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path

    env = {k: v for k, v in os.environ.items() if not k.startswith("CHESSAPP_")}
    env |= {"CHESSAPP_REQUIRE_SIGN_IN": "1", "CHESSAPP_DATABASE_URL": f"sqlite:///{tmp_path / 'x.db'}", "PYTHONPATH": str(Path(__file__).parents[1])}
    r = subprocess.run([sys.executable, "-c", "import app.main"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "not set up" in r.stderr


def test_limit_uses_the_proxys_address_not_one_the_visitor_made_up():
    async def ok(scope, receive, send):
        pass

    c = TestClient(SignIn(ok, HASH, SECRET, behind_proxy=True), base_url="http://site.test", follow_redirects=False)

    def try_wrong(fake, real="203.0.113.7:5000"):
        return c.post("/login", data={"password": "wrong"}, headers={"x-forwarded-for": f"{fake}, {real}"}).status_code

    codes = [try_wrong(f"10.0.0.{i}") for i in range(MAX_FAILURES + 1)]
    assert codes == [401] * MAX_FAILURES + [429]
    assert try_wrong("10.0.0.1", real="198.51.100.9:1") == 401
    r = c.post("/login", data={"password": PW}, headers={"x-forwarded-for": "198.51.100.8", "x-forwarded-proto": "https"})
    assert "Secure" in r.headers["set-cookie"]


@pytest.mark.parametrize("value,host", [("1.2.3.4:55", "1.2.3.4"), ("9.9.9.9, 1.2.3.4", "1.2.3.4"), ("[2001:db8::1]:443", "2001:db8::1"), ("2001:db8::1", "2001:db8::1"), ("", None)])
def test_forwarded_address(value, host):
    assert auth._forwarded({"x-forwarded-for": value})[0] == host
