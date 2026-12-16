"""The statistical gate: turn per-move data into insight cards a player can trust.

For each kind of position (phase, pawn structure, tension, time pressure) we compare the player's
average win-chance loss per move there with their average everywhere else:

* bootstrap confidence interval, resampling whole GAMES (moves within a game are correlated);
* Benjamini–Hochberg correction across every comparison, so testing many groups doesn't
  manufacture weaknesses by chance;
* a minimum sample and a minimum effect size before anything is called a strength or weakness.

Opening findings come from results vs. Elo expectation (see stats.py).

Until the rating-conditioned model (Phase 4) exists, the baseline is the player's own play in
other positions, so findings are *relative* strengths and weaknesses.
"""

import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Game, Insight, Move, Player
from .features import STRUCTURE_LABELS, TENSION_LABELS
from .stats import Filters, describe_exit, openings

MIN_GAMES = 20
MIN_MOVES = 80
MIN_EFFECT = 0.75  # win-chance points per move
MAX_Q = 0.10  # false discovery rate
BOOTSTRAP = 800
SEED = 1234

# How each group reads inside a sentence ("You lose more win chance per move in ...").
PHRASES = {
    ("phase", "opening"): "the opening phase",
    ("phase", "middlegame"): "the middlegame",
    ("phase", "endgame"): "endgames",
    ("structure", "closed"): "positions with a closed center",
    ("structure", "semi_open"): "semi-open positions",
    ("structure", "open"): "open positions",
    ("structure", "opposite_castling"): "positions with opposite-side castling",
    ("tension", "calm"): "calm positions with few forcing moves",
    ("tension", "balanced"): "positions with some tension",
    ("tension", "sharp"): "sharp positions with many forcing moves",
    ("time_pressure", True): "time trouble",
}

PHASE_LABELS = {"opening": "Opening phase", "middlegame": "Middlegame", "endgame": "Endgame"}
DIMENSIONS: dict[str, dict] = {
    "phase": PHASE_LABELS,
    "structure": STRUCTURE_LABELS,
    "tension": TENSION_LABELS,
    "time_pressure": {True: "Under time pressure"},
}


# Each comparison is made within strata of a control variable, so a finding about one dimension
# isn't just another dimension in disguise (e.g. "bad in the opening" because the opening is
# where the closed positions are). The stratified difference is the in-vs-out difference inside
# each stratum, weighted by how many of the group's moves fall in that stratum.
CONTROL = {"phase": "structure", "structure": "phase", "tension": "phase", "time_pressure": "phase", "cluster": "phase"}


def active_dimensions() -> dict[str, dict]:
    """The fixed dimensions, plus learned position types when the encoder's clusters are configured."""
    from .peer import cluster_names

    names = cluster_names()
    return {**DIMENSIONS, "cluster": names} if names else DIMENSIONS


@dataclass
class GroupResult:
    dimension: str
    value: object
    label: str
    games: int
    moves: int
    mean_loss: float
    rest_mean_loss: float
    diff: float
    ci95: tuple[float, float] | None = None
    p: float | None = None
    q: float | None = None
    kind: str = "insufficient"  # strength|weakness|neutral|insufficient
    compared_with: str = "your other positions"
    evidence: list[dict] = field(default_factory=list)


# game -> stratum -> [in_sum, in_n, out_sum, out_n]
_Aggs = list[dict[object, list[float]]]


def _stratified_diff(aggs: _Aggs) -> float | None:
    tot: dict[object, list[float]] = defaultdict(lambda: [0.0, 0, 0.0, 0])
    for g in aggs:
        for s, (a, b, c, d) in g.items():
            t = tot[s]
            t[0] += a
            t[1] += b
            t[2] += c
            t[3] += d
    num = wsum = 0.0
    for a, b, c, d in tot.values():
        if b and d:
            num += b * (a / b - c / d)
            wsum += b
    return num / wsum if wsum else None


