from datetime import date, datetime

from sqlalchemy import (
    LargeBinary,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class User(Base):
    """An account: a password, a Google sign-in, or both. No email address is stored."""

    __tablename__ = "users"
    __table_args__ = {"sqlite_autoincrement": True}  # never give a deleted account's id to a new one

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(32), unique=True)  # lowercased
    password_hash: Mapped[str | None] = mapped_column(String(200), nullable=True)
    recovery_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    # Whether typing this exact username can send a friend request (off unless turned on).
    findable: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")


class UserSession(Base):
    """A signed-in browser or app. Only a hash of its cookie is stored."""

    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class ActivityDay(Base):
    """A day (US Eastern) on which someone used their account. Only the date: no time, address or page."""

    __tablename__ = "activity_days"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)


class DailyCount(Base):
    """Daily totals that belong to nobody: front page opens, sign-ups, sign-ups turned away, accounts used."""

    __tablename__ = "daily_counts"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


class Player(Base):
    """A username someone has analyzed. With accounts on, each account has its own private copy."""

    __tablename__ = "players"
    __table_args__ = (
        UniqueConstraint("user_id", "platform", "username", name="uq_players_owner_handle"),
        # NULLs never clash in a unique constraint, so players without an owner (accounts off) need their own.
        Index(
            "uq_players_unowned_handle",
            "platform",
            "username",
            unique=True,
            sqlite_where=text("user_id IS NULL"),
            postgresql_where=text("user_id IS NULL"),
        ),
        # Ids are never reused, so a background job for a deleted player can't write into someone else's.
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE", name="fk_players_user"), nullable=True, index=True
    )
    platform: Mapped[str] = mapped_column(String(16), default="lichess")
    username: Mapped[str] = mapped_column(String(64), index=True)  # lowercased
    display_name: Mapped[str] = mapped_column(String(64))

    import_status: Mapped[str] = mapped_column(String(16), default="idle")  # idle|running|done|error
    import_done: Mapped[int] = mapped_column(Integer, default=0)
    import_skipped: Mapped[int] = mapped_column(Integer, default=0)
    import_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Stockfish worker progress (games without engine analysis).
    analysis_status: Mapped[str] = mapped_column(String(16), default="idle")  # idle|running|done|error
    analysis_done: Mapped[int] = mapped_column(Integer, default=0)
    analysis_total: Mapped[int] = mapped_column(Integer, default=0)
    analysis_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Newest game timestamp seen (ms), so refreshes only fetch new games.
    latest_game_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    # The speeds the user asked for, kept for every later sync. Empty or null: all of them.
    speeds: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Openings (names from style.CATALOG) the player has put in their repertoire.
    repertoire: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    # Look for new games every few minutes and send a debrief after each one (services/watch.py).
    watch: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    # Proof that this account is the user's own (services/shares.py): the code to put in the profile, and when it was seen there.
    proof_code: Mapped[str | None] = mapped_column(String(16), nullable=True)
    proved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # passive_deletes: let the database's ON DELETE CASCADE remove games, moves and insights in one go.
    games: Mapped[list["Game"]] = relationship(back_populates="player", cascade="all, delete-orphan", passive_deletes=True)

    @property
    def handle(self) -> str:
        return self.username if self.platform == "lichess" else f"{self.platform}:{self.username}"


