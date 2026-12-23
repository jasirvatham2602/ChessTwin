"""Sharing a twin, guest games, friends, Guess the human, alerts and the monthly report.

Routes under /public need no account. They answer from the shared copy (services/shares.py) and never use a session that
can look up players by name.
"""

import html
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_open_session, get_session
from ..models import BoardMarks, Player, User
from ..services import alerts, background, friends, guess, moving, reports, shares, twin
from ..services.study import _now
from .account import Limiter, _me, _on, _who
from .extras import _Bad, _found, _player

router = APIRouter(prefix="/players", tags=["social"])
mine = APIRouter(prefix="/me/friends", tags=["friends"], dependencies=[Depends(_on)])
open_ = APIRouter(prefix="/public", tags=["public"])
DbSession = Annotated[Session, Depends(get_session)]
Db = Annotated[Session, Depends(get_open_session)]

look_limit = Limiter(60)  # pages opened; a code can't be found by trying
start_limit: Limiter | None = None
move_limit = Limiter(150, 60, "Slow down a little.")
guess_limit = Limiter(40, 24 * 3600)
ask_limit = Limiter(30, 3600)
proof_limit = Limiter(20, 3600)
mail_limit = Limiter(4, 24 * 3600, "That’s enough confirmation emails for today.")


class ShareIn(BaseModel):
    nickname: str | None = Field(None, max_length=24)
    refresh: bool = False


class QuickIn(BaseModel):
    adds_friend: bool = False


class ReactIn(BaseModel):
    reaction: Literal["gg", "king", "clock", "again"]


class PicksIn(BaseModel):
    picks: list[Annotated[int, Field(ge=0, le=1)]] = Field(min_length=1, max_length=10)


class RoundIn(BaseModel):
    round: int = Field(ge=0, le=9)
    pick: int = Field(ge=0, le=1)


class MarksIn(BaseModel):
    data: str = Field("", max_length=20_000)


class DeviceIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    p256dh: str = Field(max_length=120)
    auth: str = Field(max_length=40)
    timezone: str | None = Field(None, max_length=64)


class EndpointIn(BaseModel):
    endpoint: str = Field(max_length=1000)


class AlertsIn(BaseModel):
    timezone: str | None = Field(None, max_length=64)
    quiet_from: int | None = Field(None, ge=0, le=23)
    quiet_to: int | None = Field(None, ge=0, le=23)
    per_day: int | None = Field(None, ge=1, le=10)
    email_every: Literal["day", "week"] | None = None


class EmailIn(BaseModel):
    email: str = Field(max_length=254)
    every: Literal["day", "week"] = "week"


class NewGameIn(BaseModel):
    name: str = Field("", max_length=60)
    color: Literal["white", "black"] = "white"
    clock: bool = False  # 5+3 for the guest


class GameIn(BaseModel):
    token: str = Field(min_length=10, max_length=64)


class MoveIn(GameIn):
    ply: int = Field(ge=0, le=shares.MAX_PLIES)
    uci: str = Field(pattern="^[a-h][1-8][a-h][1-8][qrbn]?$")


# ------------------------------------------------------------------------------------------ the owner's link
@router.get("/{username}/share")
def get_share(username: str, session: DbSession) -> dict:
    return shares.overview(session, _player(session, username))


