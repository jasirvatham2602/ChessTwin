"""Fetch a player's games from Chess.com's Published-Data API.

Docs: https://www.chess.com/news/view/published-data-api
- `GET /pub/player/{user}/games/archives` lists monthly archive URLs, oldest first.
- `GET /pub/player/{user}/games/{YYYY}/{MM}` returns that month's games, each with its PGN.
Serial requests aren't rate limited; parallel ones may get a 429, so we fetch one at a time and
wait after a 429. Chess.com games have clock times but no engine evals: the Stockfish worker
(services/engine.py) fills those in.
"""

import io
import time
from collections.abc import Callable, Iterator
from typing import Any

import chess.pgn
import httpx

from ..config import settings
from .lichess import LichessError as SourceError
from .lichess import UserNotFound
from .pgn_convert import pgn_to_raw, speed_from_time_control

BASE = "https://api.chess.com"

# Chess.com's result codes for the losing side -> Lichess-style status.
_LOSS_STATUS = {
    "checkmated": "mate",
    "resigned": "resign",
    "timeout": "outoftime",
    "abandoned": "outoftime",
    "lose": "resign",
}
_DRAW_CODES = {"agreed", "repetition", "stalemate", "insufficient", "50move", "timevsinsufficient"}
_SPEED = {"bullet": "bullet", "blitz": "blitz", "rapid": "rapid", "daily": "correspondence"}


def _get(client: httpx.Client, url: str, sleep: Callable[[float], None], retries: int = 3) -> httpx.Response:
    for attempt in range(retries + 1):
        r = client.get(url)
        if r.status_code == 429 and attempt < retries:
            sleep(settings.rate_limit_wait_s)
            continue
        return r
    return r


def convert_game(g: dict[str, Any]) -> dict[str, Any] | None:
    """One Chess.com game object -> Lichess-export-shaped dict (or None for variants / bad PGN)."""
    if g.get("rules", "chess") != "chess" or not g.get("pgn"):
        return None
    game = chess.pgn.read_game(io.StringIO(g["pgn"]))
    if game is None or game.errors:
        return None
    w, b = g.get("white", {}), g.get("black", {})
    wr, br = w.get("result"), b.get("result")
    if wr in _DRAW_CODES or br in _DRAW_CODES:
        status = "draw"
    else:
        loser = br if wr == "win" else wr
        status = _LOSS_STATUS.get(loser, "resign")
    url = g.get("url") or ""
    raw = pgn_to_raw(
        game,
        game_id="cc" + url.rstrip("/").split("/")[-1] if url else None,
        url=url or None,
        speed=_SPEED.get(g.get("time_class", ""), None) or speed_from_time_control(g.get("time_control")),
        rated=g.get("rated", True),
        status=status,
        created_ms=(g.get("end_time") or 0) * 1000,
    )
    if raw.get("variant") != "standard":
        return None  # started from a custom position: not a normal game, and there are no players to fill in
    # The JSON is authoritative for names and ratings (the PGN uses the same, but be safe).
    for side, data in (("white", w), ("black", b)):
        if data.get("username"):
            raw["players"][side]["user"] = {"name": data["username"], "id": data["username"].lower()}
        if data.get("rating"):
            raw["players"][side]["rating"] = data["rating"]
    raw["endTime"] = (g.get("end_time") or 0) * 1000
    return raw


def iter_user_games(
    username: str,
    *,
    max_games: int | None = None,
    since_ms: int | None = None,
    perf_types: list[str] | None = None,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[dict[str, Any]]:
    """Yield games newest first, converted to the pipeline's shape."""
    own = client is None
    client = client or httpx.Client(
        base_url=BASE,
        headers={"User-Agent": settings.user_agent, "Accept-Encoding": "gzip"},
        timeout=httpx.Timeout(30),
        follow_redirects=True,
    )
    try:
        r = _get(client, f"/pub/player/{username.lower()}/games/archives", sleep)
        if r.status_code in (404, 410):
            raise UserNotFound(f"Chess.com user '{username}' not found")
        if r.status_code >= 400:
            raise SourceError(f"Chess.com returned HTTP {r.status_code}")
        archives = list(reversed(r.json().get("archives", [])))  # newest month first
        count = 0
        for url in archives:
            month = _get(client, url, sleep)
            if month.status_code >= 400:
                continue
            games = sorted(month.json().get("games", []), key=lambda g: -(g.get("end_time") or 0))
            stop = False
            for g in games:
                if since_ms and (g.get("end_time") or 0) * 1000 <= since_ms:
                    stop = True  # everything older is already imported
                    break
                raw = convert_game(g)
                if raw is None:
                    continue
                if perf_types and raw["speed"] not in perf_types:
                    continue
                yield raw
                count += 1
                if max_games and count >= max_games:
                    return
            if stop:
                return
    finally:
        if own:
            client.close()
