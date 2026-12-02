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
    q, found = twin_check.check(b, moves, p, None)
    assert twin_check.band(found[qh2]) == "blunder"
    assert q[qh2] < 0.2 and abs(q.sum() - 1) < 1e-9  # from 0.5
    # A twin whose player blunders that often keeps the move.
    q2, _ = twin_check.check(b, moves, p, {"ok": 1.0, "mistake": 1.0, "blunder": 1.0, "unchecked": 1.0})
    assert q2[qh2] > 0.4


def test_engine_check_learns_the_players_own_rate():
    import numpy as np

    from app.services import twin_check

    bands = np.array(["ok", "ok", "blunder", "unchecked"], dtype=object)
    p = np.array([0.5, 0.25, 0.2, 0.05])
    careful = twin_check.calibrate([(p, bands, "ok")] * 200)
    assert careful["factors"]["blunder"] < 0.05 and careful["after_blunder_pct"] < 1 < careful["before_blunder_pct"] == 20
    wild = twin_check.calibrate([(p, bands, "blunder" if k % 5 == 0 else "ok") for k in range(200)])
    assert abs(wild["after_blunder_pct"] - 20) < 2 and wild["factors"]["blunder"] > 0.5


def test_trained_twin_plays_engine_checked_moves(session, loaded, with_policy, fake_engine):
    row = twin.train(session, loaded)
    check = row.metrics["engine_check"]
    assert check and check["positions"] >= 30 and set(check["factors"]) == {"ok", "mistake", "blunder", "unchecked"}
    fen = "5rk1/ppp1npp1/3q3p/3p4/PP1P4/2PB3P/2Q2PP1/4R1K1 b - - 0 20"
    picks = [twin.choose(row, fen, 1500, seed=s) for s in range(30)]
    assert all(c["engine_checked"] for c in picks)
    assert sum(c["move"]["san"] == "Qh2+" for c in picks) <= 2


def test_twin_still_plays_without_an_engine(session, loaded, with_policy, monkeypatch):
    from app.services import twin_check

    monkeypatch.setattr(settings, "stockfish_path", "/nonexistent/stockfish")
    monkeypatch.setattr(settings, "twin_engine_check", True)
    row = twin.train(session, loaded)
    assert row.metrics["engine_check"] is None
    c = twin.choose(row, chess.Board().fen(), 1500, seed=1)
    assert c["move"] and c["engine_checked"] is False
