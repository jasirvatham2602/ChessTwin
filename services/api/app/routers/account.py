"""Signing up, in and out, Google, recovery, and managing an account."""

import logging
import threading
import time
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import auth
from ..config import settings
from ..db import get_open_session, request_user_id
from ..gate import cookie_header, read_cookie
from ..models import Player, User
from ..services import accounts, backup, google, people, usage
from ..services.accounts import AccountError

log = logging.getLogger(__name__)
router = APIRouter(tags=["account"])
FLOW_COOKIE = "rc_google"

Db = Annotated[Session, Depends(get_open_session)]
Text = Annotated[str, Field(min_length=1, max_length=200)]
Source = Annotated[str | None, Field(max_length=40)]  # where a visitor came from (?from=...), see usage.SOURCES


class Limiter:
    """At most `limit` tries per key in `window` seconds."""

    def __init__(self, limit: int, window: float = 15 * 60, message: str = "Too many tries. Wait a while and try again."):
        self.limit, self.window, self.message = limit, window, message
        self.tries: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def take(self, *keys: str) -> None:
        t = time.time()
        with self.lock:
            self.tries = {k: r for k, v in self.tries.items() if (r := [x for x in v if t - x < self.window])}
            if any(len(self.tries.get(k, [])) >= self.limit for k in keys):
                raise HTTPException(429, self.message)
            for k in keys:
                self.tries.setdefault(k, []).append(t)

    def full(self, key: str) -> bool:
        with self.lock:
            return sum(time.time() - x < self.window for x in self.tries.get(key, [])) >= self.limit

    def clear(self, *keys: str) -> None:
        with self.lock:
            for k in keys:
                self.tries.pop(k, None)


sign_in_limit = Limiter(8)
user_limit = Limiter(50)  # per account from everywhere; high, so others can't easily lock someone out
sign_up_limit = Limiter(8, 3600)
open_limit = Limiter(20, 24 * 3600)  # front page visits counted per address
daily_limit: Limiter | None = None  # new accounts per day, everyone together


def _who(request: Request) -> str:
    return "ip:" + auth._client_key(request.scope)


def _on() -> None:
    if not settings.accounts:
        raise HTTPException(404, "Accounts are off on this server.")


def _me(request: Request, session: Session) -> User:
    user = session.get(User, request_user_id(request))
    if user is None:
        raise HTTPException(401, "Please sign in.")
    return user


def user_out(user: User) -> dict:
    return {"username": user.username, "has_password": user.password_hash is not None, "has_google": user.google_sub is not None}


def _signed_in(request: Request, session: Session, user: User, **extra) -> JSONResponse:
    res = JSONResponse({"user": user_out(user), **extra})
    res.headers.append("set-cookie", cookie_header(request.scope, accounts.start_session(session, user)))
    res.headers["cache-control"] = "no-store"
    usage.signed_in(session, user.id)
    return res


def _check_invite(invite: str | None) -> bool:
    """On an invite-only server, only people with the code may create an account. Returns whether one was needed."""
    if not settings.invite_only:
        return False
    if not invite or not settings.site_password_hash or not auth.check_password(invite, settings.site_password_hash):
        raise HTTPException(403, "That invite code isn't right.")
    return True


def _check_open(session: Session) -> None:
    """A small server has room for only so many accounts."""
    global daily_limit
    if session.scalar(select(func.count(User.id))) >= settings.max_accounts:
        usage.add(session, "turned_away:full")
        raise HTTPException(503, "This server is full and isn't taking new accounts.")
    if daily_limit is None or daily_limit.limit != settings.max_sign_ups_per_day:
        daily_limit = Limiter(settings.max_sign_ups_per_day, 24 * 3600, "Too many new accounts today. Try again tomorrow.")
    if daily_limit.full("all"):
        usage.add(session, "turned_away:day")
        raise HTTPException(429, daily_limit.message)


def claimable(session: Session) -> bool:
    """Whether players from before accounts existed are waiting for their owner (who has the old site password)."""
    return bool(settings.site_password_hash) and session.scalar(select(Player.id).where(Player.user_id.is_(None)).limit(1)) is not None


