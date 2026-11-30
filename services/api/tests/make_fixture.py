"""Generate deterministic synthetic games in Lichess's NDJSON export format for tests and offline demos.

Planted patterns the tests check for:
- results: 'testplayer' over-performs in the Sicilian (as Black), under-performs in the QGD (as White);
- move quality: extra mistakes in closed-center positions and under time pressure.

Usage: python -m tests.make_fixture > tests/fixtures/testplayer.ndjson
"""

import json
import random
import sys

import chess

from app.services.chessmath import phase_of
from app.services.features import in_time_pressure, position_features

USER = "testplayer"

OPENINGS = [
    # (moves, eco, name, player color, player win probability)
    ("e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6", "B90", "Sicilian Defense: Najdorf Variation", "black", 0.70),
    ("e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6", "B34", "Sicilian Defense: Accelerated Dragon", "black", 0.62),
    ("d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7", "D53", "Queen's Gambit Declined: Modern Variation", "white", 0.28),
    ("d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5", "D35", "Queen's Gambit Declined: Exchange Variation", "white", 0.30),
    ("e4 e5 Nf3 Nc6 Bb5 a6", "C68", "Ruy Lopez: Morphy Defense", "white", 0.50),
    ("e4 e6 d4 d5 Nc3 Bb4", "C15", "French Defense: Winawer Variation", "black", 0.45),
]
WEIGHTS = [14, 8, 14, 8, 10, 6]
VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 320, chess.ROOK: 500, chess.QUEEN: 900}


def material(board: chess.Board) -> int:
    return sum(
        v * (len(board.pieces(pt, chess.WHITE)) - len(board.pieces(pt, chess.BLACK))) for pt, v in VALUES.items()
    )


def play_out(rng: random.Random, board: chess.Board, plies: int) -> None:
    for _ in range(plies):
        legal = list(board.legal_moves)
        if not legal or board.is_game_over():
            return
        captures = [m for m in legal if board.is_capture(m)]
        pool = captures if captures and rng.random() < 0.4 else legal
        board.push(rng.choice(pool))


def make_game(rng: random.Random, i: int) -> dict:
    moves, eco, name, pcolor, p_win = rng.choices(OPENINGS, weights=WEIGHTS)[0]
    board = chess.Board()
    sans = []
    for san in moves.split():
        sans.append(san)
        board.push_san(san)
    replay = board.copy()
    play_out(rng, board, rng.randint(30, 70))
    sans += [replay.san_and_push(m) for m in board.move_stack[len(sans) :]]

    r = rng.random()
    if r < p_win:
        winner = pcolor
    elif r < p_win + 0.12:
        winner = None
    else:
        winner = "black" if pcolor == "white" else "white"

    # Evals drift toward the eventual winner, plus material and noise (White's POV).
    analysis, clocks, b = [], [], chess.Board()
    clock = {True: 18000, False: 18000}
    drift_dir = 0 if winner is None else (1 if winner == "white" else -1)
    player_is_white = pcolor == "white"
    phase = "opening"
    for k, san in enumerate(sans):
        mover = b.turn
        penalty = 0
        best = None
        if mover == player_is_white:
            if position_features(b, phase).structure == "closed":
                penalty += 90
            if in_time_pressure(clock[mover], 180):
                penalty += 110
            if penalty:
                # A deterministic "better" alternative (no rng use, so the rest of the data is unchanged).
                played = b.parse_san(san)
                alternatives = sorted(m.uci() for m in b.legal_moves if m != played)
                best = alternatives[0] if alternatives else None
        b.push_san(san)
        phase = phase_of(b, k + 1, phase)
        drift = drift_dir * min(600, 12 * k)
        cp = int(0.6 * material(b) + drift + rng.gauss(0, 40))
        cp -= penalty if player_is_white else -penalty  # the player's move gave something away
        analysis.append({"eval": cp, **({"best": best} if best else {})})
        clock[mover] = max(50, clock[mover] - rng.randint(100, 900))
        clocks.append(clock[mover])

    p_rating = 1500 + rng.randint(-30, 30)
    o_rating = int(rng.gauss(1500, 90))
    me = {"user": {"name": "TestPlayer", "id": USER}, "rating": p_rating}
    opp = {"user": {"name": f"opp{i}", "id": f"opp{i}"}, "rating": o_rating}
    game = {
        "id": f"g{i:07d}",
        "rated": True,
        "variant": "standard",
        "speed": "blitz" if i % 3 else "rapid",
        "perf": "blitz",
        "createdAt": 1_760_000_000_000 + i * 3_600_000,
        "lastMoveAt": 1_760_000_000_000 + i * 3_600_000 + 600_000,
        "status": "resign" if winner else "draw",
        "players": {pcolor: me, ("black" if pcolor == "white" else "white"): opp},
        "opening": {"eco": eco, "name": name, "ply": len(moves.split())},
        "moves": " ".join(sans),
        "clocks": clocks,
        "clock": {"initial": 180, "increment": 0, "totalTime": 180},
    }
    if winner:
        game["winner"] = winner
    if i % 10 != 0:  # 10% of games have no engine analysis, like real Lichess data
        game["analysis"] = analysis
    return game


def main(n: int = 240, seed: int = 4) -> None:
    rng = random.Random(seed)
    games = [make_game(rng, i) for i in range(n)]
    # Edge cases the importer must handle.
    games.append({**games[0], "id": "aborted01", "status": "aborted"})
    games.append({**games[1], "id": "variant01", "variant": "chess960"})
    ai = dict(games[2], id="aivsme01")
    ai["players"] = dict(ai["players"])
    other = "black" if ai["players"].get("white", {}).get("user", {}).get("id") == USER else "white"
    ai["players"][other] = {"aiLevel": 4}
    games.append(ai)
    games.sort(key=lambda g: -g["createdAt"])  # Lichess streams newest first
    for g in games:
        sys.stdout.write(json.dumps(g) + "\n")


if __name__ == "__main__":
    main()
