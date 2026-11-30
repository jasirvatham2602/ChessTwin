"""Move features for the Chess twin's personal layer.

Each legal move gets a few yes/no traits (which piece moves in which phase, capture, check,
castling, retreat, ...). The twin learns one weight per trait from the player's own choices, on top
of the base network's scores: a positive weight means the player picks moves with that trait more
often than a typical player of their rating in the same positions. Because there are few traits,
they can't memorize games, and they read as a description of style.
"""

from __future__ import annotations

import chess
import numpy as np

PIECES = [chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING]
PHASES = ("opening", "middlegame", "endgame")

TRAITS: list[tuple[str, str]] = [(f"{chess.piece_name(p)}_{ph}", f"{chess.piece_name(p).capitalize()} moves in the {ph}") for ph in PHASES for p in PIECES] + [
    ("capture", "Captures"),
    ("check", "Checks"),
    ("castling", "Castling"),
    ("pawn_push", "Pawn pushes"),
    ("retreat", "Retreats"),
    ("centralize", "Moves toward the center"),
    ("queen_trade", "Offering a queen trade"),
    ("risky_square", "Moving a piece where it can be taken for free"),
    ("early_king", "King moves before the endgame"),
    ("long_move", "Long moves (4+ squares)"),
]
N_TRAITS = len(TRAITS)


def phase(board: chess.Board) -> int:
    pieces = len(board.piece_map()) - 2
    if pieces <= 10:
        return 2
    return 0 if board.fullmove_number <= 12 and pieces > 24 else 1


def _center(sq: int) -> float:
    return abs(chess.square_file(sq) - 3.5) + abs(chess.square_rank(sq) - 3.5)


def move_features(board: chess.Board, move: chess.Move, ph: int | None = None) -> np.ndarray:
    f = np.zeros(N_TRAITS, dtype=np.float32)
    piece = board.piece_type_at(move.from_square)
    ph = phase(board) if ph is None else ph
    f[ph * 6 + PIECES.index(piece)] = 1
    k = 18
    f[k] = board.is_capture(move)
    f[k + 1] = board.gives_check(move)
    f[k + 2] = board.is_castling(move)
    forward = chess.square_rank(move.to_square) - chess.square_rank(move.from_square)
    if board.turn == chess.BLACK:
        forward = -forward
    f[k + 3] = piece == chess.PAWN and forward > 0
    f[k + 4] = piece != chess.PAWN and forward < 0
    f[k + 5] = _center(move.to_square) < _center(move.from_square)
    them = not board.turn
    if piece == chess.QUEEN:
        f[k + 6] = any(board.piece_type_at(a) == chess.QUEEN for a in board.attackers(them, move.to_square))
    f[k + 7] = piece not in (chess.PAWN, chess.KING) and board.is_attacked_by(them, move.to_square) and not board.is_attacked_by(board.turn, move.to_square)
    f[k + 8] = piece == chess.KING and ph < 2 and not board.is_castling(move)
    f[k + 9] = chess.square_distance(move.from_square, move.to_square) >= 4
    return f