class Game(Base):
    """One game, stored from the analyzed player's point of view."""

    __tablename__ = "games"
    __table_args__ = (
        UniqueConstraint("player_id", "source_id"),
        Index("ix_games_player_color_speed", "player_id", "color", "speed"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    source_id: Mapped[str] = mapped_column(String(24))  # game id on the source site (or a PGN hash)
    url: Mapped[str | None] = mapped_column(String(200), nullable=True)

    color: Mapped[str] = mapped_column(String(5))  # white|black
    result: Mapped[str] = mapped_column(String(4))  # win|draw|loss
    score: Mapped[float] = mapped_column(Float)  # 1 / 0.5 / 0
    expected_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # Elo expectation
    speed: Mapped[str] = mapped_column(String(16))  # bullet|blitz|rapid|classical|correspondence
    rated: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(24))  # mate|resign|outoftime|draw|...
    played_at: Mapped[datetime] = mapped_column(DateTime, index=True)

    player_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opp_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opp_name: Mapped[str] = mapped_column(String(64))

    eco: Mapped[str | None] = mapped_column(String(3), nullable=True, index=True)
    opening_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    opening_family: Mapped[str | None] = mapped_column(String(96), nullable=True, index=True)

    clock_initial_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    clock_increment_s: Mapped[int | None] = mapped_column(Integer, nullable=True)

    num_plies: Mapped[int] = mapped_column(Integer)
    has_evals: Mapped[bool] = mapped_column(Boolean, default=False)
    # Engine eval (centipawns, player's point of view) when leaving the opening.
    exit_eval_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Player's mean win-probability loss per move (only when evals exist).
    avg_win_pct_loss: Mapped[float | None] = mapped_column(Float, nullable=True)

    player: Mapped[Player] = relationship(back_populates="games")
    moves: Mapped[list["Move"]] = relationship(
        back_populates="game", cascade="all, delete-orphan", passive_deletes=True, order_by="Move.ply"
    )


class Move(Base):
    """One half-move. Positions are keyed by EPD (FEN without move counters) so transpositions merge."""

    __tablename__ = "moves"
    __table_args__ = (
        Index("ix_moves_game_ply", "game_id", "ply"),
        Index("ix_moves_fen_before", "fen_before"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int] = mapped_column(Integer)  # 1 = White's first move
    by_player: Mapped[bool] = mapped_column(Boolean)
    san: Mapped[str] = mapped_column(String(10))
    uci: Mapped[str] = mapped_column(String(5))
    fen_before: Mapped[str] = mapped_column(String(90))
    fen_after: Mapped[str] = mapped_column(String(90))
    phase: Mapped[str] = mapped_column(String(10))  # opening|middlegame|endgame

    eval_after_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)  # White's POV, mates mapped
    mate_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Win probability (0-100) for the side that made this move, before and after it.
    win_pct_before: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_pct_after: Mapped[float | None] = mapped_column(Float, nullable=True)
    win_pct_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    clock_cs: Mapped[int | None] = mapped_column(Integer, nullable=True)  # mover's clock after move

    # Features of the position the mover faced (before the move). See services/features.py.
    structure: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tension: Mapped[str | None] = mapped_column(String(10), nullable=True)
    forcing_moves: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_pressure: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # P(a player of the mover's rating makes a mistake here), from the trained encoder (optional).
    expected_mistake: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Learned position type: nearest cluster of the encoder's embedding (optional, see ml/cluster.py).
    position_cluster: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The engine's preferred move in the position before this move (UCI), when known.
    best_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)

    game: Mapped[Game] = relationship(back_populates="moves")


class Insight(Base):
    """A finding that passed the statistical gate (or an explicit 'not enough evidence' note).

    These are the cards the coach chat retrieves. `summary` is plain text for search/embedding.
    """

    __tablename__ = "insights"
    __table_args__ = (UniqueConstraint("player_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(80))  # stable id, e.g. "structure:closed"
    kind: Mapped[str] = mapped_column(String(16))  # strength|weakness|neutral|insufficient
    dimension: Mapped[str] = mapped_column(String(24))  # opening|phase|structure|tension|time_pressure
    label: Mapped[str] = mapped_column(String(128))
    claim: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(String(1000))
    data: Mapped[dict] = mapped_column(JSON)  # effect sizes, intervals, samples, evidence
    computed_at: Mapped[datetime] = mapped_column(DateTime)


class GameTraits(Base):
    """Style measurements of one game (services/print_features.py): what both players chose, against what players of
    their rating usually choose. Kept per game so any two periods can be compared."""

    __tablename__ = "game_traits"

    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON)


class DrillAttempt(Base):
    """One try at a drill position (spaced repetition: correct answers push the next review out)."""

    __tablename__ = "drill_attempts"
    __table_args__ = (Index("ix_drill_attempts_player_pos", "player_id", "game_id", "ply"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int] = mapped_column(Integer)
    correct: Mapped[bool] = mapped_column(Boolean)
    attempted_at: Mapped[datetime] = mapped_column(DateTime)


class SelfPrediction(Base):
    """One Predict Yourself position: what the player chose today, and what they thought they and their twin would play."""

    __tablename__ = "self_predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"))
    ply: Mapped[int] = mapped_column(Integer)
    today_uci: Mapped[str] = mapped_column(String(5))
    original_guess: Mapped[str] = mapped_column(String(5))
    twin_guess: Mapped[str | None] = mapped_column(String(5), nullable=True)
    recalled: Mapped[bool] = mapped_column(Boolean)
    twin_right: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Win-chance points given away by today's move and by the original one (no engine: unknown).
    today_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    original_loss: Mapped[float | None] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class TwinModel(Base):
    """A player's Chess twin: a linear layer fine-tuned on their moves, on top of the base policy network."""

    __tablename__ = "twin_models"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), unique=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime)
    base_model: Mapped[str] = mapped_column(String(64))
    games: Mapped[int] = mapped_column(Integer)
    positions: Mapped[int] = mapped_column(Integer)
    rating: Mapped[int] = mapped_column(Integer)
    weights: Mapped[bytes] = mapped_column(LargeBinary)  # npz: W (embed x 4096) and b (4096), float16
    metrics: Mapped[dict] = mapped_column(JSON)  # held-out accuracy, signature moves, training details


