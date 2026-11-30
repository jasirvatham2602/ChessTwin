"""Name openings by position, using the public-domain Lichess opening dataset.

Positions (not move orders) are matched, so transpositions get the right name, and games from
Lichess, Chess.com and uploaded PGNs are all named the same way.
"""

import csv
import io
from functools import lru_cache
from pathlib import Path

import chess
import chess.pgn

from .chessmath import position_key

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "openings"


@lru_cache(maxsize=1)
def _book() -> dict[str, tuple[str, str, int]]:
    """EPD -> (eco, name, ply)."""
    book: dict[str, tuple[str, str, int]] = {}
    for path in sorted(DATA_DIR.glob("*.tsv")):
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                game = chess.pgn.read_game(io.StringIO(row["pgn"]))
                if game is None:
                    continue
                board = game.board()
                ply = 0
                for move in game.mainline_moves():
                    board.push(move)
                    ply += 1
                key = position_key(board)
                # Keep the shortest line for a position (the canonical one).
                if key not in book or ply < book[key][2]:
                    book[key] = (row["eco"], row["name"], ply)
    return book


def name_opening(position_keys: list[str], max_ply: int = 40) -> tuple[str | None, str | None, int]:
    """Return (eco, name, ply) of the deepest named position among the first `max_ply` positions."""
    book = _book()
    best: tuple[str | None, str | None, int] = (None, None, 0)
    for i, key in enumerate(position_keys[:max_ply], start=1):
        hit = book.get(key)
        if hit:
            best = (hit[0], hit[1], i)
    return best
