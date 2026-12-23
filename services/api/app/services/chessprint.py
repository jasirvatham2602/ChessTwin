"""The ChessPrint: what a player tends to choose, what they do well, and how both have changed.

Identity compares each decision with what players of the same rating choose in the same position (print_features),
and then with the opponents from the same games. The network has habits of its own; the opponents, who are about the
same strength and play under the same clock, cancel them out. Ability compares win chance given away in six kinds of
situations with those opponents, relative to the player's own overall gap, so a strong player doesn't simply look
good at everything. Ranges come from resampling whole games.
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
from collections import Counter
from datetime import datetime, timedelta

import chess
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..models import Game, GameTraits, Move, Player
from . import calm
from . import print_features as pf
from .features import position_features

log = logging.getLogger(__name__)

MAX_GAMES = 400  # the most recent ones describe the player today
MIN_GAMES = 20
MIN_PERIOD = 15
MIN_DECISIONS = 60
BOOT = 400
SCALE = 0.12  # an effect this size moves a trait three quarters of the way to the edge
ABILITY_SCALE = 1.5  # win-chance points per move
EMERGING = 0.03

PERIODS = {"half": None, "1m": 30, "3m": 91, "6m": 182, "12m": 365}

PIECE = {"queen": "q", "knight": "n", "bishop": "b", "pawn": "p", "king": "k", "rook": "r"}
TITLE = {"queen": "Attack", "knight": "Invention", "bishop": "Positional play", "pawn": "Pawns and structure", "king": "Defense", "rook": "Simplifying and endgames"}
HEAD = {
    "queen": ("You go for the king", "You keep your distance from the king", "Balanced in attack"),
    "knight": ("You look for the unusual move", "You trust the natural move", "A conventional eye for tactics"),
    "bishop": ("You improve your pieces patiently", "You would rather act than maneuver", "Balanced piece play"),
    "pawn": ("You play with your pawns", "You leave your pawns where they are", "Typical with your pawns"),
    "king": ("Safety first", "You rarely stop to defend", "Typical caution"),
    "rook": ("You like simple positions", "You keep the pieces on", "Typical about trades"),
}
MORE = {
    "check": "give check",
    "king_zone": "bring pieces and pawns close to the enemy king",
    "keeps_queens": "keep the queens on when they could be traded",
    "surprise": "choose moves that few players at your rating would",
    "sharpens": "add tension instead of resolving it",
    "quiet": "spend moves on quietly improving a piece",
    "centralizes": "bring pieces toward the center",
    "pawn_break": "challenge the opponent's pawns with your own",
    "pawn_advance": "push pawns",
    "retreat": "pull pieces back",
    "king_safety": "tuck your king away",
    "guards": "look after a piece that is under attack",
    "trade": "make even trades",
    "king_walk": "activate your king in the endgame",
}
CONTEXT = {
    "queen": "pressing with an advantage in the middlegame",
    "knight": "sharp positions with many forcing moves",
    "bishop": "calm middlegames",
    "pawn": "the opening",
    "king": "defending worse positions",
    "rook": "endgames",
}
THEY = {"pawn_break": "challenge the opponent's pawns", "king_safety": "tuck their king away", "king_walk": "activate their king"}
BEST_IN = {
    "queen": "when you already have an advantage", "knight": "in sharp positions", "bishop": "in calm middlegames",
    "pawn": "in the opening", "king": "when you are defending", "rook": "in endgames",
}
# name, central piece, weights on queen, knight, bishop, pawn, king, rook, and what it means. `skill` needs proof.
ARCHETYPES: list[tuple[str, str, tuple[float, ...], str]] = [
    ("Dynamic Attacker", "q", (1, 0.4, -0.3, 0, -0.5, -0.4), "You favor positions where active pieces and immediate threats matter."),
    ("Creative Tactician", "n", (0.3, 1, -0.4, 0, 0, -0.3), "You find moves other players don't consider, and you like it when things get messy."),
    ("Strategic Architect", "b", (-0.3, -0.2, 1, 0.5, 0, 0), "You build positions over many moves, improving pieces and structure before you act."),
    ("Technical Specialist", "r", (-0.3, -0.5, 0.2, 0, 0, 1), "You steer games toward clear positions where technique decides."),
    ("Solid Defender", "k", (-0.6, -0.2, 0, 0, 1, 0.1), "You look after your king and your loose pieces before anything else."),
    ("Positional Strategist", "p", (-0.2, -0.3, 0.6, 1, 0, 0), "You shape the game with pawn moves and then put your pieces on the squares they create."),
    ("Counterattacker", "n", (0.4, 0.7, -0.2, 0, 0.8, 0), "You cover what needs covering, then strike back with moves opponents don't expect."),
    ("Gambiteer", "q", (0.8, 0.5, -0.5, 0.6, -0.6, -0.5), "You push forward and accept risk in return for the initiative."),
    ("Endgame Grinder", "r", (-0.5, -0.3, 0.5, 0.2, 0.2, 1), "You trade down, keep control and make opponents prove they can hold."),
    ("Opening Specialist", "p", (0, -0.6, 0, 1, 0, 0), "You know your structures and stick to moves you trust."),
    ("Positional Squeezer", "b", (-0.2, -0.5, 1, 0, 0.5, -0.4), "You keep pieces on, limit your opponent and wait for the position to improve."),
]
UNIVERSAL = ("Universal Player", "k", "You don't lean strongly in any one direction, so opponents can't easily steer you into positions you dislike.")


# ------------------------------------------------------------------------------------------ measuring games
_jobs: dict[int, dict] = {}
_lock = threading.Lock()


def _recent(session: Session, player: Player) -> list:
    return session.execute(
        select(Game.id, Game.played_at, Game.player_rating, Game.opp_rating, Game.color, Game.opening_family, Game.opp_name, Game.speed)
        .where(Game.player_id == player.id).order_by(Game.played_at.desc(), Game.id.desc()).limit(MAX_GAMES)
    ).all()


def _missing(session: Session, games: list) -> list:
    have = set(session.scalars(select(GameTraits.game_id).where(GameTraits.game_id.in_([g.id for g in games]), GameTraits.version == pf.VERSION)))
    return [g for g in games if g.id not in have]


def position_tension(board: chess.Board) -> str:
    return position_features(board, "middlegame").tension


def measure_game(moves: list, mine: int, theirs: int) -> dict:
    """Totals for both players of one game, and the player's most telling move for each property."""
    from . import twin

    tension = {"calm": [], "sharp": []}  # the opponents' positions; the player's are stored with the moves
    side = {True: np.zeros((3, len(pf.NAMES))), False: np.zeros((3, len(pf.NAMES)))}
    examples: dict[str, tuple[float, int]] = {}
    declined: dict[str, tuple[float, int]] = {}  # moves most players would have made, and this one didn't
    for by_player, rating in ((True, mine), (False, theirs)):
        rows = [m for m in moves if m.by_player is by_player and m.ply >= pf.MIN_PLY]
        boards = [chess.Board(f"{m.fen_before} 0 1") for m in rows]
        if not boards:
            continue
        for m, b, z in zip(rows, boards, twin._forward(boards, rating), strict=True):
            legal = list(b.legal_moves)
            if len(legal) < 2:
                continue
            got = pf.measure(b, b.parse_uci(m.uci), m.phase, legal, z)
            side[by_player] += got
            if not by_player:
                kind = position_tension(b)
                if kind in tension:
                    tension[kind].append(m.ply)
            else:
                for i, name in enumerate(pf.NAMES):
                    gain = got[0, i] - got[1, i]
                    if got[0, i] > 0 and gain > examples.get(name, (0.15, 0))[0]:
                        examples[name] = (float(gain), m.ply)
                    if name != "surprise" and got[2, i] and got[0, i] == 0 and got[1, i] > declined.get(name, (0.45, 0))[0]:
                        declined[name] = (float(got[1, i]), m.ply)
    return {
        "mine": np.round(side[True], 3).tolist(),
        "theirs": np.round(side[False], 3).tolist(),
        "examples": {k: [round(g, 3), ply] for k, (g, ply) in examples.items()},
        "declined": {k: [round(g, 3), ply] for k, (g, ply) in declined.items()},
        "their_tension": tension,
    }


