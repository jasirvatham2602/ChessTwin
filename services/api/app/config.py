from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="CHESSAPP_", extra="ignore")

    offline_imports: bool = False

    # SQLite for local development; set to a postgresql+psycopg:// URL in production.
    database_url: str = "sqlite:///./chessapp.db"

    # For hosts that wipe the disk on restart: a mounted folder for database snapshots (SQLite only).
    backup_dir: str | None = None
    backup_interval_s: float = 300
    # Folder with the built web app, to serve it from the API's own address. Unset: API only.
    web_dir: str | None = None

    # One shared password for the whole site (app/auth.py). Make these with `python -m app.auth`.
    site_password_hash: str | None = None
    session_secret: str | None = None
    # Refuse to start without them, so a misconfigured public server can't come up open.
    require_sign_in: bool = False
    # User accounts: each one has private players, drills, twins and chats. Anyone may sign up unless invite_only is on;
    # then the site password is the invite code. Needs CHESSAPP_SESSION_SECRET.
    accounts: bool = False
    invite_only: bool = False
    # Ceilings that keep a small open server usable.
    max_accounts: int = 500
    max_sign_ups_per_day: int = 60
    # The account that may open the private numbers page (/stats), and test accounts to leave out of it (comma-separated).
    owner: str | None = None
    stats_ignore: str = ""
    max_running_jobs: int = 3  # imports and analyses, everyone together
    max_total_games: int = 100_000
    max_games_per_user: int = 10_000
    max_games_per_analysis: int = 100
    max_pgn_bytes: int = 3_000_000
    # Google sign-in (optional): an OAuth client of type "Web application", and this site's own address.
    google_client_id: str | None = None
    google_client_secret: str | None = None
    public_url: str | None = None  # like https://example.com, no slash at the end
    max_players_per_user: int = 10
    max_games_per_import: int = 2000  # with accounts on
    max_games_per_player: int = 5000  # with accounts on
    chat_daily_limit_total: int = 300  # all accounts together, so the AI bill has a ceiling

    # Behind a proxy that adds the visitor's address to the end of X-Forwarded-For (Azure App Service).
    behind_proxy: bool = False

    lichess_base_url: str = "https://lichess.org"
    # Optional personal API token: raises Lichess's download speed. Never required.
    lichess_token: str | None = None
    # Lichess asks API clients to identify themselves.
    user_agent: str = "ChessTwin/0.1 (portfolio project)"

    default_max_games: int = 1000
    # Seconds to wait after a 429 before retrying, as Lichess's API docs ask.
    rate_limit_wait_s: float = 60.0
    # Ply at which we read the "eval when leaving the opening" (24 = after Black's 12th move).
    opening_exit_ply: int = 24

    cors_origins: list[str] = ["*"]

    # Coach chat. Without an API key the offline coach answers from the statistics directly.
    # Accepts CHESSAPP_OPENAI_API_KEY or the standard OPENAI_API_KEY.
    openai_api_key: str | None = Field(default=None, validation_alias=AliasChoices("CHESSAPP_OPENAI_API_KEY", "OPENAI_API_KEY"))
    openai_model: str = "gpt-6.2-sol"
    openai_base_url: str = "https://api.openai.com/v1"
    chat_daily_limit: int = 50  # messages per account per day (per analyzed username without accounts)

    # Stockfish worker for games without engine analysis (found on PATH if not set).
    stockfish_path: str | None = None
    engine_depth: int = 12
    engine_threads: int = 1
    # After an import, analyze up to this many games that have no engine analysis yet (newest first). Only without
    # accounts: on a shared server people start it themselves. 0 turns it off.
    auto_analyze_games: int = 100
    # How often to look for new games of players with debriefs turned on. 0 turns the watcher off.
    watch_interval_s: float = 180
    # Show debriefs as a notification on the computer the server runs on. Unset: yes on a Mac without accounts.
    desktop_notify: bool | None = None
    # Stockfish checks the twin's candidate moves before it plays, so it doesn't hang pieces the player wouldn't.
    twin_engine_check: bool = True

    # Email digests of debriefs: an SMTP server and the address they come from. Unset: no email option in the app.
    smtp_host: str | None = None
    smtp_port: int = 587  # 465: TLS from the start; anything else: STARTTLS
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str | None = None
    # Who push services can write to about this server's alerts: "mailto:you@example.com" or a web address.
    push_contact: str | None = None
    # Shared twins: games one visitor can start in a day, and moves the server works out at once.
    guest_games_per_day: int = 20
    guest_moves_at_once: int = 2

    # Exact endgame results for 5 to 7 pieces (up to 4 come with the app). Empty string: use Stockfish for those.
    tablebase_url: str = "https://tablebase.lichess.ovh/standard"

    # Trained position encoder (ONNX, from ml/). Enables "compared with players at your rating" cards.
    encoder_path: str | None = None
    # Position types learned from the encoder's embeddings (clusters.json from ml/repcoach_ml/cluster.py).
    clusters_path: str | None = None
    # Base move-prediction network (ONNX, from ml/repcoach_ml/policy.py) for the Chess twin.
    # Unset: the network bundled in models/policy-v2 is used. Empty string: the twin is off.
    policy_path: str | None = None


settings = Settings()
