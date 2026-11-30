"""Build training shards from Lichess games that have engine evals.

Input: the monthly dumps from https://database.lichess.org (`.pgn.zst`, games with `[%eval]` comments),
plain `.pgn` files, or Lichess API exports (`.ndjson` with `analysis`).

For every sampled position we store:
- planes: the board before the move, from the mover's side (18×8×8);
- rating: the mover's rating;
- win: the mover's win probability before the move (from the engine eval);
- mistake: 1 if the move dropped the mover's win chance by ≥ 10 points (Lichess's "mistake").

Usage:
  python -m repcoach_ml.dataset lichess_db_standard_rated_2026-10.pgn.zst out/ --max-positions 2000000
"""

import argparse
import hashlib
import io
import json
import random
import re
from collections.abc import Iterator
from pathlib import Path

import chess
import chess.pgn
import numpy as np

from .encode import MATE_CP, MISTAKE_LOSS, encode_board, win_pct

_EVAL = re.compile(r"\[%eval\s+(#?)(-?\d+(?:\.\d+)?)\]")


def _open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".zst":
        import zstandard

        fh = path.open("rb")
        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(fh), encoding="utf-8", errors="replace")
    return path.open(encoding="utf-8", errors="replace")


def _cp_from_comment(comment: str) -> int | None:
    m = _EVAL.search(comment or "")
    if not m:
        return None
    if m.group(1) == "#":
        return MATE_CP if float(m.group(2)) > 0 else -MATE_CP
    return int(round(float(m.group(2)) * 100))


def _truncation_errors() -> tuple[type[BaseException], ...]:
    try:
        import zstandard

        return (zstandard.ZstdError, EOFError)
    except ImportError:  # pragma: no cover
        return (EOFError,)


def pgn_texts(fh: io.TextIOBase) -> Iterator[str]:
    """Split a PGN stream into one text per game without parsing it.

    Stops quietly if the stream is cut off (a partial download of a monthly file), dropping the
    unfinished game.
    """
    buf: list[str] = []
    in_moves = False
    try:
        for line in fh:
            if line.startswith("["):
                if in_moves:
                    yield "".join(buf)
                    buf, in_moves = [], False
            elif line.strip():
                in_moves = True
            buf.append(line)
    except _truncation_errors():
        return
    if in_moves:
        yield "".join(buf)


def games_from_pgn(path: Path, progress_every: int = 0) -> Iterator[tuple[str, list[str], list[int | None], int, int]]:
    """(game_key, sans, white-POV evals after each move, white_elo, black_elo).

    Only games with engine evals are parsed; the rest are skipped on a cheap text check, which matters
    because monthly dumps hold ~90 million games and only a small share carry evals.
    """
    seen = kept = 0
    with _open_text(path) as fh:
        for text in pgn_texts(fh):
            seen += 1
            if progress_every and seen % progress_every == 0:
                print(f"  read {seen:,} games, {kept:,} with evals", flush=True)
            if "%eval" not in text:
                continue
            game = chess.pgn.read_game(io.StringIO(text))
            if game is None or game.next() is None:
                continue
            h = game.headers
            if h.get("Variant", "Standard") != "Standard" or "%eval" not in game.next().comment:
                continue
            try:
                we, be = int(h.get("WhiteElo", "")), int(h.get("BlackElo", ""))
            except ValueError:
                continue
            board = game.board()
            sans, evals = [], []
            for node in game.mainline():
                sans.append(board.san(node.move))
                board.push(node.move)
                evals.append(_cp_from_comment(node.comment))
            key = h.get("Site", "") or "|".join(sans[:20])
            kept += 1
            yield key, sans, evals, we, be


def games_from_ndjson(path: Path) -> Iterator[tuple[str, list[str], list[int | None], int, int]]:
    with path.open() as fh:
        for line in fh:
            g = json.loads(line)
            if g.get("variant", "standard") != "standard" or not g.get("analysis"):
                continue
            w, b = g["players"].get("white", {}), g["players"].get("black", {})
            if "rating" not in w or "rating" not in b:
                continue
            evals = []
            for a in g["analysis"]:
                if "mate" in a:
                    evals.append(MATE_CP if a["mate"] > 0 else -MATE_CP)
                else:
                    evals.append(a.get("eval"))
            yield g["id"], g["moves"].split(), evals, w["rating"], b["rating"]


def positions(game, sample_rate: float, rng: random.Random, skip_opening_plies: int = 8):
    _key, sans, evals, we, be = game
    board = chess.Board()
    prev = 20  # start position eval
    for i, san in enumerate(sans):
        mover_white = board.turn == chess.WHITE
        cur = evals[i] if i < len(evals) else None
        if cur is not None and prev is not None and i >= skip_opening_plies and rng.random() < sample_rate:
            sign = 1 if mover_white else -1
            before, after = win_pct(sign * prev), win_pct(sign * cur)
            yield encode_board(board), (we if mover_white else be), before / 100.0, int(before - after >= MISTAKE_LOSS)
        try:
            board.push_san(san)
        except ValueError:
            return
        prev = cur


def split_of(key: str, val_fraction: float) -> str:
    """Deterministic split by game, so a game's positions never land in both sets."""
    h = int(hashlib.sha1(key.encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "val" if h < val_fraction else "train"


def build(
    inputs: list[Path],
    out: Path,
    max_positions: int,
    sample_rate: float,
    shard_size: int,
    val_fraction: float,
    seed: int,
    progress_every: int = 0,
) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    bufs = {s: {"planes": [], "rating": [], "win": [], "mistake": []} for s in ("train", "val")}
    counts = {"train": 0, "val": 0}
    shard_no = {"train": 0, "val": 0}

    def flush(split: str) -> None:
        b = bufs[split]
        if not b["planes"]:
            return
        np.savez_compressed(
            out / f"{split}-{shard_no[split]:04d}.npz",
            planes=np.stack(b["planes"]),
            rating=np.array(b["rating"], dtype=np.float32),
            win=np.array(b["win"], dtype=np.float32),
            mistake=np.array(b["mistake"], dtype=np.uint8),
        )
        shard_no[split] += 1
        for v in b.values():
            v.clear()

    total = 0
    for path in inputs:
        games = games_from_ndjson(path) if path.suffix == ".ndjson" else games_from_pgn(path, progress_every)
        for game in games:
            split = split_of(game[0], val_fraction)
            for planes, rating, win, mistake in positions(game, sample_rate, rng):
                b = bufs[split]
                b["planes"].append(planes)
                b["rating"].append(rating)
                b["win"].append(win)
                b["mistake"].append(mistake)
                counts[split] += 1
                total += 1
                if len(b["planes"]) >= shard_size:
                    flush(split)
            if total >= max_positions:
                break
        if total >= max_positions:
            break
    flush("train")
    flush("val")
    meta = {"positions": counts, "inputs": [str(p) for p in inputs], "sample_rate": sample_rate}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    return meta


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--max-positions", type=int, default=2_000_000)
    ap.add_argument("--sample-rate", type=float, default=0.25, help="fraction of positions kept per game")
    ap.add_argument("--shard-size", type=int, default=200_000)
    ap.add_argument("--val-fraction", type=float, default=0.05)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--progress-every", type=int, default=200_000, help="print progress every N games read (0 = quiet)")
    a = ap.parse_args()
    meta = build(a.inputs, a.out, a.max_positions, a.sample_rate, a.shard_size, a.val_fraction, a.seed, a.progress_every)
    print(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