def measure_games(session: Session, games: list, progress=None) -> None:
    for n, g in enumerate(games, 1):
        calm.wait()
        moves = session.execute(
            select(Move.ply, Move.by_player, Move.uci, Move.fen_before, Move.phase).where(Move.game_id == g.id).order_by(Move.ply)
        ).all()
        mine = g.player_rating or g.opp_rating or 1500
        data = measure_game(moves, mine, g.opp_rating or mine)
        session.merge(GameTraits(game_id=g.id, version=pf.VERSION, data=data))
        session.commit()
        if progress:
            progress(n)


def _work(factory, player_id: int) -> None:
    session = factory()
    try:
        player = session.get(Player, player_id)
        if player is None:
            return
        todo = _missing(session, _recent(session, player))
        _jobs[player_id] = {"state": "building", "done": 0, "total": len(todo)}
        measure_games(session, todo, lambda n: _jobs[player_id].update(done=n))
        _jobs.pop(player_id, None)
    except Exception as exc:
        log.exception("measuring style failed for player %s", player_id)
        _jobs[player_id] = {"state": "error", "error": str(exc)[:300]}
    finally:
        session.close()


def ensure(session: Session, player: Player) -> dict | None:
    """None when every recent game is measured; otherwise the state of the background job (started if needed)."""
    from . import twin

    if not twin.policy_available():
        return {"state": "unavailable"}
    todo = _missing(session, _recent(session, player))
    if not todo:
        return None
    with _lock:
        job = _jobs.get(player.id)
        if job is None or job["state"] == "error":
            job = _jobs[player.id] = {"state": "building", "done": 0, "total": len(todo)}
            factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
            threading.Thread(target=_work, args=(factory, player.id), daemon=True).start()
    return dict(job)