def _resamples(n: int, rng: random.Random) -> np.ndarray:
    """How often each of n games is drawn, in every bootstrap resample (BOOTSTRAP, n)."""
    return np.random.default_rng(rng.getrandbits(64)).multinomial(n, np.full(n, 1 / n), size=BOOTSTRAP).astype(np.float64)


def _interval(diffs: np.ndarray, digits: int) -> tuple[tuple[float, float], float]:
    """95% range and two-sided p-value from resampled differences."""
    diffs = np.sort(diffs)
    k = len(diffs)
    lo, hi = diffs[int(0.025 * k)], diffs[int(0.975 * k) - 1]
    below = float((diffs <= 0).mean())
    return (round(float(lo), digits), round(float(hi), digits)), max(min(1.0, 2 * min(below, 1 - below)), 1 / k)


def _bootstrap(aggs: _Aggs, rng: random.Random) -> tuple[tuple[float, float], float]:
    """_stratified_diff for every resample of whole games at once (resampling in Python took seconds per profile)."""
    strata = {s: k for k, s in enumerate(dict.fromkeys(s for g in aggs for s in g))}
    cells = np.zeros((len(aggs), len(strata), 4))
    for i, g in enumerate(aggs):
        for s, v in g.items():
            cells[i, strata[s]] = v
    tot = (_resamples(len(aggs), rng) @ cells.reshape(len(aggs), -1)).reshape(BOOTSTRAP, len(strata), 4)
    a, b, c, d = (tot[:, :, k] for k in range(4))
    ok = (b > 0) & (d > 0)
    with np.errstate(divide="ignore", invalid="ignore"):
        num = np.where(ok, b * (a / b - c / d), 0.0).sum(axis=1)
    weight = np.where(ok, b, 0.0).sum(axis=1)
    return _interval(num[weight > 0] / weight[weight > 0], 2)


