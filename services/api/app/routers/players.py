import hashlib
import threading
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

import chess
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_session, session_for
from ..models import Game, Insight, Player, TwinModel
from ..schemas import (
    AnalyzeRequest,
    CheckMoveIn,
    EndgameMoveIn,
    ExploreIn,
    GoalIn,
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
    PracticeReview,
    PlayerOut,
    PredictIn,
    SessionItem,
    SparReportIn,
    SpeedsIn,
    TwinSpeedIn,
    VersionIn,
    ProfileOut,
    StudyPlanOut,
    SummaryOut,
    TreeOut,
    TwinMoveIn,
    ValidationOut,
)
from ..services import backup, calm
from ..services import engine as engine_svc
from ..services import insights as insights_svc
from ..services import endgames as endgames_svc
from ..services import goals as goals_svc
from ..services import look as look_svc
from ..services import mistakes as mistakes_svc
from ..services import peer as peer_svc
from ..services import predict as predict_svc
from ..services import search as search_svc
from ..services import versions as versions_svc
from ..services import prep as prep_svc
from ..services import repertoire as repertoire_svc
from ..services import stats
from ..services import study as study_svc
from ..services import style as style_svc
from ..services import think as think_svc
from ..services import today as today_svc
from ..services import twin as twin_svc
from ..services import validation as validation_svc
from ..services.handles import parse_handle
from ..services.importer import (
    choose_speeds,
    find_player,
    get_or_create_player,
    import_pgn_text,
    run_import,
)
from ..services.lichess import SPEEDS
from ..services.pgn_convert import speed_from_time_control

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
    out.games_by_speed = dict(session.execute(select(Game.speed, func.count()).where(Game.player_id == player.id).group_by(Game.speed)).all())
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
            "ratings": {k: v["rating"] for k, v in ((t.metrics or {}).get("speeds") or {}).items()},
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
    if settings.offline_imports:
        raise HTTPException(503, "Online imports are paused in this local preview. Open a saved player or paste a PGN.")
    platform, _ = parse_handle(username)
    if platform == "pgn":
        raise HTTPException(422, "Uploaded-PGN players can't be imported from a site; upload more PGN instead.")
    bad = [p for p in body.perf_types or [] if p not in SPEEDS]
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
    if body.perf_types is not None and not body.older:
        choose_speeds(player, body.perf_types)
    player.import_status = "running"
    session.commit()
    background.add_task(run_import, session_for(player.user_id), player.handle, max_games, body.perf_types or player.speeds or None, None, True, body.older)
    return _player_out(session, player)


