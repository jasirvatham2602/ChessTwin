"""Convert PGN games (Chess.com, uploads, any site) into the Lichess-export shape the pipeline uses.

Reusing one shape means one processing path: everything downstream (features, stats, insights,
chat) works the same whatever the source.
"""

import hashlib
import io
import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import chess
import chess.pgn

from .chessmath import position_key
from .openings import name_opening

_CLK = re.compile(r"\[%clk\s+(\d+):(\d+):(\d+(?:\.\d+)?)\]")
_EVAL = re.compile(r"\[%eval\s+(#?)(-?\d+(?:\.\d+)?)\]")


def speed_from_time_control(tc: str | None) -> str:
    """Lichess's buckets from estimated duration: base + 40 × increment (seconds)."""
    if not tc or tc in ("-", "?"):
        return "unknown"
    if "/" in tc:  # Chess.com daily games: "1/86400"
        return "correspondence"
    base, _, inc = tc.partition("+")
    try:
        est = int(float(base)) + 40 * int(float(inc or 0))
    except ValueError:
        return "unknown"
    if est < 30:
        return "ultraBullet"
    if est < 180:
        return "bullet"
    if est < 480:
        return "blitz"
    if est < 1500:
        return "rapid"
    return "classical"


def _clock_info(tc: str | None) -> dict | None:
    if not tc or "/" in tc or tc in ("-", "?"):
        return None
    base, _, inc = tc.partition("+")
    try:
        return {"initial": int(float(base)), "increment": int(float(inc or 0))}
    except ValueError:
        return None


def _played_at_ms(headers: chess.pgn.Headers, fallback_ms: int | None) -> int:
    for date_key, time_key in (("UTCDate", "UTCTime"), ("Date", "StartTime"), ("Date", "Time")):
        d = headers.get(date_key, "")
        if re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", d):
            t = headers.get(time_key, "00:00:00")
            if not re.fullmatch(r"\d{1,2}:\d{2}:\d{2}", t):
                t = "00:00:00"
            dt = datetime.strptime(f"{d} {t}", "%Y.%m.%d %H:%M:%S").replace(tzinfo=UTC)
            return int(dt.timestamp() * 1000)
    return fallback_ms or 0


def _rating(v: str | None) -> int | None:
    try:
        return int(v) if v and v not in ("?", "-") else None
    except ValueError:
        return None


def pgn_to_raw(
    game: chess.pgn.Game,
    *,
    game_id: str | None = None,
    url: str | None = None,
    speed: str | None = None,
    rated: bool | None = None,
    status: str | None = None,
    created_ms: int | None = None,
) -> dict[str, Any]:
    h = game.headers
    if h.get("Variant", "Standard").lower() not in ("standard", "chess", "from position") or (
        h.get("SetUp") == "1" and h.get("FEN") and h.get("FEN") != chess.STARTING_FEN
    ):
        return {"id": game_id or "x", "variant": "nonstandard", "status": "unknown"}

    board = game.board()
    sans, clocks, analysis, keys = [], [], [], []
    have_eval = False
    for node in game.mainline():
        sans.append(board.san(node.move))
        board.push(node.move)
        keys.append(position_key(board))
        c = node.comment or ""
        m = _CLK.search(c)
        clocks.append(int((int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))) * 100) if m else None)
        e = _EVAL.search(c)
        if e:
            have_eval = True
            if e.group(1) == "#":
                analysis.append({"mate": int(float(e.group(2)))})
            else:
                analysis.append({"eval": int(round(float(e.group(2)) * 100))})
        else:
            analysis.append({})

    result = h.get("Result", "*")
    winner = {"1-0": "white", "0-1": "black"}.get(result)
    if status is None:
        term = h.get("Termination", "").lower()
        status = (
            "draw" if result == "1/2-1/2"
            else "outoftime" if "time" in term
            else "mate" if board.is_checkmate()
            else "resign" if result in ("1-0", "0-1")
            else "unknown"
        )

    eco, name, ply = name_opening(keys)
    tc = h.get("TimeControl")
    gid = game_id or hashlib.sha1(
        f"{h.get('White')}|{h.get('Black')}|{h.get('Date')}|{h.get('UTCTime', '')}|{' '.join(sans)}".encode()
    ).hexdigest()[:16]
    raw: dict[str, Any] = {
        "id": gid,
        "url": url or (h.get("Site") if h.get("Site", "").startswith("http") else None),
        "rated": bool(rated) if rated is not None else h.get("Event", "").lower().startswith("rated"),
        "variant": "standard",
        "speed": speed or speed_from_time_control(tc),
        "createdAt": _played_at_ms(h, created_ms),
        "status": status,
        "players": {
            "white": {"user": {"name": h.get("White", "?"), "id": h.get("White", "?").lower()}, "rating": _rating(h.get("WhiteElo"))},
            "black": {"user": {"name": h.get("Black", "?"), "id": h.get("Black", "?").lower()}, "rating": _rating(h.get("BlackElo"))},
        },
        "moves": " ".join(sans),
        "clocks": clocks if clocks and all(c is not None for c in clocks) else [],
        "opening": {"eco": eco or h.get("ECO"), "name": name, "ply": ply} if name else {"eco": h.get("ECO"), "name": h.get("Opening")},
    }
    if have_eval:
        raw["analysis"] = analysis
    if winner:
        raw["winner"] = winner
    clock = _clock_info(tc)
    if clock:
        raw["clock"] = clock
    return raw


def iter_pgn(text: str) -> Iterator[chess.pgn.Game]:
    stream = io.StringIO(text)
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            return
        if game.errors or game.next() is None:
            continue  # skip games python-chess couldn't parse cleanly, and text with no moves
        yield game
