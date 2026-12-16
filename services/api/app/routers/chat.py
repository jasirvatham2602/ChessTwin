import threading
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session
from ..models import Conversation, ConversationMessage, Player
from ..services.chat import chat, check_limit
from .players import _player_or_404

router = APIRouter(tags=["chat"])

MAX_CONVERSATIONS = 200  # per player
MAX_MESSAGES = 400  # per conversation
HISTORY = 40  # messages the coach sees
_asking: set[tuple] = set()  # one question at a time each
_asking_lock = threading.Lock()


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)
    # Keep this exchange. Without a conversation id, a new conversation is started.
    save: bool = False
    conversation_id: int | None = None


class Citation(BaseModel):
    game_id: int
    ply: int
    label: str


class BoardStep(BaseModel):
    san: str
    uci: str
    fen: str


class ChatBoard(BaseModel):
    """A position the coach shows: with a line to step through, arrows and marked squares, or asking for a move."""

    fen: str
    color: Literal["white", "black"]
    caption: str
    arrows: list[str] = []
    squares: list[str] = []
    line: list[BoardStep] = []
    ask: bool = False
    game_id: int | None = None
    ply: int | None = None


class ChatResponse(BaseModel):
    answer: str
    mode: Literal["llm", "offline"]
    citations: list[Citation]
    insights_used: list[str]
    unverified_numbers: list[str]
    boards: list[ChatBoard] = []
    practice: dict | None = None
    conversation_id: int | None = None


class ChatStatus(BaseModel):
    llm_enabled: bool
    provider: str | None
    model: str | None
    daily_limit: int


@router.get("/chat/status", response_model=ChatStatus)
def chat_status():
    on = bool(settings.openai_api_key)
    return ChatStatus(
        llm_enabled=on,
        provider="OpenAI" if on else None,
        model=settings.openai_model if on else None,
        daily_limit=settings.chat_daily_limit,
    )


def _conversation_or_404(session: Session, player: Player, conversation_id: int) -> Conversation:
    conv = session.get(Conversation, conversation_id)
    if conv is None or conv.player_id != player.id:
        raise HTTPException(404, "Conversation not found")
    return conv


def _messages(session: Session, conv: Conversation) -> list[ConversationMessage]:
    return list(session.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == conv.id).order_by(ConversationMessage.id)))


def _with_boards(m: ConversationMessage) -> str:
    """What the coach said, and which positions it showed, so "why not Nf3 there?" makes sense later."""
    boards = (m.reply or {}).get("boards") or []
    return m.content + "".join(f"\n[Board shown: {b['fen']}{' (asked the player to find the move)' if b.get('ask') else ''}]" for b in boards)


def _conversation_out(conv: Conversation) -> dict:
    return {"id": conv.id, "title": conv.title, "created_at": conv.created_at.isoformat(), "updated_at": conv.updated_at.isoformat()}


@router.get("/players/{username}/conversations")
def list_conversations(username: str, session: Session = Depends(get_session)) -> list[dict]:
    """Saved coach chats about this player, newest first."""
    player = _player_or_404(session, username)
    rows = session.scalars(
        select(Conversation).where(Conversation.player_id == player.id).order_by(Conversation.updated_at.desc(), Conversation.id.desc()).limit(MAX_CONVERSATIONS)
    )
    return [_conversation_out(c) for c in rows]


@router.get("/players/{username}/conversations/{conversation_id}")
def get_conversation(username: str, conversation_id: int, session: Session = Depends(get_session)) -> dict:
    player = _player_or_404(session, username)
    conv = _conversation_or_404(session, player, conversation_id)
    return {**_conversation_out(conv), "messages": [{"role": m.role, "content": m.content, "reply": m.reply} for m in _messages(session, conv)]}


@router.delete("/players/{username}/conversations/{conversation_id}", status_code=204)
def delete_conversation(username: str, conversation_id: int, session: Session = Depends(get_session)):
    player = _player_or_404(session, username)
    session.delete(_conversation_or_404(session, player, conversation_id))
    session.commit()


@router.post("/players/{username}/chat", response_model=ChatResponse)
def post_chat(username: str, body: ChatRequest, session: Session = Depends(get_session)):
    """Ask the coach. With `save`, the exchange is kept, and the saved messages (not the ones sent) are its memory."""
    player = _player_or_404(session, username)
    if body.messages[-1].role != "user":
        raise HTTPException(422, "The last message must be from the user.")
    conv = _conversation_or_404(session, player, body.conversation_id) if body.conversation_id is not None else None
    history = [m.model_dump() for m in body.messages]
    if conv is not None:
        saved = _messages(session, conv)
        if len(saved) >= MAX_MESSAGES:
            raise HTTPException(422, "This chat is full. Start a new one.")
        history = [{"role": m.role, "content": _with_boards(m)} for m in saved[-(HISTORY - 1):]] + history[-1:]
    elif body.save:
        history = history[-1:]
        if session.scalar(select(func.count(Conversation.id)).where(Conversation.player_id == player.id)) >= MAX_CONVERSATIONS:
            raise HTTPException(422, f"You have {MAX_CONVERSATIONS} saved chats about this player. Delete some first.")
    user_id = session.info.get("user_id")
    if not check_limit(f"user:{user_id}" if user_id is not None else player.username):
        raise HTTPException(429, f"Daily chat limit of {settings.chat_daily_limit} messages reached.")
    asker = (user_id, player.id if user_id is None else 0)
    with _asking_lock:
        if asker in _asking:
            raise HTTPException(429, "Wait for the coach's last answer.")
        _asking.add(asker)
    try:
        result = chat(session, player, history)
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    finally:
        with _asking_lock:
            _asking.discard(asker)
    out = ChatResponse(
        answer=result.answer,
        mode=result.mode,
        citations=result.citations,
        insights_used=result.insights_used,
        unverified_numbers=result.unverified_numbers,
        boards=result.boards,
        practice=result.practice,
    )
    if body.save or conv is not None:
        now = datetime.now(UTC).replace(tzinfo=None)
        if conv is None:
            conv = Conversation(player_id=player.id, title=" ".join(history[-1]["content"].split())[:80], created_at=now, updated_at=now)
            session.add(conv)
            session.flush()
        conv.updated_at = now
        reply = out.model_dump(exclude={"answer", "conversation_id"})
        session.add(ConversationMessage(conversation_id=conv.id, role="user", content=history[-1]["content"], created_at=now))
        session.flush()  # keeps the question's id below the answer's
        session.add(ConversationMessage(conversation_id=conv.id, role="assistant", content=out.answer, reply=reply, created_at=now))
        session.commit()
        out.conversation_id = conv.id
    return out
