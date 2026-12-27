import io
import re
import sqlite3
import sys
import threading
from pathlib import Path

import chess
import chess.pgn
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app import db as db_module
from app.config import settings
from app.db import INTERRUPTED, init_db, make_engine, mark_interrupted_jobs, run_migrations
from app.gate import AccountGate
from app.models import Game, Insight, Move, Player, TwinGame
from app.routers import account, demo, players, twin_games
from app.services import engine as engine_svc
from app.services import think
from app.services import twin_games as svc
from app.services.importer import get_or_create_player
from app.services.pgn_convert import iter_pgn

FAKE = [sys.executable, str(Path(__file__).parent / "fake_uci.py")]
TINY = Path(__file__).parent / "fixtures" / "policy-tiny.onnx"
PW = "pawn takes queen 9"
P = "/players/testplayer"
MATE = "e4 e5 Qh5 Nc6 Bc4 Nf6 Qxf7#".split()
BOARD = chess.STARTING_FEN


@pytest.fixture()
def site(tmp_path, monkeypatch):
    """An app with accounts on, and a function that makes browsers for it."""
    url = f"sqlite:///{tmp_path / 'acc.db'}"
    run_migrations(url)
    factory = sessionmaker(bind=make_engine(url), expire_on_commit=False)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "accounts", True)
    monkeypatch.setattr(settings, "max_games_per_player", 60)  # a smaller demo: faster
    monkeypatch.setattr(settings, "session_secret", "s" * 40)
    for limiter in (account.sign_in_limit, account.sign_up_limit, account.user_limit):
        limiter.tries.clear()
    app = FastAPI()
    for r in (players, twin_games, demo, account):
        app.include_router(r.router)
    app.add_middleware(AccountGate, session_factory=lambda: factory())

    def browser():
        return TestClient(app, base_url="https://site.test", follow_redirects=False)

    browser.factory = factory
    return browser


def member(site, name):
    c = site()
    assert c.post("/auth/signup", json={"username": name, "password": PW}).status_code == 200
    return c


@pytest.fixture()
def ann(site):
    c = member(site, "ann")
    assert c.post("/demo").status_code == 200
    return c


@pytest.fixture()
def fake_engine(monkeypatch):
    monkeypatch.setattr(engine_svc, "engine_command", lambda: FAKE)


def game(client_id="c1", **kw):
    return {
        "color": "white",
        "opponent": {"handle": "testplayer", "name": "TestPlayer", "kind": "twin", "rating": 1700},
        "mode": "like",
        "time_control": "3+2",
        "start_fen": None,
        "moves": MATE,
        "clocks_ms": [],
        "result": "win",
        "termination": "checkmate",
        "source": "play",
        "source_game_id": None,
        "client_id": client_id,
        **kw,
    }


def save(c, status=201, **kw):
    r = c.post(f"{P}/twin-games", json=game(**kw))
    assert r.status_code == status, r.text
    return r.json()


# --- isolation
def new_routes():
    for r in twin_games.router.routes:
        if isinstance(r, APIRoute):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                yield m, r.path


def test_signed_out_gets_401_everywhere(site):
    c = site()
    routes = list(new_routes())
    assert len(routes) == 8
    for method, path in routes:
        assert c.request(method, re.sub(r"\{[^}]+\}", "1", path), json=game()).status_code == 401, path


def test_another_account_gets_404_everywhere(site, ann):
    gid = save(ann)["id"]
    bob = member(site, "bob")
    for method, path in new_routes():
        url = path.replace("{username}", "testplayer").replace("{game_id}", str(gid))
        assert bob.request(method, url, json=game()).status_code == 404, (method, path)
    # Not even through a player of the same name of his own.
    bob.post("/demo")
    for method, path in new_routes():
        if "{game_id}" in path:
            url = path.replace("{username}", "testplayer").replace("{game_id}", str(gid))
            assert bob.request(method, url).status_code == 404, (method, path)
    assert bob.get(f"{P}/twin-games").json() == [] and bob.get(f"{P}/twin-games/stats").json()["total"] == 0
    with site.factory() as s:
        anns = s.scalar(select(Game.id).join(Player).where(Player.user_id == 1))
    save(bob, 404, source="second_chance", source_game_id=anns)
    assert ann.get(f"{P}/twin-games/{gid}").status_code == 200


