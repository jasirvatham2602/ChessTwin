import math
import sys
from pathlib import Path

import chess
import pytest

from app import db as db_module
from app.config import settings
from app.models import TwinModel
from app.services import style, twin

TINY = Path(__file__).parent / "fixtures" / "policy-tiny.onnx"
ML = Path(__file__).resolve().parents[3] / "ml"


@pytest.fixture()
def with_policy(monkeypatch):
    pytest.importorskip("onnxruntime")
    monkeypatch.setattr(settings, "policy_path", str(TINY))
    twin._session.cache_clear()
    yield
    twin._session.cache_clear()


def test_move_index_matches_the_training_code():
    sys.path.insert(0, str(ML))
    try:
        from repcoach_ml.policy import move_index as ml_index
    finally:
        sys.path.remove(str(ML))
    b = chess.Board()
    for _ in range(6):
        for m in list(b.legal_moves)[:5]:
            assert twin.move_index(m, b.turn) == ml_index(m, b.turn)
        b.push(next(iter(b.legal_moves)))
    # Black's 1...e5 is White's 1.e4 seen from the other side.
    assert twin.move_index(chess.Move.from_uci("e7e5"), chess.BLACK) == twin.move_index(chess.Move.from_uci("e2e4"), chess.WHITE)


def test_training_learns_the_player(session, loaded, with_policy):
    row = twin.train(session, loaded)
    m = row.metrics
    assert row.positions > 1000 and m["holdout_games"] > 10
    # The tiny base network knows nothing; the fine-tuned layer has learned the player's habits.
    assert m["twin_top1_pct"] > m["generic_top1_pct"] + 3
    assert m["twin_avg_prob_pct"] > m["generic_avg_prob_pct"]
    assert m["train_loss"][-1] < m["train_loss"][0]
    for s in m["signature"]:
        assert s["twin_pct"] >= 40 and s["generic_pct"] <= 15 and s["times"] >= 2 and s["generic_choice"]
    assert m["memory_positions"] > 100 and 0 < m["memory_coverage_pct"] <= 100
    assert all(abs(t["weight"]) >= 0.1 and t["factor"] > 0 for t in m["traits"])
    assert 0.02 <= m["safety"]["f3"] <= 1 and 0.02 <= m["safety"]["f1"] <= 1 and m["safety"]["played_pct"] >= 0
    assert session.query(TwinModel).count() == 1
    twin.train(session, loaded)  # retraining replaces the model
    assert session.query(TwinModel).count() == 1


def test_predict_and_choose(session, loaded, with_policy):
    row = twin.train(session, loaded)
    start = chess.Board().fen()
    p = twin.predict(row, start, 1500)
    assert len(p["moves"]) == 20 and abs(sum(x["pct"] for x in p["moves"]) - 100) < 1
    # The fixture player always opens 1.d4 as White: the opening memory knows it.
    assert p["moves"][0]["san"] == "d4" and p["memory_visits"] > 100
    c = twin.choose(row, start, 1500, temperature=0)
    assert c["move"]["san"] == p["moves"][0]["san"]  # temperature 0: always the most likely move
    after = chess.Board()
    after.push_san(c["move"]["san"])
    assert c["fen_after"] == after.fen()
    mate = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
    assert twin.predict(row, mate, 1500)["game_over"] is True
    assert twin.predict(None, start, 1500)["moves"]  # generic network without a twin