@router.put("/{username}/speeds", response_model=PlayerOut)
def set_speeds(username: str, body: SpeedsIn, background: BackgroundTasks, session: DbSession):
    """Use only games at these speeds: stored games at other speeds are removed, and later syncs skip them."""
    player = _player_or_404(session, username)
    if "running" in (player.import_status, player.analysis_status) or twin_svc.status(player)["state"] == "running":
        raise HTTPException(409, "Your games are being worked on. Try again when that finishes.")
    choose_speeds(player, body.speeds)
    keep = set(body.speeds)
    if not session.scalar(select(func.count()).select_from(Game).where(Game.player_id == player.id, Game.speed.in_(keep))):
        session.rollback()
        raise HTTPException(422, "You have no games at that speed yet. Import some first.")
    session.execute(delete(Game).where(Game.player_id == player.id, Game.speed.not_in(keep)))
    session.commit()
    insights_svc.rebuild_insights(session, player)
    session.commit()
    if twin_svc.policy_available():
        twin_svc.enqueue(player.id)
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
    q: Annotated[str | None, Query(max_length=200, description="Plain words, like 'games I lost with a closed center'")] = None,
    mistake: Annotated[str | None, Query(max_length=20)] = None,
    structure: Annotated[str | None, Query(pattern="^(closed|open|semi_open|opposite_castling)$")] = None,
    castling: Annotated[str | None, Query(pattern="^(opposite|same|short|long|none)$")] = None,
    ended: Annotated[str | None, Query(pattern="^(opening|middlegame|endgame)$")] = None,
    material: Annotated[str | None, Query(pattern="^(exchange_down|exchange_up|queen_for|up_piece|down_piece|imbalance)$")] = None,
    opp_min: Annotated[int | None, Query(ge=0, le=4000)] = None,
    opp_max: Annotated[int | None, Query(ge=0, le=4000)] = None,
    since: date | None = None,
    until: Annotated[date | None, Query(description="the last day to include")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    player = _player_or_404(session, username)
    words, understood, ignored = q, [], []
    q = stats.filtered_games(player.id, f)
    if words and words.strip():
        wanted = search_svc.parse(session, player, words)
        q, understood, ignored = search_svc.apply(session, player, q, wanted), wanted.labels, wanted.ignored
    start = datetime.combine(since, datetime.min.time()) if since else None
    end = datetime.combine(until, datetime.min.time()) + timedelta(days=1) if until and until < date.max else None
    q = search_svc.apply(session, player, q, search_svc.Wanted(mistake=mistake, structure=structure, castling=castling, ended=ended, material=material, opp_min=opp_min, opp_max=opp_max, since=start, until=end))
    if opening:
        q = q.where(Game.opening_name.ilike(f"%{opening}%"))
    if eco:
        q = q.where(Game.eco == eco.upper())
    if result:
        q = q.where(Game.result == result)
    total = session.scalar(select(func.count()).select_from(q.subquery())) or 0
    items = session.scalars(q.order_by(Game.played_at.desc()).limit(limit).offset(offset))
    return GamesPage(total=total, items=[_game_out(g) for g in items], understood=understood, ignored=ignored)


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


@router.delete("/{username}/twin", status_code=204)
def delete_twin(username: str, session: DbSession) -> Response:
    """Forget the trained twin. The games stay, and it can be trained again."""
    player = _player_or_404(session, username)
    if twin_svc.status(player).get("state") == "running":
        raise HTTPException(409, "Your twin is being trained. Delete it when that finishes.")
    row = _twin_row(session, player)
    if row is None:
        raise HTTPException(404, "Twin not found")
    session.delete(row)
    session.commit()
    return Response(status_code=204)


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


@router.put("/{username}/twin/speed")
def set_twin_speed(username: str, body: TwinSpeedIn, session: DbSession) -> dict:
    """Which of the player's speeds the twin stands for: its rating, style and the players they're compared with."""
    player = _player_or_404(session, username)
    row = _twin_row(session, player)
    if row is None:
        raise HTTPException(404, "Train your twin first.")
    try:
        twin_svc.set_speed(session, row, body.speed)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"model": _twin_out(row)}


@router.get("/{username}/style")
def get_style(username: str, session: DbSession) -> dict:
    """Playing-style facts, improvement plan and a written report."""
    player = _player_or_404(session, username)
    row = _twin_row(session, player)
    return _cached(session, player, f"style:{row.trained_at.isoformat() + str(row.rating) if row else ''}", lambda: style_svc.report(session, player, _twin_out(row)))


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
    if row is not None and body.speed:
        row = twin_svc.at_speed(row, body.speed)
        rating = row.rating
    try:
        return {"trained": row is not None, **twin_svc.predict(row, body.fen, rating)}
    except ValueError as exc:
        raise HTTPException(422, f"Invalid position: {exc}") from exc


def _aim(session: Session, player: Player, mode: str, focus: str | None = None) -> dict | None:
    from ..services import spar

    return spar.chosen_aim(session, player, focus) if mode == "anti" else None


def _custom(model: TwinModel, body: TwinMoveIn) -> TwinModel:
    from ..services import spar

    c = body.custom.model_dump() if body.custom else {}
    return spar.custom_model(model, {k: v for k, v in c.items() if k != "rating"}, c.get("rating", 0))


@router.post("/{username}/twin/move")
def twin_move(username: str, body: TwinMoveIn, session: DbSession) -> dict:
    """The twin's move in a position, sampled the way the player chooses moves, and how long it thinks about it."""
    with calm.playing():
        return _twin_move(session, _player_or_404(session, username), body)


@router.post("/{username}/twin/ready", status_code=204)
def twin_ready(username: str, session: DbSession, mode: str = "like") -> Response:
    """Loads what this twin's first move needs, while the player is still looking at the board."""
    player = _player_or_404(session, username)
    with calm.playing():
        row, rating = _twin_or_generic(session, player)
        think_svc.habits(session, player)
        if twin_svc.policy_available():
            twin_svc.predict(row, chess.STARTING_FEN, rating)
            if mode == "past":
                from ..services import spar

                try:
                    spar.past(session, player)
                except ValueError:
                    pass  # said when the game asks for a move
    return Response(status_code=204)


