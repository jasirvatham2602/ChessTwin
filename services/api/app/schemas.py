from datetime import date, datetime

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from .services.stats import ResultStats


def _whole_ms(v: Any) -> Any:
    """Clocks come from timers: fractions of a millisecond, or just below zero when the flag falls."""
    if isinstance(v, float) and abs(v) < 1e12:
        v = round(v)
    return max(0, v) if isinstance(v, int) and not isinstance(v, bool) else v


Milliseconds = Annotated[int, BeforeValidator(_whole_ms), Field(le=86_400_000)]


class PgnUpload(BaseModel):
    pgn: str


class PgnImportOut(BaseModel):
    player: "PlayerOut"
    stored: int
    skipped: int


class AnalyzeRequest(BaseModel):
    max_games: int = 100


class ImportRequest(BaseModel):
    max_games: int | None = None
    # Lichess perf types, e.g. ["blitz", "rapid"]; remembered for later syncs. Empty = all. Left out = as chosen before.
    perf_types: list[str] | None = None
    older: bool = False  # also fetch games from before the last import (with perf_types: more games at one speed)


class PlayerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    handle: str  # what to put in URLs: "name", "chesscom:name" or "pgn:name"
    username: str
    display_name: str
    platform: str
    import_status: str
    import_done: int
    import_skipped: int
    import_error: str | None
    last_synced_at: datetime | None
    games_stored: int = 0
    games_without_evals: int = 0
    speeds: list[str] | None = None  # the speeds chosen for imports (none: all)
    games_by_speed: dict[str, int] = {}
    watch: bool = False  # send a debrief after each new game
    analysis_status: str = "idle"
    analysis_done: int = 0
    analysis_total: int = 0
    analysis_error: str | None = None
    engine_available: bool = False


class SummaryOut(BaseModel):
    overall: ResultStats
    by_color: dict[str, ResultStats]
    by_speed: dict[str, ResultStats]
    games_with_evals: int
    avg_win_pct_loss: float | None
    current_rating: int | None
    ratings: dict[str, dict[str, int]] = {}  # speed -> {rating, games, moves}
    rating_speed: str | None = None  # the speed current_rating is for
    first_game: datetime | None
    last_game: datetime | None


class ExitEval(BaseModel):
    """How games stood after move 12, from the player's side (centipawns; better/worse = half a pawn or more)."""

    median_cp: int
    better: int
    equal: int
    worse: int
    games: int


class OpeningRow(BaseModel):
    color: str
    name: str
    eco: str | None
    stats: ResultStats
    exit_eval: ExitEval | None


class TreeChild(BaseModel):
    san: str
    uci: str
    fen_after: str
    share_pct: float
    stats: ResultStats
    exit_eval: ExitEval | None
    opening_name: str | None


class TreeOut(BaseModel):
    fen: str
    games: int
    player_to_move: bool | None
    children: list[TreeChild]


class GameOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_id: str
    color: str
    result: str
    speed: str
    rated: bool
    status: str
    played_at: datetime
    player_rating: int | None
    opp_rating: int | None
    opp_name: str
    eco: str | None
    opening_name: str | None
    num_plies: int
    has_evals: bool
    exit_eval_cp: int | None
    avg_win_pct_loss: float | None
    url: str | None = None
    lichess_url: str = ""  # deprecated alias of url


class MoveOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    ply: int
    by_player: bool
    san: str
    uci: str
    fen_after: str
    phase: str
    eval_after_cp: int | None
    mate_after: int | None
    win_pct_loss: float | None
    clock_cs: int | None
    best_uci: str | None = None
    structure: str | None = None
    time_pressure: bool | None = None
    # The rating-peer model's chance that a player of this rating makes a mistake here (0-1).
    expected_mistake: float | None = None
    position_type: str | None = None


class GameDetailOut(GameOut):
    moves: list[MoveOut]


