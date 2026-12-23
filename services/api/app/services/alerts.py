"""Telling a player about their games when the site is closed: push alerts, and an email digest if they want one.

One alert per playing session, never one per game: it waits until 15 minutes have passed without a new game, keeps quiet
hours in the player's own time zone, and stops at a daily limit. Email needs an SMTP server (config) and a confirmed
address; every message has a one-click way out.
"""

from __future__ import annotations

import logging
import re
import secrets
import smtplib
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import AlertSettings, Game, GameDebrief, Player, PushDevice
from . import push
from .study import _now

log = logging.getLogger(__name__)

SESSION_OVER = timedelta(minutes=15)
MAX_DEVICES = 10
ADDRESS = re.compile(r"^[A-Za-z0-9._%+'-]{1,64}@([A-Za-z0-9-]+\.)+[A-Za-z]{2,24}$")


def mail_available() -> bool:
    return bool(settings.smtp_host and settings.mail_from and settings.public_url)


def _zone(name: str) -> ZoneInfo | None:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


def row(session: Session, player: Player) -> AlertSettings:
    s = session.get(AlertSettings, player.id)
    if s is None:
        s = AlertSettings(player_id=player.id, timezone="UTC", quiet_from=22, quiet_to=8, per_day=3, sent=[], told_until=_now(), email_every="week", email_confirmed=False)
        session.add(s)
    return s


def devices(session: Session, player_id: int) -> list[PushDevice]:
    return list(session.scalars(select(PushDevice).where(PushDevice.player_id == player_id).order_by(PushDevice.id)))


def out(session: Session, player: Player) -> dict:
    s = session.get(AlertSettings, player.id)
    return {
        "push": push.available(), "key": push.public_key(session) if push.available() else None, "devices": len(devices(session, player.id)),
        "mail": mail_available(), "email": s.email if s else None, "email_confirmed": bool(s and s.email_confirmed), "email_every": s.email_every if s else "week",
        "quiet_from": s.quiet_from if s else 22, "quiet_to": s.quiet_to if s else 8, "per_day": s.per_day if s else 3,
    }


def change(session: Session, player: Player, **values) -> None:
    s = row(session, player)
    if (tz := values.pop("timezone", None)) and _zone(tz):
        s.timezone = tz
    for k, v in values.items():
        if v is not None:
            setattr(s, k, v)
    session.commit()


def add_device(session: Session, player: Player, endpoint: str, p256dh: str, auth: str, timezone: str | None) -> None:
    if not push.available() or not push.allowed(endpoint) or not push.valid_keys(p256dh, auth):
        raise ValueError("This browser’s alerts can’t be used here.")
    change(session, player, timezone=timezone)
    d = session.scalar(select(PushDevice).where(PushDevice.endpoint == endpoint))
    if d is None:
        have = devices(session, player.id)
        for old in have[: max(0, len(have) - MAX_DEVICES + 1)]:
            session.delete(old)
        d = PushDevice(endpoint=endpoint, created_at=_now())
        session.add(d)
    # A browser belongs to whoever turned alerts on last.
    d.player_id, d.p256dh, d.auth = player.id, p256dh, auth
    player.watch = True
    session.commit()


def drop_device(session: Session, endpoint: str, player_ids: list[int]) -> None:
    d = session.scalar(select(PushDevice).where(PushDevice.endpoint == endpoint, PushDevice.player_id.in_(player_ids)))
    if d is not None:
        session.delete(d)
        session.commit()


# ------------------------------------------------------------------------------------------ when, and what
def quiet(s: AlertSettings, now: datetime) -> bool:
    hour = now.replace(tzinfo=UTC).astimezone(_zone(s.timezone) or UTC).hour
    a, b = s.quiet_from, s.quiet_to
    return a <= hour < b if a <= b else hour >= a or hour < b


def _new(session: Session, player_id: int, since: datetime) -> list[tuple[GameDebrief, Game]]:
    return [tuple(r) for r in session.execute(
        select(GameDebrief, Game).join(Game, Game.id == GameDebrief.game_id)
        .where(GameDebrief.player_id == player_id, GameDebrief.created_at > since, GameDebrief.seen.is_(False)).order_by(Game.played_at.desc(), Game.id.desc())
    ).all()]


def compose(rows: list[tuple[GameDebrief, Game]]) -> tuple[str, str, int]:
    """Title, text and the game it opens. Kind after a loss: what went right first, then the one idea."""
    pick, game = max(rows, key=lambda r: (r[0].data.get("ply") is not None, r[1].result != "win", bool(r[0].data.get("decisive")), r[1].played_at))
    d = pick.data
    n = (d["ply"] + 1) // 2 if d.get("ply") else None
    if game.result == "loss" and d.get("decisive"):
        line = f"You were in it until move {n} against {game.opp_name}. Here’s the one idea to fix."
    elif n:
        line = f"Move {n} against {game.opp_name} is the one to look at. It takes a minute."
    else:
        line = d["text"]
    if len(rows) == 1:
        return ("You won. Here’s your debrief." if game.result == "win" else "Your debrief is ready."), line, game.id
    count = {k: sum(g.result == k for _, g in rows) for k in ("win", "draw", "loss")}
    parts = [f"{count[k]} {w}" for k, w in (("win", "won"), ("draw", "drawn"), ("loss", "lost")) if count[k]]
    return f"{len(rows)} games: {', '.join(parts)}", line, game.id