class TwinVersion(Base):
    """A saved twin: a copy of the trained one, or a separate model of the games from one period (a past self)."""

    __tablename__ = "twin_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # snapshot|period
    name: Mapped[str] = mapped_column(String(60))
    trained_at: Mapped[datetime] = mapped_column(DateTime)
    starts: Mapped[datetime] = mapped_column(DateTime)  # first and last game it learned from
    ends: Mapped[datetime] = mapped_column(DateTime)
    games: Mapped[int] = mapped_column(Integer)
    positions: Mapped[int] = mapped_column(Integer)
    rating: Mapped[int] = mapped_column(Integer)
    base_model: Mapped[str] = mapped_column(String(64))
    weights: Mapped[bytes] = mapped_column(LargeBinary)
    metrics: Mapped[dict] = mapped_column(JSON)


class EndgameAttempt(Base):
    """One endgame played out in the trainer."""

    __tablename__ = "endgame_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))  # a lesson, or "game-<id>-<ply>" for one of the player's own
    solved: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class CoachGoal(Base):
    """Something the player asked the coach to keep in mind. Shown to them, and theirs to delete."""

    __tablename__ = "coach_goals"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    text: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Conversation(Base):
    """A saved coach chat about one player."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class ConversationMessage(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(10))  # user|assistant
    content: Mapped[str] = mapped_column(Text)
    reply: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # mode, citations, checks (assistant only)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class TwinGame(Base):
    """A game the player played here against a twin. Kept apart from their real games: never part of
    statistics, insights or twin training."""

    __tablename__ = "twin_games"
    __table_args__ = (
        UniqueConstraint("player_id", "client_id", name="uq_twin_games_client"),
        # Ids are never reused, so an analysis of a deleted game can't be written into a newer one.
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"))
    client_id: Mapped[str] = mapped_column(String(64))  # chosen by the app, so saving again is harmless
    created_at: Mapped[datetime] = mapped_column(DateTime)

    color: Mapped[str] = mapped_column(String(5))  # white|black
    opp_handle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    opp_name: Mapped[str] = mapped_column(String(80))
    opp_kind: Mapped[str] = mapped_column(String(8))  # twin|rating
    opp_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    mode: Mapped[str] = mapped_column(String(8))  # like|best
    time_control: Mapped[str | None] = mapped_column(String(8), nullable=True)  # "3+2": minutes+seconds
    speed: Mapped[str | None] = mapped_column(String(16), nullable=True)
    start_fen: Mapped[str | None] = mapped_column(String(100), nullable=True)  # None = the normal start
    result: Mapped[str] = mapped_column(String(4))  # win|draw|loss
    termination: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16))  # play|second_chance
    source_game_id: Mapped[int | None] = mapped_column(ForeignKey("games.id", ondelete="SET NULL"), nullable=True, index=True)
    plies: Mapped[int] = mapped_column(Integer)
    moves: Mapped[list] = mapped_column(JSON)  # [[san, uci, mover's clock in ms or null], ...]

    analysis_status: Mapped[str] = mapped_column(String(16), default="none")  # none|running|done|error
    analysis_done: Mapped[int] = mapped_column(Integer, default=0)
    analysis_total: Mapped[int] = mapped_column(Integer, default=0)
    analysis_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Engine results: the start position's eval and then one per move (White's point of view), see engine.evaluate_line.
    evals: Mapped[list | None] = mapped_column(JSON, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # accuracy, counts, turning point


class GameDebrief(Base):
    """The short message about one finished game. Written once, when the game has been analyzed."""

    __tablename__ = "game_debriefs"

    game_id: Mapped[int] = mapped_column(ForeignKey("games.id", ondelete="CASCADE"), primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)
    data: Mapped[dict] = mapped_column(JSON)


class ArenaEvent(Base):
    """A match or round-robin between twins, played by the server."""

    __tablename__ = "arena_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running|done|error
    data: Mapped[dict] = mapped_column(JSON)


class TournamentFolder(Base):
    """Preparation for one real tournament: opponents, lines and notes."""

    __tablename__ = "tournament_folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON)


class Student(Base):
    """Someone this player coaches: which of their own imported players it is, with homework and notes."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)  # the coach
    student_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON)