class GamesPage(BaseModel):
    total: int
    items: list[GameOut]
    understood: list[str] = []  # what a plain-words search was read as
    ignored: list[str] = []


class InsightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    kind: str
    dimension: str
    label: str
    claim: str
    summary: str
    data: dict[str, Any]
    computed_at: datetime


class BreakdownRow(BaseModel):
    value: str
    label: str
    games: int
    moves: int
    mean_loss: float
    rest_mean_loss: float
    diff: float
    ci95: tuple[float, float] | None
    q: float | None
    kind: str


class ProfileOut(BaseModel):
    baseline_mean_loss: float | None
    analyzed_moves: int
    insights: list[InsightOut]
    breakdowns: dict[str, list[BreakdownRow]]
    peer_baseline: dict[str, Any] | None = None  # overall mistake rate vs. rating peers (needs the encoder)
    method: str


class ValidatedFindingOut(BaseModel):
    key: str
    label: str
    kind: str
    train_diff: float
    test_diff: float | None
    test_moves: int
    test_ci95: tuple[float, float] | None
    holds_up: bool | None


class ValidationOut(BaseModel):
    status: str  # ok | no_findings | insufficient
    message: str
    train_games: int
    test_games: int
    findings: list[ValidatedFindingOut]
    held_up: int
    checked: int
    # The same check on raw differences with no statistical filters (None when too few games).
    baseline: dict[str, int] | None = None


class StudyPlanOut(BaseModel):
    keep: list[dict[str, Any]]
    review: list[dict[str, Any]]
    train: list[dict[str, Any]]
    drills_available: int
    drill_progress: dict[str, int]


class CustomTwin(BaseModel):
    attack: int = Field(0, ge=-2, le=2)
    trades: int = Field(0, ge=-2, le=2)
    pawns: int = Field(0, ge=-2, le=2)
    caution: int = Field(0, ge=-2, le=2)
    rating: int = Field(0, ge=-400, le=400)  # points above or below the twin's own rating


class TwinMoveIn(BaseModel):
    mode: Literal["like", "best", "anti", "past", "future", "custom"] = "like"
    fen: str = Field(max_length=100)
    seed: str | None = Field(None, max_length=80)  # a game's id: makes the twin's choice repeatable
    # 1 = play like the player (sample from their move probabilities); lower = only their most likely moves.
    temperature: float = Field(1.0, ge=0, le=2, allow_inf_nan=False)
    # For a timed game: the mover's clock, so the twin thinks about as long as the player would.
    clock_ms: Milliseconds | None = None
    initial_s: float | None = Field(None, ge=0, le=86_400)
    increment_s: float | None = Field(None, ge=0, le=3_600)
    ply: int | None = Field(None, ge=0, le=2_000)
    # Play a typical player (of this rating) instead of the twin.
    generic: bool = False
    rating: int | None = Field(None, ge=400, le=3200)
    speed: str | None = Field(None, max_length=16)  # predict: as the player plays at this speed
    # Practice opponents: a saved twin version, what an Anti-Twin aims for or a future self is better at, and how hard.
    version: int | None = Field(None, ge=1)
    focus: str | None = Field(None, max_length=20)
    level: Literal["easy", "normal", "hard"] = "normal"
    custom: CustomTwin | None = None


class WatchIn(BaseModel):
    watch: bool


class ArenaIn(BaseModel):
    name: str = Field("", max_length=80)
    format: Literal["round_robin", "knockout"] = "round_robin"
    handles: list[str] = Field(min_length=2, max_length=8)
    rounds: int = Field(1, ge=1, le=3)
    opening: list[str] = Field([], max_length=24)  # SAN moves every game starts with


class Opponent(BaseModel):
    handle: str = Field(max_length=80)
    note: str = Field("", max_length=2000)
    surprise: str = Field("", max_length=500)
    lines: list[str] = Field([], max_length=20)


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    date: str | None = Field(None, max_length=10)
    notes: str = Field("", max_length=5000)
    opponents: list[Opponent] = Field([], max_length=40)


