"""After-game debriefs, opening pages, style comparisons, the arena, tournament folders and the coach's workspace."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import Player
from ..schemas import ArenaIn, ChosenOpening, FolderIn, HomeworkIn, NoteIn, StudentIn, WatchIn
from ..services import arena, coaching, debrief, folders, learning, opening_page, similar, watch
from ..services import chessprint as chessprint_svc
from ..services import twin_games as twin_games_svc
from ..services.importer import find_player

router = APIRouter(prefix="/players", tags=["extras"])
DbSession = Annotated[Session, Depends(get_session)]


def _player(session: Session, username: str) -> Player:
    p = find_player(session, username)
    if p is None:
        raise HTTPException(404, f"Player '{username}' not found")
    return p


def _found(x, what: str):
    if not x:
        raise HTTPException(404, f"{what} not found")
    return x


class _Bad:
    """Turns a ValueError from a service into a 422 with its message."""

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        if kind is not None and issubclass(kind, ValueError):
            raise HTTPException(422, str(exc)) from exc


# ------------------------------------------------------------------------------------------ debriefs
@router.get("/{username}/debriefs")
def get_debriefs(username: str, session: DbSession) -> dict:
    p = _player(session, username)
    return {"watching": p.watch, "can_watch": watch.available() and p.platform != "pgn", "desktop": watch.desktop(), "items": debrief.listing(session, p)}


@router.get("/{username}/debriefs/{game_id}")
def get_debrief(username: str, game_id: int, session: DbSession) -> dict:
    return _found(debrief.detail(session, _player(session, username), game_id), "Debrief")


@router.post("/{username}/debriefs/{game_id}/seen", status_code=204)
def see_debrief(username: str, game_id: int, session: DbSession) -> Response:
    _found(debrief.mark_seen(session, _player(session, username), game_id), "Debrief")
    return Response(status_code=204)


@router.put("/{username}/watch")
def set_watch(username: str, body: WatchIn, session: DbSession) -> dict:
    p = _player(session, username)
    if body.watch and p.platform == "pgn":
        raise HTTPException(422, "Uploaded games have no account to watch.")
    p.watch = body.watch
    session.commit()
    return {"watching": p.watch}


# ------------------------------------------------------------------------------------------ openings
@router.get("/{username}/opening-library")
def get_library(username: str, session: DbSession) -> dict:
    return opening_page.library(session, _player(session, username))


@router.get("/{username}/opening-page")
def get_opening(username: str, session: DbSession, name: str = "") -> dict:
    return _found(opening_page.page(session, _player(session, username), name), "Opening")


@router.put("/{username}/my-repertoire")
def put_repertoire(username: str, body: ChosenOpening, session: DbSession) -> dict:
    chosen = opening_page.choose(session, _player(session, username), body.name, body.chosen)
    if chosen is None:
        raise HTTPException(404, "Opening not found")
    return {"openings": chosen}


# ------------------------------------------------------------------------------------------ learning
@router.get("/{username}/learning")
def get_learning(username: str, session: DbSession) -> list[dict]:
    """For each kind of mistake practiced: recognized, applied in a new position, or demonstrated in real games."""
    return learning.stages(session, _player(session, username))


# ------------------------------------------------------------------------------------------ style comparisons
@router.get("/{username}/similar")
def get_similar(username: str, session: DbSession) -> dict:
    return similar.similar(session, _player(session, username))


@router.get("/{username}/compare")
def get_compare(username: str, session: DbSession, opponent: str = "") -> dict:
    me, other = _player(session, username), _player(session, opponent)
    if me.id == other.id:
        raise HTTPException(422, "Choose someone else to compare with.")
    return similar.compare(session, me, other)


@router.get("/{username}/chessprint/pair")
def get_pair(username: str, session: DbSession, region: str = "queen", versus: str = "half") -> dict:
    p = _player(session, username)
    with _Bad():
        return chessprint_svc.pair(session, p, region, versus)


# ------------------------------------------------------------------------------------------ arena
@router.get("/{username}/twin-boards")
def get_twin_boards(username: str, session: DbSession) -> list[dict]:
    """Finished games against twins with their moves, newest first, for small boards."""
    return twin_games_svc.boards(session, _player(session, username))


@router.get("/{username}/arena")
def get_arena(username: str, session: DbSession) -> list[dict]:
    return arena.listing(session, _player(session, username))


@router.post("/{username}/arena", status_code=201)
def post_arena(username: str, body: ArenaIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return arena.out(session, arena.create(session, p, body.name, body.handles, body.rounds, body.opening, body.format), full=True)


@router.get("/{username}/arena/{event_id}")
def get_event(username: str, event_id: int, session: DbSession) -> dict:
    return arena.out(session, _found(arena.get(session, _player(session, username), event_id), "Event"), full=True)


@router.get("/{username}/arena/{event_id}/evals")
def get_event_evals(username: str, event_id: int, session: DbSession, game: int = 0) -> list:
    """[centipawns, mate] for White after every move of one game."""
    e = _found(arena.get(session, _player(session, username), event_id), "Event")
    if not 0 <= game < len(e.data["games"]):
        raise HTTPException(404, "Game not found")
    return arena.evaluate(session, e, game)


@router.delete("/{username}/arena/{event_id}", status_code=204)
def delete_event(username: str, event_id: int, session: DbSession) -> Response:
    session.delete(_found(arena.get(session, _player(session, username), event_id), "Event"))
    session.commit()
    return Response(status_code=204)


# ------------------------------------------------------------------------------------------ tournament folders
@router.get("/{username}/folders")
def get_folders(username: str, session: DbSession) -> list[dict]:
    return folders.listing(session, _player(session, username))


@router.post("/{username}/folders", status_code=201)
def post_folder(username: str, body: FolderIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return folders.save(session, p, body.model_dump())


@router.put("/{username}/folders/{folder_id}")
def put_folder(username: str, folder_id: int, body: FolderIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return _found(folders.save(session, p, body.model_dump(), folder_id), "Folder")


@router.delete("/{username}/folders/{folder_id}", status_code=204)
def delete_folder(username: str, folder_id: int, session: DbSession) -> Response:
    session.delete(_found(folders.get(session, _player(session, username), folder_id), "Folder"))
    session.commit()
    return Response(status_code=204)


@router.get("/{username}/folders/{folder_id}/summary")
def get_folder_summary(username: str, folder_id: int, session: DbSession) -> dict:
    p = _player(session, username)
    return {"markdown": folders.summary(session, p, _found(folders.get(session, p, folder_id), "Folder"))}


# ------------------------------------------------------------------------------------------ coach's workspace
def _student(session: Session, username: str, student_id: int):
    return _found(coaching.get(session, _player(session, username), student_id), "Student")


@router.get("/{username}/homework")
def get_homework(username: str, session: DbSession) -> list[dict]:
    return coaching.my_homework(session, _player(session, username))


@router.get("/{username}/students")
def get_students(username: str, session: DbSession) -> list[dict]:
    return coaching.listing(session, _player(session, username))


@router.post("/{username}/students", status_code=201)
def post_student(username: str, body: StudentIn, session: DbSession) -> dict:
    p = _player(session, username)
    with _Bad():
        return coaching.detail(session, coaching.add(session, p, body.student))


@router.get("/{username}/students/{student_id}")
def get_student(username: str, student_id: int, session: DbSession) -> dict:
    return coaching.detail(session, _student(session, username, student_id))


@router.delete("/{username}/students/{student_id}", status_code=204)
def delete_student(username: str, student_id: int, session: DbSession) -> Response:
    session.delete(_student(session, username, student_id))
    session.commit()
    return Response(status_code=204)


@router.post("/{username}/students/{student_id}/homework", status_code=201)
def post_homework(username: str, student_id: int, body: HomeworkIn, session: DbSession) -> dict:
    s = _student(session, username, student_id)
    with _Bad():
        coaching.assign(session, s, body.concept, body.count, body.due)
    return coaching.detail(session, s)


@router.post("/{username}/students/{student_id}/notes", status_code=201)
def post_note(username: str, student_id: int, body: NoteIn, session: DbSession) -> dict:
    s = _student(session, username, student_id)
    with _Bad():
        coaching.note(session, s, body.text, body.game_id, body.ply)
    return coaching.detail(session, s)


@router.delete("/{username}/students/{student_id}/homework/{item_id}", status_code=204)
def delete_homework(username: str, student_id: int, item_id: int, session: DbSession) -> Response:
    _found(coaching.remove(session, _student(session, username, student_id), "homework", item_id), "Homework")
    return Response(status_code=204)


@router.delete("/{username}/students/{student_id}/notes/{item_id}", status_code=204)
def delete_note(username: str, student_id: int, item_id: int, session: DbSession) -> Response:
    _found(coaching.remove(session, _student(session, username, student_id), "notes", item_id), "Note")
    return Response(status_code=204)
