"""Moving to an account: what exists only on one computer (games against twins, drills, goals, chats, folders, drawings)
as one file, and adding that file to the same player somewhere else.

Real games aren't in the file: they are imported again from Chess.com or Lichess, and matched here by the site's own
game id. Everything in the file is checked like anything else a stranger could send. Adding the same file twice adds
nothing the second time.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import BoardMarks, CoachGoal, Conversation, ConversationMessage, DrillAttempt, EndgameAttempt, Game, Player, SelfPrediction, TournamentFolder, TwinGame
from ..schemas import TwinGameIn
from . import folders, goals, twin_games
from .study import _now

VERSION = 1
Uci = Annotated[str, Field(pattern="^[a-h][1-8][a-h][1-8][qrbn]?$")]
Source = Annotated[str, Field(min_length=1, max_length=24)]
Ply = Annotated[int, Field(ge=0, le=1200)]
Loss = Annotated[float, Field(ge=0, le=100)]


class Played(BaseModel):
    at: datetime
    source_id: Source | None = None  # the real game it started from
    game: dict


class Drill(BaseModel):
    source_id: Source
    ply: Ply
    correct: bool
    at: datetime


class Prediction(BaseModel):
    source_id: Source
    ply: Ply
    today_uci: Uci
    original_guess: Uci
    twin_guess: Uci | None = None
    recalled: bool
    twin_right: bool | None = None
    today_loss: Loss | None = None
    original_loss: Loss | None = None
    at: datetime


class Endgame(BaseModel):
    key: str = Field(max_length=40)
    source_id: Source | None = None
    ply: Ply | None = None
    solved: bool
    at: datetime


class Goal(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    at: datetime


class Message(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20_000)
    mode: str | None = Field(None, max_length=20)
    at: datetime


class Chat(BaseModel):
    title: str = Field(max_length=80)
    at: datetime
    updated: datetime
    messages: list[Message] = Field(max_length=500)


class Folder(BaseModel):
    at: datetime
    data: dict


class Drawing(BaseModel):
    source_id: Source | None = None  # a real game, or:
    client_id: str | None = Field(None, max_length=64)  # a game against a twin
    data: str = Field(max_length=20_000)
    at: datetime


class Export(BaseModel):
    chesstwin: Literal[1]
    platform: str = Field(max_length=16)
    username: str = Field(max_length=64)
    twin_games: list[Played] = Field([], max_length=2000)
    drills: list[Drill] = Field([], max_length=20_000)
    predictions: list[Prediction] = Field([], max_length=5000)
    endgames: list[Endgame] = Field([], max_length=10_000)
    goals: list[Goal] = Field([], max_length=100)
    chats: list[Chat] = Field([], max_length=200)
    folders: list[Folder] = Field([], max_length=30)
    drawings: list[Drawing] = Field([], max_length=2000)


def _plain(at: datetime) -> datetime:
    """Stored times have no zone, and nothing comes from the future."""
    return min(at.replace(tzinfo=None), _now())


def export(session: Session, player: Player) -> dict:
    ids = dict(session.execute(select(Game.id, Game.source_id).where(Game.player_id == player.id)).all())
    of = lambda table, *order: list(session.scalars(select(table).where(table.player_id == player.id).order_by(*order)))  # noqa: E731
    out: dict = {"chesstwin": VERSION, "platform": player.platform, "username": player.username}
    played = of(TwinGame, TwinGame.id)
    out["twin_games"] = [
        {"at": g.created_at, "source_id": ids.get(g.source_game_id), "game": {
            "color": g.color, "opponent": {"handle": g.opp_handle, "name": g.opp_name, "kind": g.opp_kind, "rating": g.opp_rating}, "mode": g.mode,
            "time_control": g.time_control, "start_fen": g.start_fen, "moves": [m[0] for m in g.moves],
            "clocks_ms": [m[2] for m in g.moves] if any(m[2] is not None for m in g.moves) else [],
            "result": g.result, "termination": g.termination, "source": g.source, "client_id": g.client_id}}
        for g in played
    ]
    out["drills"] = [{"source_id": ids[d.game_id], "ply": d.ply, "correct": d.correct, "at": d.attempted_at} for d in of(DrillAttempt, DrillAttempt.id) if d.game_id in ids]
    out["predictions"] = [
        {"source_id": ids[p.game_id], "at": p.created_at, **{k: getattr(p, k) for k in ("ply", "today_uci", "original_guess", "twin_guess", "recalled", "twin_right", "today_loss", "original_loss")}}
        for p in of(SelfPrediction, SelfPrediction.id) if p.game_id in ids
    ]
    out["endgames"] = []
    for e in of(EndgameAttempt, EndgameAttempt.id):
        own = re.fullmatch(r"game-(\d+)-(\d+)", e.key)
        if own and int(own[1]) not in ids:
            continue
        out["endgames"].append({"key": "game" if own else e.key, "source_id": ids[int(own[1])] if own else None, "ply": int(own[2]) if own else None, "solved": e.solved, "at": e.created_at})
    out["goals"] = [{"text": g.text, "at": g.created_at} for g in of(CoachGoal, CoachGoal.id)]
    out["chats"] = []
    for c in of(Conversation, Conversation.id):
        rows = session.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == c.id).order_by(ConversationMessage.id))
        # Without the links to games: those point at this copy's own numbers.
        out["chats"].append({"title": c.title, "at": c.created_at, "updated": c.updated_at,
                             "messages": [{"role": m.role, "content": m.content, "mode": (m.reply or {}).get("mode"), "at": m.created_at} for m in rows][-500:]})
    out["folders"] = [{"at": f.created_at, "data": f.data} for f in of(TournamentFolder, TournamentFolder.id)]
    clients = {g.id: g.client_id for g in played}
    out["drawings"] = []
    for m in of(BoardMarks, BoardMarks.key):
        twin = re.fullmatch(r"twin-(\d+)", m.key)
        source = None if twin else ids.get(int(m.key)) if m.key.isdigit() else None
        client = clients.get(int(twin[1])) if twin else None
        if m.data and (source or client):
            out["drawings"].append({"source_id": source, "client_id": client, "data": m.data, "at": m.updated_at})
    return out


def restore(session: Session, player: Player, x: Export) -> dict:
    """What was added, and how much belongs to games that aren't imported here."""
    if (x.platform, x.username) != (player.platform, player.username):
        raise ValueError(f"This file is for {x.username}, not {player.display_name}.")
    ids = dict(session.execute(select(Game.source_id, Game.id).where(Game.player_id == player.id)).all())
    added = {k: 0 for k in ("twin_games", "drills", "predictions", "endgames", "goals", "chats", "folders", "drawings")}
    missing = 0

    # One at a time and first, through the same checks as a game just played.
    for p in x.twin_games:
        try:
            body = TwinGameIn(**{**p.game, "source_game_id": ids.get(p.source_id or "")})
            row, new = twin_games.create(session, player, body)
        except (ValidationError, TypeError) as exc:
            raise ValueError("One of the games in this file can’t be read.") from exc
        if new:
            row.created_at = _plain(p.at)
            added["twin_games"] += 1
    session.commit()

    def times(table, column):
        return set(session.execute(select(column).where(table.player_id == player.id)).scalars())

    have = times(DrillAttempt, DrillAttempt.attempted_at)
    for d in x.drills:
        at = _plain(d.at)
        if d.source_id not in ids:
            missing += 1
        elif at not in have:
            session.add(DrillAttempt(player_id=player.id, game_id=ids[d.source_id], ply=d.ply, correct=d.correct, attempted_at=at))
            added["drills"] += 1
    have = times(SelfPrediction, SelfPrediction.created_at)
    for q in x.predictions:
        at = _plain(q.at)
        if q.source_id not in ids:
            missing += 1
        elif at not in have:
            session.add(SelfPrediction(player_id=player.id, game_id=ids[q.source_id], created_at=at, **q.model_dump(exclude={"source_id", "at"})))
            added["predictions"] += 1
    have = times(EndgameAttempt, EndgameAttempt.created_at)
    for e in x.endgames:
        at, key = _plain(e.at), e.key
        if e.source_id is not None:
            if e.source_id not in ids:
                missing += 1
                continue
            key = f"game-{ids[e.source_id]}-{e.ply or 0}"
        if at not in have:
            session.add(EndgameAttempt(player_id=player.id, key=key[:40], solved=e.solved, created_at=at))
            added["endgames"] += 1
    texts = set(session.scalars(select(CoachGoal.text).where(CoachGoal.player_id == player.id)))
    for g in x.goals:
        if g.text not in texts and len(texts) < goals.MAX_GOALS:
            texts.add(g.text)
            session.add(CoachGoal(player_id=player.id, text=g.text, created_at=_plain(g.at)))
            added["goals"] += 1
    have = times(Conversation, Conversation.created_at)
    for c in x.chats:
        if _plain(c.at) in have:
            continue
        row = Conversation(player_id=player.id, title=c.title or "Chat", created_at=_plain(c.at), updated_at=_plain(c.updated))
        session.add(row)
        session.flush()
        for m in c.messages:
            reply = {"mode": m.mode or "llm", "citations": []} if m.role == "assistant" else None
            session.add(ConversationMessage(conversation_id=row.id, role=m.role, content=m.content, reply=reply, created_at=_plain(m.at)))
        added["chats"] += 1
    have = times(TournamentFolder, TournamentFolder.created_at)
    room = folders.MAX_FOLDERS - session.scalar(select(func.count(TournamentFolder.id)).where(TournamentFolder.player_id == player.id))
    for f in x.folders:
        if _plain(f.at) in have or room <= 0:
            continue
        session.add(TournamentFolder(player_id=player.id, created_at=_plain(f.at), data=_folder(f.data)))
        added["folders"] += 1
        room -= 1
    clients = dict(session.execute(select(TwinGame.client_id, TwinGame.id).where(TwinGame.player_id == player.id)).all())
    for m in x.drawings:
        number = ids.get(m.source_id or "")
        client = clients.get(m.client_id or "")
        key = str(number) if number else f"twin-{client}" if client else None
        if key is None:
            missing += 1
            continue
        row = session.get(BoardMarks, (player.id, key))
        if row is None or row.updated_at < _plain(m.at):
            row = row or BoardMarks(player_id=player.id, key=key)
            row.data, row.updated_at = m.data, _plain(m.at)
            session.add(row)
            added["drawings"] += 1
    session.commit()
    return {"added": added, "missing": missing}


def _folder(data: dict) -> dict:
    from ..schemas import FolderIn

    try:
        return folders.clean(FolderIn(**data).model_dump())
    except (ValidationError, TypeError) as exc:
        raise ValueError("One of the tournament folders in this file can’t be read.") from exc