# ------------------------------------------------------------------------------------------ statistics
SIGN = np.array([pf.PROPERTIES[n][1] for n in pf.NAMES], dtype=float)
REGION_OF = [pf.PROPERTIES[n][0] for n in pf.NAMES]
_surprise = np.array([n == "surprise" for n in pf.NAMES])


def _effects(mine: np.ndarray, theirs: np.ndarray) -> np.ndarray:
    """Per property: (played - expected) for the player minus the same for opponents, in standard deviations of one
    decision. Inputs are totals shaped (..., 3, properties)."""
    n1, n2 = np.maximum(mine[..., 2, :], 1), np.maximum(theirs[..., 2, :], 1)
    gap = (mine[..., 0, :] - mine[..., 1, :]) / n1 - (theirs[..., 0, :] - theirs[..., 1, :]) / n2
    rate = np.clip((mine[..., 1, :] + theirs[..., 1, :]) / (n1 + n2), 0.02, 0.98)
    sd = np.where(_surprise, 1.0, np.sqrt(rate * (1 - rate)))
    ok = (mine[..., 2, :] >= MIN_DECISIONS) & (theirs[..., 2, :] >= MIN_DECISIONS)
    return np.where(ok, SIGN * gap / sd, np.nan)


def _regions(effects: np.ndarray, decisions: np.ndarray) -> np.ndarray:
    """Each region is the average of its properties. One that rarely comes up counts for less, as it is measured less well."""
    w = np.where(np.isnan(effects), 0.0, np.minimum(1.0, decisions / 400))
    x = np.nan_to_num(effects) * w
    out = []
    for region in pf.REGIONS:
        c = [i for i, r in enumerate(REGION_OF) if r == region]
        total = w[..., c].sum(-1)
        out.append(np.where(total > 0, x[..., c].sum(-1) / np.maximum(total, 1e-9), np.nan))
    return np.stack(out, axis=-1)


def _squash(x: float, scale: float) -> float:
    return round(0.5 + 0.5 * math.tanh(x / scale), 3)


def _num(x) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), 3)


def _p_value(boot: np.ndarray) -> float:
    return float(max(1 / len(boot), 2 * min((boot <= 0).mean(), (boot >= 0).mean())))


def _supported(ps: dict[str, float], q: float = 0.1) -> set[str]:
    """Benjamini-Hochberg over the six regions."""
    order = sorted(ps, key=ps.get)
    cut = max((i for i, k in enumerate(order, 1) if ps[k] <= q * i / len(order)), default=0)
    return set(order[:cut])


