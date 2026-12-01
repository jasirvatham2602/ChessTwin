from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session
from ..models import Game, Player, TwinGame
from ..schemas import TwinGameIn
from ..services import backup
from ..services import engine as engine_svc
from ..services import twin_games as svc
from .players import _player_or_404

router = APIRouter(prefix="/players/{username}", tags=["twin games"])

DbSession = Annotated[Session, Depends(get_session)]
GameId = Annotated[int, Path(ge=1, le=2**31 - 1)]


def _game_or_404(session: Session, player: Player, game_id: int) -> TwinGame:
    game = svc.get_game(session, player, game_id)
    if game is None:
        raise HTTPException(404, "Game not found")
    return game


@router.post("/twin-games", status_code=201)
def save_twin_game(username: str, body: TwinGameIn, session: DbSession, response: Response) -> dict:
    """Save a finished game against a twin. Sending it again (same client_id) returns the stored game with 200."""
    player = _player_or_404(session, username)
    if body.source_game_id is not None:
        source = session.get(Game, body.source_game_id)
        if source is None or source.player_id != player.id:
            raise HTTPException(404, "Game not found")
    try:
        game, new = svc.create(session, player, body)
    except svc.GameError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not new:
        response.status_code = 200
    return svc.game_out(game)


@router.get("/twin-games")
def list_twin_games(username: str, session: DbSession) -> list[dict]:
    """Games against twins, newest first, without their moves."""
    return [svc.summary_out(g) for g in svc.list_games(session, _player_or_404(session, username))]


@router.get("/twin-games/stats")  # before /{game_id}
def twin_game_stats(username: str, session: DbSession) -> dict:
    return svc.stats(session, _player_or_404(session, username))


@router.get("/twin-games/{game_id}")
def get_twin_game(username: str, game_id: GameId, session: DbSession) -> dict:
    return svc.game_out(_game_or_404(session, _player_or_404(session, username), game_id))


@router.delete("/twin-games/{game_id}", status_code=204)
def delete_twin_game(username: str, game_id: GameId, session: DbSession):
    session.delete(_game_or_404(session, _player_or_404(session, username), game_id))
    session.commit()
    backup.after_delete()  # and from the backups


@router.get("/twin-games/{game_id}/pgn", response_class=PlainTextResponse)
def twin_game_pgn(username: str, game_id: GameId, session: DbSession) -> str:
    player = _player_or_404(session, username)
    return svc.to_pgn(_game_or_404(session, player, game_id), player)


@router.post("/twin-games/{game_id}/analyze", status_code=202)
def analyze_twin_game(username: str, game_id: GameId, session: DbSession) -> dict:
    """Run Stockfish over the game in the background; poll GET for progress."""
    player = _player_or_404(session, username)
    game = _game_or_404(session, player, game_id)
    try:
        engine_svc.engine_command()
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    if settings.accounts and game.analysis_status in ("none", "error") and svc.waiting_for(session, player) >= svc.MAX_WAITING:
        raise HTTPException(429, f"Wait: {svc.MAX_WAITING} of your games are already in line for analysis.")
    svc.start_analysis(session, game)
    return svc.game_out(game)


@router.get("/second-chances")
def second_chances(username: str, session: DbSession, limit: Annotated[int, Query(ge=1, le=50)] = 12) -> list[dict]:
    """Positions from the player's own games, just before the mistake that cost them."""
    return svc.second_chances(session, _player_or_404(session, username), limit)
