"""A shared password for the whole site (optional; see deploy/azure).

Visitors get a sign-in page and then a signed cookie, which also works in a web app added to an iPhone's
home screen. There are no accounts: whoever knows the password has full access. The cookie holds only an
expiry date, and changing the password signs everyone out.

`python -m app.auth` reads a password from standard input and prints the settings to store.
"""

import base64
import hashlib
import hmac
import html
import ipaddress
import json
import secrets
import sys
import threading
import time
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, quote

import anyio

COOKIE = "rc_session"
MAX_AGE = 90 * 24 * 3600
RENEW_AFTER = 7 * 24 * 3600
MAX_FAILURES, WINDOW_S = 8, 15 * 60
MAX_FORM = 4096
# The home screen icon and manifest are fetched without the cookie. None of these reveal anything.
PUBLIC = {"/health", "/session", "/manifest.json", "/favicon.ico", "/apple-touch-icon.png", "/icon-192.png", "/icon-512.png"}

_N, _R, _P = 2**15, 8, 1
_scrypt_lock = threading.Lock()  # one at a time: each check takes 32 MB


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _scrypt_lock:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 2**20, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    # No "$" in the result: it would be expanded in a Docker env file.
    return f"scrypt:{_N}:{_R}:{_P}:{salt.hex()}:{_scrypt(password, salt, _N, _R, _P).hex()}"


def _parse(stored: str) -> tuple[bytes, int, int, int, bytes]:
    try:
        kind, n, r, p, salt, digest = stored.split(":")
        if kind != "scrypt":
            raise ValueError
        return bytes.fromhex(salt), int(n), int(r), int(p), bytes.fromhex(digest)
    except ValueError:
        raise RuntimeError("CHESSAPP_SITE_PASSWORD_HASH isn't valid. Make one with: python -m app.auth") from None


def check_password(password: str, stored: str) -> bool:
    salt, n, r, p, digest = _parse(stored)
    return hmac.compare_digest(_scrypt(password, salt, n, r, p), digest)


def safe_next(target: str | None) -> str:
    """Only paths on this site, so the sign-in page can't be used to send people elsewhere."""
    if not target or not target.startswith("/") or target.startswith(("//", "/login", "/logout")):
        return "/"
    return target if target.isprintable() and "\\" not in target else "/"


def _forwarded(headers: dict[str, str]) -> tuple[str | None, str | None]:
    """The visitor's address and scheme as reported by the proxy in front of us.

    Only the last address is the proxy's own; anything before it was sent by the visitor and could be made up.
    """
    last = headers.get("x-forwarded-for", "").rpartition(",")[2].strip()
    if last.startswith("["):  # [2001:db8::1]:443
        last = last[1:].partition("]")[0]
    elif last.count(":") == 1:  # 203.0.113.7:51234
        last = last.partition(":")[0]
    return last or None, headers.get("x-forwarded-proto", "").rpartition(",")[2].strip() or None


def _client_key(scope) -> str:
    host = (scope.get("client") or ("?",))[0]
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    # One home network gets a whole /64 of IPv6 addresses.
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else host