def test_another_accounts_client_id_is_not_a_retry(site, ann):
    a = save(ann)
    bob = member(site, "bob")
    bob.post("/demo")
    assert save(bob)["id"] != a["id"]


# --- saving
def test_save_list_get_delete(ann):
    clocks = [180000, 179500.4, 170000, 171000, 160000, 165000, -3]
    g = save(ann, clocks_ms=clocks)
    assert set(g) == {"id", "color", "opponent", "mode", "time_control", "speed", "start_fen", "result", "termination", "source", "source_game_id",
                      "created_at", "plies", "moves", "analysis"}
    assert g["speed"] == "blitz" and g["plies"] == 7 and g["opponent"]["kind"] == "twin"
    assert [m["clock_ms"] for m in g["moves"]] == [180000, 179500, 170000, 171000, 160000, 165000, 0]
    assert [m["by_player"] for m in g["moves"][:3]] == [True, False, True]
    first, last = g["moves"][0], g["moves"][-1]
    assert set(first) == {"ply", "san", "uci", "fen_before", "fen_after", "clock_ms", "by_player", "eval_cp", "mate", "best_uci", "best_san", "win_pct_loss", "label"}
    assert first["ply"] == 1 and first["uci"] == "e2e4" and first["fen_before"] == BOARD and chess.Board(last["fen_after"]).is_checkmate()
    assert g["analysis"]["status"] == "none" and g["analysis"]["accuracy"] == {"player": None, "opponent": None}
    assert save(ann, 200)["id"] == g["id"]  # a retry
    h = save(ann, client_id="c2")
    listed = ann.get(f"{P}/twin-games").json()
    assert [x["id"] for x in listed] == [h["id"], g["id"]] and "moves" not in listed[0]
    assert ann.get(f"{P}/twin-games/{g['id']}").json() == g
    assert ann.delete(f"{P}/twin-games/{g['id']}").status_code == 204
    assert ann.get(f"{P}/twin-games/{g['id']}").status_code == 404
    assert save(ann, client_id="c3")["id"] > h["id"]


BAD = [
    {"moves": ["e4", "e5", "Ke3"], "termination": "resign"},
    {"moves": ["e4", "--"], "termination": "resign"},
    {"moves": MATE + ["Kxf7"]},
    {"moves": ["e4"] * 601},
    {"result": "loss"},
    {"termination": "resign"},
    {"termination": "timeout"},
    {"moves": MATE[:-1]},
    {"moves": ["e4"], "termination": "resign", "result": "draw"},
    {"moves": ["e4"], "termination": "agreement"},
    {"moves": ["e4"], "termination": "stalemate", "result": "draw"},
    {"moves": ["e4"], "termination": "repetition", "result": "draw"},
    {"moves": ["e4"], "termination": "fifty_move", "result": "draw"},
    {"moves": ["e4"], "termination": "insufficient", "result": "draw"},
    {"moves": ["e4"], "termination": "timeout", "result": "loss"},  # it is Black's clock that runs
    {"moves": ["e4"], "termination": "timeout", "result": "draw"},
    {"moves": ["e4"], "termination": "timeout", "time_control": None},
    {"clocks_ms": [1, 2]},
    {"clocks_ms": [10**12] * 7},
    {"time_control": "7+7"},
    {"start_fen": "8/8/8/8/8/8/8/8 w - - 0 1"},
    {"start_fen": "nonsense"},
    {"start_fen": "k7/8/1Q6/8/8/8/8/K7 b - - 0 1"},  # stalemate already
    {"opponent": {"handle": None, "name": "\n", "kind": "twin", "rating": None}},
    {"opponent": {"handle": None, "name": "x", "kind": "engine", "rating": None}},
    {"client_id": ""},
    {"color": "green"},
]


def test_impossible_games_are_rejected(ann):
    for i, bad in enumerate(BAD):
        save(ann, 422, **{"client_id": str(i), **bad})
    assert ann.get(f"{P}/twin-games").json() == []


SHUFFLE = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6 Ng1 Ng8".split()