def test_endpoints(client, session_factory, monkeypatch, with_policy):
    monkeypatch.setattr(db_module, "SessionLocal", session_factory)
    r = client.get("/players/testplayer/twin").json()
    assert r["available"] and r["model"] is None
    assert client.post("/players/testplayer/twin/train").status_code == 202  # runs in the background
    twin._jobs.join()
    r = client.get("/players/testplayer/twin").json()
    assert r["status"]["state"] == "done" and r["model"]["twin_top1_pct"] > 0
    mv = client.post("/players/testplayer/twin/move", json={"fen": chess.Board().fen(), "temperature": 1}).json()
    assert mv["trained"] and chess.Move.from_uci(mv["move"]["uci"]) in chess.Board().legal_moves
    assert client.post("/players/testplayer/twin/predict", json={"fen": "not a fen"}).status_code == 422
    twins = client.get("/players/-/twins").json()  # anyone's twin can be played
    assert [t["handle"] for t in twins] == ["testplayer"] and twins[0]["rating"] > 0
    st = client.get("/players/testplayer/style").json()
    assert st["report"]["mode"] == "offline" and "## Openings" in st["report"]["text"]
    assert client.delete("/players/testplayer").status_code in (200, 204)
    with session_factory() as s:
        assert s.query(TwinModel).count() == 0  # deleting the player deletes the twin


def test_bundled_network_is_found_without_configuration(monkeypatch):
    pytest.importorskip("onnxruntime")
    monkeypatch.setattr(settings, "policy_path", None)
    assert twin.policy_path() == str(twin.BUNDLED) and twin.policy_available()


def test_twin_needs_the_base_network(client, monkeypatch):
    monkeypatch.setattr(settings, "policy_path", "")  # "" turns the twin off; None would use the bundled network
    assert client.get("/players/testplayer/twin").json()["available"] is False
    assert client.post("/players/testplayer/twin/train").status_code == 503
    assert client.post("/players/testplayer/twin/move", json={"fen": chess.Board().fen()}).status_code == 503


def test_style_facts_and_plan(session, loaded):
    assert style.endgame_type(chess.Board("8/5k2/8/8/8/8/2R5/4K3 w - - 0 1")) == "Rook endgames"
    assert style.endgame_type(chess.Board("8/5k2/8/8/8/8/2P5/4K3 w - - 0 1")) == "Pawn endgames"
    assert style.endgame_type(chess.Board("8/5k2/5n2/8/8/8/2B5/4K3 w - - 0 1")) == "Minor-piece endgames"
    f = style.facts(session, loaded)
    assert f["games"] > 200 and f["first_move_as_white"][0]["move"] == "d4"
    assert abs(sum(s["share_pct"] for s in f["structures"]) - 100) < 1
    assert sum(f["castling"].values()) == pytest.approx(100, abs=1)
    p = style.plan(session, loaded, f)
    played = {r["name"] for c in f["openings"].values() for r in c}
    for o in p["lean_into_strengths"] + p["train_weaknesses"]:
        assert o["name"] not in played and o["reasons"]
        if o["side"] == "white":
            assert o["moves"].startswith("1. d4")  # fits the player's first move
    # The fixture player has a planted weakness in closed centers.
    assert any(x["kind"] == "structure" and "closed" in x["title"] for x in p["focus"])
    text = style.write(f, p, None)["text"]
    assert "## How to improve" in text and "Lean into your strengths" in text


def test_forecast_between_two_twins(client, session, session_factory, monkeypatch, with_policy):
    from tests.test_prep import _rival

    monkeypatch.setattr(db_module, "SessionLocal", session_factory)
    _rival(session)
    r = client.get("/players/testplayer/twin/forecast?opponent=rival").json()
    assert r == {"ready": False, "missing": ["you", "opponent"]}
    for who in ("testplayer", "rival"):
        assert client.post(f"/players/{who}/twin/train").status_code == 202
    twin._jobs.join()
    r = client.get("/players/testplayer/twin/forecast?opponent=rival").json()
    assert r["ready"]
    for color in ("white", "black"):
        lines = r[f"as_{color}"]
        assert lines and 0 < sum(x["pct"] for x in lines) <= 100.01
        assert all(x["line"].startswith("1. ") for x in lines)
    assert client.get("/players/testplayer/twin/forecast?opponent=nobody").status_code == 404