@router.put("/{username}/share")
def put_share(username: str, body: ShareIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        shares.publish(session, p, body.nickname, body.refresh)
    return shares.overview(session, p)


@router.delete("/{username}/share")
def delete_share(username: str, session: DbSession) -> dict:
    p = _player(session, username)
    shares.turn_off(session, p)
    return shares.overview(session, p)


@router.post("/{username}/share/proof")
def post_proof(username: str, session: DbSession, request: Request) -> dict:
    p = _player(session, username)
    proof_limit.take(f"proof:{p.user_id}")
    with _Bad():
        return {"found": shares.check_proof(session, p), "proof": shares.proof(session, p)}


@router.post("/{username}/share/quick")
def post_quick(username: str, body: QuickIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return shares.quick(session, p, body.adds_friend)


@router.post("/{username}/share/seen", status_code=204)
def post_seen(username: str, session: DbSession) -> Response:
    shares.see(session, _player(session, username))
    return Response(status_code=204)


@router.post("/{username}/share/games/{game_id}/react", status_code=204)
def post_react(username: str, game_id: int, body: ReactIn, session: DbSession) -> Response:
    g = _found(shares.owned_game(session, _player(session, username), game_id), "Game")
    g.reaction = body.reaction
    session.commit()
    return Response(status_code=204)


@router.delete("/{username}/share/games/{game_id}", status_code=204)
def delete_guest_game(username: str, game_id: int, session: DbSession) -> Response:
    session.delete(_found(shares.owned_game(session, _player(session, username), game_id), "Game"))
    session.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------ guess the human
@router.get("/{username}/guess")
def get_guess(username: str, session: DbSession) -> dict:
    p = _player(session, username)
    return {**guess.overview(session, p), "work": background.state(f"guess:{p.id}")}


@router.post("/{username}/guess", status_code=202)
def post_guess(username: str, session: DbSession) -> dict:
    p = _player(session, username)
    if not twin.policy_available():
        raise HTTPException(503, "The twin network isn’t set up on this server.")
    pid = p.id
    return background.start(f"guess:{pid}", lambda s: guess.build(s, s.get(Player, pid)))


@router.post("/{username}/guess/{share_id}/answer")
def post_own_guess(username: str, share_id: int, body: PicksIn, session: DbSession) -> dict:
    p = _player(session, username)
    row = _found(guess.owned(session, p, share_id), "Set")
    with _Bad():
        return {**guess.answer(session, row, body.picks, True), "games": [{"game_id": r["game_id"], "ply": r["ply"]} for r in row.data["rounds"]]}


@router.post("/{username}/guess/{share_id}/check")
def post_own_round(username: str, share_id: int, body: RoundIn, session: DbSession) -> dict:
    row = _found(guess.owned(session, _player(session, username), share_id), "Set")
    with _Bad():
        return guess.check(row, body.round, body.pick)


@router.put("/{username}/guess/{share_id}/share")
def put_guess_share(username: str, share_id: int, body: ShareIn, session: DbSession) -> dict:
    p = _player(session, username)
    row = _found(guess.owned(session, p, share_id), "Set")
    if not shares.proof(session, p)["ok"]:
        raise HTTPException(422, "Show that this account is yours first.")
    row.nickname, row.active = shares.clean_name(body.nickname or "", row.nickname or "A player"), True
    session.commit()
    return guess.overview(session, p)


@router.delete("/{username}/guess/{share_id}/share")
def delete_guess_share(username: str, share_id: int, session: DbSession) -> dict:
    p = _player(session, username)
    _found(guess.owned(session, p, share_id), "Set").active = False
    session.commit()
    return guess.overview(session, p)


# ------------------------------------------------------------------------------------------ drawings
MAX_DRAWINGS = 2000
MarksKey = Annotated[str, Path(min_length=1, max_length=80)]


@router.get("/{username}/marks/{key}")
def get_marks(username: str, key: MarksKey, session: DbSession) -> dict:
    row = session.get(BoardMarks, (_player(session, username).id, key))
    return {"data": row.data if row else None, "at": row.updated_at.isoformat() if row else None}


@router.put("/{username}/marks/{key}")
def put_marks(username: str, key: MarksKey, body: MarksIn, session: DbSession) -> dict:
    p = _player(session, username)
    row = session.get(BoardMarks, (p.id, key))
    if row is None:
        if session.scalar(select(func.count()).select_from(BoardMarks).where(BoardMarks.player_id == p.id)) >= MAX_DRAWINGS:
            raise HTTPException(422, "That’s the most drawings an account can keep.")
        row = BoardMarks(player_id=p.id, key=key)
        session.add(row)
    row.data, row.updated_at = body.data, _now()
    session.commit()
    return {"at": row.updated_at.isoformat()}


# ------------------------------------------------------------------------------------------ moving to an account
@router.get("/{username}/export")
def get_export(username: str, session: DbSession) -> dict:
    return moving.export(session, _player(session, username))


@router.post("/{username}/restore")
def post_restore(username: str, body: moving.Export, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return moving.restore(session, p, body)


# ------------------------------------------------------------------------------------------ monthly report
@router.get("/{username}/reports")
def get_reports(username: str, session: DbSession) -> list[dict]:
    return reports.months(session, _player(session, username))


def _report(session: Session, p: Player, month: str) -> dict:
    row = reports.get(session, p, month)
    if row:
        return {"state": "done", "month": month, "name": p.display_name, "data": row.data}
    return background.state(f"report:{p.id}:{month}") or {"state": "none"}


@router.get("/{username}/reports/{month}")
def get_report(username: str, month: str, session: DbSession) -> dict:
    p = _player(session, username)
    return _report(session, p, month)


@router.post("/{username}/reports/{month}", status_code=202)
def post_report(username: str, month: str, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        reports.bounds(month)
    if reports.get(session, p, month) is None:
        pid = p.id
        background.start(f"report:{pid}:{month}", lambda s: reports.build(s, s.get(Player, pid), month))
    return _report(session, p, month)


# ------------------------------------------------------------------------------------------ alerts
@router.get("/{username}/alerts")
def get_alerts(username: str, session: DbSession) -> dict:
    return alerts.out(session, _player(session, username))


@router.put("/{username}/alerts")
def put_alerts(username: str, body: AlertsIn, session: DbSession) -> dict:
    p = _player(session, username)
    alerts.change(session, p, **body.model_dump())
    return alerts.out(session, p)


@router.post("/{username}/alerts/device")
def post_device(username: str, body: DeviceIn, session: DbSession) -> dict:
    p = _player(session, username)
    if p.platform == "pgn":
        raise HTTPException(422, "Uploaded games have no account to watch.")
    with _Bad():
        alerts.add_device(session, p, body.endpoint, body.p256dh, body.auth, body.timezone)
    return alerts.out(session, p)


@router.post("/{username}/alerts/device/off")
def post_device_off(username: str, body: EndpointIn, session: DbSession) -> dict:
    p = _player(session, username)
    alerts.drop_device(session, body.endpoint, list(session.scalars(select(Player.id).where(Player.user_id == p.user_id))))
    return alerts.out(session, p)


@router.post("/{username}/alerts/test")
def post_test(username: str, session: DbSession) -> dict:
    from ..services import push

    p = _player(session, username)
    proof_limit.take(f"test-alert:{p.id}")
    return {"sent": push.send(session, alerts.devices(session, p.id), "ChessTwin alerts work", "You’ll hear from your twin after your next games.", "/debrief")}


@router.put("/{username}/alerts/email")
def put_email(username: str, body: EmailIn, session: DbSession) -> dict:
    p = _player(session, username)
    mail_limit.take(f"mail:{p.user_id or p.id}")
    with _Bad():
        alerts.set_email(session, p, body.email, body.every)
    return alerts.out(session, p)


@router.delete("/{username}/alerts/email")
def delete_email(username: str, session: DbSession) -> dict:
    p = _player(session, username)
    alerts.remove_email(session, alerts.row(session, p))
    return alerts.out(session, p)


# ------------------------------------------------------------------------------------------ friends
class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=40)


class NameIn(BaseModel):
    username: str = Field(min_length=1, max_length=40)


class FindableIn(BaseModel):
    findable: bool


class AnswerIn(BaseModel):
    what: Literal["accept", "ignore", "remove", "block", "unblock"]


@mine.get("")
def get_friends(request: Request, session: Db) -> dict:
    return friends.listing(session, _me(request, session).id)


@mine.post("/code")
def add_by_code(body: CodeIn, request: Request, session: Db) -> dict:
    me = _me(request, session)
    ask_limit.take(f"ask:{me.id}")
    try:
        with _Bad():
            state, name = friends.ask_by_code(session, me.id, body.code)
    except LookupError:
        raise HTTPException(404, "That code has run out or doesn’t exist.") from None
    return {"state": state, "name": name}


@mine.post("/name")
def add_by_name(body: NameIn, request: Request, session: Db) -> dict:
    """The same answer whether or not that person exists or can be found."""
    me = _me(request, session)
    ask_limit.take(f"ask:{me.id}")
    with _Bad():
        friends.ask_by_name(session, me.id, body.username)
    return {"state": "sent"}


@mine.put("/findable")
def set_findable(body: FindableIn, request: Request, session: Db) -> dict:
    me = _me(request, session)
    me.findable = body.findable
    session.commit()
    return friends.listing(session, me.id)


@mine.post("/{user_id}")
def answer_friend(user_id: int, body: AnswerIn, request: Request, session: Db) -> dict:
    me = _me(request, session)
    if body.what == "unblock":
        friends.unblock(session, me.id, user_id)
    elif not friends.answer(session, me.id, user_id, body.what):
        raise HTTPException(404, "Friend not found")
    return friends.listing(session, me.id)


@mine.post("/{user_id}/react")
def react_to_friend(user_id: int, body: ReactIn, request: Request, session: Db) -> dict:
    me = _me(request, session)
    if not friends.react(session, me.id, user_id, body.reaction):
        raise HTTPException(404, "Friend not found")
    return friends.listing(session, me.id)


@mine.get("/{user_id}/match")
def get_match(user_id: int, request: Request, session: Db) -> dict:
    return _found(friends.match(session, _me(request, session).id, user_id), "Friend")


# ------------------------------------------------------------------------------------------ guests
GONE = "This link has been turned off, or the code has run out."


def _twin(session: Session, code: str):
    found = shares.find(session, code)
    if found is None:
        raise HTTPException(404, GONE)
    return found


def _running(session: Session, token: str):
    found = shares.running(session, token)
    if found is None:
        raise HTTPException(404, GONE)
    return found


@open_.get("/twins/{code}")
def open_twin(code: str, request: Request, session: Db) -> dict:
    look_limit.take(f"look {_who(request)}")
    share, q = _twin(session, code)
    uid = request.scope.get("user_id")
    them = friends.owner(session, share)
    friend = None  # whether adding a friend makes sense here, for someone signed in
    if settings.accounts and them is not None:
        friend = "you" if uid == them else "friends" if uid and friends.are_friends(session, uid, them) else "can"
    return {**shares.public(session, share), "friend": friend, "adds_at_once": bool(q and q.adds_friend)}


@open_.post("/twins/{code}/games", status_code=201)
def start_game(code: str, body: NewGameIn, request: Request, session: Db) -> dict:
    global start_limit
    share, _ = _twin(session, code)
    if start_limit is None or start_limit.limit != settings.guest_games_per_day:
        start_limit = Limiter(settings.guest_games_per_day, 24 * 3600, "That’s all the games for today. Come back tomorrow.")
    start_limit.take(_who(request))
    uid = request.scope.get("user_id")
    user = session.get(User, uid) if uid else None
    if uid is not None and uid == friends.owner(session, share):
        uid = None  # trying your own link isn't a score against yourself
    try:
        token, g = shares.begin(session, share, user.username if user else body.name, body.color, uid, body.clock)
    except shares.Busy as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"token": token, **shares.state(g)}


@open_.post("/games/state")
def game_state(body: GameIn, request: Request, session: Db) -> dict:
    move_limit.take(_who(request))
    share, g = _running(session, body.token)
    if shares.check_clock(session, g):
        _tell_owner(session, share, g)
    return {**shares.state(g), "twin": shares.public(session, share)}


def _tell_owner(session: Session, share, g) -> None:
    alerts.say(session, share.player_id, "Someone played your twin", shares.game_row(g)["text"], "/challenge")


@open_.post("/games/move")
def game_move(body: MoveIn, request: Request, session: Db) -> dict:
    move_limit.take(_who(request))
    share, g = _running(session, body.token)
    open_before = g.result is None
    try:
        with _Bad():
            g = shares.move(session, share, g, body.ply, body.uci)
    except shares.Busy as exc:
        raise HTTPException(503, str(exc)) from exc
    if open_before and g.result:
        _tell_owner(session, share, g)
    return shares.state(g)


@open_.post("/games/resign")
def game_resign(body: GameIn, request: Request, session: Db) -> dict:
    move_limit.take(_who(request))
    share, g = _running(session, body.token)
    if g.result is None and g.moves:
        shares.resign(session, g)
        _tell_owner(session, share, g)
    return shares.state(g)


@open_.get("/guess/{code}")
def open_guess(code: str, request: Request, session: Db) -> dict:
    look_limit.take(f"look {_who(request)}")
    row = _found(guess.find(session, code), "Game")
    return {"name": row.nickname, "rounds": guess.questions(row), "everyone": guess.record(session, [row.id])}


@open_.post("/guess/{code}/check")
def check_guess(code: str, body: RoundIn, request: Request, session: Db) -> dict:
    move_limit.take(_who(request))
    row = _found(guess.find(session, code), "Game")
    with _Bad():
        return guess.check(row, body.round, body.pick)


@open_.post("/guess/{code}")
def answer_guess(code: str, body: PicksIn, request: Request, session: Db) -> dict:
    guess_limit.take(f"guess {_who(request)}")
    row = _found(guess.find(session, code), "Game")
    with _Bad():
        return {**guess.answer(session, row, body.picks, False), "everyone": guess.record(session, [row.id])}


# ------------------------------------------------------------------------------------------ links in emails
def _page(title: str, text: str, form: str = "") -> HTMLResponse:
    body = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><meta name=robots content=noindex><title>{html.escape(title)}</title><body style='font:17px/1.5 system-ui;background:#FAF8F2;color:#202420;max-width:32em;margin:15vh auto;padding:0 1.5em'><h1 style='font-weight:500'>{html.escape(title)}</h1><p>{html.escape(text)}</p>{form}<p><a style='color:#0B3825' href='/'>Open ChessTwin</a></p>"
    return HTMLResponse(body, headers={"cache-control": "no-store", "referrer-policy": "no-referrer"})


# Mail programs open links by themselves to check them, so a link only shows a button; pressing it does the thing.
def _button(label: str) -> str:
    return f"<form method=post><button style='font:inherit;padding:.6em 1.2em;border:0;border-radius:12px;background:#0B3825;color:#FAF8F2'>{label}</button></form>"


@open_.get("/mail/on")
def mail_on_page(token: str = "") -> HTMLResponse:
    return _page("Confirm your emails", "ChessTwin will send your debriefs here. Every email has a link to stop them.", _button("Confirm"))


@open_.post("/mail/on")
def mail_on(session: Db, token: str = "") -> HTMLResponse:
    ok = alerts.confirm_email(session, token)
    return _page("You’re set" if ok else "That link is out of date", "Your next debrief email comes after your next games." if ok else "Ask for a new one in ChessTwin, under Debriefs.")


@open_.get("/mail/off")
def mail_off_page(token: str = "") -> HTMLResponse:
    return _page("Stop these emails?", "Your address will be removed from ChessTwin.", _button("Stop them"))


@open_.post("/mail/off")
def mail_off(session: Db, token: str = "") -> HTMLResponse:
    s = alerts.by_token(session, token)
    if s:
        alerts.remove_email(session, s)
    return _page("Done", "No more emails. Your address has been removed.")