OK = [
    {"moves": ["e4"], "termination": "resign", "result": "win"},
    {"moves": [], "termination": "timeout", "result": "loss"},
    {"moves": ["e4"], "termination": "timeout", "result": "win"},
    {"moves": ["e4"], "termination": "agreement", "result": "draw"},
    {"moves": SHUFFLE, "termination": "repetition", "result": "draw"},
    {"color": "black", "result": "loss"},
    {"start_fen": "k7/8/8/8/8/8/5q2/K7 b - - 0 1", "moves": ["Qc2"], "termination": "stalemate", "result": "draw"},
    {"start_fen": "k7/8/8/8/8/8/1r6/K7 w - - 0 1", "moves": ["Kxb2"], "termination": "insufficient", "result": "draw"},
    {"start_fen": "k7/7R/8/8/8/8/8/K7 w - - 99 80", "moves": ["Rg7"], "termination": "fifty_move", "result": "draw"},
    # Black has only a king: he can't win on time.
    {"start_fen": "k7/7R/8/8/8/8/8/K7 b - - 0 1", "moves": ["Kb8"], "termination": "timeout", "result": "draw"},
    # One knight against a pawn: the sites disagree, so both are fine.
    {"start_fen": "k6n/8/8/8/8/8/P7/K7 b - - 0 1", "moves": ["Kb8"], "termination": "timeout", "result": "draw"},
    {"start_fen": "k6n/8/8/8/8/8/P7/K7 b - - 0 1", "moves": ["Kb8"], "termination": "timeout", "result": "loss"},
]


def test_possible_games_are_saved(ann):
    for i, ok in enumerate(OK):
        g = save(ann, client_id=str(i), **ok)
        assert g["plies"] == len(g["moves"]) == len(ok.get("moves", MATE))
        assert ann.get(f"{P}/twin-games/{g['id']}/pgn").status_code == 200


def test_bare_king_cannot_win_on_time(ann):
    save(ann, 422, start_fen="k7/7R/8/8/8/8/8/K7 b - - 0 1", moves=["Kb8"], termination="timeout", result="loss")


def test_no_moves_after_a_dead_position(ann):
    save(ann, 422, start_fen="k7/8/8/8/8/8/1r6/K7 w - - 0 1", moves=["Kxb2", "Kb8"], termination="resign", result="win")


def test_at_most_500_games(ann, monkeypatch):
    monkeypatch.setattr(svc, "MAX_GAMES", 1)
    a = save(ann)
    save(ann, 422, client_id="c2")
    assert save(ann, 200)["id"] == a["id"]  # retries still work


def test_stats(ann):
    assert ann.get(f"{P}/twin-games/stats").json()["by_speed"]["rapid"] == {"total": 0, "win": 0, "draw": 0, "loss": 0}
    for i, (tc, res) in enumerate([("1+0", "win"), ("3+0", "loss"), ("10+0", "win"), (None, "win")]):
        save(ann, client_id=str(i), moves=["e4"], termination="resign", result=res, time_control=tc)
    st = ann.get(f"{P}/twin-games/stats").json()
    assert (st["total"], st["win"], st["draw"], st["loss"], st["streak"]) == (4, 3, 0, 1, 2)
    assert st["by_speed"]["blitz"] == {"total": 1, "win": 0, "draw": 0, "loss": 1} and st["by_speed"]["bullet"]["win"] == 1


def test_real_games_and_insights_stay_untouched(site, ann):
    def snapshot():
        with site.factory() as s:
            return [len(s.scalars(select(t.id)).all()) for t in (Game, Move, Insight)]

    before = snapshot(), ann.get(f"{P}/summary").json(), ann.get(f"{P}/games").json()["total"]
    save(ann)
    assert (snapshot(), ann.get(f"{P}/summary").json(), ann.get(f"{P}/games").json()["total"]) == before


# --- PGN
def test_pgn(ann):
    g = save(ann, clocks_ms=[180000, 179500, 170000, 171000, 160000, 165000, 3_601_000], opponent={"handle": None, "name": 'Evil "Bob" \\ [x]\n', "kind": "rating", "rating": 1500})
    r = ann.get(f"{P}/twin-games/{g['id']}/pgn")
    assert r.headers["content-type"].startswith("text/plain")
    text = r.text
    assert [line[1:].split()[0] for line in text.splitlines()[:7]] == ["Event", "Site", "Date", "Round", "White", "Black", "Result"]
    assert '[TimeControl "180+2"]' in text and "[%clk 0:02:59]" in text and "[%clk 1:00:01]" in text
    p = chess.pgn.read_game(io.StringIO(text))
    assert not p.errors and p.headers["Result"] == "1-0" and p.headers["White"] == "TestPlayer" and p.headers["Black"] == "Evil 'Bob' / [x]"
    assert [m.uci() for m in p.mainline_moves()] == [m["uci"] for m in g["moves"]] and p.end().board().is_checkmate()
    assert len(list(iter_pgn(text))) == 1


