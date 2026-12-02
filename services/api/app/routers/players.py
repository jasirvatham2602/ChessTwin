import hashlib
import threading
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session, session_for
from ..models import Game, Insight, Player, TwinModel
from ..schemas import (
    AnalyzeRequest,
    DrillAttemptIn,
    DrillOut,
    GameDetailOut,
    GameOut,
    GamesPage,
    ImportRequest,
    InsightOut,
    OpeningRow,
    PgnImportOut,
    PgnUpload,
    PlayerOut,
    ProfileOut,
    StudyPlanOut,
    SummaryOut,
    TreeOut,
    TwinMoveIn,
    ValidationOut,
)
from ..services import backup
from ..services import engine as engine_svc
from ..services import insights as insights_svc
from ..services import peer as peer_svc
from ..services import prep as prep_svc
from ..services import repertoire as repertoire_svc
from ..services import stats
from ..services import study as study_svc
from ..services import style as style_svc
from ..services import think as think_svc
from ..services import twin as twin_svc
from ..services import validation as validation_svc
from ..services.handles import parse_handle
from ..services.importer import (
    find_player,
    get_or_create_player,
    import_pgn_text,
    run_import,
)
from ..services.lichess import SPEEDS

router = APIRouter(prefix="/players", tags=["players"])

DbSession = Annotated[Session, Depends(get_session)]


def _player_or_404(session: Session, username: str) -> Player:
    player = find_player(session, username)
    if player is None:
        raise HTTPException(404, f"No data for '{username}'. Start an import first.")
    return player


def check_room(session: Session, handle: str) -> None:
    """With accounts on, limits on what one account can store and run at once."""
    if not settings.accounts:
        return
    owner = session.info.get("user_id")
    mine = list(session.scalars(select(Player).where(Player.user_id == owner)))
    existing = find_player(session, handle)
    if existing is None and len(mine) >= settings.max_players_per_user:
        raise HTTPException(422, f"You have {len(mine)} players, the most an account can hold. Delete one first.")
    running = session.scalar(select(func.count(Player.id)).where((Player.import_status == "running") | (Player.analysis_status == "running")))
    if running >= settings.max_running_jobs:
        raise HTTPException(429, "The server is busy with other imports. Try again in a minute.")
    if session.scalar(select(func.count(Game.id))) >= settings.max_total_games:
        raise HTTPException(503, "This server's storage is full.")
    if session.scalar(select(func.count(Game.id)).join(Player).where(Player.user_id == owner)) >= settings.max_games_per_user:
        raise HTTPException(422, f"Your account holds {settings.max_games_per_user:,} games, the most it can. Delete a player first.")
    busy = [p for p in mine if p.id != (existing.id if existing else None) and "running" in (p.import_status, p.analysis_status)]
    if busy:
        raise HTTPException(429, f"Wait until {busy[0].display_name} is finished: one import or analysis at a time.")


def _filters(
    color: Annotated[str | None, Query(pattern="^(white|black)$")] = None,
    speed: Annotated[list[str] | None, Query()] = None,
    rated_only: bool = False,
    days: Annotated[int | None, Query(ge=1, le=3650, description="only games from the last N days")] = None,
) -> stats.Filters:
    since = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=days) if days else None
    return stats.Filters(color=color, speeds=speed or [], rated_only=rated_only, since=since)


FilterDep = Annotated[stats.Filters, Depends(_filters)]


# Profile and validation take seconds to compute and only change when the findings are rebuilt
# (after an import or engine analysis), so keep the latest result per player.
_CACHE: dict[tuple[int, str], tuple[tuple, object]] = {}
_CACHE_LOCKS: dict[tuple[int, str], threading.Lock] = defaultdict(threading.Lock)
_pgn_lock = threading.Lock()  # one upload at a time: parsing and storing a big one takes a while