class ChosenOpening(BaseModel):
    name: str = Field(max_length=80)
    chosen: bool


class StudentIn(BaseModel):
    student: str = Field(max_length=80)


class HomeworkIn(BaseModel):
    concept: str = Field(max_length=20)
    count: int = Field(5, ge=1, le=30)
    due: str | None = Field(None, max_length=10)


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    game_id: int | None = None
    ply: int | None = Field(None, ge=1, le=2000)


class TwinSpeedIn(BaseModel):
    speed: Literal["all", "ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence"]


class SpeedsIn(BaseModel):
    speeds: list[Literal["ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence"]] = Field(min_length=1, max_length=6)


class VersionIn(BaseModel):
    kind: Literal["snapshot", "period"]
    name: str | None = Field(None, max_length=60)
    start: date | None = None
    end: date | None = None


class SparReportIn(BaseModel):
    moves: list[Annotated[str, Field(min_length=4, max_length=5)]] = Field(min_length=1, max_length=400)
    offset: int = Field(0, ge=0)
    black: bool = False
    version: int | None = Field(None, ge=1)
    aim: list[Annotated[str, Field(max_length=20)]] = Field([], max_length=5)


class EndgameMoveIn(BaseModel):
    key: str = Field(max_length=40)
    moves: list[Annotated[str, Field(min_length=4, max_length=5)]] = Field(min_length=1, max_length=300)


class GoalIn(BaseModel):
    text: str = Field(min_length=3, max_length=200)


class TwinOpponentIn(BaseModel):
    handle: str | None = Field(None, max_length=80)
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["twin", "rating"]
    rating: int | None = Field(None, ge=0, le=4000)


class TwinGameIn(BaseModel):
    color: Literal["white", "black"]
    opponent: TwinOpponentIn
    mode: Literal["like", "best", "anti", "past", "future", "custom"] = "like"
    time_control: Literal["1+0", "2+1", "3+0", "3+2", "5+0", "5+3", "10+0", "10+5", "15+10"] | None = None
    start_fen: str | None = Field(None, max_length=100)
    moves: list[Annotated[str, Field(min_length=2, max_length=10)]] = Field(max_length=600)
    clocks_ms: list[Milliseconds | None] = Field([], max_length=600)
    result: Literal["win", "loss", "draw"]
    termination: Literal["checkmate", "resign", "timeout", "stalemate", "repetition", "insufficient", "fifty_move", "agreement"]
    source: Literal["play", "second_chance"] = "play"
    source_game_id: Annotated[int, Field(ge=1, le=2**31 - 1)] | None = None
    client_id: str = Field(min_length=1, max_length=64)


class DrillAttemptIn(BaseModel):
    game_id: int
    ply: int
    correct: bool


class DrillOut(BaseModel):
    game_id: int
    ply: int
    fen: str
    color: str
    played_san: str
    played_uci: str
    best_uci: str
    best_san: str
    win_pct_loss: float
    opponent: str
    date: str
    opening: str | None
    status: str = "new"  # new | review
    box: int = 0  # correct answers in a row


class SessionItem(DrillOut):
    kind: str  # tactics | positional | opening | endgame


class CheckMoveIn(BaseModel):
    fen: str = Field(max_length=100)
    move: str = Field(min_length=4, max_length=5)


class ExploreIn(BaseModel):
    fen: str = Field(max_length=100)
    played: str | None = Field(default=None, min_length=4, max_length=5)


class PredictIn(BaseModel):
    game_id: int
    ply: int
    today: str = Field(min_length=4, max_length=5)
    original: str = Field(min_length=4, max_length=5)
    twin: str | None = Field(default=None, min_length=4, max_length=5)


class PracticeReview(BaseModel):
    moves: list[str] = Field(min_length=1, max_length=300)
    offset: int = Field(default=0, ge=0, le=40)
    black: bool = False


