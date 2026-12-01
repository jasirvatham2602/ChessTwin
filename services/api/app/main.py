import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .auth import SignIn
from .config import settings
from . import db
from .routers import chat, demo, players
from .services import backup
from .web import WebApp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    saver = backup.Backups(settings.database_url, settings.backup_dir, settings.backup_interval_s) if settings.backup_dir else None
    if saver:
        saver.restore()
    db.run_migrations()  # apply any pending schema migrations
    db.mark_interrupted_jobs()
    if saver:
        saver.start()
    backup.current = saver
    yield
    backup.current = None
    if saver:
        saver.stop()


app = FastAPI(title="Repertoire Coach API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
SIGN_IN = bool(settings.require_sign_in or settings.site_password_hash or settings.session_secret)
if SIGN_IN:
    # Checked here because middleware is only created on first use: a bad setup must stop the server at once.
    SIGN_IN_OPTIONS = dict(password_hash=settings.site_password_hash, secret=settings.session_secret, behind_proxy=settings.behind_proxy)
    SignIn(None, **SIGN_IN_OPTIONS)
    app.add_middleware(SignIn, **SIGN_IN_OPTIONS)
app.include_router(players.router)
app.include_router(demo.router)
app.include_router(chat.router)


@app.get("/health", tags=["meta"])
def health():
    if backup.current:
        return {"ok": True, "backups_ok": backup.current.ok}
    return {"ok": True}


@app.get("/session", tags=["meta"])
def session():
    """Whether this server uses the sign-in page (so the app knows to offer signing out)."""
    return {"sign_in": SIGN_IN}


if settings.web_dir:
    app.mount("/", WebApp(directory=settings.web_dir, html=True), name="web")  # last: API routes win
