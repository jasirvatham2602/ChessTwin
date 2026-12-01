"""Checks against live Lichess data, run on a machine that can reach lichess.org.

- `bench_import`: times an import of up to 5,000 games into a scratch database, re-imports to confirm no
  duplicates, and compares win/draw/loss totals with the counts on the Lichess profile.
- `accuracy_check`: for games Lichess has analyzed, computes each player's accuracy from Lichess's own
  engine evals with this app's win-chance curve, and compares it with the accuracy Lichess reports.
"""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from ..config import settings
from ..models import Game, Player
from .chessmath import MATE_CP, game_accuracy
from .importer import run_import


def _client() -> httpx.Client:
    headers = {"User-Agent": settings.user_agent}
    if settings.lichess_token:
        headers["Authorization"] = f"Bearer {settings.lichess_token}"
    return httpx.Client(base_url=settings.lichess_base_url, headers=headers, timeout=httpx.Timeout(30, read=180))


def bench_import(_session_factory, username: str, max_games: int = 5000) -> dict:
    from ..db import run_migrations

    db = Path(tempfile.mkdtemp()) / "bench.db"
    url = f"sqlite:///{db}"
    run_migrations(url)
    factory = sessionmaker(bind=create_engine(url), expire_on_commit=False)

    print(f"Importing up to {max_games:,} games for {username} into a scratch database ({db})…", flush=True)
    t0 = time.time()
    run_import(factory, username, max_games)
    first = time.time() - t0
    with factory() as s:
        p = s.scalar(select(Player).where(Player.username == username.lower()))
        if p is None or p.import_status != "done":
            raise SystemExit(f"Import failed: {p.import_error if p else 'no player'}")
        stored, skipped = p.import_done, p.import_skipped
        results = Counter(dict(s.execute(select(Game.result, func.count()).where(Game.player_id == p.id).group_by(Game.result)).all()))
    t1 = time.time()
    run_import(factory, username, max_games)
    second = time.time() - t1
    with factory() as s:
        p = s.scalar(select(Player).where(Player.username == username.lower()))
        total = s.scalar(select(func.count()).select_from(Game).where(Game.player_id == p.id))

    with _client() as c:
        profile = c.get(f"/api/user/{username}").json()
    count = profile.get("count", {})
    out = {
        "games_stored": stored,
        "games_skipped": skipped,
        "seconds": round(first, 1),
        "games_per_second": round(stored / first, 1) if first else None,
        "reimport_new_games": total - stored,
        "reimport_seconds": round(second, 1),
        "ours": {"win": results["win"], "draw": results["draw"], "loss": results["loss"]},
        "lichess_profile": {"all": count.get("all"), "win": count.get("win"), "draw": count.get("draw"), "loss": count.get("loss")},
    }
    print(json.dumps(out, indent=2))
    print(f"\n{'PASS' if first < 300 else 'SLOW'}: {stored:,} games in {first:.0f} s (plan: 5,000 in under 5 minutes)")
    print(f"{'PASS' if out['reimport_new_games'] == 0 else 'CHECK'}: re-import added {out['reimport_new_games']} games")
    if count.get("all") and count["all"] <= max_games:
        same = all(out["ours"][k] + 0 == (count.get(k) or 0) for k in ("win", "draw", "loss"))
        print(f"{'PASS' if same else 'DIFFERENT'}: results vs. the Lichess profile (skipped variants and unfinished games can explain small gaps)")
    else:
        print(f"Totals: Lichess counts {count.get('all'):,} games in all, more than the {max_games:,} imported, so totals can't be compared directly.")
    return out


def _cps(analysis: list[dict]) -> list[int]:
    out = []
    for a in analysis:
        if "eval" in a:
            out.append(int(a["eval"]))
        elif "mate" in a:
            out.append(MATE_CP if a["mate"] > 0 else -MATE_CP)
        else:
            return []
    return out


def accuracy_check(_session_factory, username: str, n_games: int = 100) -> dict:
    params = {"max": n_games, "analysed": "true", "evals": "true", "accuracy": "true", "moves": "false", "opening": "false"}
    diffs: list[float] = []
    pairs: list[tuple[float, float]] = []
    with _client() as c, c.stream("GET", f"/api/games/user/{username}", params=params, headers={"Accept": "application/x-ndjson"}) as r:
        if r.status_code >= 400:
            raise SystemExit(f"Lichess returned HTTP {r.status_code}")
        for line in r.iter_lines():
            if not line.strip():
                continue
            g = json.loads(line)
            cps = _cps(g.get("analysis") or [])
            if not cps:
                continue
            ours = game_accuracy(cps)
            for color in ("white", "black"):
                theirs = ((g.get("players") or {}).get(color) or {}).get("analysis", {}).get("accuracy")
                if theirs is not None and ours[color] is not None:
                    diffs.append(ours[color] - theirs)
                    pairs.append((ours[color], float(theirs)))
    if not diffs:
        raise SystemExit("No analyzed games with Lichess accuracy found for that player.")
    mae = statistics.fmean(abs(d) for d in diffs)
    within2 = 100 * sum(abs(d) <= 2 for d in diffs) / len(diffs)
    corr = statistics.correlation([a for a, _ in pairs], [b for _, b in pairs]) if len(pairs) > 2 else None
    out = {"player_games": len(diffs), "mean_abs_diff": round(mae, 2), "mean_diff": round(statistics.fmean(diffs), 2),
           "within_2_points_pct": round(within2, 1), "correlation": round(corr, 3) if corr else None}
    print(json.dumps(out, indent=2))
    print(f"\n{'PASS' if mae <= 3 else 'CHECK'}: accuracy is within {mae:.1f} points of Lichess's on average (plan: within a few points)")
    return out