def test_pgn_from_a_position(ann):
    fen = "4k3/8/8/8/8/8/4P3/4K3 b - - 3 40"
    g = save(ann, start_fen=fen, moves=["Kd7", "e4"], termination="resign", result="loss", color="black", time_control=None)
    text = ann.get(f"{P}/twin-games/{g['id']}/pgn").text
    assert '[SetUp "1"]' in text and f'[FEN "{fen}"]' in text and '[TimeControl "-"]' in text and "40... Kd7 41. e4 1-0" in text
    assert '[White "TestPlayer (twin)"]' in text
    p = chess.pgn.read_game(io.StringIO(text))
    assert not p.errors and p.board().fen() == fen and len(list(p.mainline_moves())) == 2


# --- analysis
def test_analysis(ann, fake_engine):
    g = save(ann, moves="e4 d5 exd5 Qxd5 Nc3 Qxg2 Bxg2".split(), termination="resign")
    r = ann.post(f"{P}/twin-games/{g['id']}/analyze")
    assert r.status_code == 202 and r.json()["analysis"]["total"] == 7
    svc._jobs.join()
    g = ann.get(f"{P}/twin-games/{g['id']}").json()
    a = g["analysis"]
    assert a["status"] == "done" and a["done"] == a["total"] == 7 and a["error"] is None
    # Black gives the queen for a pawn (FakeFish only counts what is on the board, so it shows when it is taken).
    assert a["turning_point_ply"] == 7
    assert g["moves"][1]["eval_cp"] == 0 and g["moves"][1]["best_uci"]
    assert g["moves"][2]["eval_cp"] == 100 and g["moves"][0]["best_san"] and g["moves"][0]["best_uci"]
    assert all(m["label"] for m in g["moves"]) and all(m["win_pct_loss"] >= 0 for m in g["moves"])
    assert 0 <= a["accuracy"]["player"] <= 100 and a["accuracy"]["opponent"] is not None
    assert ann.get(f"{P}/twin-games").json()[0]["analysis"] == a
    assert ann.post(f"{P}/twin-games/{g['id']}/analyze").json()["analysis"]["status"] == "done"  # nothing to do again


def judged(evals, ucis, **kw):
    g = TwinGame(color="white", result="loss", start_fen=None, moves=[["x", u, None] for u in ucis], **kw)
    g.evals = evals
    return svc.judge(g), svc.make_report(g)


def test_labels_and_turning_point():
    #         start   White slips (5-10)        Black fine          White 10-15           Black's engine move   White blunders
    evals = [{"eval": 15}, {"eval": -60, "best": "x"}, {"eval": -60}, {"eval": -190, "best": "x"}, {"eval": -190, "best": "b2"}, {"eval": -480, "best": "x"}]
    moves, report = judged(evals, ["a1", "a2", "a3", "b2", "a5"])
    assert [m["label"] for m in moves] == ["inaccuracy", "good", "mistake", "best", "blunder"]
    assert report["counts"]["player"] == {"inaccuracy": 1, "mistake": 1, "blunder": 1} and sum(report["counts"]["opponent"].values()) == 0
    assert report["turning_point_ply"] == 5
    assert report["accuracy"]["opponent"] > report["accuracy"]["player"]
    moves, report = judged([{"eval": 15}, {"eval": 10}, {"eval": 12}], ["a1", "a2"])
    assert report["turning_point_ply"] is None and [m["label"] for m in moves] == ["good", "good"]
    moves, _ = judged([{"eval": 0}, {"mate": -2, "best": "x"}], ["a1"])
    assert moves[0]["mate"] == -2 and moves[0]["eval_cp"] == -10000 and moves[0]["label"] == "blunder"