class SignIn:
    """ASGI middleware: everything needs the cookie except the sign-in page and PUBLIC."""

    def __init__(self, app, password_hash: str | None, secret: str | None, now=time.time, behind_proxy: bool = False):
        if not password_hash or not secret or len(secret) < 32:
            raise RuntimeError("Sign-in is required but not set up: CHESSAPP_SITE_PASSWORD_HASH and CHESSAPP_SESSION_SECRET must be set.")
        _parse(password_hash)
        self.app, self.hash, self.now, self.behind_proxy = app, password_hash, now, behind_proxy
        self.key = hashlib.sha256(f"{secret}|{password_hash}".encode()).digest()
        self.failures: dict[str, list[float]] = {}

    def make_token(self) -> str:
        body = f"{int(self.now()) + MAX_AGE}.{secrets.token_urlsafe(9)}"
        return f"{body}.{self._sign(body)}"

    def _sign(self, body: str) -> str:
        return base64.urlsafe_b64encode(hmac.digest(self.key, body.encode(), "sha256")).decode().rstrip("=")

    def expiry(self, token: str) -> int | None:
        body, _, sig = token.rpartition(".")
        if not hmac.compare_digest(sig.encode(), self._sign(body).encode()):
            return None
        try:
            exp = int(body.split(".")[0])
        except ValueError:
            return None
        return exp if exp > self.now() else None

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":  # no websockets in this app
            return await send({"type": "websocket.close", "code": 1008})
        path, method = scope["path"], scope["method"]
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if self.behind_proxy:
            host, scheme = _forwarded(headers)
            scope = {**scope, "client": (host, 0) if host else scope.get("client"), "scheme": scheme or scope.get("scheme")}
        exp = self._session(headers.get("cookie", ""))
        if path == "/login":
            return await self._login(scope, receive, send, exp)
        if path == "/logout" and method == "POST":
            return await _respond(send, 303, b"", [("location", "/login"), ("set-cookie", self._cookie(scope, "", 0))])
        if exp is None and path not in PUBLIC:
            if method in ("GET", "HEAD") and "text/html" in headers.get("accept", ""):
                target = path + ("?" + scope["query_string"].decode("latin-1") if scope["query_string"] else "")
                return await _respond(send, 303, b"", [("location", "/login?next=" + quote(target, safe=""))])
            body = json.dumps({"detail": "Please sign in."}).encode()
            return await _respond(send, 401, body, [("content-type", "application/json")])
        if exp is not None and exp - self.now() < MAX_AGE - RENEW_AFTER:
            cookie = self._cookie(scope, self.make_token(), MAX_AGE).encode()

            async def send_renewed(message):
                if message["type"] == "http.response.start":
                    message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie)]}
                await send(message)

            return await self.app(scope, receive, send_renewed)
        await self.app(scope, receive, send)

    def _session(self, header: str) -> int | None:
        try:
            morsel = SimpleCookie(header).get(COOKIE)
        except CookieError:
            return None
        return self.expiry(morsel.value) if morsel else None

    def _cookie(self, scope, value: str, age: int) -> str:
        secure = "; Secure" if scope.get("scheme") == "https" else ""
        return f"{COOKIE}={value}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax{secure}"

    async def _login(self, scope, receive, send, exp):
        query = parse_qs(scope["query_string"].decode("latin-1"))
        target = safe_next(query.get("next", [None])[0])
        if scope["method"] in ("GET", "HEAD"):
            if exp is not None:
                return await _respond(send, 303, b"", [("location", quote(target, safe="/?&=%:+,~"))])
            return await _page(send, 200, target)
        if scope["method"] != "POST":
            return await _respond(send, 405, b"", [("allow", "GET, POST")])
        body = b""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            if len(body) > MAX_FORM:
                return await _page(send, 413, target, "That was too long.")
            if not message.get("more_body"):
                break
        form = parse_qs(body.decode("utf-8", "replace"))
        target = safe_next(form.get("next", [None])[0])
        who, now = _client_key(scope), self.now()
        # Forget old failures, so the list can't grow forever.
        self.failures = {k: r for k, v in self.failures.items() if (r := [t for t in v if now - t < WINDOW_S])}
        if len(self.failures.get(who, [])) >= MAX_FAILURES:
            return await _page(send, 429, target, "Too many tries. Wait 15 minutes.")
        # Counted before checking, so parallel guesses can't slip past the limit.
        self.failures.setdefault(who, []).append(now)
        if not await anyio.to_thread.run_sync(check_password, form.get("password", [""])[0], self.hash):
            return await _page(send, 401, target, "That's not the right password.")
        self.failures.pop(who, None)
        await _respond(send, 303, b"", [("location", quote(target, safe="/?&=%:+,~")), ("set-cookie", self._cookie(scope, self.make_token(), MAX_AGE))])


async def _respond(send, status: int, body: bytes, headers: list[tuple[str, str]]):
    raw = [(k.encode(), v.encode("latin-1")) for k, v in [*headers, ("cache-control", "no-store"), ("content-length", str(len(body)))]]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": body})


async def _page(send, status: int, target: str, error: str = ""):
    note = f'<p class="error" role="alert">{html.escape(error)}</p>' if error else ""
    body = PAGE.replace("{{error}}", note).replace("{{next}}", html.escape(target, quote=True)).encode()
    await _respond(send, status, body, [
        ("content-type", "text/html; charset=utf-8"),
        ("content-security-policy", "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"),
    ])


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Sign in · Repertoire Coach</title>
<meta name="theme-color" content="#F6F7F3">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Repertoire">
<link rel="manifest" href="/manifest.json">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<style>
  * { box-sizing: border-box }
  body { margin: 0; min-height: 100vh; min-height: 100dvh; display: grid; place-items: center; padding: 24px;
    background: #F6F7F3; color: #111511; font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif }
  main { width: 100%; max-width: 380px; background: #fff; border: 1px solid #E5E8E1; border-radius: 16px; padding: 28px }
  img { width: 52px; height: 52px; border-radius: 12px; display: block }
  h1 { font-size: 24px; letter-spacing: -.4px; line-height: 1.2; margin: 16px 0 4px }
  p { margin: 0 0 20px; color: #5E655E }
  .error { color: #C0412C; background: #FBE7E2; border-radius: 10px; padding: 10px 12px; margin-bottom: 16px }
  label { display: block; font-weight: 600; margin-bottom: 6px }
  input[type=password] { width: 100%; font-size: 16px; padding: 12px; border: 1px solid #9AA199; border-radius: 10px; background: #fff; color: inherit }
  input:focus-visible, button:focus-visible { outline: 3px solid #1F5A3A; outline-offset: 2px }
  button { width: 100%; margin-top: 16px; padding: 13px; border: 0; border-radius: 10px; background: #D6F25E; color: #1D2E0B; font: inherit; font-weight: 700; cursor: pointer }
</style>
</head>
<body>
<main>
  <img src="/icon-192.png" alt="">
  <h1>Repertoire Coach</h1>
  <p>This site is private. Enter its password to continue.</p>
  {{error}}
  <form method="post" action="/login">
    <input type="hidden" name="next" value="{{next}}">
    <input type="text" name="username" value="Repertoire Coach" autocomplete="username" hidden>
    <label for="password">Password</label>
    <input id="password" type="password" name="password" autocomplete="current-password" required autofocus>
    <button type="submit">Sign in</button>
  </form>
</main>
</body>
</html>
"""


if __name__ == "__main__":
    password = sys.stdin.readline().rstrip("\n")
    if len(password) < 12:
        sys.exit("Use a password of 12 characters or more.")
    print(f"CHESSAPP_SITE_PASSWORD_HASH={hash_password(password)}")
    print(f"CHESSAPP_SESSION_SECRET={secrets.token_urlsafe(32)}")
