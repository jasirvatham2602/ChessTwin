"""Accounts and signed-in sessions."""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import check_password, hash_password
from ..models import Player, User, UserSession

SESSION_DAYS = 90
RENEW_AFTER_DAYS = 7
USERNAME = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{1,28})[a-z0-9]$")
MIN_PASSWORD = 10
# Checked when there is no such user, so a wrong username takes as long as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


class AccountError(ValueError):
    """A problem to show the person."""


def now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def clean_username(raw: str) -> str:
    name = raw.strip().lower()
    if not USERNAME.match(name):
        raise AccountError("Usernames are 3 to 30 letters, digits, - or _, starting and ending with a letter or digit.")
    return name


def check_new_password(password: str, username: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"Use a password of {MIN_PASSWORD} characters or more.")
    if username in password.lower() or len(set(password)) < 4:
        raise AccountError("That password is too easy to guess.")


# --- recovery codes (there is no email address to send a reset link to)
def new_recovery_code(user: User) -> str:
    raw = base64.b32encode(secrets.token_bytes(15)).decode()[:20]  # 100 random bits
    user.recovery_hash = _recovery_hash(raw)
    return "-".join(raw[i : i + 5] for i in range(0, 20, 5))


def _recovery_hash(code: str) -> str:
    return hashlib.sha256(re.sub(r"[^A-Z2-7]", "", code.upper()).encode()).hexdigest()


# --- accounts
def create_user(
    session: Session, username: str, password: str | None = None, google_sub: str | None = None, claim_unowned: bool = False
) -> tuple[User, str]:
    """A new account and its recovery code. `claim_unowned` gives the very first account the players imported
    before accounts existed."""
    name = clean_username(username)
    if password is not None:
        check_new_password(password, name)
    first = session.scalar(select(func.count(User.id))) == 0
    user = User(username=name, google_sub=google_sub, created_at=now(), password_hash=hash_password(password) if password is not None else None)
    code = new_recovery_code(user)
    session.add(user)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise AccountError("That username is taken.") from None
    if first and claim_unowned:
        session.execute(update(Player).where(Player.user_id.is_(None)).values(user_id=user.id))
    session.commit()
    return user, code


def verify_login(session: Session, username: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.username == username.strip().lower()))
    ok = check_password(password, user.password_hash if user and user.password_hash else _DUMMY_HASH)
    return user if ok and user and user.password_hash else None


def recover(session: Session, username: str, code: str, password: str) -> tuple[User, str]:
    user = session.scalar(select(User).where(User.username == username.strip().lower()))
    good = hmac.compare_digest(_recovery_hash(code), (user.recovery_hash if user else None) or "0" * 64)
    if not (user and good):
        raise AccountError("That username and recovery code don't match.")
    check_new_password(password, user.username)
    user.password_hash = hash_password(password)
    user.google_sub = None  # someone else may have linked theirs; the owner can link again
    new_code = new_recovery_code(user)
    end_sessions(session, user.id)
    session.commit()
    return user, new_code


def google_user(session: Session, sub: str) -> User | None:
    return session.scalar(select(User).where(User.google_sub == sub))


def free_username(session: Session, wish: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", wish.lower()).strip("-")[:20].strip("-") or "player"
    if len(base) < 3:
        base = f"player-{base}"
    name = base
    while session.scalar(select(User.id).where(User.username == name)):
        name = f"{base}-{secrets.randbelow(9000) + 1000}"
    return name


# --- sessions
def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(session: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    session.execute(delete(UserSession).where(UserSession.expires_at < now()))
    session.add(UserSession(token_hash=_token_hash(token), user_id=user.id, created_at=now(), expires_at=now() + timedelta(days=SESSION_DAYS)))
    session.commit()
    return token


def session_user(session: Session, token: str) -> tuple[int, bool] | None:
    """(user id, whether the cookie was just extended) for a valid token."""
    row = session.get(UserSession, _token_hash(token))
    if row is None or row.expires_at < now():
        return None
    extended = row.expires_at - now() < timedelta(days=SESSION_DAYS - RENEW_AFTER_DAYS)
    if extended:
        row.expires_at = now() + timedelta(days=SESSION_DAYS)
        session.commit()
    return row.user_id, extended


def end_session(session: Session, token: str) -> None:
    session.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))
    session.commit()


def end_sessions(session: Session, user_id: int, keep: str | None = None) -> None:
    q = delete(UserSession).where(UserSession.user_id == user_id)
    session.execute(q.where(UserSession.token_hash != _token_hash(keep)) if keep else q)
