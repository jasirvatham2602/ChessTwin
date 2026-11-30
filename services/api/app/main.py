import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from . import db
from .routers import chat, demo, players

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.run_migrations()  # apply any pending schema migrations
    yield


app = FastAPI(title="Repertoire Coach API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(players.router)
app.include_router(demo.router)
app.include_router(chat.router)


@app.get("/health", tags=["meta"])
def health():
    return {"ok": True}