class Share(Base):
    """Something people without an account can open by its link: a frozen copy of a twin, or a Guess the human set.
    It holds everything the public page shows, so that page never reads the player's own data."""

    __tablename__ = "shares"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # twin|guess
    code: Mapped[str] = mapped_column(String(16), unique=True)
    nickname: Mapped[str] = mapped_column(String(24))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON)  # twin: print, rating, metrics; guess: the rounds with their answers
    weights: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class QuickCode(Base):
    """A code that opens a shared twin for ten minutes, for someone sitting next to you."""

    __tablename__ = "quick_codes"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    adds_friend: Mapped[bool] = mapped_column(Boolean, default=False)


class GuestGame(Base):
    """A game someone played against a shared twin. The server keeps the moves, so the result can't be made up."""

    __tablename__ = "guest_games"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(primary_key=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(24))
    color: Mapped[str] = mapped_column(String(5))
    moves: Mapped[list] = mapped_column(JSON)  # UCI
    result: Mapped[str | None] = mapped_column(String(4), nullable=True)  # win|draw|loss for the guest; null while playing
    ending: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    moved_at: Mapped[datetime] = mapped_column(DateTime)
    seen: Mapped[bool] = mapped_column(Boolean, default=False)  # by the twin's owner
    reaction: Mapped[str | None] = mapped_column(String(8), nullable=True)  # from the owner
    # The guest's clock, if they chose one. Only the guest is timed: the twin answers at once.
    left_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    increment_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class GuessAnswer(Base):
    """One guess at which of two clips a person played. Nothing about who guessed."""

    __tablename__ = "guess_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    share_id: Mapped[int] = mapped_column(ForeignKey("shares.id", ondelete="CASCADE"), index=True)
    round: Mapped[int] = mapped_column(Integer)
    right: Mapped[bool] = mapped_column(Boolean)
    by_owner: Mapped[bool] = mapped_column(Boolean, default=False)


class Friendship(Base):
    """A friend request (accepted=False) or a friendship. `ignored`: the receiver put it away; the sender isn't told."""

    __tablename__ = "friendships"
    __table_args__ = (UniqueConstraint("from_id", "to_id", name="uq_friendships_pair"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    from_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    to_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    accepted: Mapped[bool] = mapped_column(Boolean, default=False)
    ignored: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Block(Base):
    __tablename__ = "blocks"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    blocked_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class AlertSettings(Base):
    """How a player wants to hear about finished games."""

    __tablename__ = "alert_settings"

    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), primary_key=True)
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    quiet_from: Mapped[int] = mapped_column(Integer, default=22)  # hours, local time; equal: no quiet hours
    quiet_to: Mapped[int] = mapped_column(Integer, default=8)
    per_day: Mapped[int] = mapped_column(Integer, default=3)
    sent: Mapped[list] = mapped_column(JSON, default=list)  # times of the last day's alerts
    told_until: Mapped[datetime] = mapped_column(DateTime)  # debriefs written before this have been dealt with
    # Email is opt-in, and nothing is sent to an address until its owner has opened the confirmation link.
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    email_every: Mapped[str] = mapped_column(String(8), default="week")  # day|week
    email_token: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    email_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    emailed_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PushDevice(Base):
    """A browser or installed app that agreed to alerts for one player."""

    __tablename__ = "push_devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(120))
    auth: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class BoardMarks(Base):
    """What a player drew on one game's boards, so it follows the account to every device."""

    __tablename__ = "board_marks"

    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(80), primary_key=True)  # chosen by the app, e.g. "game:123"
    data: Mapped[str] = mapped_column(Text)  # empty: cleared, kept so an older device doesn't bring it back
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class ServerKey(Base):
    """Keys the server makes for itself on first use (the one that signs push messages)."""

    __tablename__ = "server_keys"

    name: Mapped[str] = mapped_column(String(32), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class TwinReport(Base):
    """The story of one month. Written once, after the month is over."""

    __tablename__ = "twin_reports"
    __table_args__ = (UniqueConstraint("player_id", "month", name="uq_twin_reports_month"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    player_id: Mapped[int] = mapped_column(ForeignKey("players.id", ondelete="CASCADE"), index=True)
    month: Mapped[str] = mapped_column(String(7))  # 2026-12
    created_at: Mapped[datetime] = mapped_column(DateTime)
    data: Mapped[dict] = mapped_column(JSON)