class Sample:
    """The measured games of one period."""

    def __init__(self, session: Session, games: list, seed: int = 0):
        rows = {t.game_id: t.data for t in session.scalars(select(GameTraits).where(GameTraits.game_id.in_([g.id for g in games]), GameTraits.version == pf.VERSION))}
        self.games = [g for g in games if g.id in rows]
        self.data = [rows[g.id] for g in self.games]
        self.mine = np.array([d["mine"] for d in self.data]).reshape(-1, 3, len(pf.NAMES))
        self.theirs = np.array([d["theirs"] for d in self.data]).reshape(-1, 3, len(pf.NAMES))
        self.rng = np.random.default_rng(seed)
        n = len(self.games)
        self.effects = _effects(self.mine.sum(0), self.theirs.sum(0))
        self.region = _regions(self.effects, self.mine.sum(0)[2])
        w = self.rng.multinomial(n, [1 / n] * n, size=BOOT).astype(float) if n else np.zeros((BOOT, 0))
        mine = np.tensordot(w, self.mine, 1)
        self.boot = _regions(_effects(mine, np.tensordot(w, self.theirs, 1)), mine[:, 2])


def _ability(session: Session, games: list, seed: int = 0) -> dict[str, dict]:
    ids = [g.id for g in games]
    theirs = {t.game_id: {ply: k for k, plies in t.data["their_tension"].items() for ply in plies}
              for t in session.scalars(select(GameTraits).where(GameTraits.game_id.in_(ids)))}
    rows = session.execute(
        select(Move.game_id, Move.ply, Move.by_player, Move.phase, Move.tension, Move.win_pct_before, Move.win_pct_loss)
        .where(Move.game_id.in_(ids), Move.win_pct_loss.is_not(None), Move.win_pct_before.is_not(None))
    ).all()
    def kind(m):
        return m.tension if m.by_player else theirs.get(m.game_id, {}).get(m.ply)

    where = {
        "queen": lambda m: m.phase == "middlegame" and m.win_pct_before >= 60,
        "knight": lambda m: m.phase != "endgame" and m.ply >= pf.MIN_PLY and kind(m) == "sharp",
        "bishop": lambda m: m.phase == "middlegame" and m.ply >= pf.MIN_PLY and kind(m) == "calm",
        "pawn": lambda m: m.phase == "opening",
        "king": lambda m: m.win_pct_before <= 40,
        "rook": lambda m: m.phase == "endgame",
    }
    index = {g: i for i, g in enumerate(sorted({r.game_id for r in rows}))}
    # totals[game][context][side] = (loss, moves); the last context is every move
    t = np.zeros((len(index), 7, 2, 2))
    for m in rows:
        i, s, loss = index[m.game_id], 0 if m.by_player else 1, min(m.win_pct_loss, 40.0)
        for c, name in enumerate(pf.REGIONS):
            if where[name](m):
                t[i, c, s] += (loss, 1)
        t[i, 6, s] += (loss, 1)

    def gaps(x: np.ndarray) -> np.ndarray:
        mean = x[..., 0] / np.maximum(x[..., 1], 1)
        g = mean[..., 1] - mean[..., 0]  # opponents' loss minus the player's: positive is good
        return g[..., :6] - g[..., 6:7]

    n = len(index)
    total = t.sum(0)
    value = gaps(total)
    boot = gaps(np.tensordot(np.random.default_rng(seed).multinomial(n, [1 / n] * n, size=BOOT).astype(float), t, 1)) if n else None
    enough = {r: n >= MIN_GAMES and total[c, 0, 1] >= MIN_DECISIONS and total[c, 1, 1] >= MIN_DECISIONS for c, r in enumerate(pf.REGIONS)}
    good = _supported({r: _p_value(boot[:, c]) for c, r in enumerate(pf.REGIONS) if enough[r]}) if any(enough.values()) else set()
    return {
        r: {
            "score": _squash(value[c], ABILITY_SCALE) if enough[r] else None,
            "points": _num(value[c]) if enough[r] else None,
            "evidence": "supported" if r in good else "emerging" if enough[r] and abs(value[c]) >= 0.5 else "inconclusive",
            "moves": int(total[c, 0, 1]),
            "games": n,
            "context": CONTEXT[r],
        }
        for c, r in enumerate(pf.REGIONS)
    }