def _bh(ps: list[float]) -> list[float]:
    """Benjamini–Hochberg adjusted q-values, in the original order."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    q = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, ps[i] * m / rank)
        q[i] = running
    return q


def _compare(rows, dim: str, value, label: str, exclude: set, rng: random.Random) -> GroupResult | None:
    control = CONTROL[dim]
    per_game: dict[int, dict[object, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0, 0.0, 0]))
    in_moves, out_sum, out_n = [], 0.0, 0
    for r in rows:
        v = getattr(r, dim)
        if dim == "structure" and v == "endgame":
            continue  # endgames are covered by the phase dimension
        cell = per_game[r.game_id][getattr(r, control)]
        if v == value:
            cell[0] += r.win_pct_loss
            cell[1] += 1
            in_moves.append(r)
        elif v not in exclude:
            cell[2] += r.win_pct_loss
            cell[3] += 1
            out_sum += r.win_pct_loss
            out_n += 1
    if not in_moves:
        return None
    aggs = [dict(g) for g in per_game.values()]
    in_mean = sum(m.win_pct_loss for m in in_moves) / len(in_moves)
    games_in = len({m.game_id for m in in_moves})
    diff = _stratified_diff(aggs)
    g = GroupResult(
        dimension=dim,
        value=value,
        label=label,
        games=games_in,
        moves=len(in_moves),
        mean_loss=round(in_mean, 2),
        rest_mean_loss=round(out_sum / out_n, 2) if out_n else round(in_mean, 2),
        diff=round(diff if diff is not None else in_mean - in_mean, 2),
    )
    if exclude:
        dims = active_dimensions()
        g.compared_with = "your other positions, leaving out " + ", ".join(
            dims[dim][x].lower() for x in exclude if x in dims[dim]
        )
    if games_in >= MIN_GAMES and len(in_moves) >= MIN_MOVES and out_n >= MIN_MOVES and diff is not None:
        g.ci95, g.p = _bootstrap(aggs, rng)
    g.evidence = _evidence(in_moves)
    return g


def _gate(tested: list[GroupResult]) -> None:
    for g, q in zip(tested, _bh([g.p for g in tested]), strict=True):
        g.q = round(q, 4)
        clear = g.ci95 is not None and (g.ci95[0] > 0 or g.ci95[1] < 0)
        if clear and q <= MAX_Q and abs(g.diff) >= MIN_EFFECT:
            g.kind = "weakness" if g.diff > 0 else "strength"
        else:
            g.kind = "neutral"


def load_move_rows(session: Session, player_id: int, game_ids: set[int] | None = None):
    q = (
        select(
            Move.game_id,
            Move.ply,
            Move.san,
            Move.fen_before,
            Move.win_pct_loss,
            Move.phase,
            Move.structure,
            Move.tension,
            Move.time_pressure,
            Move.position_cluster.label("cluster"),
        )
        .join(Game, Move.game_id == Game.id)
        .where(Game.player_id == player_id, Move.by_player.is_(True), Move.win_pct_loss.is_not(None))
    )
    rows = session.execute(q).all()
    return [r for r in rows if game_ids is None or r.game_id in game_ids]


def analyze_moves(
    session: Session, player_id: int, game_ids: set[int] | None = None
) -> tuple[list[GroupResult], float | None, int]:
    rows = load_move_rows(session, player_id, game_ids)
    if not rows:
        return [], None, 0
    baseline = sum(r.win_pct_loss for r in rows) / len(rows)

    # Pass 1: every group against everything else.
    rng = random.Random(SEED)
    results = []
    for dim, labels in active_dimensions().items():
        for value, label in labels.items():
            if dim == "structure" and value == "endgame":
                continue
            g = _compare(rows, dim, value, label, set(), rng)
            if g:
                results.append(g)
    _gate([g for g in results if g.p is not None])

    # Pass 2: a group only looks good next to a weakness of the same kind ("fine in open positions"
    # because closed ones are bad), so re-test apparent strengths with those weaknesses left out.
    weak = defaultdict(set)
    for g in results:
        if g.kind == "weakness":
            weak[g.dimension].add(g.value)
    if weak:
        rng = random.Random(SEED + 1)
        retested = []
        for i, g in enumerate(results):
            if g.diff < 0 and weak[g.dimension]:
                r2 = _compare(rows, g.dimension, g.value, g.label, weak[g.dimension], rng)
                if r2:
                    results[i] = r2
                    retested.append(r2)
        tested = [g for g in results if g.p is not None]
        _gate(tested)
        # The re-test can only confirm or cancel a strength, never turn it into a weakness.
        for g in retested:
            if g.kind == "weakness":
                g.kind = "neutral"
    return results, round(baseline, 2), len(rows)


def _evidence(moves, k: int = 3) -> list[dict]:
    """The costliest moves in the group, one per game: concrete positions to study."""
    seen: set[int] = set()
    out = []
    for m in sorted(moves, key=lambda m: -m.win_pct_loss):
        if m.game_id in seen:
            continue
        seen.add(m.game_id)
        out.append({"game_id": m.game_id, "ply": m.ply, "san": m.san, "fen": m.fen_before, "win_pct_loss": round(m.win_pct_loss, 1)})
        if len(out) == k:
            break
    return out


def _fmt(x: float) -> str:
    return f"{x:+.1f}"


def _move_card(g: GroupResult) -> dict:
    where = PHRASES.get((g.dimension, g.value)) or (f"“{g.label}” positions" if g.dimension == "cluster" else g.label.lower())
    if g.kind == "insufficient":
        claim = f"Not enough evidence yet about {where}: {g.moves} analyzed moves in {g.games} games (need {MIN_MOVES} moves in {MIN_GAMES} games)."
    elif g.kind == "neutral":
        claim = f"No clear difference in {where}: {g.mean_loss:.1f} win-chance points lost per move vs {g.rest_mean_loss:.1f} in {g.compared_with}."
    else:
        better = "less" if g.kind == "strength" else "more"
        claim = (
            f"You lose {better} win chance per move in {where} ({g.mean_loss:.1f} points) than in "
            f"{g.compared_with} ({g.rest_mean_loss:.1f}); difference {_fmt(g.diff)} after accounting for "
            f"{'game phase' if CONTROL[g.dimension] == 'phase' else 'pawn structure'}, 95% range "
            f"{_fmt(g.ci95[0])} to {_fmt(g.ci95[1])}."
        )
    data = {
        "metric": "win_pct_loss_per_move",
        "mean": g.mean_loss,
        "rest_mean": g.rest_mean_loss,
        "diff": g.diff,
        "ci95": g.ci95,
        "p": g.p,
        "q": g.q,
        "games": g.games,
        "moves": g.moves,
        "value": g.value,
        "compared_with": g.compared_with,
        "controlled_for": CONTROL[g.dimension],
        "evidence": g.evidence if g.kind in ("weakness", "strength") else g.evidence[:1],
    }
    return {
        "key": f"{g.dimension}:{g.value}",
        "kind": g.kind,
        "dimension": g.dimension,
        "label": g.label,
        "claim": claim,
        "data": data,
    }


def _opening_cards(session: Session, player_id: int) -> list[dict]:
    cards = []
    for r in openings(session, player_id, Filters(), group_by="family", min_games=1):
        s = r["stats"]
        if s.games < 3:
            continue
        name = f"{r['name']} as {r['color']}"
        exit_txt = (" " + describe_exit(r["exit_eval"])) if r["exit_eval"] else ""
        if s.confidence == "significant":
            kind = "strength" if s.delta_pct > 0 else "weakness"
            claim = (
                f"{name}: you score {s.score_pct}% against an expected {s.expected_pct}% "
                f"({_fmt(s.delta_pct)} points, 95% range {_fmt(s.delta_ci95[0])} to {_fmt(s.delta_ci95[1])}; {s.games} games).{exit_txt}"
            )
        elif s.confidence == "inconclusive":
            kind = "neutral"
            claim = f"{name}: {s.score_pct}% vs {s.expected_pct}% expected over {s.games} games, but the range ({_fmt(s.delta_ci95[0])} to {_fmt(s.delta_ci95[1])}) includes zero, so no clear verdict.{exit_txt}"
        else:
            kind = "insufficient"
            claim = f"{name}: only {s.games} games, not enough to judge.{exit_txt}"
        cards.append(
            {
                "key": f"opening:{r['color']}:{r['name']}",
                "kind": kind,
                "dimension": "opening",
                "label": name,
                "claim": claim,
                "data": {
                    "color": r["color"],
                    "name": r["name"],
                    "eco": r["eco"],
                    "games": s.games,
                    "wins": s.wins,
                    "draws": s.draws,
                    "losses": s.losses,
                    "score_pct": s.score_pct,
                    "expected_pct": s.expected_pct,
                    "delta_pct": s.delta_pct,
                    "ci95": s.delta_ci95,
                    "exit_eval": r["exit_eval"],
                    "avg_rating_gap": s.avg_rating_gap,
                },
            }
        )
    return cards


PEER_MIN_EFFECT = 2.0  # percentage points of mistake rate
MISTAKE = 10.0


def analyze_peers(session: Session, player_id: int) -> list[GroupResult]:
    """Actual vs. rating-expected mistake rate, overall and per kind of position."""
    rows = session.execute(
        select(Move.game_id, Move.win_pct_loss, Move.expected_mistake, Move.phase, Move.structure, Move.tension, Move.time_pressure, Move.position_cluster.label("cluster"), Move.ply, Move.san, Move.fen_before)
        .join(Game, Move.game_id == Game.id)
        .where(Game.player_id == player_id, Move.by_player.is_(True), Move.expected_mistake.is_not(None), Move.win_pct_loss.is_not(None))
    ).all()
    if len(rows) < MIN_MOVES:
        return []
    rng = random.Random(SEED + 7)
    groups: list[tuple[str, object, str]] = [("all", True, "All your moves")]
    for dim, labels in active_dimensions().items():
        for value, label in labels.items():
            if not (dim == "structure" and value == "endgame"):
                groups.append((dim, value, label))
    results = []
    for dim, value, label in groups:
        sel = [r for r in rows if dim == "all" or getattr(r, dim) == value]
        if not sel:
            continue
        per_game: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
        for r in sel:
            a = per_game[r.game_id]
            a[0] += r.win_pct_loss >= MISTAKE
            a[1] += r.expected_mistake
            a[2] += 1
        aggs = list(per_game.values())
        actual = 100 * sum(a[0] for a in aggs) / len(sel)
        expected = 100 * sum(a[1] for a in aggs) / len(sel)
        g = GroupResult(
            dimension=f"peer_{dim}" if dim != "all" else "peer",
            value=value,
            label=label,
            games=len(aggs),
            moves=len(sel),
            mean_loss=round(actual, 1),
            rest_mean_loss=round(expected, 1),
            diff=round(actual - expected, 1),
            compared_with="players at your benchmark rating in the same positions",
        )
        if len(aggs) >= MIN_GAMES and len(sel) >= MIN_MOVES:
            m, e, n = (_resamples(len(aggs), rng) @ np.array(aggs)).T
            g.ci95, g.p = _interval(100 * (m - e) / n, 1)
        worst = sorted((r for r in sel if r.win_pct_loss >= MISTAKE), key=lambda r: r.expected_mistake)
        g.evidence = [
            {"game_id": r.game_id, "ply": r.ply, "san": r.san, "fen": r.fen_before, "win_pct_loss": round(r.win_pct_loss, 1)}
            for r in worst[:3]
        ]  # mistakes in positions where peers rarely go wrong
        results.append(g)
    tested = [g for g in results if g.p is not None]
    for g, q in zip(tested, _bh([g.p for g in tested]), strict=True):
        g.q = round(q, 4)
        clear = g.ci95 is not None and (g.ci95[0] > 0 or g.ci95[1] < 0)
        g.kind = ("weakness" if g.diff > 0 else "strength") if clear and q <= MAX_Q and abs(g.diff) >= PEER_MIN_EFFECT else "neutral"
    return results


def _peer_card(g: GroupResult) -> dict:
    base_dim = g.dimension.removeprefix("peer_")
    where = "overall" if g.dimension == "peer" else "in " + (
        PHRASES.get((base_dim, g.value)) or (f"“{g.label}” positions" if base_dim == "cluster" else g.label.lower())
    )
    if g.kind == "insufficient":
        claim = f"Not enough evidence yet to compare you with players at your benchmark rating {where} ({g.moves} moves in {g.games} games)."
    else:
        claim = (
            f"You make a mistake (a drop of 10+ win-chance points) on {g.mean_loss:.1f}% of moves {where}; players at your "
            f"rating would be expected to on {g.rest_mean_loss:.1f}% in the same positions ({g.diff:+.1f} points"
            + (f", 95% range {g.ci95[0]:+.1f} to {g.ci95[1]:+.1f}" if g.ci95 else "")
            + f"; {g.moves} moves in {g.games} games)."
        )
        if g.kind == "neutral":
            claim += " That's within the normal range."
    label = "Mistakes vs. players at your benchmark rating" if g.dimension == "peer" else f"{g.label} vs. rating peers"
    return {
        "key": f"{g.dimension}:{g.value}",
        "kind": g.kind,
        "dimension": g.dimension,
        "label": label,
        "claim": claim,
        "data": {
            "metric": "mistake_rate_vs_expected",
            "mean": g.mean_loss,
            "rest_mean": g.rest_mean_loss,
            "diff": g.diff,
            "ci95": g.ci95,
            "p": g.p,
            "q": g.q,
            "games": g.games,
            "moves": g.moves,
            "value": g.value,
            "compared_with": g.compared_with,
            "evidence": g.evidence if g.kind in ("weakness", "strength") else [],
        },
    }


KIND_WORD = {"strength": "Strength", "weakness": "Weakness", "neutral": "No clear difference", "insufficient": "Not enough evidence"}


def rebuild_insights(session: Session, player: Player) -> list[Insight]:
    """Recompute and store all insight cards for a player (called after every import)."""
    from .peer import annotate_expected

    annotate_expected(session, player)
    groups, _baseline, _n = analyze_moves(session, player.id)
    cards = [_move_card(g) for g in groups] + _opening_cards(session, player.id)
    peers = analyze_peers(session, player.id)
    cards += [_peer_card(g) for g in peers]
    # When the rating-peer model is available it is the better baseline: a self-comparison finding
    # that peers don't confirm is downgraded (e.g. "worse in the opening" when everyone is).
    peer_verdict = {(g.dimension.removeprefix("peer_"), g.value): g for g in peers if g.p is not None}
    for c in cards:
        pv = peer_verdict.get((c["dimension"], c["data"].get("value")))
        if pv and c["kind"] in ("weakness", "strength") and pv.kind == "neutral":
            c["kind"] = "neutral"
            c["claim"] += (
                f" Compared with players at your benchmark rating in the same positions there's no clear difference "
                f"({pv.mean_loss:.1f}% vs {pv.rest_mean_loss:.1f}% mistakes), so this is likely just how hard these positions are."
            )
    session.execute(delete(Insight).where(Insight.player_id == player.id))
    now = datetime.now(UTC).replace(tzinfo=None)
    rows = []
    for c in cards:
        summary = f"{KIND_WORD[c['kind']]} — {c['label']}. {c['claim']}"
        rows.append(Insight(player_id=player.id, computed_at=now, summary=summary, **c))
    session.add_all(rows)
    session.commit()
    return rows


def get_insights(session: Session, player: Player) -> list[Insight]:
    rows = list(session.scalars(select(Insight).where(Insight.player_id == player.id)))
    if not rows and session.scalar(select(Game.id).where(Game.player_id == player.id).limit(1)):
        rows = rebuild_insights(session, player)
    return rows


def profile(session: Session, player: Player) -> dict:
    insights = get_insights(session, player)
    groups, baseline, n = analyze_moves(session, player.id)
    breakdowns: dict[str, list[dict]] = defaultdict(list)
    for g in groups:
        breakdowns[g.dimension].append(
            {
                "value": str(g.value).lower(),
                "label": g.label,
                "games": g.games,
                "moves": g.moves,
                "mean_loss": g.mean_loss,
                "rest_mean_loss": g.rest_mean_loss,
                "diff": g.diff,
                "ci95": g.ci95,
                "q": g.q,
                "kind": g.kind,
            }
        )
    # Bars use the same verdicts as the cards (a finding downgraded by the rating-peer check is
    # drawn as neutral too).
    card_kind = {i.key: i.kind for i in insights}
    for dim, rows in breakdowns.items():
        for row in rows:
            row["kind"] = card_kind.get(f"{dim}:{row['value'] if dim != 'time_pressure' else 'True'}", row["kind"])
    order = {"weakness": 0, "strength": 1, "neutral": 2, "insufficient": 3}
    insights.sort(key=lambda i: (order[i.kind], i.dimension == "opening", -abs(i.data.get("diff") or i.data.get("delta_pct") or 0), i.label))
    peer = next((i for i in insights if i.key == "peer:True"), None)
    return {
        "baseline_mean_loss": baseline,
        "analyzed_moves": n,
        "insights": insights,
        "breakdowns": dict(breakdowns),
        "peer_baseline": peer.data if peer else None,
        "method": (
            "Win-chance loss per move, compared with your other positions. 95% ranges come from resampling whole "
            "games; findings must survive a false-discovery correction across all comparisons."
        ),
    }