def _twin_move(session: Session, player: Player, body: TwinMoveIn) -> dict:
    row, rating = _twin_or_generic(session, player)
    if row is not None and body.initial_s is not None:  # a timed game: how they play with that much time
        row = twin_svc.at_speed(row, speed_from_time_control(f"{int(body.initial_s)}+{int(body.increment_s or 0)}"))
        rating = row.rating
    if body.generic:
        row, rating = None, body.rating or rating
    try:
        # The same game and position always get the same answer, so asking again can't fish for a better one.
        seed = int.from_bytes(hashlib.sha256(f"{player.id}|{body.seed}|{body.fen}".encode()).digest()[:8]) if body.seed else None
        if body.mode == "custom" and not body.generic:
            if row is None:
                raise ValueError("Train this player's twin before starting a match.")
            made = _custom(row, body)
            out = twin_svc.choose(made, body.fen, made.rating, body.temperature, seed, clock_ms=body.clock_ms)
        elif body.mode in ("anti", "future", "past") and not body.generic:
            from ..services import spar
            if body.mode == "past":
                old = spar.past(session, player)
                out = twin_svc.choose(old, body.fen, old.rating, body.temperature, seed, clock_ms=body.clock_ms)
            elif row is None:
                raise ValueError("Train this player's twin before starting a match.")
            else:
                out = spar.challenge(row, body.fen, body.mode == "anti", _aim(session, player, body.mode), seed)
        else:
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


@router.get("/{username}/mistakes")
def get_mistakes(username: str, session: DbSession) -> dict:
    """The mistake library: the player's costly moves by the idea behind them, compared with their opponents'."""
    return mistakes_svc.library(session, _player_or_404(session, username))


@router.post("/{username}/check-move")
def check_move(username: str, body: CheckMoveIn, session: DbSession) -> dict:
    """How good is this move? The engine's verdict and its best line."""
    _player_or_404(session, username)
    session.commit()  # no open connection while the engine thinks
    try:
        return look_svc.check(body.fen, body.move)
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, f"Invalid position or move: {exc}") from exc


@router.post("/{username}/explore")
def explore(username: str, body: ExploreIn, session: DbSession) -> dict:
    """Any position: its evaluation, the engine's top moves with theirs, and how the move from the game compares."""
    _player_or_404(session, username)
    session.commit()  # no open connection while the engine thinks
    try:
        return look_svc.explore(body.fen, body.played)
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, f"Invalid position or move: {exc}") from exc


@router.get("/{username}/predict")
def get_predict(username: str, session: DbSession, limit: Annotated[int, Query(ge=1, le=20)] = 5) -> dict:
    """Predict Yourself: positions from the player's games (without what was played), and their record so far."""
    return predict_svc.session_for_player(session, _player_or_404(session, username), limit)


@router.post("/{username}/predict")
def post_predict(username: str, body: PredictIn, session: DbSession) -> dict:
    """Answer one position: returns the original move, the twin's, the engine's, and what it says about the player."""
    try:
        return predict_svc.answer(session, _player_or_404(session, username), body.game_id, body.ply, body.today, body.original, body.twin)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, f"Invalid move: {exc}") from exc


@router.get("/{username}/chessprint")
def chessprint(
    username: str, session: DbSession, versus: Annotated[str, Query(pattern=r"^(half|1m|3m|6m|12m|peak|20\d\d-\d\d-\d\d)$")] = "half"
) -> dict:
    """Style compared with players at the same rating, what the player does best, and what has changed since `versus`.
    While games are being measured for the first time: {"state": "building", "done", "total"}; ask again."""
    from ..services.chessprint import report

    try:
        return report(session, _player_or_404(session, username), versus)
    except ValueError as exc:
        raise HTTPException(422, f"Invalid date: {exc}") from exc


@router.get("/{username}/today")
def get_today(username: str, session: DbSession, tz: Annotated[int, Query(ge=-840, le=840, description="Minutes to add to UTC for local time")] = 0) -> dict:
    """The daily page: the practice streak and up to three things worth knowing."""
    return today_svc.today(session, _player_or_404(session, username), tz)


