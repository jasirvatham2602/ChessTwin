"""What the player asked the coach to keep in mind. Only saved when they ask; always visible and theirs to delete."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CoachGoal, Player
from .study import _now

MAX_GOALS = 10


def listing(session: Session, player: Player) -> list[dict]:
    rows = session.scalars(select(CoachGoal).where(CoachGoal.player_id == player.id).order_by(CoachGoal.id))
    return [{"id": g.id, "text": g.text, "since": g.created_at.date().isoformat()} for g in rows]


def add(session: Session, player: Player, text: str) -> dict:
    text = " ".join(text.split())[:200]
    if len(text) < 3:
        raise ValueError("Write the goal in a few words.")
    have = listing(session, player)
    same = next((g for g in have if g["text"].lower() == text.lower()), None)
    if same:
        return same
    if len(have) >= MAX_GOALS:
        raise ValueError(f"{MAX_GOALS} goals is the most. Delete one first.")
    g = CoachGoal(player_id=player.id, text=text, created_at=_now())
    session.add(g)
    session.commit()
    return {"id": g.id, "text": g.text, "since": g.created_at.date().isoformat()}


def delete(session: Session, player: Player, goal_id: int) -> bool:
    g = session.get(CoachGoal, goal_id)
    if g is None or g.player_id != player.id:
        return False
    session.delete(g)
    session.commit()
    return True
