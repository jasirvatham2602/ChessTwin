"""Sign in with Google (OpenID Connect, authorization code flow with PKCE). Only Google's account id and
first name are used; no email address is asked for."""

import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

from ..config import settings

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = {"https://accounts.google.com", "accounts.google.com"}
MAX_AGE = 600


class GoogleError(RuntimeError):
    pass


def enabled() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret and settings.public_url)


def redirect_uri() -> str:
    return f"{settings.public_url.rstrip('/')}/auth/google/callback"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(body: str) -> str:
    return _b64(hmac.digest(settings.session_secret.encode(), f"google|{body}".encode(), "sha256"))


def begin(invited: bool, link_user_id: int | None, app: str | None = None, source: str | None = None) -> tuple[str, str]:
    """(where to send the browser, a signed cookie that ties the answer to this browser)."""
    flow = {
        "state": secrets.token_urlsafe(24),
        "nonce": secrets.token_urlsafe(24),
        "verifier": secrets.token_urlsafe(48),
        "invited": invited,
        "link": link_user_id,
        "app": app,  # the phone app's challenge: the answer goes back to it as a one-time code
        "source": source,  # where the visitor came from, for the daily totals
        "exp": int(time.time()) + MAX_AGE,
    }
    body = _b64(json.dumps(flow).encode())
    url = AUTH_URL + "?" + urlencode({
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": "openid profile",
        "state": flow["state"],
        "nonce": flow["nonce"],
        "code_challenge": _b64(hashlib.sha256(flow["verifier"].encode()).digest()),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    return url, f"{body}.{_sign(body)}"


# The phone app opens the sign-in in the phone's own browser, which can't hand it a cookie. It gets a code instead: good
# for one use, for a minute, and only together with the secret that the app kept (as in RFC 7636).
APP_LINK = "repertoirecoach://signed-in"
_codes: dict[str, tuple[int, str, float]] = {}
_codes_lock = threading.Lock()


def app_code(user_id: int, challenge: str) -> str:
    code = secrets.token_urlsafe(32)
    with _codes_lock:
        for k in [k for k, v in _codes.items() if v[2] < time.time()]:
            del _codes[k]
        _codes[code] = (user_id, challenge, time.time() + 60)
    return code


def redeem(code: str, verifier: str) -> int | None:
    with _codes_lock:
        user_id, challenge, until = _codes.pop(code, (None, "", 0))
    ok = hmac.compare_digest(challenge.encode(), _b64(hashlib.sha256(verifier.encode()).digest()).encode())
    return user_id if ok and until >= time.time() else None


def read_flow(cookie: str, state: str) -> dict:
    body, _, sig = cookie.rpartition(".")
    if not body or not hmac.compare_digest(sig.encode(), _sign(body).encode()):
        raise GoogleError("bad cookie")
    flow = json.loads(_unb64(body))
    if flow["exp"] < time.time() or not hmac.compare_digest(flow["state"].encode(), state.encode()):
        raise GoogleError("expired or wrong state")
    return flow


def finish(flow: dict, code: str) -> dict:
    """The person's verified id-token claims."""
    r = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
            "code_verifier": flow["verifier"],
        },
        timeout=15,
    )
    if r.status_code != 200:
        raise GoogleError(f"token endpoint said {r.status_code}")
    try:
        claims = json.loads(_unb64(r.json()["id_token"].split(".")[1]))
    except (KeyError, IndexError, ValueError) as exc:
        raise GoogleError("no readable id token") from exc
    # The token came straight from Google over HTTPS, so its signature needs no separate check (OpenID Connect
    # Core 3.1.3.7); these claims do.
    if claims.get("iss") not in ISSUERS or claims.get("aud") != settings.google_client_id:
        raise GoogleError("id token is for someone else")
    if claims.get("exp", 0) < time.time() or not hmac.compare_digest(str(claims.get("nonce", "")).encode(), flow["nonce"].encode()):
        raise GoogleError("id token is old")
    if not claims.get("sub"):
        raise GoogleError("no account id")
    return claims