class SignUp(BaseModel):
    username: Text
    password: Text
    invite: str | None = Field(default=None, max_length=200)
    source: Source = None


class SignIn(BaseModel):
    username: Text
    password: Text


class Recover(BaseModel):
    username: Text
    code: Text
    password: Text


class GoogleStart(BaseModel):
    invite: str | None = Field(default=None, max_length=200)
    link: bool = False
    source: Source = None
    password: str | None = Field(default=None, max_length=200)  # to link


class AppCode(BaseModel):
    code: Text
    verifier: Text


class NewPassword(BaseModel):
    current: str | None = Field(default=None, max_length=200)
    password: Text


class NewCode(BaseModel):
    code: Text


class Confirm(BaseModel):
    password: str | None = Field(default=None, max_length=200)
    username: str | None = Field(default=None, max_length=40)


@router.post("/auth/signup", dependencies=[Depends(_on)])
def sign_up(body: SignUp, request: Request, session: Db):
    sign_up_limit.take(_who(request))
    invited = _check_invite(body.invite)
    _check_open(session)
    try:
        user, code = accounts.create_user(session, body.username, body.password, claim_unowned=invited)
        daily_limit.take("all")  # counted only once there is an account
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    usage.add(session, "sign_up", body.source)
    return _signed_in(request, session, user, recovery_code=code)


@router.post("/auth/login", dependencies=[Depends(_on)])
def sign_in(body: SignIn, request: Request, session: Db):
    name = body.username.strip().lower()
    sign_in_limit.take(_who(request), f"{_who(request)} user:{name}")
    user_limit.take(name)
    user = accounts.verify_login(session, body.username, body.password)
    if user is None:
        raise HTTPException(401, "That username and password don't match.")
    sign_in_limit.clear(f"{_who(request)} user:{name}")  # not the address: that would allow endless guessing at others
    user_limit.clear(name)
    return _signed_in(request, session, user)


@router.post("/auth/recover", dependencies=[Depends(_on)])
def recover(body: Recover, request: Request, session: Db):
    sign_in_limit.take(_who(request))
    try:
        user, code = accounts.recover(session, body.username, body.code, body.password)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _signed_in(request, session, user, recovery_code=code)


@router.post("/auth/logout", dependencies=[Depends(_on)], status_code=204)
def sign_out(request: Request, session: Db):
    token = read_cookie(dict(request.headers))
    if token:
        accounts.end_session(session, token)
    res = Response(status_code=204)
    res.headers.append("set-cookie", cookie_header(request.scope, "", 0))
    return res


# --- Google
@router.post("/auth/google/start", dependencies=[Depends(_on)])
def google_start(body: GoogleStart, request: Request, session: Db):
    if not google.enabled():
        raise HTTPException(404, "Google sign-in isn't set up on this server.")
    invited = not settings.invite_only
    if body.invite and settings.invite_only:
        sign_up_limit.take(_who(request))
        invited = _check_invite(body.invite) or invited
    link = None
    if body.link:
        me = _me(request, session)
        _confirm(me, body.password)
        if me.google_sub is not None:
            raise HTTPException(422, "Unlink the Google login you have first.")
        link = me.id
    url, flow = google.begin(invited, link, source=body.source)
    res = JSONResponse({"url": url})
    res.headers.append("set-cookie", cookie_header(request.scope, flow, google.MAX_AGE, FLOW_COOKIE, "/auth/google"))
    return res


@router.get("/auth/google/app", dependencies=[Depends(_on)])
def google_app(request: Request, challenge: Annotated[str, Query(pattern="^[A-Za-z0-9_-]{43}$")]):
    """Where the phone app sends the phone's browser. New accounts need the website on invite-only servers."""
    if not google.enabled():
        return RedirectResponse(f"{google.APP_LINK}?error=off", status_code=303)
    url, flow = google.begin(not settings.invite_only, None, challenge)
    res = RedirectResponse(url, status_code=303)
    res.headers.append("set-cookie", cookie_header(request.scope, flow, google.MAX_AGE, FLOW_COOKIE, "/auth/google"))
    res.headers["cache-control"] = "no-store"
    return res