@router.post("/{username}/spar/{variant}")
def practice_variant(username: str, variant: str, body: TwinMoveIn, session: DbSession):
    from ..services import spar
    player = _player_or_404(session, username)
    model, rating = _twin_or_generic(session, player)
    try:
        if variant == "past" and body.version:
            old = spar.version_model(session, player, body.version)
            return {**twin_svc.choose(old, body.fen, old.rating), "history": {**old.metrics, "rating": old.rating, "games": old.games}}
        if variant == "past":
            old = spar.past(session, player)
            return {**twin_svc.choose(old, body.fen, old.rating),
                    "history": {**old.metrics, "rating": old.rating, "games": old.games}}
        if model is None:
            raise ValueError("Train this player's twin before starting a match.")
        if variant == "anti":
            targets = _aim(session, player, variant, body.focus)
            return {**spar.challenge(model, body.fen, True, targets, level=body.level), "aim_keys": sorted(v for d in targets.values() for v in d)}
        if variant == "future":
            return spar.improved(model, body.fen, body.focus or "everything")
        if variant == "custom":
            made = _custom(model, body)
            return {**twin_svc.choose(made, body.fen, made.rating), "target": made.rating}
        if variant == "mirror":
            return twin_svc.choose(model, body.fen, rating)
        raise ValueError("Unknown opponent")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{username}/practice-review")
def practice_review(username: str, body: PracticeReview, session: DbSession):
    from ..services import spar
    model, _ = _twin_or_generic(session, _player_or_404(session, username))
    if model is None:
        raise HTTPException(422, "Train your twin for a personalized review.")
    try:
        return spar.review(model, body.moves, body.offset, body.black)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/{username}/spar-report")
def spar_report(username: str, body: SparReportIn, session: DbSession) -> dict:
    """After a practice game: how accurate it was, the costliest moves, how the aimed-at positions went, and what the
    chosen past self would have done differently."""
    from ..services import spar_report as svc

    player = _player_or_404(session, username)
    try:
        return svc.report(session, player, body.moves, body.offset, body.black, body.version, body.aim)
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{username}/twin/versions")
def list_versions(username: str, session: DbSession) -> dict:
    """Saved twins, newest first, and the periods a new one can be made from."""
    return versions_svc.overview(session, _player_or_404(session, username))


@router.post("/{username}/twin/versions", status_code=201)
def make_version(username: str, body: VersionIn, session: DbSession) -> dict:
    """Keep a copy of the current twin, or learn a separate one from the games of a period (takes a moment)."""
    player = _player_or_404(session, username)
    if not twin_svc.policy_available():
        raise HTTPException(503, "The Chess twin needs the base move-prediction network (CHESSAPP_POLICY_PATH) and onnxruntime.")
    try:
        return versions_svc.make(session, player, body.kind, body.name, body.start, body.end)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{username}/twin/versions/{version_id}", status_code=204)
def delete_version(username: str, version_id: int, session: DbSession) -> None:
    if not versions_svc.delete(session, _player_or_404(session, username), version_id):
        raise HTTPException(404, "Version not found")


@router.get("/{username}/session", response_model=list[SessionItem])
def get_session_items(username: str, session: DbSession, limit: Annotated[int, Query(ge=1, le=40)] = 12):
    """A balanced practice session: due reviews first, then tactics, positional play, openings and endgames in turn."""
    return study_svc.balanced(session, _player_or_404(session, username), limit)


@router.get("/{username}/week")
def get_week(username: str, session: DbSession, tz: Annotated[int, Query(ge=-840, le=840)] = 0) -> dict:
    """The last seven days next to the seven before: games, quality and practice."""
    return today_svc.week(session, _player_or_404(session, username), tz)


@router.get("/{username}/endgames")
def get_endgames(username: str, session: DbSession) -> dict:
    """Endgame lessons, and endgames from the player's own games that should have gone better."""
    return endgames_svc.catalog(session, _player_or_404(session, username))


@router.post("/{username}/endgames/move")
def endgame_move(username: str, body: EndgameMoveIn, session: DbSession) -> dict:
    """Judge the player's last move in an endgame and answer it with the engine's best defense."""
    player = _player_or_404(session, username)
    try:
        return endgames_svc.play(session, player, body.key, body.moves)
    except engine_svc.EngineUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/{username}/goals")
def get_goals(username: str, session: DbSession) -> list[dict]:
    """What the player asked the coach to keep in mind."""
    return goals_svc.listing(session, _player_or_404(session, username))


@router.post("/{username}/goals", status_code=201)
def add_goal(username: str, body: GoalIn, session: DbSession) -> dict:
    try:
        return goals_svc.add(session, _player_or_404(session, username), body.text)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/{username}/goals/{goal_id}", status_code=204)
def delete_goal(username: str, goal_id: int, session: DbSession) -> None:
    if not goals_svc.delete(session, _player_or_404(session, username), goal_id):
        raise HTTPException(404, "Goal not found")