def test_coach_knows_the_style(session, loaded):
    from app.services.chat import offline_chat
    from app.services.chat_tools import run_tool

    r = run_tool(session, loaded, "get_playing_style", {})
    assert r["style"]["games"] > 200 and "lean_into_strengths" in r["plan"]
    res = offline_chat(session, loaded, [{"role": "user", "content": "What's my playing style and how can I improve?"}])
    assert "Openings" in res.answer and "Lean into your strengths" in res.answer


def test_style_evolution(session, loaded, with_policy):
    ev = twin.train(session, loaded).metrics["evolution"]
    assert ev and ev["older"]["to"] <= ev["newer"]["from"]
    for c in ev["changes"]:
        assert c["then"] > 0 and c["now"] > 0 and abs(math.log(c["now"]) - math.log(c["then"])) >= 0.14


def test_material_safety():
    from app.services import blunder

    # The game that prompted this: 20...Qh2+ just gives the queen away (21.Kxh2).
    b = chess.Board("5rk1/ppp1npp1/3q3p/3p4/PP1P4/2PB3P/2Q2PP1/4R1K1 b - - 0 20")
    moves = list(b.legal_moves)
    loss = dict(zip((b.san(m) for m in moves), blunder.losses(b, moves), strict=True))
    assert loss["Qh2+"] == 9 and loss["Nf5"] == 3  # Nf5 hangs the knight to Bxf5
    assert loss["Ng6"] == 0 and loss["g6"] == 0 and loss["Qf6"] == 0
    # Winning material back, or mating, is not a loss.
    mate = chess.Board("6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1")
    ms = list(mate.legal_moves)
    assert dict(zip((mate.san(m) for m in ms), blunder.losses(mate, ms), strict=True))["Rd8#"] == 0
    trade = chess.Board("4k3/8/8/3q4/8/8/3Q4/4K3 w - - 0 1")
    ms = list(trade.legal_moves)
    assert dict(zip((trade.san(m) for m in ms), blunder.losses(trade, ms), strict=True))["Qxd5"] == 0


def test_twin_rarely_hangs_its_queen(session, loaded, with_policy):
    row = twin.train(session, loaded)
    fen = "5rk1/ppp1npp1/3q3p/3p4/PP1P4/2PB3P/2Q2PP1/4R1K1 b - - 0 20"
    row.metrics = {**row.metrics, "safety": {"f1": 0.5, "f3": 0.05}}
    scaled = {m["san"]: m["pct"] for m in twin.predict(row, fen, 1500)["moves"]}
    row.metrics = {**row.metrics, "safety": {"f1": 1.0, "f3": 1.0}}
    raw = {m["san"]: m["pct"] for m in twin.predict(row, fen, 1500)["moves"]}
    assert scaled["Qh2+"] < raw["Qh2+"] / 5 + 0.2
    assert abs(sum(scaled.values()) - 100) < 1


FAKE_ENGINE = [sys.executable, str(Path(__file__).parent / "fake_uci.py")]


@pytest.fixture()
def fake_engine(monkeypatch):
    from app.services import twin_check

    monkeypatch.setattr(settings, "stockfish_path", FAKE_ENGINE)
    monkeypatch.setattr(settings, "twin_engine_check", True)
    monkeypatch.setattr(twin_check, "NODES", 1)
    yield


def test_engine_check_catches_what_the_capture_search_cannot(fake_engine):
    import numpy as np

    from app.services import twin_check

    # 20...Qh2+ gives the queen away: even if the network loves it, the checked twin rarely plays it.
    b = chess.Board("5rk1/ppp1npp1/3q3p/3p4/PP1P4/2PB3P/2Q2PP1/4R1K1 b - - 0 20")
    moves = list(b.legal_moves)
    qh2 = next(i for i, m in enumerate(moves) if b.san(m) == "Qh2+")
    p = np.full(len(moves), 0.5 / (len(moves) - 1))
    p[qh2] = 0.5
    q, found = twin_check.check(b, moves, p, 1800)
    assert found[qh2] >= 25
    assert q[qh2] < 0.1 and abs(q.sum() - 1) < 1e-9  # from 0.5
    weak, _ = twin_check.check(b, moves, p, 800)
    strong, _ = twin_check.check(b, moves, p, 2400)
    assert weak[qh2] > q[qh2] > strong[qh2] and strong[qh2] < 0.001


