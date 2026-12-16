"""How much material a move gives away, by a short capture-only search.

The twin's network sees patterns, not tactics: it learns that a player likes checks and queen moves, but
can't tell a check that wins from one that hangs the queen. This catches the obvious cases (a piece left
where it can be taken for nothing, a queen "sacrificed" with no follow-up) so the twin doesn't play them
far more often than the player really would.
"""

from __future__ import annotations

import chess

VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}
MATE = 1000


def material(board: chess.Board) -> int:
    """Material balance from the side to move's point of view."""
    s = 0
    for piece in board.piece_map().values():
        v = VALUE[piece.piece_type]
        s += v if piece.color == board.turn else -v
    return s


def _gain(board: chess.Board, move: chess.Move) -> int:
    g = VALUE[chess.PAWN] if board.is_en_passant(move) else 0
    captured = board.piece_at(move.to_square)
    if captured:
        g = VALUE[captured.piece_type]
    if move.promotion:
        g += VALUE[move.promotion] - 1
    return g


def qsearch(board: chess.Board, alpha: int = -MATE, beta: int = MATE, depth: int = 6) -> int:
    """Material after the best sequence of captures, from the side to move's point of view."""
    if board.is_checkmate():
        return -MATE
    stand = material(board)
    if depth == 0 or stand >= beta:
        return stand
    alpha = max(alpha, stand)
    caps = [m for m in board.legal_moves if board.is_capture(m) or m.promotion]
    caps.sort(key=lambda m: -_gain(board, m))
    for m in caps:
        board.push(m)
        score = -qsearch(board, -beta, -alpha, depth - 1)
        board.pop()
        if score >= beta:
            return score
        alpha = max(alpha, score)
    return alpha


def losses(board: chess.Board, moves: list[chess.Move], *, against_best: bool = False) -> list[int]:
    """For each move: how much material it throws away (0 for most moves).

    A move loses material when, after the opponent's best captures, the mover ends up worse than both the
    best move available and the current balance. Moves that mate, or win the material back, lose nothing.
    """
    now = material(board)
    vals = []
    for m in moves:
        board.push(m)
        v = MATE if board.is_checkmate() else -qsearch(board)
        board.pop()
        vals.append(v)
    ref = max(vals) if against_best else min(max(vals), now)
    return [max(0, ref - v) for v in vals]
