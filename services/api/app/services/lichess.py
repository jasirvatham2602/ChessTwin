"""Stream a user's games from the Lichess API.

Follows Lichess's API guidance: one request at a time, identify the client, and
wait a full minute after a 429 before trying again.
Docs: https://lichess.org/api#tag/Games/operation/apiGamesUser
"""

import json
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from ..config import settings

SPEEDS = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")


class LichessError(Exception):
    pass


class UserNotFound(LichessError):
    pass


def iter_user_games(
    username: str,
    *,
    max_games: int | None = None,
    since_ms: int | None = None,
    perf_types: list[str] | None = None,
    client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
    max_retries: int = 3,
) -> Iterator[dict[str, Any]]:
    """Yield games newest first as dicts (Lichess export JSON with moves, clocks, evals, opening)."""
    params: dict[str, Any] = {
        "moves": "true",
        "clocks": "true",
        "evals": "true",
        "opening": "true",
        "pgnInJson": "false",
        "sort": "dateDesc",
    }
    if max_games:
        params["max"] = max_games
    if since_ms:
        params["since"] = since_ms + 1  # strictly newer than what we already have
    if perf_types:
        params["perfType"] = ",".join(perf_types)

    headers = {"Accept": "application/x-ndjson", "User-Agent": settings.user_agent}
    if settings.lichess_token:
        headers["Authorization"] = f"Bearer {settings.lichess_token}"

    own_client = client is None
    client = client or httpx.Client(base_url=settings.lichess_base_url, timeout=httpx.Timeout(30, read=120))
    try:
        for attempt in range(max_retries + 1):
            with client.stream("GET", f"/api/games/user/{username}", params=params, headers=headers) as resp:
                if resp.status_code == 429:
                    if attempt == max_retries:
                        raise LichessError("Lichess rate limit: try again in a few minutes")
                    sleep(settings.rate_limit_wait_s)
                    continue
                if resp.status_code == 404:
                    raise UserNotFound(f"Lichess user '{username}' not found")
                if resp.status_code >= 400:
                    raise LichessError(f"Lichess returned HTTP {resp.status_code}")
                for line in resp.iter_lines():
                    if line.strip():
                        yield json.loads(line)
                return
    finally:
        if own_client:
            client.close()
