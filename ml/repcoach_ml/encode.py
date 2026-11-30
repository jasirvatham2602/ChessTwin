"""Board and rating encoding shared by training and inference.

The board is always shown from the side to move ("us" vs "them"), like Leela and Maia, so the
network doesn't have to learn everything twice.
"""

import chess
import numpy as np

PLANES = 18  # 6 own pieces, 6 opponent pieces, 4 castling rights, en passant, constant ones
_ORDER = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)


def encode_board(board: chess.Board) -> np.ndarray:
    """(18, 8, 8) uint8 planes from the side to move's point of view."""
    b = board if board.turn == chess.WHITE else board.mirror()
    planes = np.zeros((PLANES, 8, 8), dtype=np.uint8)
    for i, pt in enumerate(_ORDER):
        for sq in b.pieces(pt, chess.WHITE):
            planes[i, sq // 8, sq % 8] = 1
        for sq in b.pieces(pt, chess.BLACK):
            planes[6 + i, sq // 8, sq % 8] = 1
    planes[12] = b.has_kingside_castling_rights(chess.WHITE)
    planes[13] = b.has_queenside_castling_rights(chess.WHITE)
    planes[14] = b.has_kingside_castling_rights(chess.BLACK)
    planes[15] = b.has_queenside_castling_rights(chess.BLACK)
    if b.ep_square is not None and b.has_legal_en_passant():
        planes[16, b.ep_square // 8, b.ep_square % 8] = 1
    planes[17] = 1
    return planes


def encode_rating(rating: float) -> np.ndarray:
    """Rating features: centred and scaled, plus a square term for curvature."""
    r = (float(rating) - 1500.0) / 400.0
    return np.array([r, r * r], dtype=np.float32)


# Lichess's centipawn -> win% curve, as in the API service.
def win_pct(cp: float) -> float:
    cp = max(-1000.0, min(1000.0, cp))
    return 50 + 50 * (2 / (1 + np.exp(-0.00368208 * cp)) - 1)


MATE_CP = 10_000
MISTAKE_LOSS = 10.0  # win-chance points: Lichess's "mistake" threshold