@router.post("/auth/google/redeem", dependencies=[Depends(_on)])
def google_redeem(body: AppCode, request: Request, session: Db):
    sign_in_limit.take(f"app {_who(request)}")
    user_id = google.redeem(body.code, body.verifier)
    user = session.get(User, user_id) if user_id else None
    if user is None:
        raise HTTPException(401, "That sign-in ran out. Please try again.")
    return _signed_in(request, session, user)


@router.get("/auth/google/callback", dependencies=[Depends(_on)])
def google_callback(request: Request, session: Db, state: str = "", code: str = "", error: str = ""):
    linking, app, signed = False, False, ""

    def back(problem: str | None = None, new: bool = False) -> RedirectResponse:
        page = "/account" if linking else "/"
        if app:
            where = f"{google.APP_LINK}?error={quote(problem)}" if problem else f"{google.APP_LINK}?code={signed}"
        else:
            where = f"{page}?sign_in_error={quote(problem)}" if problem else "/account?welcome=1" if new else page
        res = RedirectResponse(where, status_code=303)
        res.headers.append("set-cookie", cookie_header(request.scope, "", 0, FLOW_COOKIE, "/auth/google"))
        res.headers["cache-control"] = "no-store"
        return res

    if not google.enabled():
        return back("off")
    if error or not code:
        try:
            app = bool(google.read_flow(read_cookie(dict(request.headers), FLOW_COOKIE) or "", state).get("app"))
        except Exception:
            app = False
        return back("cancelled")
    try:
        flow = google.read_flow(read_cookie(dict(request.headers), FLOW_COOKIE) or "", state)
        linking, app = flow["link"] is not None, bool(flow.get("app"))
        claims = google.finish(flow, code)
    except Exception as exc:  # never show details of a failed sign-in
        log.warning("Google sign-in failed: %s", exc)
        return back("failed")
    sub = str(claims["sub"])[:255]
    user = accounts.google_user(session, sub)
    if flow["link"] is not None:
        me = session.get(User, flow["link"])
        if me is None or request.scope.get("user_id") != me.id or me.google_sub is not None:
            return back("failed")
        if user is not None and user.id != me.id:
            return back("linked_elsewhere")
        me.google_sub = sub
        accounts.end_sessions(session, me.id, keep=request.scope.get("session_token"))
        session.commit()
        return back()
    new = user is None
    if new:
        if not flow["invited"]:
            return back("invite")
        try:
            _check_open(session)
        except HTTPException:
            return back("full")
        name = accounts.free_username(session, str(claims.get("given_name") or "player"))
        try:
            user, _ = accounts.create_user(session, name, google_sub=sub)
            daily_limit.take("all")
        except AccountError:
            return back("failed")
        usage.add(session, "sign_up", flow.get("source"))
    if app:
        signed = google.app_code(user.id, flow["app"])
        return back()  # the browser itself stays signed out
    res = back(new=new)
    res.headers.append("set-cookie", cookie_header(request.scope, accounts.start_session(session, user)))
    usage.signed_in(session, user.id)
    return res


# --- how much the server is used (services/usage.py)
class Opened(BaseModel):
    source: Source = None


@router.post("/public/opened", dependencies=[Depends(_on)], status_code=204)
def opened(body: Opened, request: Request, session: Db):
    """Someone who isn't signed in opened the front page. Adds one to today's total; nothing about them is kept."""
    try:
        open_limit.take(_who(request))
    except HTTPException:
        return  # one address can't blow up the numbers, and needn't know
    usage.add(session, "open", body.source)


@router.post("/me/active", dependencies=[Depends(_on)])
def active(request: Request, session: Db):
    """The account was used today. The app asks again only after `until` (ms)."""
    usage.used(session, _me(request, session).id)
    return {"until": int(usage.day_ends().timestamp() * 1000)}


@router.get("/me/stats", dependencies=[Depends(_on)])
def stats(request: Request, response: Response, session: Db):
    """Totals for the server's owner. For everyone else this page doesn't exist."""
    _owner_only(request, response, session)
    return usage.report(session)