def test_black_to_move_first():
    g = TwinGame(color="black", result="loss", start_fen="4k3/8/8/8/8/8/4P3/4K3 b - - 0 1", moves=[["x", "a", None], ["x", "b", None]])
    g.evals = [{"eval": -300}, {"eval": 0, "best": "z"}, {"eval": 10, "best": "z"}]
    assert svc.judge(g)[0]["label"] == "blunder"
    r = svc.make_report(g)
    assert r["turning_point_ply"] == 1 and r["counts"]["player"]["blunder"] == 1
    assert r["accuracy"]["player"] < 60 and r["accuracy"]["opponent"] == 100


def test_evaluate_game_from_a_position():
    with engine_svc.open_engine(FAKE) as eng:
        line = list(engine_svc.evaluate_line(eng, ["Kd7", "e4"], chess.engine.Limit(depth=1), "4k3/8/8/8/8/8/4P3/4K3 b - - 0 1"))
        assert [e["eval"] for e in line] == [100, 100, 100]
        assert engine_svc.evaluate_game(eng, ["Kd7", "e4"], chess.engine.Limit(depth=1), "4k3/8/8/8/8/8/4P3/4K3 b - - 0 1") == line[1:]


def test_game_without_moves_can_be_analyzed(ann, fake_engine):
    g = save(ann, moves=[], termination="timeout", result="loss")
    ann.post(f"{P}/twin-games/{g['id']}/analyze")
    svc._jobs.join()
    assert ann.get(f"{P}/twin-games/{g['id']}").json()["analysis"]["status"] == "done"


def test_analyze_without_stockfish(ann, monkeypatch):
    g = save(ann)
    monkeypatch.setattr(settings, "stockfish_path", None)
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert ann.post(f"{P}/twin-games/{g['id']}/analyze").status_code == 503
    assert ann.get(f"{P}/twin-games/{g['id']}").json()["analysis"]["status"] == "none"


def test_broken_engine_is_reported_and_can_be_retried(ann, monkeypatch):
    g = save(ann)
    monkeypatch.setattr(engine_svc, "engine_command", lambda: [sys.executable, "-c", "raise SystemExit(1)"])
    ann.post(f"{P}/twin-games/{g['id']}/analyze")
    svc._jobs.join()
    a = ann.get(f"{P}/twin-games/{g['id']}").json()["analysis"]
    assert a["status"] == "error" and a["error"]
    monkeypatch.setattr(engine_svc, "engine_command", lambda: FAKE)
    ann.post(f"{P}/twin-games/{g['id']}/analyze")
    svc._jobs.join()
    assert ann.get(f"{P}/twin-games/{g['id']}").json()["analysis"]["status"] == "done"


def slow_engine(monkeypatch):
    """An engine that waits before every answer; returns (started, go, games running at once)."""
    started, go, running, peak = threading.Event(), threading.Event(), [], []
    real = engine_svc.evaluate_line

    def wait(engine, sans, limit, start_fen=None):
        running.append(1)
        peak.append(len(running))
        started.set()
        assert go.wait(10)
        yield from real(engine, sans, limit, start_fen)
        running.pop()

    monkeypatch.setattr(engine_svc, "evaluate_line", wait)
    return started, go, peak


def test_one_at_a_time_without_duplicates(site, ann, fake_engine, monkeypatch):
    started, go, peak = slow_engine(monkeypatch)
    ids = [save(ann, client_id=str(i))["id"] for i in range(3)]
    for i in ids + ids:
        assert ann.post(f"{P}/twin-games/{i}/analyze").status_code == 202
    assert started.wait(10)
    # Nothing is locked or held while the engine thinks: no connection is out, and others can write.
    assert site.factory.kw["bind"].pool.checkedout() == 0
    save(ann, client_id="other")
    monkeypatch.setattr(svc, "MAX_WAITING", 3)
    extra = save(ann, client_id="extra")["id"]
    assert ann.post(f"{P}/twin-games/{extra}/analyze").status_code == 429
    go.set()
    svc._jobs.join()
    assert max(peak) == 1 and len(peak) == 3
    assert all(ann.get(f"{P}/twin-games/{i}").json()["analysis"]["status"] == "done" for i in ids)


