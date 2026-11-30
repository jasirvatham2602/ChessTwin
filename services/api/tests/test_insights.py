import chess
import pytest

from app.services.features import in_time_pressure, position_features
from app.services.insights import _bh, profile, rebuild_insights


def test_closed_and_open_structures():
    # Advance French: e5/d4 chain locked against e6/d5.
    closed = chess.Board("rnbqkbnr/pp3ppp/4p3/2ppP3/3P4/2P5/PP3PPP/RNBQKBNR b KQkq - 0 4")
    assert position_features(closed, "opening").structure == "closed"
    # Open Sicilian: c- and d-files half-open, nothing locked.
    sicilian = chess.Board("rnbqkb1r/pp2pppp/3p1n2/8/3NP3/8/PPP2PPP/RNBQKB1R w KQkq - 1 5")
    assert position_features(sicilian, "opening").structure == "semi_open"
    # Central pawns traded off: d- and e-files fully open.
    open_ = chess.Board("r1bqkbnr/ppp2ppp/2n5/8/8/5N2/PPP2PPP/RNBQKB1R w KQkq - 0 5")
    assert position_features(open_, "opening").structure == "open"
    assert position_features(chess.Board(), "opening").tension == "calm"


def test_time_pressure_rule():
    assert in_time_pressure(1500, 180) is True  # 15 s of 3 min
    assert in_time_pressure(6000, 180) is False
    assert in_time_pressure(2500, 600) is True  # under 30 s in a 10-minute game
    assert in_time_pressure(None, 180) is None


def test_benjamini_hochberg():
    q = _bh([0.01, 0.04, 0.03, 0.5])
    assert q == pytest.approx([0.04, 0.0533, 0.0533, 0.5], abs=1e-3)
    assert all(qi >= pi for qi, pi in zip(q, [0.01, 0.04, 0.03, 0.5], strict=True))


def test_planted_weaknesses_are_found(session, loaded):
    cards = {c.key: c for c in rebuild_insights(session, loaded)}
    assert cards["structure:closed"].kind == "weakness"
    assert cards["time_pressure:True"].kind == "weakness"
    # Mirror images of the closed-center weakness must not show up as strengths.
    assert cards["structure:open"].kind != "strength"
    assert cards["structure:semi_open"].kind != "strength"
    # Small groups are reported honestly.
    assert cards["structure:opposite_castling"].kind == "insufficient"
    # Opening findings come from results vs. expectation.
    assert cards["opening:white:Queen's Gambit Declined"].kind == "weakness"
    assert cards["opening:black:Sicilian Defense"].kind == "strength"


def test_cards_carry_their_evidence(session, loaded):
    closed = next(c for c in rebuild_insights(session, loaded) if c.key == "structure:closed")
    d = closed.data
    assert d["games"] >= 20 and d["moves"] >= 80
    assert d["ci95"][0] > 0 and d["q"] <= 0.10
    assert len(d["evidence"]) == 3 and all("fen" in e and e["win_pct_loss"] > 0 for e in d["evidence"])
    assert "95% range" in closed.claim and closed.summary.startswith("Weakness")


def test_profile_endpoint(client):
    r = client.get("/players/testplayer/profile")
    assert r.status_code == 200
    body = r.json()
    assert body["analyzed_moves"] > 1000
    assert body["insights"][0]["kind"] == "weakness"  # weaknesses first
    assert {"phase", "structure", "tension", "time_pressure"} <= set(body["breakdowns"])
    weak = client.get("/players/testplayer/insights", params={"kind": "weakness"}).json()
    assert weak and all(i["kind"] == "weakness" for i in weak)
