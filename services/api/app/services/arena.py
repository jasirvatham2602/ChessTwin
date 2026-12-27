"""The arena: twins play each other on the server, in a match, a round-robin or a knockout.

A side that is hopelessly behind resigns, as a person would.

Games are simulations of how the players choose moves, not predictions of who would win. A game that reaches
MAX_PLIES is decided by Stockfish if one side is clearly winning and is a draw otherwise. Every finished game is saved
at once, so an event cut off by a restart carries on where it stopped.
"""

import logging
import threading
import time
from contextlib import nullcontext
from itertools import combinations

import chess
import chess.engine
import chess.pgn
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..models import ArenaEvent, Player, TwinModel
from . import calm, engine, twin
from .importer import find_player
from .study import _now

log = logging.getLogger(__name__)

MAX_PLIES = 240
RESIGN, RESIGN_FROM, RESIGN_EVERY = 800, 40, 6  # centipawns behind; people don't play lost games to the end
MAX_EVENTS = 30
EXTRA = 2  # more games a tied knockout match may take
SITE = {"lichess": "Lichess", "chesscom": "Chess.com"}
EVAL_NODES = 40_000
CLEAR = 300  # centipawns that decide a game stopped at the limit
_running: set[int] = set()
_live: dict[int, dict] = {}  # event -> the game being played, for watching
_lock = threading.Lock()
_board = threading.Lock()  # one game at a time, whoever's event it is


def circle(n: int) -> list[list[tuple[int, int]]]:
    """Round-robin rounds: everyone plays once per round (with an odd number, one sits out). The circle method."""
    ids: list[int | None] = list(range(n)) + ([None] if n % 2 else [])
    half, out = len(ids) // 2, []
    for r in range(len(ids) - 1):
        pairs = []
        for i in range(half):
            a, b = ids[i], ids[-1 - i]
            if a is not None and b is not None:
                pairs.append((a, b) if (r + i) % 2 == 0 else (b, a))
        out.append(pairs)
        ids = [ids[0], ids[-1], *ids[1:-1]]
    return out


def pairings(n: int, rounds: int) -> list[tuple[int, int]]:
    """How events made before rounds existed were paired; kept so that they still open."""
    out = []
    for r in range(rounds):
        for k, (a, b) in enumerate(combinations(range(n), 2)):
            out.append((a, b) if (k + r) % 2 == 0 else (b, a))
    return out


def _seeds(size: int) -> list[int]:
    """Bracket order: the two best can only meet in the final."""
    order = [0]
    while len(order) < size:
        order = [x for s in order for x in (s, 2 * len(order) - 1 - s)]
    return order


def _points(games: list[dict], a: int) -> float:
    return sum(0.5 if g["result"] == "1/2-1/2" else float((g["result"] == "1-0") == (g["white"] == a)) for g in games)


def _knockout_match(a: int, b: int, games: list[dict], length: int) -> dict:
    """Who goes through, or who has White next. Colors alternate. A tied match goes on for up to two more games; if
    the last is drawn too, Black goes through, as in an armageddon game."""
    pa, pb, played = _points(games, a), _points(games, b), len(games)
    left = max(0, length - played)
    winner, tiebreak = None, False
    if abs(pa - pb) > left or (played >= length and pa != pb):
        winner = a if pa > pb else b
    elif played >= length + EXTRA:
        winner, tiebreak = games[-1]["black"], True
    nxt = None if winner is not None else ((a, b) if played % 2 == 0 else (b, a))
    return {"a": a, "b": b, "score": [pa, pb], "winner": winner, "tiebreak": tiebreak, "next": nxt}


def _round_name(left: int, k: int) -> str:
    return {1: "Final", 2: "Semifinals", 3: "Quarterfinals"}.get(left, f"Round {k + 1}")