def test_deleting_during_analysis(site, ann, fake_engine, monkeypatch):
    started, go, peak = slow_engine(monkeypatch)
    a, b = save(ann)["id"], save(ann, client_id="c2")["id"]
    ann.post(f"{P}/twin-games/{a}/analyze")
    ann.post(f"{P}/twin-games/{b}/analyze")
    assert started.wait(10)
    assert ann.delete("/players/testplayer").status_code == 204  # takes the games with it
    go.set()
    svc._jobs.join()
    assert len(peak) == 1
    with site.factory() as s:
        assert s.scalars(select(TwinGame)).all() == []


def test_deleting_the_account_deletes_the_games(site, ann):
    save(ann)
    assert ann.request("DELETE", "/me", json={"password": PW, "username": "ann"}).status_code == 204
    with site.factory() as s:
        assert s.scalars(select(TwinGame)).all() == []


def test_interrupted_analysis_is_reset_at_startup(site, ann):
    g = save(ann)["id"]
    with site.factory() as s:
        s.get(TwinGame, g).analysis_status = "running"
        s.commit()
    assert mark_interrupted_jobs(site.factory.kw["bind"]) == 1
    a = ann.get(f"{P}/twin-games/{g}").json()["analysis"]
    assert a["status"] == "error" and a["error"] == INTERRUPTED


# --- second chances
def test_second_chances(site, ann):
    out = ann.get(f"{P}/second-chances?limit=50").json()
    assert out and set(out[0]) == {"game_id", "ply", "fen", "color", "opponent", "opponent_rating", "played_at", "result", "win_pct_before", "played_san", "loss", "opening"}
    assert len({x["game_id"] for x in out}) == len(out) <= 50
    for x in out:
        board = chess.Board(x["fen"])
        assert board.is_valid() and board.turn == (x["color"] == "white") and board.ply() + 1 == x["ply"]
        board.parse_san(x["played_san"])
        assert x["result"] != "win" and x["win_pct_before"] >= 45 and x["loss"] >= 10
        with site.factory() as s:
            m = s.scalar(select(Move).where(Move.game_id == x["game_id"], Move.ply == x["ply"]))
            assert m.by_player and m.san == x["played_san"]
    assert [x["played_at"] for x in out] == sorted((x["played_at"] for x in out), reverse=True)
    assert len(ann.get(f"{P}/second-chances?limit=3").json()) == min(3, len(out))
    assert ann.get(f"{P}/second-chances?limit=0").status_code == 422
    # Replay the first one; then it moves to the end of the line.
    x = out[0]
    g = save(ann, start_fen=x["fen"], color=x["color"], moves=[], termination="resign", result="loss", source="second_chance", source_game_id=x["game_id"])
    assert g["source_game_id"] == x["game_id"] and g["start_fen"] == x["fen"]
    if len(out) < 50:
        assert ann.get(f"{P}/second-chances?limit=50").json()[-1]["game_id"] == x["game_id"]


# --- thinking time
def test_think_time_follows_the_player(site):
    with site.factory() as s:
        p = get_or_create_player(s, "slowpoke")
        for n in range(10):
            g = Game(player_id=p.id, source_id=f"g{n}", color="white", result="win", score=1, speed="blitz", rated=True, status="mate", played_at=svc._now(),
                     opp_name="x", num_plies=40, clock_initial_s=300, clock_increment_s=0)
            clock = 300.0
            for ply in range(1, 41):
                if ply % 2:  # 10% of the clock in the opening, then quick
                    clock *= 0.9 if ply <= 8 else 0.98
                g.moves.append(Move(ply=ply, by_player=bool(ply % 2), san="e4", uci="e2e4", fen_before="a", fen_after="b", phase="opening",
                                    clock_cs=int(clock * 100) if ply % 2 else 30000))
            s.add(g)
        s.commit()
        learned = think.habits(s, p)
        assert think.habits(s, p) is learned  # remembered
    opening = [think.think_ms(learned, BOARD, 300_000, 300, 0, 5) for _ in range(50)]
    later = [think.think_ms(learned, BOARD, 150_000, 300, 0, 21) for _ in range(50)]
    assert 24_000 < np.median(opening) < 36_000 and 2_000 < np.median(later) < 4_500
    # A position from later on is past the opening, whatever the new game's own count says.
    late_start = [think.think_ms(learned, BOARD.replace("0 1", "0 11"), 300_000, 300, 0, 1) for _ in range(50)]
    assert np.median(late_start) < 10_000


