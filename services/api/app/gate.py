"""ASGI middleware for accounts: works out who is asking, and closes everything that isn't public.

Public: signing in, /health, /session, shared twins under /public and the web app's own files (they hold no data). Everything else needs a
signed-in account. Requests that change something must come from this site's own pages.
"""

import json
import time
from http.cookies import CookieError, SimpleCookie
from urllib.parse import urlsplit

import anyio

from . import auth
from .services import accounts
from .web import API_PREFIXES

COOKIE = "rc_account"
MAX_AGE = accounts.SESSION_DAYS * 24 * 3600
RATE = 300
OPEN = {"/health", "/session"}


def read_cookie(headers: dict[str, str], name: str = COOKIE) -> str | None:
    try:
        morsel = SimpleCookie(headers.get("cookie", "")).get(name)
    except CookieError:
        return None
    return morsel.value if morsel else None


def is_public(path: str, method: str) -> bool:
    if path in OPEN or path.startswith(("/auth/", "/public/")):
        return True
    first = path.lstrip("/").split("/", 1)[0]
    return method in ("GET", "HEAD") and first not in API_PREFIXES


def body_limit(path: str) -> int:
    if path.startswith(("/auth/", "/me", "/public/")):
        return 16_000
    return 4_000_000 if path.endswith(("/pgn", "/restore")) else 256_000


def limited(receive, limit: int):
    """Stops reading a body that grows past the limit (a sender can leave out or lie about its length)."""
    size = 0

    async def wrapped():
        nonlocal size
        message = await receive()
        if message["type"] == "http.request":
            size += len(message.get("body", b""))
            if size > limit:
                raise ValueError("request body too large")  # the API answers 400
        return message

    return wrapped


def same_site(headers: dict[str, str], public_url: str | None) -> bool:
    """Browsers say which site a request comes from. Apps that aren't browsers don't, and have no shared cookies."""
    if headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
        return False
    origin = headers.get("origin")
    if origin is None:
        return True
    host = urlsplit(origin).netloc
    return bool(host) and host in {headers.get("host"), urlsplit(public_url or "").netloc}


class AccountGate:
    def __init__(self, app, session_factory, behind_proxy: bool = False, public_url: str | None = None):
        self.app, self.factory, self.behind_proxy, self.public_url = app, session_factory, behind_proxy, public_url
        self._minute, self._counts = 0, {}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":  # no websockets in this app
            return await send({"type": "websocket.close", "code": 1008})
        path, method = scope["path"], scope["method"]
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        scope = {**scope, "user_id": None, "session_token": None}
        if self.behind_proxy:
            host, scheme = auth._forwarded(headers)
            scope["client"] = (host, 0) if host else scope.get("client")
            scope["scheme"] = scheme or scope.get("scheme")
        if method not in ("GET", "HEAD", "OPTIONS") and not same_site(headers, self.public_url):
            return await _json(send, 403, "That request came from another site.")
        limit = body_limit(path)
        if headers.get("content-length", "0").isdigit() and int(headers.get("content-length", "0")) > limit:
            return await _json(send, 413, "That's too large.")
        receive = limited(receive, limit)
        token, extended = read_cookie(headers), False
        # Signing in, /session and the API need to know who this is; the web app's files don't.
        needs_user = not is_public(path, method)
        if token and (needs_user or path == "/session" or path.startswith(("/auth/", "/public/"))):
            found = await anyio.to_thread.run_sync(self._lookup, token)
            if found:
                scope["user_id"], extended = found
                scope["session_token"] = token
        if needs_user and scope["user_id"] is None and method != "OPTIONS":
            return await _json(send, 401, "Please sign in.")
        if needs_user and not self._allow(scope["user_id"]):
            return await _json(send, 429, "Too many requests. Wait a moment.")
        if not extended:
            return await self.app(scope, receive, send)

        async def send_renewed(message):
            if message["type"] == "http.response.start" and not any(k.lower() == b"set-cookie" for k, _ in message.get("headers", [])):
                message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie_header(scope, token).encode())]}
            await send(message)

        await self.app(scope, receive, send_renewed)

    def _allow(self, user_id: int) -> bool:
        """At most RATE requests a minute per account."""
        minute = int(time.monotonic() // 60)
        if minute != self._minute:
            self._minute, self._counts = minute, {}
        self._counts[user_id] = self._counts.get(user_id, 0) + 1
        return self._counts[user_id] <= RATE

    def _lookup(self, token: str):
        with self.factory() as session:
            return accounts.session_user(session, token)


def cookie_header(scope, value: str, age: int = MAX_AGE, name: str = COOKIE, path: str = "/") -> str:
    secure = "; Secure" if scope.get("scheme") == "https" else ""
    return f"{name}={value}; Path={path}; Max-Age={age}; HttpOnly; SameSite=Lax{secure}"


async def _json(send, status: int, detail: str):
    body = json.dumps({"detail": detail}).encode()
    headers = [(b"content-type", b"application/json"), (b"cache-control", b"no-store"), (b"content-length", str(len(body)).encode())]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