def _owner_only(request: Request, response: Response, session: Session) -> None:
    if _me(request, session).id != usage.owner_id(session):
        raise HTTPException(404, "Not found")
    response.headers["cache-control"] = "no-store"


@router.get("/me/stats/people", dependencies=[Depends(_on)])
def people_list(request: Request, response: Response, session: Db):
    """The owner's list of accounts: their chess player, when they were last here and what they mostly use."""
    _owner_only(request, response, session)
    return people.everyone(session)


@router.get("/me/stats/people/{user_id}", dependencies=[Depends(_on)])
def person(user_id: int, request: Request, response: Response, session: Db):
    """What one account used, day by day. Never what they wrote."""
    _owner_only(request, response, session)
    if (out := people.one(session, user_id)) is None:
        raise HTTPException(404, "Not found")
    return out


# --- managing the account (the gate lets only signed-in people reach /me)
def _confirm(user: User, given: str | None) -> None:
    if user.password_hash is None:
        return
    key = f"confirm:{user.id}"
    sign_in_limit.take(key)
    if not given or not auth.check_password(given, user.password_hash):
        raise HTTPException(403, "That isn't your current password.")
    sign_in_limit.clear(key)


@router.post("/me/password", dependencies=[Depends(_on)], status_code=204)
def set_password(body: NewPassword, request: Request, session: Db):
    """Change the password, or add one to a Google account. Signs out everywhere else."""
    user = _me(request, session)
    _confirm(user, body.current)
    try:
        accounts.check_new_password(body.password, user.username)
    except AccountError as exc:
        raise HTTPException(422, str(exc)) from exc
    user.password_hash = auth.hash_password(body.password)
    accounts.end_sessions(session, user.id, keep=request.scope.get("session_token"))
    session.commit()


@router.delete("/me/google", dependencies=[Depends(_on)], status_code=204)
def unlink_google(body: Confirm, request: Request, session: Db):
    user = _me(request, session)
    if user.password_hash is None:
        raise HTTPException(422, "Add a password first, or you couldn't sign in again.")
    _confirm(user, body.password)
    user.google_sub = None
    accounts.end_sessions(session, user.id, keep=request.scope.get("session_token"))
    session.commit()


@router.post("/me/recovery-code", dependencies=[Depends(_on)])
def renew_recovery_code(body: Confirm, request: Request, session: Db):
    user = _me(request, session)
    _confirm(user, body.password)
    code = accounts.new_recovery_code(user)
    session.commit()
    return JSONResponse({"recovery_code": code}, headers={"cache-control": "no-store"})


@router.post("/me/claim", dependencies=[Depends(_on)])
def claim(body: NewCode, request: Request, session: Db):
    """Take over the players imported before accounts existed, by knowing the old site password."""
    user = _me(request, session)
    sign_in_limit.take(f"claim {_who(request)}", f"claim:{user.id}")
    if not settings.site_password_hash or not auth.check_password(body.code, settings.site_password_hash):
        raise HTTPException(403, "That isn't the old site password.")
    mine = {(p.platform, p.username) for p in session.scalars(select(Player).where(Player.user_id == user.id))}
    moved = 0
    for p in session.scalars(select(Player).where(Player.user_id.is_(None))):
        if (p.platform, p.username) not in mine:  # keep your own copy of a player you have imported again
            p.user_id = user.id
            moved += 1
    session.commit()
    return {"claimed": moved}


@router.post("/me/sign-out-everywhere", dependencies=[Depends(_on)], status_code=204)
def sign_out_everywhere(request: Request, session: Db):
    user = _me(request, session)
    accounts.end_sessions(session, user.id)
    session.commit()


@router.delete("/me", dependencies=[Depends(_on)], status_code=204)
def delete_account(body: Confirm, request: Request, session: Db):
    """Delete the account and everything in it: players, games, twins, drills and chats."""
    user = _me(request, session)
    _confirm(user, body.password)
    if (body.username or "").strip().lower() != user.username:
        raise HTTPException(422, "Type your username to confirm.")
    session.delete(user)
    session.commit()
    backup.after_delete()  # and from the backups
    res = Response(status_code=204)
    res.headers.append("set-cookie", cookie_header(request.scope, "", 0))
    return res
