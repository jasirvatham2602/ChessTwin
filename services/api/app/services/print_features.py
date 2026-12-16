"""What each decision says about style, measured against what a typical player would do in the same position.

For every move of a game (both players' moves), the base policy network gives the probability that a player of
that rating picks each legal move. For a yes/no property of a move ("gives check", "trades queens") the expected
rate is the sum of those probabilities over the moves that have it. Style is the gap between what was played and
what was expected, so a player isn't called aggressive because their openings happen to offer more checks.

Results are kept per game (GameTraits), so a new import only costs the new games and any period can be compared.
"""

from __future__ import annotations

import chess
import numpy as np

# Raise when the meaning of a property changes: stored rows of older versions are measured again.
VERSION = 1

# property -> (region, sign). A negative sign means more of it is *less* of that tendency.
PROPERTIES: dict[str, tuple[str, int]] = {
    "check": ("queen", 1),
    "king_zone": ("queen", 1),  # a piece or pawn lands within two squares of the enemy king
    "keeps_queens": ("queen", 1),  # queens could come off, and stay on
    "surprise": ("knight", 1),  # moves that few players of this rating would choose
    "sharpens": ("knight", 1),  # leaves more captures on the board than before
    "quiet": ("bishop", 1),  # a piece improves its square: no capture, no check, no pawn move
    "centralizes": ("bishop", 1),
    "pawn_break": ("pawn", 1),  # a pawn attacks a pawn
    "pawn_advance": ("pawn", 1),
    "retreat": ("king", 1),
    "king_safety": ("king", 1),  # castling, or a king move before the endgame
    "guards": ("king", 1),  # defends an attacked piece
    "trade": ("rook", 1),  # an even exchange of pieces
    "king_walk": ("rook", 1),  # an active king in the endgame
}
REGIONS = ("queen", "knight", "bishop", "pawn", "king", "rook")
NAMES = list(PROPERTIES)
VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
MIN_PLY = 9  # the first four moves are habit, not decisions
TAIL = 0.005  # moves less likely than this barely change the expected rate, and are skipped


def _center(sq: int) -> float:
    return max(abs(chess.square_file(sq) - 3.5), abs(chess.square_rank(sq) - 3.5))


def _captures(board: chess.Board) -> int:
    """Pieces and pawns under attack by the other side, for both sides (cheap, no move generation)."""
    n = 0
    for color in chess.COLORS:
        mine = board.occupied_co[color]
        for sq in chess.SquareSet(board.occupied_co[not color]):
            if board.attackers_mask(color, sq) & mine:
                n += 1
    return n


class Position:
    """The parts of a position every candidate move is compared with."""

    def __init__(self, board: chess.Board, phase: str):
        self.board, self.phase = board, phase
        us, them = board.turn, not board.turn
        self.tension = _captures(board)
        self.enemy_king = board.king(them)
        self.queens = bool(board.pieces(chess.QUEEN, us)) and bool(board.pieces(chess.QUEEN, them))
        self.can_trade_queens = self.queens and any(
            board.piece_type_at(m.from_square) == chess.QUEEN and board.piece_type_at(m.to_square) == chess.QUEEN for m in board.generate_legal_captures()
        )
        # Our pieces that are attacked and not defended, the ones a defensive move would look after.
        self.loose = [
            sq for sq in chess.SquareSet(board.occupied_co[us])
            if board.piece_type_at(sq) not in (chess.PAWN, chess.KING) and board.is_attacked_by(them, sq) and not board.is_attacked_by(us, sq)
        ]

    def applies(self) -> np.ndarray:
        """Which properties mean something here. The rest are neither played nor expected."""
        end = self.phase == "endgame"
        on = dict.fromkeys(NAMES, True)
        on.update(
            check=not end, king_zone=not end, keeps_queens=self.can_trade_queens, quiet=not end, centralizes=not end,
            pawn_advance=not end, king_safety=not end, guards=bool(self.loose), king_walk=end, surprise=True,
        )
        return np.array([on[n] for n in NAMES])

    def of(self, move: chess.Move) -> np.ndarray:
        b = self.board
        us, them = b.turn, not b.turn
        piece = b.piece_type_at(move.from_square)
        taken = b.piece_type_at(move.to_square) or (chess.PAWN if b.is_en_passant(move) else None)
        forward = chess.square_rank(move.to_square) - chess.square_rank(move.from_square)
        if us == chess.BLACK:
            forward = -forward
        castling = b.is_castling(move)
        check = b.gives_check(move)
        guarded = b.is_attacked_by(them, move.to_square)
        brk = False
        if piece == chess.PAWN and not taken:
            hits = chess.BB_PAWN_ATTACKS[us][move.to_square] & b.pieces_mask(chess.PAWN, them)
            brk = bool(hits)
        b.push(move)
        tension = _captures(b)
        guards = any(b.is_attacked_by(us, move.to_square if sq == move.from_square else sq) or not b.is_attacked_by(them, move.to_square if sq == move.from_square else sq)
                     for sq in self.loose) if self.loose else False
        b.pop()
        f = {
            "check": check,
            "king_zone": piece != chess.KING and chess.square_distance(move.to_square, self.enemy_king) <= 2,
            "keeps_queens": not (piece == chess.QUEEN and taken == chess.QUEEN),
            "surprise": 0.0,  # filled in from the probabilities
            "sharpens": tension > self.tension,
            "quiet": piece not in (chess.PAWN, chess.KING) and not taken and not check,
            "centralizes": piece not in (chess.PAWN, chess.KING) and not taken and _center(move.to_square) < _center(move.from_square),
            "pawn_break": brk,
            "pawn_advance": piece == chess.PAWN and not taken,
            "retreat": piece not in (chess.PAWN, chess.KING) and forward < 0 and not taken,
            "king_safety": castling or piece == chess.KING,
            "guards": guards,
            "trade": taken not in (None, chess.PAWN) and VALUE[taken] == VALUE[piece] and guarded,
            "king_walk": piece == chess.KING and _center(move.to_square) < _center(move.from_square),
        }
        return np.array([float(f[n]) for n in NAMES])


SURPRISE = NAMES.index("surprise")


def measure(board: chess.Board, move: chess.Move, phase: str, moves: list[chess.Move], logits: np.ndarray) -> np.ndarray:
    """(3, properties): what was played, what was expected, and whether the property applies."""
    z = logits - logits.max()
    p = np.exp(z)
    p /= p.sum()
    pos = Position(board, phase)
    on = pos.applies()
    played = pos.of(move)
    keep = [i for i in np.argsort(-p) if p[i] >= TAIL]
    total = p[keep].sum()
    expected = sum((p[i] / total) * pos.of(moves[i]) for i in keep)
    # Surprise in nats, capped so that one strange move can't define a player; expected = the position's entropy.
    cap = 6.0
    s = np.minimum(-np.log(p + 1e-9), cap)
    played[SURPRISE] = s[moves.index(move)]
    expected[SURPRISE] = float((p * s).sum())
    return np.stack([played * on, expected * on, on.astype(float)])