def _cached(session: Session, player: Player, kind: str, compute):
    stamp = tuple(
        session.execute(
            select(func.max(Insight.computed_at), func.count(Insight.id)).where(Insight.player_id == player.id)
        ).one()
    ) + (session.scalar(select(func.count(Game.id)).where(Game.player_id == player.id)),)
    hit = _CACHE.get((player.id, kind))
    if hit and hit[0] == stamp:
        return hit[1]
    session.commit()  # don't hold a database connection while waiting
    with _CACHE_LOCKS[(player.id, kind)]:  # several requests for the same thing: compute it once
        hit = _CACHE.get((player.id, kind))
        if hit and hit[0] == stamp:
            return hit[1]
        result = compute()
        _CACHE[(player.id, kind)] = (stamp, result)
        return result


def _player_out(session: Session, player: Player) -> PlayerOut:
    out = PlayerOut.model_validate(player)
    out.games_stored = session.scalar(select(func.count()).select_from(Game).where(Game.player_id == player.id)) or 0
    out.games_without_evals = (
        session.scalar(
            select(func.count()).select_from(Game).where(Game.player_id == player.id, Game.has_evals.is_(False))
        )
        or 0
    )
    try:
        engine_svc.engine_command()
        out.engine_available = True
    except engine_svc.EngineUnavailable:
        out.engine_available = False
    return out


@router.get("", response_model=list[PlayerOut])
def list_players(session: DbSession):
    """Your players (with accounts on), or every player on this server."""
    owner = session.info.get("user_id")
    return [_player_out(session, p) for p in session.scalars(select(Player).where(Player.user_id == owner).order_by(Player.display_name))]


@router.get("/-/twins")
def list_twins(session: DbSession) -> list[dict]:
    """The trained Chess twins of your players (or, without accounts, of every player on this server)."""
    from ..services.handles import make_handle

    rows = session.execute(
        select(Player, TwinModel)
        .join(TwinModel, TwinModel.player_id == Player.id)
        .where(Player.user_id == session.info.get("user_id"))
        .order_by(Player.display_name)
    ).all()
    return [
        {
            "handle": make_handle(p.platform, p.username),
            "name": p.display_name or p.username,
            "platform": p.platform,
            "rating": t.rating,
            "games": t.games,
            "twin_top1_pct": (t.metrics or {}).get("twin_top1_pct"),
            "trained_at": t.trained_at.isoformat(),
        }
        for p, t in rows
    ]


@router.post("/{username}/import", response_model=PlayerOut, status_code=202)
def start_import(
    username: str, body: ImportRequest, background: BackgroundTasks, session: DbSession, force: bool = False
):
    """Start (or refresh) an import. Only games newer than the last import are fetched.

    `force=true` restarts an import that looks stuck (e.g. the server restarted mid-import).
    """
    platform, _ = parse_handle(username)
    if platform == "pgn":
        raise HTTPException(422, "Uploaded-PGN players can't be imported from a site; upload more PGN instead.")
    bad = [p for p in body.perf_types if p not in SPEEDS]
    if bad:
        raise HTTPException(422, f"Unknown perf types: {bad}")
    check_room(session, username)
    max_games = body.max_games
    if settings.accounts:
        max_games = max(1, min(max_games or settings.default_max_games, settings.max_games_per_import))
        force = False  # unfinished imports are marked when the server starts, so none can be stuck
    player = get_or_create_player(session, username)
    if player.import_status == "running" and not force:
        return _player_out(session, player)
    player.import_status = "running"
    session.commit()
    background.add_task(run_import, session_for(player.user_id), player.handle, max_games, body.perf_types or None, None, True)
    return _player_out(session, player)


@router.post("/{username}/pgn", response_model=PgnImportOut)
def upload_pgn(username: str, body: PgnUpload, session: DbSession):
    """Import games from PGN text. `username` is the player's name as it appears in the PGN headers."""
    limit = settings.max_pgn_bytes if settings.accounts else 20_000_000
    if len(body.pgn) > limit:
        raise HTTPException(413, f"PGN too large ({limit // 1_000_000} MB max per upload)")
    check_room(session, username)
    if not _pgn_lock.acquire(blocking=False):
        raise HTTPException(429, "Someone else is uploading. Try again in a moment.")
    try:
        player, stored, skipped = import_pgn_text(session, username, body.pgn)
    finally:
        _pgn_lock.release()
    if stored == 0 and skipped == 0:
        raise HTTPException(422, "No games found in that PGN.")
    if stored and twin_svc.policy_available():
        twin_svc.enqueue(player.id)
    return PgnImportOut(player=_player_out(session, player), stored=stored, skipped=skipped)


