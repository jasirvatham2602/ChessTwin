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


# --- Lichess-style game accuracy --------------------------------------------------------------------
# Follows Lichess's published method (lila: AccuracyPercent): each move's accuracy comes from the drop in
# win chance, and the game figure averages a volatility-weighted mean with a harmonic mean, so a few
# blunders in a calm game count heavily. `accuracy-check` compares this with Lichess's own numbers.
START_CP_LICHESS = 15


def move_accuracy(win_before: float, win_after: float) -> float:
    """Accuracy (0-100) of one move from the mover's win chance before and after it."""
    if win_after >= win_before:
        return 100.0
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * (win_before - win_after)) - 3.166924740191411
    return max(0.0, min(100.0, raw + 1))  # +1: Lichess's bonus for imperfect analysis


def _stdev(xs: list[float]) -> float:
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def game_accuracy(cps_white: list[int], start_cp: int = START_CP_LICHESS, white_first: bool = True) -> dict[str, float | None]:
    """Accuracy per color from White-POV centipawn evals after every ply (mates as big centipawn values).

    `start_cp` and `white_first` describe the first position, for games that don't begin at the normal start."""
    if len(cps_white) < 2:
        return {"white": None, "black": None}
    wins = [win_pct(c) for c in [start_cp, *cps_white]]
    size = max(2, min(8, len(cps_white) // 10))
    windows = [wins[:size]] * max(0, min(size, len(wins)) - 2) + [wins[i : i + size] for i in range(len(wins) - size + 1)]
    weights = [max(0.5, min(12.0, _stdev(w))) for w in windows]
    per: dict[str, list[tuple[float, float]]] = {"white": [], "black": []}
    for i in range(len(wins) - 1):
        white = (i % 2 == 0) == white_first
        before, after = (wins[i], wins[i + 1]) if white else (100 - wins[i], 100 - wins[i + 1])
        per["white" if white else "black"].append((move_accuracy(before, after), weights[i] if i < len(weights) else weights[-1]))
    out: dict[str, float | None] = {}
    for color, xs in per.items():
        if not xs:
            out[color] = None
            continue
        weighted = sum(a * w for a, w in xs) / sum(w for _, w in xs)
        pos = [a for a, _ in xs if a > 0]
        harmonic = len(pos) / sum(1 / a for a in pos) if pos else 0.0
        out[color] = round((weighted + harmonic) / 2, 1)
    return out