def tell(session: Session, player: Player, now: datetime | None = None, client=None) -> bool:
    """Send this player's alert if one is due."""
    now = now or _now()
    s = session.get(AlertSettings, player.id)
    if s is None or not (to := devices(session, player.id)):
        return False
    rows = _new(session, player.id, s.told_until)
    if not rows or quiet(s, now):
        return False
    newest = max(d.created_at for d, _ in rows)
    recent = [t for t in s.sent or [] if datetime.fromisoformat(t) > now - timedelta(days=1)]
    if now - newest < SESSION_OVER or len(recent) >= s.per_day:
        return False
    title, text, game_id = compose(rows)
    # Before sending: a crash in between must not repeat an alert every few minutes.
    s.told_until, s.sent = newest, [*recent, now.isoformat()]
    session.commit()
    return push.send(session, to, title, text, f"/debrief?id={game_id}&fix=1", client) > 0


def say(session: Session, player_id: int, title: str, text: str, url: str) -> None:
    """Something else worth an alert (a guest finished a game, a report is ready). Kept back in quiet hours."""
    s = session.get(AlertSettings, player_id)
    if s is None or quiet(s, _now()):
        return
    recent = [t for t in s.sent or [] if datetime.fromisoformat(t) > _now() - timedelta(days=1)]
    if len(recent) >= s.per_day:
        return
    s.sent = [*recent, _now().isoformat()]
    session.commit()
    push.send(session, devices(session, player_id), title, text, url)


# ------------------------------------------------------------------------------------------ email
def _link(path: str) -> str:
    return f"{settings.public_url.rstrip('/')}{path}"


def deliver(to: str, subject: str, text: str, token: str) -> None:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = settings.mail_from, to, subject
    off = _link(f"/public/mail/off?token={token}")
    m["List-Unsubscribe"], m["List-Unsubscribe-Post"] = f"<{off}>", "List-Unsubscribe=One-Click"
    m.set_content(f"{text}\n\n--\nStop these emails: {off}\n")
    tls = ssl.create_default_context()
    if settings.smtp_port == 465:
        server = smtplib.SMTP_SSL(settings.smtp_host, 465, timeout=20, context=tls)
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
    with server:
        if settings.smtp_port != 465:
            server.starttls(context=tls)
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password or "")
        server.send_message(m)


def set_email(session: Session, player: Player, address: str, every: str) -> None:
    address = address.strip()
    if not mail_available():
        raise ValueError("Email isn’t set up on this server.")
    if not ADDRESS.match(address):
        raise ValueError("That doesn’t look like an email address.")
    s = row(session, player)
    s.email_every = every
    if s.email == address and s.email_confirmed:
        session.commit()
        return
    s.email, s.email_confirmed, s.email_token, s.emailed_until = address, False, secrets.token_urlsafe(32), None
    session.commit()
    try:
        deliver(address, "Confirm your ChessTwin emails", f"Someone asked ChessTwin to send {player.display_name}’s debriefs here.\n\nIf that was you, confirm: {_link('/public/mail/on?token=' + s.email_token)}\n\nIf not, ignore this. Nothing else will be sent.", s.email_token)
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("could not send a confirmation email: %s", type(exc).__name__)
        remove_email(session, s)
        raise ValueError("The email couldn’t be sent. Try again later.") from exc


def remove_email(session: Session, s: AlertSettings) -> None:
    s.email = s.email_token = s.emailed_until = None
    s.email_confirmed = False
    session.commit()


def by_token(session: Session, token: str) -> AlertSettings | None:
    return session.scalar(select(AlertSettings).where(AlertSettings.email_token == token)) if token else None


def confirm_email(session: Session, token: str) -> bool:
    s = by_token(session, token)
    if s is None:
        return False
    if not s.email_confirmed:
        s.email_confirmed, s.emailed_until = True, _now()
        player = session.get(Player, s.player_id)
        player.watch = True
        session.commit()
    return True


def digest(session: Session, player: Player, now: datetime | None = None) -> bool:
    now = now or _now()
    s = session.get(AlertSettings, player.id)
    if s is None or not s.email_confirmed or not s.email or not mail_available() or quiet(s, now):
        return False
    if now - s.emailed_until < timedelta(days=1 if s.email_every == "day" else 7):
        return False
    since, s.emailed_until = s.emailed_until, now
    session.commit()
    rows = _new(session, player.id, since)
    if not rows:
        return False
    lines = [f"{d.data['title']} ({g.result} against {g.opp_name})\n{d.data['text']}\n{_link(f'/debrief?id={g.id}&fix=1')}" for d, g in rows[:5]]
    more = f"\n\nAnd {len(rows) - 5} more: {_link('/debrief')}" if len(rows) > 5 else ""
    try:
        deliver(s.email, compose(rows)[0], "\n\n".join(lines) + more, s.email_token)
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("could not send a digest: %s", type(exc).__name__)
        return False
    return True