@router.post("/{username}/analyze", response_model=PlayerOut, status_code=202)
def start_analysis(username: str, body: AnalyzeRequest, background: BackgroundTasks, session: DbSession):
    """Run Stockfish over games that have no engine analysis yet (newest first)."""
    player = _player_or_404(session, username)
    try:
        engine_svc.engine_command()
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    check_room(session, username)
    max_games = max(1, min(body.max_games, 2000))
    if settings.accounts:
        max_games = min(max_games, settings.max_games_per_analysis)
        others = select(func.count(Player.id)).where(Player.analysis_status == "running", Player.id != player.id)
        if session.scalar(others):
            raise HTTPException(429, "The engine is analyzing someone else's games. Try again in a few minutes.")
    if player.analysis_status != "running":
        player.analysis_status = "running"
        session.commit()
        background.add_task(engine_svc.run_analysis, session_for(player.user_id), player.handle, max_games)
    return _player_out(session, player)


@router.get("/{username}", response_model=PlayerOut)
def get_player(username: str, session: DbSession):
    return _player_out(session, _player_or_404(session, username))


@router.get("/{username}/summary", response_model=SummaryOut)
def get_summary(username: str, session: DbSession, f: FilterDep):
    player = _player_or_404(session, username)
    return stats.summary(session, player.id, f)


@router.get("/{username}/openings", response_model=list[OpeningRow])
def get_openings(
    username: str,
    session: DbSession,
    f: FilterDep,
    group_by: Annotated[str, Query(pattern="^(family|variation)$")] = "family",
    min_games: int = 1,
):
    player = _player_or_404(session, username)
    return stats.openings(session, player.id, f, group_by=group_by, min_games=min_games)


@router.get("/{username}/tree", response_model=TreeOut)
def get_tree(username: str, session: DbSession, f: FilterDep, fen: str | None = None):
    """Children of a position in the player's games. `fen` = EPD/FEN of the position (default: start)."""
    player = _player_or_404(session, username)
    if fen:
        fen = " ".join(fen.split()[:4])  # accept full FEN; drop move counters
    return stats.tree_children(session, player.id, f, fen)


def _game_out(g: Game, model=GameOut):
    out = model.model_validate(g)
    out.url = g.url
    out.lichess_url = g.url or ""
    return out


