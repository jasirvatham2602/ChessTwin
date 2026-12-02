"""A tiny UCI engine for tests: scores positions by material (White's point of view in centipawns,
reported from the side to move, as real engines do). Lets the Stockfish worker be tested without Stockfish.

With searchmoves or MultiPV it scores each move by looking one reply ahead, so a queen left where it can be taken
shows up as lost (what the twin's engine check needs)."""

import sys

import chess

VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300, chess.ROOK: 500, chess.QUEEN: 900}


def material(board: chess.Board) -> int:
    return sum(v * (len(board.pieces(p, chess.WHITE)) - len(board.pieces(p, chess.BLACK))) for p, v in VALUES.items())


def two_ply(board: chess.Board, move: chess.Move) -> int:
    """The mover's material after this move and the opponent's best reply, in centipawns."""
    side = 1 if board.turn == chess.WHITE else -1
    board.push(move)
    if board.is_checkmate():
        board.pop()
        return 100_000
    worst = None
    for reply in board.legal_moves:
        board.push(reply)
        v = side * material(board)
        board.pop()
        worst = v if worst is None else min(worst, v)
    board.pop()
    return side * material(board) if worst is None else worst


def main() -> None:
    board = chess.Board()
    multipv = 1
    for line in sys.stdin:
        cmd = line.strip()
        if cmd == "uci":
            print(
                "id name FakeFish\nid author tests\noption name Threads type spin default 1 min 1 max 8\n"
                "option name Hash type spin default 16 min 1 max 1024\noption name MultiPV type spin default 1 min 1 max 500\nuciok",
                flush=True,
            )
        elif cmd == "isready":
            print("readyok", flush=True)
        elif cmd.startswith("position"):
            parts = cmd.split()
            if parts[1] == "startpos":
                board = chess.Board()
                rest = parts[2:]
            else:
                fen_end = parts.index("moves") if "moves" in parts else len(parts)
                board = chess.Board(" ".join(parts[2:fen_end]))
                rest = parts[fen_end:]
            if rest and rest[0] == "moves":
                for uci in rest[1:]:
                    board.push_uci(uci)
        elif cmd.startswith("setoption name MultiPV value"):
            multipv = int(cmd.split()[-1])
        elif cmd.startswith("go") and ("searchmoves" in cmd or multipv > 1):
            parts = cmd.split()
            only = parts[parts.index("searchmoves") + 1 :] if "searchmoves" in parts else None
            moves = [m for m in board.legal_moves if only is None or m.uci() in only]
            scored = sorted(((two_ply(board, m), m) for m in moves), key=lambda t: -t[0])[:multipv]
            for k, (score, m) in enumerate(scored, 1):
                print(f"info depth 2 seldepth 2 multipv {k} score cp {score} nodes 1 pv {m.uci()}", flush=True)
            print(f"bestmove {scored[0][1].uci()}" if scored else "bestmove 0000", flush=True)
        elif cmd.startswith("go"):
            score = material(board) * (1 if board.turn == chess.WHITE else -1)
            best = next(iter(board.legal_moves)).uci()
            print(f"info depth 1 seldepth 1 score cp {score} nodes 1 pv {best}", flush=True)
            print(f"bestmove {best}", flush=True)
        elif cmd == "quit":
            return


if __name__ == "__main__":
    main()
