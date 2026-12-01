import json
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_session
from ..schemas import PlayerOut
from ..services.importer import get_or_create_player, import_games
from ..services.insights import rebuild_insights
from .players import _player_out, check_room

router = APIRouter(tags=["demo"])

DEMO_FILE = Path(__file__).resolve().parent.parent / "data" / "demo.ndjson"
DEMO_USER = "TestPlayer"


@router.post("/demo", response_model=PlayerOut)
def load_demo(session: Session = Depends(get_session)):
    """Load 240 bundled synthetic games for 'TestPlayer' (works offline; safe to call repeatedly)."""
    check_room(session, DEMO_USER)
    player = get_or_create_player(session, DEMO_USER)
    games = (json.loads(line) for line in DEMO_FILE.read_text().splitlines() if line.strip())
    stored, _ = import_games(session, player, games)
    if stored or not player.import_status == "done":
        rebuild_insights(session, player)
    player.import_status = "done"
    session.commit()
    return _player_out(session, player)
