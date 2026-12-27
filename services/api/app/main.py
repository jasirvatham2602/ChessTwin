import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .auth import SignIn
from .config import settings
from . import db
from .gate import AccountGate
from .routers import account, chat, demo, extras, players, social, twin_games
from .models import User
from .services import google
from .services import backup, jobs, usage, watch
from .web import WebApp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    saver = backup.Backups(settings.database_url, settings.backup_dir, settings.backup_interval_s) if settings.backup_dir else None
    if saver:
        saver.restore()
    db.run_migrations()  # apply any pending schema migrations
    unfinished = [] if settings.accounts or settings.offline_imports else jobs.interrupted()
    db.mark_interrupted_jobs()
    if settings.accounts:
        with db.SessionLocal() as s:
            usage.remember_owner(s)
            usage.tidy(s, force=True)
    if saver:
        saver.start()
    backup.current = saver
    jobs.resume(unfinished)
    watch.start(db.session_for)
    yield
    watch.stop()
    backup.current = None
    if saver:
        saver.stop()


app = FastAPI(title="ChessTwin API", version="0.1.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1500, compresslevel=4)  # answers of the API; files: see web.py
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
if settings.accounts and (not settings.session_secret or len(settings.session_secret) < 32):
    raise RuntimeError("Accounts need CHESSAPP_SESSION_SECRET (32 characters or more). Make one with: python -m app.auth")
if settings.accounts and settings.invite_only and not settings.site_password_hash:
    raise RuntimeError("CHESSAPP_INVITE_ONLY needs CHESSAPP_SITE_PASSWORD_HASH (the invite code).")
# Without accounts, one shared password can protect the whole site.
SIGN_IN = not settings.accounts and bool(settings.require_sign_in or settings.site_password_hash or settings.session_secret)
if settings.accounts:
    app.add_middleware(AccountGate, session_factory=lambda: db.SessionLocal(), behind_proxy=settings.behind_proxy, public_url=settings.public_url)
elif SIGN_IN:
    # Checked here because middleware is only created on first use: a bad setup must stop the server at once.
    SIGN_IN_OPTIONS = dict(password_hash=settings.site_password_hash, secret=settings.session_secret, behind_proxy=settings.behind_proxy)
    SignIn(None, **SIGN_IN_OPTIONS)
    app.add_middleware(SignIn, **SIGN_IN_OPTIONS)
app.include_router(players.router)
app.include_router(twin_games.router)
app.include_router(extras.router)
app.include_router(social.router)
app.include_router(social.mine)
app.include_router(social.open_)
app.include_router(demo.router)
app.include_router(chat.router)
app.include_router(account.router)


@app.get("/health", tags=["meta"])
def health():
    if backup.current:
        return {"ok": True, "backups_ok": backup.current.ok}
    return {"ok": True}


@app.get("/session", tags=["meta"])
def session(request: Request, response: Response):
    """How this server handles signing in, and who is signed in."""
    response.headers["cache-control"] = "no-store"
    out = {"sign_in": SIGN_IN, "accounts": settings.accounts, "google": False, "invite_required": False, "user": None, "claimable": False, "owner": False}
    if settings.accounts:
        out |= {"google": google.enabled(), "invite_required": settings.invite_only}
        if (uid := request.scope.get("user_id")) is not None:
            with db.SessionLocal() as s:
                if user := s.get(User, uid):
                    out["user"] = account.user_out(user)
                    out["claimable"] = account.claimable(s)
                    out["owner"] = user.id == usage.owner_id(s)
    return out


if settings.web_dir:
    app.mount("/", WebApp(directory=settings.web_dir, html=True), name="web")  # last: API routes win
