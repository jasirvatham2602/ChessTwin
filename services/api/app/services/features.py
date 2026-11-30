"""Engineered position features: readable descriptions of what kind of position the player faced.

These are the interpretable baseline the plan calls for. The neural encoder (Phase 4) will add
learned position types later; these labels stay as the human-readable vocabulary.
"""

from dataclasses import dataclass

import chess

CENTER_FILES = (chess.FILE_NAMES.index("c"), chess.FILE_NAMES.index("d"), chess.FILE_NAMES.index("e"), chess.FILE_NAMES.index("f"))

STRUCTURE_LABELS = {
    "closed": "Closed center",
    "semi_open": "Semi-open center",
    "open": "Open center",
    "opposite_castling": "Opposite-side castling",
    "endgame": "Endgame",
}
TENSION_LABELS = {"calm": "Calm (few forcing moves)", "balanced": "Some tension", "sharp": "Sharp (many forcing moves)"}


@dataclass(frozen=True)
class PositionFeatures:
    structure: str  # closed | semi_open | open | opposite_castling | endgame
    tension: str  # calm | balanced | sharp
    locked_pawns: int
    open_files: int
    forcing_moves: int  # captures + checks available to the side to move
    queens_on: bool


def _locked_pawns(board: chess.Board) -> int:
    """White pawns on c-f files directly blocked by a black pawn (a locked chain link)."""
    n = 0
    for sq in board.pieces(chess.PAWN, chess.WHITE):
        if chess.square_file(sq) in CENTER_FILES and chess.square_rank(sq) < 7:
            ahead = sq + 8
            if board.piece_at(ahead) == chess.Piece(chess.PAWN, chess.BLACK):
                n += 1
    return n


def _open_files(board: chess.Board) -> int:
    pawns = board.pieces(chess.PAWN, chess.WHITE) | board.pieces(chess.PAWN, chess.BLACK)
    files_with_pawns = {chess.square_file(sq) for sq in pawns}
    return 8 - len(files_with_pawns)


def _forcing_moves(board: chess.Board) -> int:
    return sum(1 for m in board.legal_moves if board.is_capture(m) or board.gives_check(m))


def _wing(square: int | None) -> str | None:
    if square is None:
        return None
    f = chess.square_file(square)
    return "king" if f >= 5 else "queen" if f <= 2 else "center"


def position_features(board: chess.Board, phase: str) -> PositionFeatures:
    locked = _locked_pawns(board)
    open_f = _open_files(board)
    forcing = _forcing_moves(board)
    queens_on = bool(board.pieces(chess.QUEEN, chess.WHITE) or board.pieces(chess.QUEEN, chess.BLACK))
    wk, bk = _wing(board.king(chess.WHITE)), _wing(board.king(chess.BLACK))

    if phase == "endgame":
        structure = "endgame"
    elif queens_on and {wk, bk} == {"king", "queen"}:
        structure = "opposite_castling"
    elif locked >= 2 or (locked >= 1 and open_f == 0):
        structure = "closed"
    elif open_f >= 2 and locked == 0:
        structure = "open"
    else:
        structure = "semi_open"

    tension = "calm" if forcing <= 2 else "sharp" if forcing >= 6 else "balanced"
    return PositionFeatures(structure, tension, locked, open_f, forcing, queens_on)


def in_time_pressure(clock_cs: int | None, initial_s: int | None) -> bool | None:
    """Under 10% of the starting time, or under 30 seconds in games of 5+ minutes."""
    if clock_cs is None or not initial_s:
        return None
    seconds = clock_cs / 100
    return seconds < max(0.1 * initial_s, 30 if initial_s >= 300 else 0)
