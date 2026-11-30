"""Small, pure chess-statistics helpers. No database access here, so everything is easy to test."""

import math

import chess

# Lichess's centipawn -> win% curve (used for its accuracy figures).
_WIN_K = 0.00368208
_CP_CLAMP = 1000
# Mate scores are mapped to a large centipawn value before clamping.
MATE_CP = 10_000
# Eval of the starting position, roughly what Stockfish reports.
START_EVAL_CP = 20


def win_pct(cp: int) -> float:
    """Win probability (0-100) for the side whose point of view `cp` is in."""
    cp = max(-_CP_CLAMP, min(_CP_CLAMP, cp))
    return 50 + 50 * (2 / (1 + math.exp(-_WIN_K * cp)) - 1)


def mate_to_cp(mate: int) -> int:
    """Positive mate = White mates. Mapped to a big centipawn number (White's POV)."""
    return MATE_CP if mate > 0 else -MATE_CP


def expected_score(rating: int | None, opp_rating: int | None) -> float | None:
    """Elo expected score for `rating` against `opp_rating`."""
    if rating is None or opp_rating is None:
        return None
    return 1 / (1 + 10 ** ((opp_rating - rating) / 400))


def position_key(board: chess.Board) -> str:
    """FEN without halfmove/fullmove counters; en passant only when a capture is legal.

    Two games that reach the same position by different move orders get the same key.
    """
    return board.epd(en_passant="legal")


START_KEY = position_key(chess.Board())

_MINOR_MAJOR = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)


def _minors_majors(board: chess.Board) -> int:
    return sum(len(board.pieces(pt, color)) for pt in _MINOR_MAJOR for color in chess.COLORS)


def _backrank_sparse(board: chess.Board) -> bool:
    """Either side has fewer than 4 pieces left on its back rank (development is done)."""
    white = sum(1 for sq in chess.SquareSet(chess.BB_RANK_1) if board.color_at(sq) == chess.WHITE)
    black = sum(1 for sq in chess.SquareSet(chess.BB_RANK_8) if board.color_at(sq) == chess.BLACK)
    return white < 4 or black < 4


def phase_of(board: chess.Board, ply: int, previous: str) -> str:
    """Opening -> middlegame -> endgame, never going backwards.

    A simplified version of Lichess's phase divider: middlegame once development is done
    or pieces come off; endgame once few pieces remain.
    """
    pieces = _minors_majors(board)
    if previous == "endgame" or pieces <= 6:
        return "endgame"
    if previous == "middlegame" or pieces <= 10 or _backrank_sparse(board) or ply > 40:
        return "middlegame"
    return "opening"


def opening_family(name: str | None) -> str | None:
    """'Sicilian Defense: Najdorf Variation, English Attack' -> 'Sicilian Defense'."""
    if not name:
        return None
    return name.split(":")[0].strip()