def test_a_higher_rating_means_fewer_costly_moves():
    import numpy as np

    from app.services import twin_check

    ps = [twin_check.patience(r) for r in (800, 1400, 2000, 2400, 2800)]
    assert ps == sorted(ps, reverse=True)
    p = np.array([0.2, 0.7, 0.1])
    found = {0: 0.0, 1: 15.0, 2: 1.0}
    bad = [twin_check.reweight(p, found, r)[1] for r in (1400, 2000, 2400)]
    assert bad[0] > 1.5 * bad[1] > 3 * bad[2]
    # Losing already is no reason to drop a piece: it costs as much as a mistake even at -8.
    assert twin_check.cost(-800, -1100) >= 12 and twin_check.cost(-800, -830) < 2
    # Between moves of the same worth, the player's habits decide.
    assert twin_check.reweight(p, {0: 0.0, 1: 0.0, 2: 0.0}, 2400)[1] > 0.65


def test_trained_twin_plays_engine_checked_moves(session, loaded, with_policy, fake_engine):
    row = twin.train(session, loaded)
    fen = "5rk1/ppp1npp1/3q3p/3p4/PP1P4/2PB3P/2Q2PP1/4R1K1 b - - 0 20"
    picks = [twin.choose(row, fen, 1500, seed=s) for s in range(30)]
    assert all(c["engine_checked"] for c in picks)
    assert sum(c["move"]["san"] == "Qh2+" for c in picks) <= 2


def test_twin_still_plays_without_an_engine(session, loaded, with_policy, monkeypatch):
    from app.services import twin_check

    monkeypatch.setattr(settings, "stockfish_path", "/nonexistent/stockfish")
    monkeypatch.setattr(settings, "twin_engine_check", True)
    row = twin.train(session, loaded)
    c = twin.choose(row, chess.Board().fen(), 1500, seed=1)
    assert c["move"] and c["engine_checked"] is False