@pytest.mark.parametrize("inc", [0, 2])
def test_think_time_never_flags_by_itself(inc):
    slow = {(None, f, None): np.full(50, 0.9) for f in range(7)}
    for clock in (0, 1, 100, 400, 600, 1000, 3000, 9000, 15_000, 60_000, 600_000):
        for learned in (slow, {}, None):
            for _ in range(20):
                t = think.think_ms(learned, BOARD, clock, 180, inc, 41)
                assert 0 <= t <= clock / 2 and (clock < 500 or t >= 250)
    if not inc:  # fast in a scramble: many moves from ten seconds
        clock, n = 10_000, 0
        while clock > 600:
            clock -= think.think_ms(slow, BOARD, clock, 180, 0, 41)
            n += 1
        assert n >= 20


def test_think_time_without_a_clock():
    assert all(500 <= think.think_ms(None, BOARD, None) <= 700 for _ in range(50))


def test_forced_moves_are_quick():
    assert think.think_ms({}, "7k/8/8/8/8/8/1q6/K7 w - - 0 1", 300_000, 300, 0, 41) <= 1200


def test_twin_move_api(ann, monkeypatch):
    monkeypatch.setattr(settings, "policy_path", str(TINY))
    r = ann.post(f"{P}/twin/move", json={"fen": BOARD}).json()
    assert 500 <= r["think_ms"] <= 700 and r["move"]["uci"]
    r = ann.post(f"{P}/twin/move", json={"fen": BOARD, "clock_ms": 59_999.7, "initial_s": 60, "increment_s": 0, "ply": 3}).json()
    assert 250 <= r["think_ms"] <= 12_000
    seen = {}
    from app.services import twin

    real = twin.choose
    monkeypatch.setattr(twin, "choose", lambda model, fen, rating, *a, **k: seen.update(model=model, rating=rating) or real(model, fen, rating, *a, **k))
    r = ann.post(f"{P}/twin/move", json={"fen": BOARD, "generic": True, "rating": 1234, "clock_ms": 60000, "initial_s": 60}).json()
    assert seen == {"model": None, "rating": 1234} and r["trained"] is False and r["think_ms"] >= 250
    for bad in ({"rating": 9}, {"clock_ms": "x"}, {"ply": -1}, {"fen": "nonsense"}):
        assert ann.post(f"{P}/twin/move", json={"fen": BOARD, **bad}).status_code == 422


# --- upgrading
def test_adopts_a_database_from_before_twin_games(tmp_path):
    db = tmp_path / "old.db"
    url = f"sqlite:///{db}"
    init_db(make_engine(url))
    con = sqlite3.connect(db)
    con.execute("DROP TABLE twin_games")
    con.execute("DROP TABLE game_traits")
    for later in ("self_predictions", "twin_versions", "endgame_attempts", "coach_goals", "game_debriefs", "arena_events", "tournament_folders", "students",
                  "quick_codes", "guest_games", "guess_answers", "shares", "friendships", "blocks", "alert_settings", "push_devices", "server_keys", "twin_reports", "board_marks", "activity_days", "daily_counts"):
        con.execute(f"DROP TABLE {later}")
    con.execute("ALTER TABLE players DROP COLUMN speeds")
    con.execute("ALTER TABLE players DROP COLUMN watch")
    con.execute("ALTER TABLE players DROP COLUMN repertoire")
    con.execute("ALTER TABLE players DROP COLUMN proof_code")
    con.execute("ALTER TABLE players DROP COLUMN proved_at")
    con.execute("ALTER TABLE users DROP COLUMN findable")
    con.commit()
    con.close()
    run_migrations(url)
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM twin_games").fetchone() == (0,)
    assert con.execute("SELECT version_num FROM alembic_version").fetchone() == ("c7e1a4d9b350",)


def test_checkmate_overrides_stale_engine_evaluation():
    g = TwinGame(color="white", result="win", start_fen="7k/5Q2/6K1/8/8/8/8/8 w - - 0 1",
                 moves=[["Qg7#", "f7g7", None]])
    g.evals = [{"mate": 1}, {"mate": -1, "best": "f7f8"}]
    move = svc.judge(g)[0]
    assert (move["mate"], move["win_pct_loss"], move["label"]) == (1, 0.0, "best")
    assert svc.make_report(g)["counts"]["player"]["blunder"] == 0
