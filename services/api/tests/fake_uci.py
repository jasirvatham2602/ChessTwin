"""A tiny UCI engine for tests: scores positions by material (White's point of view in centipawns,
reported from the side to move, as real engines do). Lets the Stockfish worker be tested without Stockfish."""

import sys

import chess

VALUES = {chess.PAWN: 100, chess.KNIGHT: 300, chess.BISHOP: 300, chess.ROOK: 500, chess.QUEEN: 900}


def material(board: chess.Board) -> int:
    return sum(v * (len(board.pieces(p, chess.WHITE)) - len(board.pieces(p, chess.BLACK))) for p, v in VALUES.items())


def main() -> None:
    board = chess.Board()
    for line in sys.stdin:
        cmd = line.strip()
        if cmd == "uci":
            print("id name FakeFish\nid author tests\noption name Threads type spin default 1 min 1 max 8\nuciok", flush=True)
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
        elif cmd.startswith("go"):
            score = material(board) * (1 if board.turn == chess.WHITE else -1)
            best = next(iter(board.legal_moves)).uci()
            print(f"info depth 1 seldepth 1 score cp {score} nodes 1 pv {best}", flush=True)
            print(f"bestmove {best}", flush=True)
        elif cmd == "quit":
            return


if __name__ == "__main__":
    main()
