from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session
from ..services.chat import chat, check_limit
from .players import _player_or_404

router = APIRouter(tags=["chat"])


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=40)


class Citation(BaseModel):
    game_id: int
    ply: int
    label: str


class ChatResponse(BaseModel):
    answer: str
    mode: Literal["llm", "offline"]
    citations: list[Citation]
    insights_used: list[str]
    unverified_numbers: list[str]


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


@router.post("/players/{username}/chat", response_model=ChatResponse)
def post_chat(username: str, body: ChatRequest, session: Session = Depends(get_session)):
    player = _player_or_404(session, username)
    if body.messages[-1].role != "user":
        raise HTTPException(422, "The last message must be from the user.")
    if not check_limit(player.username):
        raise HTTPException(429, f"Daily chat limit of {settings.chat_daily_limit} messages reached for this player.")
    try:
        result = chat(session, player, [m.model_dump() for m in body.messages])
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    return ChatResponse(
        answer=result.answer,
        mode=result.mode,
        citations=result.citations,
        insights_used=result.insights_used,
        unverified_numbers=result.unverified_numbers,
    )