@router.get("/{username}/games", response_model=GamesPage)
def list_games(
    username: str,
    session: DbSession,
    f: FilterDep,
    opening: str | None = None,
    eco: str | None = None,
    result: Annotated[str | None, Query(pattern="^(win|draw|loss)$")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    player = _player_or_404(session, username)
    q = stats.filtered_games(player.id, f)
    if opening:
        q = q.where(Game.opening_name.ilike(f"%{opening}%"))
    if eco:
        q = q.where(Game.eco == eco.upper())
    if result:
        q = q.where(Game.result == result)
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = session.scalars(q.order_by(Game.played_at.desc()).limit(limit).offset(offset))
    return GamesPage(total=total, items=[_game_out(g) for g in items])


@router.get("/{username}/games/{game_id}", response_model=GameDetailOut)
def get_game(username: str, game_id: int, session: DbSession):
    player = _player_or_404(session, username)
    game = session.get(Game, game_id)
    if game is None or game.player_id != player.id:
        raise HTTPException(404, "Game not found")
    out = _game_out(game, GameDetailOut)
    names = peer_svc.cluster_names()
    for mo, m in zip(out.moves, game.moves, strict=True):
        mo.position_type = names.get(m.position_cluster) if m.position_cluster is not None else None
    return out


@router.get("/{username}/timeline")
def get_timeline(username: str, session: DbSession, f: FilterDep, window: Annotated[int, Query(ge=1, le=12)] = 3) -> list[dict]:
    """Month-by-month score vs. the rating expectation, with a trailing average for charts."""
    return stats.timeline(session, _player_or_404(session, username).id, f, window)


@router.get("/{username}/profile", response_model=ProfileOut)
def get_profile(username: str, session: DbSession):
    """Strengths and weaknesses by kind of position, plus opening findings, each with its evidence."""
    player = _player_or_404(session, username)
    return _cached(session, player, "profile", lambda: insights_svc.profile(session, player))


@router.get("/{username}/insights", response_model=list[InsightOut])
def list_insights(username: str, session: DbSession, kind: str | None = None, dimension: str | None = None):
    rows = insights_svc.get_insights(session, _player_or_404(session, username))
    return [r for r in rows if (kind is None or r.kind == kind) and (dimension is None or r.dimension == dimension)]


@router.get("/{username}/validation", response_model=ValidationOut)
def get_validation(username: str, session: DbSession):
    """Re-check findings from the player's older games on their newest games (held out)."""
    player = _player_or_404(session, username)
    return _cached(session, player, "validation", lambda: validation_svc.validate(session, player))


@router.delete("/{username}", status_code=204)
def delete_player(username: str, session: DbSession):
    """Delete everything stored for this player: games, moves, findings (privacy / data deletion)."""
    player = _player_or_404(session, username)
    session.delete(player)
    session.commit()
    backup.after_delete()  # and from the backups


@router.get("/{username}/study", response_model=StudyPlanOut)
def get_study_plan(username: str, session: DbSession):
    """What to keep, review and train, built from the verified findings."""
    return study_svc.study_plan(session, _player_or_404(session, username))


@router.get("/{username}/drills", response_model=list[DrillOut])
def get_drills(
    username: str,
    session: DbSession,
    dimension: str | None = None,
    value: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """The player's own costly moves where the engine's better move is known, costliest first."""
    return study_svc.drills(session, _player_or_404(session, username), dimension, value, limit)


@router.get("/{username}/prep")
def get_prep(username: str, opponent: str, session: DbSession) -> dict:
    """Prepare for `opponent` (a handle that has been imported): their openings against each of
    your colors, your record there, the expected line, and their weak kinds of positions."""
    me = _player_or_404(session, username)
    opp = find_player(session, opponent)
    if opp is None:
        raise HTTPException(404, f"No games imported for opponent '{opponent}'. Import them first.")
    if opp.id == me.id:
        raise HTTPException(422, "Pick a different player as the opponent.")
    return prep_svc.prepare(session, me, opp)


@router.get("/{username}/repertoire")
def get_repertoire(
    username: str, session: DbSession, recent: Annotated[int, Query(ge=5, le=200)] = repertoire_svc.DEFAULT_RECENT
) -> dict:
    """Check the latest `recent` games against the usual moves learned from the older games."""
    return repertoire_svc.check(session, _player_or_404(session, username), recent)


def _twin_row(session: Session, player: Player) -> TwinModel | None:
    return session.scalar(select(TwinModel).where(TwinModel.player_id == player.id))


def _twin_out(row: TwinModel | None) -> dict | None:
    if row is None:
        return None
    return {
        "trained_at": row.trained_at.isoformat(),
        "base_model": row.base_model,
        "games": row.games,
        "positions": row.positions,
        "rating": row.rating,
        **row.metrics,
    }


@router.get("/{username}/twin")
def get_twin(username: str, session: DbSession) -> dict:
    """The player's Chess twin (if trained) and training status."""
    player = _player_or_404(session, username)
    return {"available": twin_svc.policy_available(), "status": twin_svc.status(player), "model": _twin_out(_twin_row(session, player))}


@router.post("/{username}/twin/train", status_code=202)
def train_twin(username: str, session: DbSession) -> dict:
    """Fine-tune the player's twin on their moves (runs in the background; poll GET /twin)."""
    player = _player_or_404(session, username)
    if not twin_svc.policy_available():
        raise HTTPException(503, "The Chess twin needs the base move-prediction network (CHESSAPP_POLICY_PATH) and onnxruntime.")
    if twin_svc.status(player).get("state") == "running":
        return {"status": twin_svc.status(player)}
    if settings.accounts:
        mine = session.scalars(select(Player).where(Player.user_id == player.user_id))
        if any(twin_svc.status(p).get("state") == "running" for p in mine):
            raise HTTPException(429, "Wait until your other twin is trained.")
    twin_svc.enqueue(player.id)
    return {"status": twin_svc.status(player)}


@router.get("/{username}/style")
def get_style(username: str, session: DbSession) -> dict:
    """Playing-style facts, improvement plan and a written report."""
    player = _player_or_404(session, username)
    row = _twin_row(session, player)
    return _cached(session, player, f"style:{row.trained_at.isoformat() if row else ''}", lambda: style_svc.report(session, player, _twin_out(row)))


def _twin_or_generic(session: Session, player: Player) -> tuple[TwinModel | None, int]:
    if not twin_svc.policy_available():
        raise HTTPException(503, "The Chess twin needs the base move-prediction network (CHESSAPP_POLICY_PATH) and onnxruntime.")
    row = _twin_row(session, player)
    return row, row.rating if row else twin_svc.player_rating(session, player)


@router.get("/{username}/twin/forecast")
def twin_forecast(username: str, opponent: str, session: DbSession) -> dict:
    """Simulate the opening between your twin and your opponent's twin, for each color you could have."""
    me = _player_or_404(session, username)
    opp = find_player(session, opponent)
    if opp is None:
        raise HTTPException(404, f"No data for '{opponent}'. Import their games first.")
    if not twin_svc.policy_available():
        raise HTTPException(503, "The Chess twin needs the base move-prediction network (CHESSAPP_POLICY_PATH) and onnxruntime.")
    mine, theirs = _twin_row(session, me), _twin_row(session, opp)
    missing = [who for who, row in (("you", mine), ("opponent", theirs)) if row is None]
    if missing:
        return {"ready": False, "missing": missing}
    out = {"ready": True, "you": me.display_name, "opponent": opp.display_name}
    for color in ("white", "black"):
        history = {r["name"]: r["stats"] for r in stats.openings(session, me.id, stats.Filters(color=color), group_by="family")}
        lines = twin_svc.forecast(mine, theirs, color)
        for line in lines:
            st = history.get(line["family"])
            line["your_games"] = st.games if st else 0
            line["your_score_pct"] = st.score_pct if st else None
            line["your_delta_pct"] = st.delta_pct if st else None
        out[f"as_{color}"] = lines
    return out


@router.post("/{username}/twin/predict")
def twin_predict(username: str, body: TwinMoveIn, session: DbSession) -> dict:
    """What would this player play here? Twin and generic probabilities for every legal move."""
    row, rating = _twin_or_generic(session, _player_or_404(session, username))
    try:
        return {"trained": row is not None, **twin_svc.predict(row, body.fen, rating)}
    except ValueError as exc:
        raise HTTPException(422, f"Invalid position: {exc}") from exc


@router.post("/{username}/twin/move")
def twin_move(username: str, body: TwinMoveIn, session: DbSession) -> dict:
    """The twin's move in a position, sampled the way the player chooses moves, and how long it thinks about it."""
    player = _player_or_404(session, username)
    row, rating = _twin_or_generic(session, player)
    if body.generic:
        row, rating = None, body.rating or rating
    try:
        # The same game and position always get the same answer, so asking again can't fish for a better one.
        seed = int.from_bytes(hashlib.sha256(f"{player.id}|{body.seed}|{body.fen}".encode()).digest()[:8]) if body.seed else None
        out = twin_svc.choose(row, body.fen, rating, body.temperature, seed, clock_ms=body.clock_ms)
        think = think_svc.think_ms(
            None if body.generic else think_svc.habits(session, player),
            body.fen,
            body.clock_ms,
            body.initial_s,
            body.increment_s,
            body.ply,
        )
        return {"trained": row is not None, **out, "think_ms": think}
    except ValueError as exc:
        raise HTTPException(422, f"Invalid position: {exc}") from exc


@router.post("/{username}/drills/attempt")
def post_drill_attempt(username: str, body: DrillAttemptIn, session: DbSession) -> dict:
    """Record one try at a drill; returns when it comes back for review."""
    player = _player_or_404(session, username)
    game = session.get(Game, body.game_id)
    if game is None or game.player_id != player.id:
        raise HTTPException(404, "Game not found")
    return study_svc.record_attempt(session, player, body.game_id, body.ply, body.correct)