def test_practice_variants(session, loaded, with_policy, monkeypatch):
    # Without Stockfish, so the result is the same on every machine: it would narrow the tiny test network's choices.
    monkeypatch.setattr(settings, "stockfish_path", "/nonexistent/stockfish")
    from app.services import spar
    from app.models import Game
    live = twin.train(session, loaded)
    snapshot = live.weights
    earlier = spar.past(session, loaded)
    assert earlier.games == min(500, session.query(Game).filter_by(player_id=loaded.id).count()) // 2
    assert earlier is not live and live.weights == snapshot
    board = chess.Board()
    for anti in (True, False):
        reply = spar.challenge(live, board.fen(), anti)
        assert board.parse_uci(reply['move']['uci']) in board.legal_moves
        assert reply['target'] == live.rating + (0 if anti else 200)
    # A rematch varies, and the same game and position always get the same answer.
    spots = [board.fen(), 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3', 'rnbqkb1r/pppp1ppp/4pn2/8/2PP4/8/PP2PPPP/RNBQKBNR w KQkq - 0 3']
    assert any(len({spar.challenge(live, f, True, None, n)['move']['uci'] for n in range(15)}) > 1 for f in spots)
    assert spar.challenge(live, board.fen(), True, None, 7) == spar.challenge(live, board.fen(), True, None, 7)
    result = spar.review(live, ['e2e4','e7e5','d1h5','b8c6','h5e5'], 2, False)
    assert result['ply'] == 5 and result['risk'] >= 7 and result['decisions'] == 2
    with pytest.raises(ValueError):
        spar.review(live, ['0000'], 0, False)


def test_anti_twin_steers_for_weak_spots():
    from app.services import spar
    french = chess.Board("rnbqkbnr/ppp2ppp/4p3/3p4/3PP3/8/PPP2PPP/RNBQKBNR w KQkq - 0 3")
    def gain(uci, weak):
        child = french.copy()
        child.push_uci(uci)
        return spar._steer(french, child, weak)
    closed, open_ = {"structure": {"closed"}}, {"structure": {"open"}}
    assert gain("e4e5", closed) > gain("b1c3", closed) > gain("e4d5", closed)
    assert gain("e4d5", open_) > gain("e4e5", open_)
    assert spar.aim_labels(closed) == ["closed centers"]


@pytest.fixture()
def two_speeds(session, loaded):
    """The fixture player, with every other game made rapid and the player rated 600 higher there."""
    from app.models import Game

    games = session.query(Game).filter_by(player_id=loaded.id).order_by(Game.played_at).all()
    for i, g in enumerate(games):
        g.speed, g.player_rating, g.rated = ("rapid", 2000, True) if i % 2 else ("blitz", 1400, True)
    session.commit()
    return loaded


def test_each_speed_has_its_own_rating(session, two_speeds, with_policy, monkeypatch):
    monkeypatch.setattr(twin, "MIN_SPEED_MOVES", 200)
    assert {k: v["rating"] for k, v in twin.ratings_by_speed(session, two_speeds).items()} == {"rapid": 2000, "blitz": 1400}
    used = []
    real = twin._forward
    monkeypatch.setattr(twin, "_forward", lambda b, r: used.append(r) or real(b, r))
    row = twin.train(session, two_speeds)
    assert set(used[0]) == {1400.0, 2000.0}  # each move is compared at the rating of its own game
    m = row.metrics
    both = m["speeds"]["rapid"]["speed_positions"], m["speeds"]["blitz"]["speed_positions"]
    assert set(m["speeds"]) == {"rapid", "blitz", "all"} and m["speed"] == "all"
    # Together: the average of the two ratings, weighted by moves.
    assert row.rating == round((2000 * both[0] + 1400 * both[1]) / sum(both))
    twin.set_speed(session, row, "rapid")
    m = row.metrics
    assert row.rating == 2000 and m["twin_top1_pct"] == m["speeds"]["rapid"]["twin_top1_pct"] and m["speeds"]["blitz"]["rating"] == 1400
    blitz = twin.at_speed(row, "blitz")
    assert blitz.rating == 1400 and row.rating == 2000 and twin.at_speed(row, "bullet") is row
    # Choosing a speed lasts through retraining.
    twin.set_speed(session, row, "blitz")
    again = twin.train(session, two_speeds)
    assert (again.rating, again.metrics["speed"]) == (1400, "blitz")
    with pytest.raises(ValueError):
        twin.set_speed(session, again, "bullet")


def test_one_chosen_speed_is_the_default(session, two_speeds, with_policy, monkeypatch):
    monkeypatch.setattr(twin, "MIN_SPEED_MOVES", 200)
    two_speeds.speeds = ["rapid"]
    row = twin.train(session, two_speeds)
    assert (row.rating, row.metrics["speed"]) == (2000, "rapid")


def test_chosen_speeds_are_kept(client, session, session_factory, two_speeds, monkeypatch):
    from app.models import Game
    from app.routers import players

    asked = []
    monkeypatch.setattr(players, "run_import", lambda f, h, n, perf, *a: asked.append(perf))
    monkeypatch.setattr(players, "session_for", lambda _: session_factory)
    url = "/players/testplayer/import"

    def sync(body):
        assert client.post(url + "?force=true", json=body).status_code == 202
        return asked[-1]

    assert sync({}) is None
    assert sync({"perf_types": ["rapid"]}) == ["rapid"]
    assert sync({}) == ["rapid"]  # what the automatic sync sends
    assert sync({"perf_types": ["blitz"], "older": True}) == ["blitz"] and sync({}) == ["rapid"]
    assert sync({"perf_types": []}) is None and sync({}) is None
    session.refresh(two_speeds)
    two_speeds.import_status = "done"
    session.commit()
    r = client.put("/players/testplayer/speeds", json={"speeds": ["rapid"]})
    assert r.status_code == 200 and set(r.json()["games_by_speed"]) == {"rapid"} and r.json()["speeds"] == ["rapid"]
    session.expire_all()
    assert {g.speed for g in session.query(Game).filter_by(player_id=two_speeds.id)} == {"rapid"}
    assert client.put("/players/testplayer/speeds", json={"speeds": ["blitz"]}).status_code == 422  # would leave nothing


def test_headline_speed():
    def s(rating, games=100, moves=3000):
        return {"rating": rating, "games": games, "moves": moves}

    assert twin.headline_speed({"rapid": s(2000), "blitz": s(1700), "bullet": s(2300)}) == "rapid"
    assert twin.headline_speed({"rapid": s(2000, 5, 100), "blitz": s(1700)}) == "blitz"
    assert twin.headline_speed({"bullet": s(1500)}) == "bullet"
    assert twin.headline_speed({}) is None


def test_a_few_rapid_games_are_not_crowded_out(session, two_speeds, monkeypatch):
    from app.models import Game

    rapid = session.query(Game).filter_by(player_id=two_speeds.id, speed="rapid").order_by(Game.played_at).all()
    for g in rapid[10:]:
        g.speed = "blitz"
    session.commit()
    monkeypatch.setattr(twin, "MAX_POSITIONS", 1000)
    got = {m.game_id for m in twin._newest_moves(session, two_speeds)}
    assert {g.id for g in rapid[:10]} <= got  # the oldest games of all, but the only rapid ones


def test_twin_speed_endpoint(client, session, two_speeds, with_policy, monkeypatch):
    monkeypatch.setattr(twin, "MIN_SPEED_MOVES", 200)
    twin.train(session, two_speeds)
    r = client.put("/players/testplayer/twin/speed", json={"speed": "blitz"})
    assert r.status_code == 200 and r.json()["model"]["rating"] == 1400
    assert client.put("/players/testplayer/twin/speed", json={"speed": "bullet"}).status_code == 422
    assert client.get("/players/testplayer/twin").json()["model"]["speed"] == "blitz"
    p = client.post("/players/testplayer/twin/predict", json={"fen": chess.STARTING_FEN, "speed": "rapid"})
    assert p.status_code == 200 and p.json()["moves"]


def test_background_work_steps_aside_for_a_move(monkeypatch):
    import time

    from app.services import calm

    monkeypatch.setattr(calm, "_last", float("-inf"))
    t = time.monotonic()
    calm.wait()
    assert time.monotonic() - t < 0.05 and not calm.busy()
    monkeypatch.setattr(calm, "QUIET_S", 0.3)
    with calm.playing():
        assert calm.busy()
        calm.wait(0.2)  # never longer than asked
    assert calm.busy()
    calm.wait()
    assert not calm.busy() and 0.45 < time.monotonic() - t < 2


def test_captures_are_the_legal_captures_and_promotions():
    import random

    import chess

    from app.services import blunder

    rng = random.Random(4)
    seen = 0
    for _ in range(60):
        b = chess.Board() if rng.random() < 0.7 else chess.Board("4k3/P5P1/8/3pP3/8/8/p1p5/1N2K2R w K d6 0 1")
        for _ in range(60):
            if b.is_game_over():
                break
            want = {m for m in b.legal_moves if b.is_capture(m) or m.promotion}
            got = blunder._captures(b)
            assert set(got) == want and len(got) == len(want)
            seen += len(want)
            assert blunder.material(b) == sum(blunder.VALUE[p.piece_type] * (1 if p.color == b.turn else -1) for p in b.piece_map().values())
            b.push(rng.choice(list(b.legal_moves)))
    assert seen > 1000