def board(data: dict) -> list[dict]:
    """Every round with its matches: played, being played, and still to come. A place that isn't decided yet is None.
    Each match lists its games by their number in data["games"], and `next` is the (white, black) of its next game."""
    n, games = len(data["players"]), data["games"]
    if data.get("format") == "knockout":
        size = 1
        while size < n:
            size *= 2
        by_rating = sorted(range(n), key=lambda i: -data["players"][i]["rating"])
        slots: list = [by_rating[s] if s < n else "bye" for s in _seeds(size)]
        rounds, total = [], size.bit_length() - 1
        for r in range(total):
            matches, ahead = [], []
            for m in range(len(slots) // 2):
                a, b = slots[2 * m], slots[2 * m + 1]
                at = [i for i, g in enumerate(games) if g.get("round") == r and g.get("match") == m]
                row = {"round": r, "match": m, "a": a, "b": b, "score": [0, 0], "winner": None, "tiebreak": False, "next": None, "games": at, "bye": False}
                if b == "bye" or a == "bye":
                    row |= {"a": a if b == "bye" else b, "b": None, "winner": a if b == "bye" else b, "bye": True}
                elif a is not None and b is not None:
                    row |= _knockout_match(a, b, [games[i] for i in at], data["rounds"])
                matches.append(row)
                ahead.append(row["winner"])
            rounds.append({"name": _round_name(total - r, r), "matches": matches})
            slots = ahead
        return rounds
    if "format" not in data:  # an old event: one column per time everyone met
        per = n * (n - 1) // 2
        plan = [pairings(n, data["rounds"])[i : i + per] for i in range(0, per * data["rounds"], per)]
    else:
        plan = [[(a, b) if c % 2 == 0 else (b, a) for a, b in pairs] for c in range(data["rounds"]) for pairs in circle(n)]
    rounds, k = [], 0
    for r, pairs in enumerate(plan):
        matches = []
        for m, (w, b) in enumerate(pairs):
            g = games[k] if k < len(games) else None
            score = [_points([g], w), _points([g], b)] if g else [0, 0]
            matches.append({"round": r, "match": m, "a": w, "b": b, "score": score, "winner": (w if score[0] > score[1] else b) if g and score[0] != score[1] else None,
                            "tiebreak": False, "next": None if g else (w, b), "games": [k] if g else [], "bye": False})
            k += 1
        sits = set(range(n)) - {x for p in pairs for x in p}
        rounds.append({"name": f"Round {r + 1}", "matches": matches, "sits_out": sorted(sits)})
    return rounds


def next_game(data: dict) -> dict | None:
    return next((m for r in board(data) for m in r["matches"] if m["next"]), None)


def _total(data: dict) -> int | None:
    """How many games there will be; a knockout can need more or fewer, so it has none."""
    return None if data.get("format") == "knockout" else sum(len(r["matches"]) for r in board(data))


def create(session: Session, player: Player, name: str, handles: list[str], rounds: int, opening: list[str], fmt: str = "round_robin") -> ArenaEvent:
    start = chess.Board()
    for san in opening:
        start.push_san(san)  # ValueError for a move that doesn't fit
    if start.is_game_over():
        raise ValueError("That opening already ends the game.")
    if session.scalar(select(ArenaEvent.id).where(ArenaEvent.player_id == player.id, ArenaEvent.status == "running")):
        raise ValueError("One event is already being played. Wait for it to finish, or delete it.")
    if len(session.scalars(select(ArenaEvent.id).where(ArenaEvent.player_id == player.id)).all()) >= MAX_EVENTS:
        raise ValueError(f"You can keep {MAX_EVENTS} events. Delete one first.")
    seen, players = set(), []
    for h in handles:
        p = find_player(session, h)
        if p is None or p.id in seen:
            raise ValueError("Choose different players you have imported.")
        seen.add(p.id)
        m = session.scalar(select(TwinModel).where(TwinModel.player_id == p.id))
        if m is None:
            raise ValueError(f"{p.display_name} has no trained twin yet.")
        players.append({"handle": p.handle, "name": p.display_name, "rating": m.rating, "player_id": p.id})
    names = [p["name"] for p in players]
    for p, n in zip(players, names, strict=True):
        if names.count(n) > 1:  # one person on two sites
            p["name"] = f"{n} ({SITE.get(p['handle'].split(':')[0] if ':' in p['handle'] else 'lichess', 'PGN')})"
    e = ArenaEvent(player_id=player.id, name=(name.strip() or " vs ".join(p["name"] for p in players))[:80], created_at=_now(), status="running",
                   data={"format": fmt, "players": players, "rounds": rounds, "opening": opening, "games": []})
    session.add(e)
    session.commit()
    launch(session, e.id)
    return e


def launch(session: Session, event_id: int) -> None:
    factory = sessionmaker(bind=session.get_bind(), expire_on_commit=False)
    with _lock:
        if event_id in _running:
            return
        _running.add(event_id)
    threading.Thread(target=_work, args=(factory, event_id), name="arena", daemon=True).start()


def _value(board: chess.Board, sf: chess.engine.SimpleEngine | None = None) -> tuple[int, int | None]:
    """Centipawns and mate distance from White's side; level without an engine. `sf` is one that is already running."""
    if board.is_checkmate():
        return (-10_000 if board.turn == chess.WHITE else 10_000), 0
    if board.is_game_over():
        return 0, None
    try:
        with engine.ENGINE_LOCK, nullcontext(sf) if sf else engine.open_engine() as running:
            score = running.analyse(board, chess.engine.Limit(nodes=EVAL_NODES, time=1.0))["score"].white()
        return score.score(mate_score=10_000), score.mate()
    except (engine.EngineUnavailable, chess.engine.EngineError, OSError):
        return 0, None


def _judge(cp: int) -> tuple[str, str]:
    if abs(cp) < CLEAR:
        return "1/2-1/2", "Stopped at the move limit"
    return ("1-0" if cp > 0 else "0-1"), "Stopped at the move limit in a winning position"


def play(white: TwinModel, black: TwinModel, opening: list[str], seed: int, stop=lambda: False, watch: dict | None = None) -> dict | None:
    """One game with Stockfish's evaluation after every move. None if it was called off. `watch` is kept up to date."""
    board, sans, evals = chess.Board(), [], []
    watch = {} if watch is None else watch
    watch.update(moves=sans, evals=evals)

    def put(move: chess.Move) -> int:
        calm.pause()
        san = board.san(move)
        board.push(move)
        cp, mate = _value(board)
        evals.append([cp, mate])
        sans.append(san)
        return cp

    for san in opening:
        put(board.parse_san(san))
    while not board.is_game_over(claim_draw=True) and board.ply() < MAX_PLIES:
        if stop():
            return None
        m = white if board.turn == chess.WHITE else black
        cp = put(chess.Move.from_uci(twin.choose(m, board.fen(), m.rating, seed=seed * 1000 + board.ply())["move"]["uci"]))
        if board.ply() >= RESIGN_FROM and board.ply() % RESIGN_EVERY < 2 and not board.is_game_over():
            if abs(cp) >= RESIGN and (cp > 0) == (board.turn == chess.BLACK):  # only on one's own turn
                return {"moves": sans, "evals": evals, "result": "1-0" if cp > 0 else "0-1", "why": f"{'Black' if cp > 0 else 'White'} resigned"}
    end = board.outcome(claim_draw=True)
    result, why = (end.result(), end.termination.name.replace("_", " ").capitalize()) if end else _judge(evals[-1][0])
    return {"moves": sans, "evals": evals, "result": result, "why": why}


def evaluate(session: Session, e: ArenaEvent, k: int) -> list:
    """Evaluations of a finished game. Games from before they were kept get theirs now."""
    g = e.data["games"][k]
    if g.get("evals"):
        return g["evals"]
    board, evals = chess.Board(), []
    try:
        with engine.open_engine() as sf:
            for san in g["moves"]:
                board.push_san(san)
                evals.append(list(_value(board, sf)))
    except (engine.EngineUnavailable, chess.engine.EngineError, OSError):
        return []
    session.refresh(e)  # games may have finished in the meantime
    games = list(e.data["games"])
    games[k] = {**g, "evals": evals}
    e.data = {**e.data, "games": games}
    session.commit()
    return evals


def _work(factory, event_id: int) -> None:
    with calm.background():
        _play_all(factory, event_id)


def _play_all(factory, event_id: int) -> None:
    session = factory()
    try:
        e = session.get(ArenaEvent, event_id)
        if e is None:
            return
        models = []
        for p in e.data["players"]:
            m = session.scalar(select(TwinModel).where(TwinModel.player_id == p["player_id"]))
            if m is None:
                raise ValueError(f"{p['name']}’s twin is gone.")
            session.expunge(m)
            models.append(m)

        def gone() -> bool:
            with factory() as s:
                return s.get(ArenaEvent, event_id) is None

        while (m := next_game(e.data)) is not None:
            w, b = m["next"]
            k = len(e.data["games"])
            with _board:
                _live[event_id] = now = {"white": w, "black": b, "round": m["round"], "match": m["match"], "started": time.time()}
                g = play(models[w], models[b], e.data["opening"], event_id * 100 + k, gone, now)
            if g is None or gone():
                return
            e.data = {**e.data, "games": [*e.data["games"], {"white": w, "black": b, "round": m["round"], "match": m["match"], **g}]}
            session.commit()
            _live.pop(event_id, None)
        e.status = "done"
        session.commit()
    except Exception as exc:
        session.rollback()
        log.exception("arena event %s failed", event_id)
        e = session.get(ArenaEvent, event_id)
        if e is not None:
            e.status, e.data = "error", {**e.data, "error": str(exc)[:200]}
            session.commit()
    finally:
        session.close()
        _live.pop(event_id, None)
        with _lock:
            _running.discard(event_id)


def standings(data: dict) -> list[dict]:
    rows = [{"name": p["name"], "handle": p["handle"], "rating": p["rating"], "points": 0.0, "wins": 0, "draws": 0, "losses": 0} for p in data["players"]]
    for g in data["games"]:
        for side, mine in (("white", "1-0"), ("black", "0-1")):
            r = rows[g[side]]
            if g["result"] == "1/2-1/2":
                r["points"] += 0.5
                r["draws"] += 1
            elif g["result"] == mine:
                r["points"] += 1
                r["wins"] += 1
            else:
                r["losses"] += 1
    return sorted(rows, key=lambda r: (-r["points"], -r["wins"]))


def pgn(e: ArenaEvent, k: int) -> str:
    g, players = e.data["games"][k], e.data["players"]
    game = chess.pgn.Game()
    game.headers.update({"Event": f"{e.name} (simulated by ChessTwin)", "Site": "ChessTwin", "Date": e.created_at.strftime("%Y.%m.%d"), "Round": str(k + 1),
                         "White": f"{players[g['white']]['name']}'s twin", "Black": f"{players[g['black']]['name']}'s twin", "Result": g["result"]})
    node = game
    board = chess.Board()
    for san in g["moves"]:
        node = node.add_variation(board.push_san(san))
    return str(game)


def out(session: Session, e: ArenaEvent, full: bool = False) -> dict:
    if e.status == "running":
        launch(session, e.id)  # does nothing if it is being played; picks it up again after a restart
    d = e.data
    names = [p["name"] for p in d["players"]]
    fmt = d.get("format", "round_robin")
    rounds = board(d)
    champion = rounds[-1]["matches"][0]["winner"] if fmt == "knockout" and rounds else None
    r = {"id": e.id, "name": e.name, "status": e.status, "created_at": e.created_at.isoformat(), "played": len(d["games"]), "total": _total(d), "format": fmt,
         "opening": d["opening"], "error": d.get("error"), "standings": standings(d), "champion": names[champion] if champion is not None else None}
    if full:
        r["players"] = [{k: p[k] for k in ("name", "handle", "rating")} for p in d["players"]]
        r["rounds"] = [{**x, "matches": [{k: v for k, v in m.items() if k != "next"} for m in x["matches"]]} for x in rounds]
        r["games"] = [{"white": names[g["white"]], "black": names[g["black"]], "result": g["result"], "why": g["why"], "moves": g["moves"], "evals": g.get("evals"), "pgn": pgn(e, k)}
                      for k, g in enumerate(d["games"])]
        now = _live.get(e.id)
        n = min(len(now.get("moves", [])), len(now.get("evals", []))) if now else 0  # written by the playing thread
        r["live"] = {"white": names[now["white"]], "black": names[now["black"]], "round": now["round"], "match": now["match"],
                     "moves": list(now.get("moves", []))[:n], "evals": list(now.get("evals", []))[:n]} if now else None
    return r


def listing(session: Session, player: Player) -> list[dict]:
    return [out(session, e) for e in session.scalars(select(ArenaEvent).where(ArenaEvent.player_id == player.id).order_by(ArenaEvent.id.desc()))]


def get(session: Session, player: Player, event_id: int) -> ArenaEvent | None:
    e = session.get(ArenaEvent, event_id)
    return e if e is not None and e.player_id == player.id else None
