"""Command-line helpers.

  python -m app.cli lichess <username> [--max 500] [--perf blitz rapid]
  python -m app.cli chesscom <username> [--max 500]
  python -m app.cli pgn <games.pgn> <name-in-pgn>
  python -m app.cli analyze <handle> [--games 100] [--depth 12]   # Stockfish for unanalyzed games
  python -m app.cli file <path.ndjson> <username>     # offline: import a saved Lichess export
"""

import argparse
import json
from pathlib import Path

from .db import SessionLocal, run_migrations
from .services.engine import analyze_player
from .services.importer import find_player, get_or_create_player, import_games, import_pgn_text, run_lichess_import
from .services.insights import rebuild_insights


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    lic = sub.add_parser("lichess", help="import a user's games from the Lichess API")
    lic.add_argument("username")
    lic.add_argument("--max", type=int, default=None)
    lic.add_argument("--perf", nargs="*", default=None)
    cc = sub.add_parser("chesscom", help="import a user's games from Chess.com")
    cc.add_argument("username")
    cc.add_argument("--max", type=int, default=None)
    pg = sub.add_parser("pgn", help="import games from a PGN file for the named player")
    pg.add_argument("path", type=Path)
    pg.add_argument("username", help="the player's name as written in the PGN headers")
    an = sub.add_parser("analyze", help="run Stockfish over games without engine analysis")
    an.add_argument("handle", help="e.g. 'name', 'chesscom:name' or 'pgn:name'")
    an.add_argument("--games", type=int, default=100)
    an.add_argument("--depth", type=int, default=None)
    va = sub.add_parser("validate", help="check findings from older games against the newest games")
    va.add_argument("handle")
    ce = sub.add_parser("coach-eval", help="grade the coach on ~50 questions built from a player's own statistics")
    ce.add_argument("handle")
    ce.add_argument("--limit", type=int, default=None)
    ce.add_argument("--out", type=Path, default=None, help="save every question, answer and grade as JSON")
    bi = sub.add_parser("bench-import", help="time a live Lichess import and compare the totals with Lichess's own")
    bi.add_argument("username")
    bi.add_argument("--max", type=int, default=5000)
    ac = sub.add_parser("accuracy-check", help="compare per-game accuracy with Lichess's own figures for analyzed games")
    ac.add_argument("username")
    ac.add_argument("--games", type=int, default=100)
    fil = sub.add_parser("file", help="import games from a Lichess NDJSON export file")
    fil.add_argument("path", type=Path)
    fil.add_argument("username")
    args = parser.parse_args()

    run_migrations()
    if args.cmd in ("lichess", "chesscom"):
        handle = args.username if args.cmd == "lichess" else f"chesscom:{args.username}"
        run_lichess_import(SessionLocal, handle, args.max, getattr(args, "perf", None))
        s = SessionLocal()
        p = get_or_create_player(s, handle)
        print(f"{p.display_name}: status={p.import_status} stored={p.import_done} skipped={p.import_skipped}")
        if p.import_error:
            print("error:", p.import_error)
    elif args.cmd == "pgn":
        s = SessionLocal()
        p, stored, skipped = import_pgn_text(s, args.username, args.path.read_text(errors="replace"))
        print(f"{p.handle}: stored={stored} skipped={skipped}")
    elif args.cmd == "validate":
        from .services.validation import validate

        s = SessionLocal()
        p = find_player(s, args.handle)
        if p is None:
            raise SystemExit(f"No player '{args.handle}'.")
        r = validate(s, p)
        print(r["message"])
        for f in r["findings"]:
            verdict = {True: "holds up", False: "doesn't hold", None: "too few newer moves"}[f["holds_up"]]
            print(f"  {f['kind']:9} {f['label']:32} older {f['train_diff']:+.2f}  newer {f['test_diff'] if f['test_diff'] is not None else '-'}  {verdict}")
        print(f"{r['held_up']} of {r['checked']} findings hold up in the newer games.")
    elif args.cmd == "coach-eval":
        from .services import coach_eval

        s = SessionLocal()
        p = find_player(s, args.handle)
        if p is None:
            raise SystemExit(f"No player '{args.handle}'. Import games first.")

        def show(i, n, g):
            mark = "pass" if g["passed"] else "FAIL"
            print(f"[{i:2}/{n}] {mark}  {g['question']}" + ("" if g["passed"] else f"\n         {'; '.join(g['problems'])}"), flush=True)

        r = coach_eval.run(s, p, args.limit, show)
        print(f"\n{r['mode']} coach: {r['passed']} of {r['cases']} passed ({r['pct']}%). By category: {r['by_category']}")
        if args.out:
            args.out.write_text(json.dumps(r, indent=2))
            print(f"saved {args.out}")
    elif args.cmd == "bench-import":
        from .services import live_checks

        live_checks.bench_import(SessionLocal, args.username, args.max)
    elif args.cmd == "accuracy-check":
        from .services import live_checks

        live_checks.accuracy_check(SessionLocal, args.username, args.games)
    elif args.cmd == "analyze":
        s = SessionLocal()
        p = find_player(s, args.handle)
        if p is None:
            raise SystemExit(f"No player '{args.handle}'. Import games first.")
        n = analyze_player(s, p, args.games, args.depth, progress=lambda d, t: print(f"\ranalyzed {d}/{t}", end="", flush=True))
        print(f"\n{p.handle}: analyzed {n} games")
    else:
        s = SessionLocal()
        p = get_or_create_player(s, args.username)
        games = (json.loads(line) for line in args.path.read_text().splitlines() if line.strip())
        stored, skipped = import_games(s, p, games)
        rebuild_insights(s, p)
        p.import_status = "done"
        s.commit()
        print(f"{p.display_name}: stored={stored} skipped={skipped}")


if __name__ == "__main__":
    main()