# ------------------------------------------------------------------------------------------ words
def _join(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _region_text(region: str, effects: np.ndarray, value: float, evidence: str) -> tuple[str, str]:
    if evidence == "inconclusive":
        return HEAD[region][2], "Your choices here are close to those of other players at your rating."
    i = 0 if value > 0 else 1
    # Only the properties that point the same way as the region; small ones would be noise dressed up as a trait.
    rel = [(n, effects[k]) for k, n in enumerate(pf.NAMES) if REGION_OF[k] == region and np.isfinite(effects[k])]
    up = [MORE[n] for n, e in sorted(rel, key=lambda x: -x[1]) if e >= EMERGING]
    down = [MORE[n] for n, e in sorted(rel, key=lambda x: x[1]) if e <= -EMERGING]
    say = []
    if i == 0 and up:
        say.append(f"You {_join(up[:2])} more often than players at your rating do in the same positions.")
    if i == 1 and down:
        say.append(f"You {_join(down[:2])} less often than players at your rating do in the same positions.")
    return HEAD[region][i], " ".join(say) or "The lean is small, but it shows up consistently across your games."


def _archetype(prefs: dict[str, dict]) -> dict:
    v = np.array([prefs[r]["effect"] or 0.0 if prefs[r]["evidence"] != "inconclusive" else 0.0 for r in pf.REGIONS])
    solid = sum(prefs[r]["evidence"] in ("supported", "confirmed") for r in pf.REGIONS)
    size = float(np.linalg.norm(v))
    if size < EMERGING or not solid:
        return {"name": UNIVERSAL[0], "piece": UNIVERSAL[1], "about": UNIVERSAL[2], "secondary": None, "evidence": "inconclusive"}
    scored = sorted(((float(v @ np.array(w)) / (size * float(np.linalg.norm(w))), name, piece, about) for name, piece, w, about in ARCHETYPES), reverse=True)
    best, second = scored[0], scored[1]
    return {
        "name": best[1], "piece": best[2], "about": best[3],
        "secondary": second[1] if second[0] >= 0.35 and best[0] - second[0] < 0.35 else None,
        "evidence": "supported" if solid >= 2 else "emerging",
    }


# ------------------------------------------------------------------------------------------ the report
def _step(x: float) -> float:
    """Rounded, so that a handful of new games doesn't redraw someone's print."""
    return round(min(1.0, max(0.0, x)) * 20) / 20


def _visual(session: Session, player: Player, sample: Sample) -> dict:
    families = Counter((g.color, g.opening_family) for g in sample.games if g.opening_family)
    n = sum(families.values())
    variety = math.exp(-sum(c / n * math.log(c / n) for c in families.values())) if n else 1
    ids = [g.id for g in sample.games]
    seen: dict[str, Counter] = {}
    for fen, uci in session.execute(select(Move.fen_before, Move.uci).where(Move.game_id.in_(ids), Move.by_player.is_(True), Move.ply <= 24)):
        seen.setdefault(fen, Counter())[uci] += 1
    repeat = [c for c in seen.values() if sum(c.values()) >= 4]
    same = sum(max(c.values()) for c in repeat) / sum(sum(c.values()) for c in repeat) if repeat else 0.5
    r = {k: (0.0 if not np.isfinite(x) else float(x)) for k, x in zip(pf.REGIONS, sample.region, strict=True)}
    return {
        "seed": int.from_bytes(hashlib.sha256(player.handle.encode()).digest()[:4], "big") % 100_000,
        "density": _step(_squash(r["knight"] - r["rook"], 2 * SCALE)),
        "curvature": _step(_squash(r["queen"] + r["knight"] - r["bishop"] - r["king"], 4 * SCALE)),
        "branching": _step((math.log(max(variety, 1)) - math.log(3)) / (math.log(30) - math.log(3))),
        "regularity": _step((same - 0.4) / 0.6),
        "openings": round(variety, 1),
        "same_move_pct": round(100 * same),
    }


def _example(session: Session, sample: Sample, region: str, up: bool) -> dict | None:
    """A real move that shows the lean: one the player made and few would, or one most would make and the player didn't."""
    eff, key = sample.effects, "examples" if up else "declined"
    names = [n for k, n in enumerate(pf.NAMES) if REGION_OF[k] == region and np.isfinite(eff[k]) and (eff[k] > 0) == up]
    names.sort(key=lambda n: -abs(eff[pf.NAMES.index(n)]))
    for name in names:
        best = sorted(((d[key][name], g) for d, g in zip(sample.data, sample.games, strict=True) if name in d[key]), key=lambda x: -x[0][0])
        if not best:
            continue
        # The most recent of the clearest: an old game is less of a mirror.
        (_, ply), g = max(best[:12], key=lambda x: x[1].played_at)
        m = session.execute(select(Move.san, Move.uci, Move.fen_before).where(Move.game_id == g.id, Move.ply == ply)).one()
        return {"id": g.id, "ply": ply, "san": m.san, "uci": m.uci, "fen": m.fen_before, "color": g.color, "opponent": g.opp_name,
                "opening": g.opening_family, "date": str(g.played_at.date()),
                "caption": f"Here you chose to {MORE[name]}." if up and name != "surprise" else "Few players at your rating would play this." if up
                else f"Most players would {THEY.get(name, MORE[name])} here. You didn't."}
    return None


def _period(sample: Sample) -> dict:
    return {"games": len(sample.games), "start": str(sample.games[-1].played_at.date()), "end": str(sample.games[0].played_at.date())}


def report(session: Session, player: Player, versus: str = "half") -> dict:
    games = _recent(session, player)
    if len(games) < MIN_GAMES:
        return {"state": "few", "games": len(games), "needed": MIN_GAMES}
    waiting = ensure(session, player)
    if waiting:
        return waiting
    now = Sample(session, games)
    newest = Sample(session, games[: max(MIN_PERIOD, len(games) // 4)])
    ok = {r: np.isfinite(now.region[i]) for i, r in enumerate(pf.REGIONS)}
    passed = _supported({r: _p_value(now.boot[:, i]) for i, r in enumerate(pf.REGIONS) if ok[r]}) if any(ok.values()) else set()
    ability = _ability(session, games)
    regions: dict[str, dict] = {}
    for i, r in enumerate(pf.REGIONS):
        x = now.region[i]
        evidence = "inconclusive"
        if r in passed and abs(x) >= EMERGING / 2:
            fresh = newest.region[i]
            evidence = "confirmed" if np.isfinite(fresh) and fresh * x > 0 and abs(fresh) >= abs(x) / 2 else "supported"
        elif ok[r] and abs(x) >= EMERGING:
            evidence = "emerging"
        head, text = _region_text(r, now.effects, x, evidence) if ok[r] else (HEAD[r][2], "Not enough decisions of this kind yet.")
        regions[r] = {
            "piece": PIECE[r], "title": TITLE[r], "headline": head, "text": text,
            "preference": _squash(x, SCALE) if ok[r] else None, "effect": _num(x),
            "range": [_num(q) for q in np.nanquantile(now.boot[:, i], (0.025, 0.975))] if ok[r] else None,
            "evidence": evidence, "ability": ability[r],
            "example": _example(session, now, r, x > 0) if ok[r] else None,
            "details": [
                {"name": MORE[n], "played_pct": _rate(now.mine, 0, k), "expected_pct": _rate(now.mine, 1, k), "opponents_pct": _rate(now.theirs, 0, k),
                 "opponents_expected_pct": _rate(now.theirs, 1, k), "decisions": int(now.mine[:, 2, k].sum())}
                for k, n in enumerate(pf.NAMES) if REGION_OF[k] == r and n != "surprise"
            ],
        }
    out = {
        "state": "ready", "version": pf.VERSION, **_period(now), "speeds": dict(Counter(g.speed for g in now.games)),
        "archetype": _archetype(regions), "regions": regions, "visual": _visual(session, player, now), "evolution": _evolution(session, player, games, versus),
        "signature_opening": next(({"name": f, "color": c, "games": n} for (c, f), n in Counter((g.color, g.opening_family) for g in games if g.opening_family).most_common(1)), None),
    }
    best = max((r for r in pf.REGIONS if ability[r]["evidence"] == "supported" and ability[r]["points"] > 0), key=lambda r: ability[r]["points"], default=None)
    lean = max((r for r in pf.REGIONS if regions[r]["evidence"] in ("supported", "confirmed") and regions[r]["effect"] > 0), key=lambda r: regions[r]["effect"], default=None)
    out["surprise"] = (
        f"You lean toward {TITLE[lean].lower()}, but you outplay your opponents most {BEST_IN[best]}." if best and lean and best != lean else None
    )
    return out


def _rate(x: np.ndarray, row: int, k: int) -> float | None:
    n = x[:, 2, k].sum()
    return round(100 * float(x[:, row, k].sum() / n), 1) if n else None


def _peak(games: list) -> datetime | None:
    """When the rating was highest, as an average over 20 games so one lucky evening doesn't count. Ratings of
    different speeds aren't comparable, so only the most played speed is used."""
    speed = Counter(g.speed for g in games if g.player_rating).most_common(1)
    rated = [g for g in reversed(games) if speed and g.speed == speed[0][0] and g.player_rating]
    if len(rated) < 40:
        return None
    ratings = np.convolve([g.player_rating for g in rated], np.ones(20) / 20, "valid")
    return rated[int(np.argmax(ratings)) + 19].played_at


def _split(games: list, versus: str) -> tuple[list, list, str | None]:
    """The newer and the older games to compare, or why they can't be."""
    days = PERIODS.get(versus)
    if versus == "peak" or versus.startswith("20"):
        if versus == "peak":
            cut = _peak(games)
            if cut is None:
                return [], [], "There aren't enough rated games to find your best stretch."
        else:
            cut = datetime.fromisoformat(versus)
        new, old = [g for g in games if g.played_at > cut], [g for g in games if g.played_at <= cut]
    elif days:
        cut = games[0].played_at - timedelta(days=days)
        new, old = [g for g in games if g.played_at > cut], [g for g in games if g.played_at <= cut]
    else:
        half = len(games) // 2
        new, old = games[:half], games[-half:]
    old = old[: max(len(new), 100)]
    if min(len(new), len(old)) < MIN_PERIOD:
        return [], [], f"Each side needs {MIN_PERIOD} games: there are {len(old)} from before and {len(new)} since."
    return new, old, None


def pair(session: Session, player: Player, region: str, versus: str = "half") -> dict:
    """The same side of chess in two games, one from each period: a move that shows the older habit and one that shows
    the newer. Both are picked because they are clear examples, so they illustrate the change and don't prove it."""
    if region not in pf.REGIONS:
        raise ValueError("Unknown region.")
    games = _recent(session, player)
    if ensure(session, player):
        raise ValueError("Your ChessPrint is still being made. Try again when it is ready.")
    new, old, reason = _split(games, versus)
    if reason:
        raise ValueError(reason)
    a, b = Sample(session, old, 1), Sample(session, new, 2)
    i = pf.REGIONS.index(region)
    up = bool(b.region[i] > a.region[i])
    return {"region": region, "title": TITLE[region], "up": up, "then": _example(session, a, region, not up), "now": _example(session, b, region, up)}


def _evolution(session: Session, player: Player, games: list, versus: str) -> dict:
    new, old, reason = _split(games, versus)
    if reason:
        return {"ready": False, "versus": versus, "reason": reason}
    return between(session, player, old, new, versus)


def between(session: Session, player: Player, old: list, new: list, versus: str = "") -> dict:
    """How the style in two sets of measured games differs, and which differences pass the checks."""
    a, b = Sample(session, old, 1), Sample(session, new, 2)
    diff, boot = b.region - a.region, b.boot - a.boot
    ok = [i for i in range(6) if np.isfinite(diff[i])]
    real = _supported({pf.REGIONS[i]: _p_value(boot[:, i]) for i in ok}) if ok else set()
    changes = []
    for i in ok:
        r = pf.REGIONS[i]
        if r not in real:
            continue
        per = b.effects - a.effects
        k = max((k for k, reg in enumerate(REGION_OF) if reg == r and np.isfinite(per[k])), key=lambda k: per[k] * np.sign(diff[i]))
        changes.append({"region": r, "title": TITLE[r], "up": bool(diff[i] > 0), "size": _num(diff[i]), "text": f"You {MORE[pf.NAMES[k]]} {'more' if diff[i] > 0 else 'less'} often than you used to."})
    changes.sort(key=lambda c: -abs(c["size"]))
    return {
        "ready": True, "versus": versus, "then": _period(a), "now": _period(b), "changes": changes,
        "then_visual": _visual(session, player, a), "now_visual": _visual(session, player, b),
        "then_preference": {r: _squash(x, SCALE) if np.isfinite(x) else None for r, x in zip(pf.REGIONS, a.region, strict=True)},
        "now_preference": {r: _squash(x, SCALE) if np.isfinite(x) else None for r, x in zip(pf.REGIONS, b.region, strict=True)},
    }
