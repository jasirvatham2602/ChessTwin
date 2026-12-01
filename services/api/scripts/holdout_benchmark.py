"""Held-out benchmark across many real players: do the findings predict their newer games?

Picks players with many engine-analyzed games from a Lichess database file (database.lichess.org,
CC0), imports each into a scratch database, and runs the held-out check (findings from the older
80% of games, re-measured on the newest 20%). Reports, pooled over all players, how often the
filtered findings hold up, compared with raw differences (no statistical filters) and with chance.

    python scripts/holdout_benchmark.py lichess_db_standard_rated_2026-10.pgn.zst --players 40 --min-games 150
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

HEADER = re.compile(r'^\[(White|Black) "([^"]+)"\]', re.M)


def open_text(path: Path) -> io.TextIOBase:
    if path.suffix == ".zst":
        import zstandard

        return io.TextIOWrapper(zstandard.ZstdDecompressor().stream_reader(path.open("rb")), encoding="utf-8", errors="replace")
    return path.open(encoding="utf-8", errors="replace")


def games(fh):
    """Game texts from a PGN stream; stops quietly at a cut-off end."""
    buf, in_moves = [], False
    try:
        for line in fh:
            if line.startswith("["):
                if in_moves:
                    yield "".join(buf)
                    buf, in_moves = [], False
            elif line.strip():
                in_moves = True
            buf.append(line)
    except Exception:  # truncated .zst download
        return
    if in_moves:
        yield "".join(buf)


def pick_players(path: Path, n: int, min_games: int, max_games: int) -> dict[str, list[str]]:
    by_player: dict[str, list[str]] = defaultdict(list)
    seen = 0
    with open_text(path) as fh:
        for text in games(fh):
            seen += 1
            if seen % 1_000_000 == 0:
                print(f"  scanned {seen:,} games", flush=True)
            if "%eval" not in text:
                continue
            for _, name in HEADER.findall(text):
                if len(by_player[name]) < max_games:
                    by_player[name].append(text)
    ranked = sorted((p for p in by_player if len(by_player[p]) >= min_games), key=lambda p: -len(by_player[p]))
    print(f"{seen:,} games scanned; {len(ranked)} players with at least {min_games} analyzed games", flush=True)
    return {p: by_player[p] for p in ranked[:n]}


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (100 * (c - m) / d, 100 * (c + m) / d)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pgn", type=Path)
    ap.add_argument("--players", type=int, default=40)
    ap.add_argument("--min-games", type=int, default=150)
    ap.add_argument("--max-games", type=int, default=600)
    ap.add_argument("--db", default="/tmp/holdout-bench.db")
    ap.add_argument("--out", type=Path, default=Path("holdout-benchmark.json"))
    args = ap.parse_args()

    if os.path.exists(args.db):
        os.remove(args.db)
    os.environ["CHESSAPP_DATABASE_URL"] = f"sqlite:///{args.db}"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from app.db import SessionLocal, run_migrations
    from app.services.importer import import_pgn_text
    from app.services.validation import validate

    t0 = time.time()
    chosen = pick_players(args.pgn, args.players, args.min_games, args.max_games)
    run_migrations()
    rows = []
    for i, (name, texts) in enumerate(chosen.items(), 1):
        s = SessionLocal()
        try:
            player, stored, _ = import_pgn_text(s, f"pgn:{name}", "\n\n".join(texts))
            v = validate(s, player)
        finally:
            s.close()
        b = v.get("baseline") or {"checked": 0, "held_up": 0}
        rows.append({"player": name, "games": stored, "train_games": v["train_games"], "test_games": v["test_games"],
                     "held_up": v["held_up"], "checked": v["checked"], "baseline_held_up": b["held_up"], "baseline_checked": b["checked"]})
        print(f"[{i}/{len(chosen)}] {name}: {stored} games; filtered {v['held_up']}/{v['checked']}, raw {b['held_up']}/{b['checked']}  ({time.time() - t0:.0f}s)", flush=True)

    k, n = sum(r["held_up"] for r in rows), sum(r["checked"] for r in rows)
    bk, bn = sum(r["baseline_held_up"] for r in rows), sum(r["baseline_checked"] for r in rows)
    summary = {
        "players": len(rows),
        "filtered": {"held_up": k, "checked": n, "pct": round(100 * k / n, 1) if n else None, "ci95": [round(x, 1) for x in wilson(k, n)]},
        "raw_differences": {"held_up": bk, "checked": bn, "pct": round(100 * bk / bn, 1) if bn else None, "ci95": [round(x, 1) for x in wilson(bk, bn)]},
        "chance_pct": 50,
        "per_player": rows,
    }
    args.out.write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: v for k, v in summary.items() if k != "per_player"}, indent=2))


if __name__ == "__main__":
    main()
