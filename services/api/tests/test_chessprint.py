import chess
import numpy as np
import pytest

from app.models import Game, GameTraits
from app.services import chessprint, print_features as pf, today
from app.services.importer import get_or_create_player
from tests.test_twin import with_policy  # noqa: F401


def _on(fen, uci):
    b = chess.Board(fen)
    pos = pf.Position(b, "middlegame")
    return dict(zip(pf.NAMES, pos.of(chess.Move.from_uci(uci)), strict=True)), dict(zip(pf.NAMES, pos.applies(), strict=True)), b


def test_properties_of_moves():
    f, on, b = _on("4k3/8/8/3q4/8/8/3Q4/4K3 w - - 0 1", "d2d5")
    assert on["keeps_queens"] and not f["keeps_queens"]
    f, _, after = _on("4k3/8/8/3q4/8/8/3Q4/4K3 w - - 0 1", "d2e2")
    assert f["keeps_queens"] and f["check"] and after.fen() == b.fen()  # the board is put back
    f, _, _ = _on("4k3/3p4/8/8/2P5/8/8/4K3 w - - 0 1", "c4c5")
    assert f["pawn_advance"] and not f["pawn_break"]
    f, _, _ = _on("4k3/8/3p4/8/2P5/8/8/4K3 w - - 0 1", "c4c5")
    assert f["pawn_break"]
    # Black's pawns go the other way, and a piece going back is a retreat for either side.
    f, _, _ = _on("4k3/8/8/2p5/8/3P4/8/4K3 b - - 0 1", "c5c4")
    assert f["pawn_break"]
    f, _, _ = _on("4k3/8/8/4n3/8/8/8/4K3 b - - 0 1", "e5d7")
    assert f["retreat"] and f["quiet"]


def test_expected_rate_is_the_probability_of_the_property():
    b = chess.Board("4k3/8/8/3q4/8/8/3Q4/4K3 w - - 0 1")
    moves = list(b.legal_moves)
    trade = moves.index(chess.Move.from_uci("d2d5"))
    z = np.zeros(len(moves))
    z[trade] = np.log(3 * (len(moves) - 1))  # 75% on the trade
    played, expected, on = pf.measure(b, moves[trade], "middlegame", moves, z)
    k = pf.NAMES.index("keeps_queens")
    assert on[k] and played[k] == 0 and expected[k] == pytest.approx(0.25, abs=0.01)
    assert played[pf.SURPRISE] == pytest.approx(-np.log(0.75), abs=0.01)


def _fill(session, player, lean, start=0):
    """Measured games where the player is `lean` more likely than expected to give check."""
    rng = np.random.default_rng(1)
    for n, g in enumerate(session.query(Game).filter_by(player_id=player.id)):
        def side(p):
            x = np.zeros((3, len(pf.NAMES)))
            x[1:] = [[6.0], [20.0]]
            x[0] = rng.binomial(20, 0.3, len(pf.NAMES))
            x[0, 0] = rng.binomial(20, p)
            return x.tolist()
        session.merge(GameTraits(game_id=g.id, version=pf.VERSION, data={"mine": side(0.3 + lean), "theirs": side(0.3), "examples": {}, "declined": {}, "their_tension": {}}))
    session.commit()


def test_report_finds_a_real_lean_and_only_that(session, loaded, monkeypatch):
    monkeypatch.setattr(chessprint, "ensure", lambda *a: None)
    _fill(session, loaded, 0.3)
    r = chessprint.report(session, loaded)
    assert r["state"] == "ready" and r["games"] == 241
    q = r["regions"]["queen"]
    assert q["evidence"] == "confirmed" and q["preference"] > 0.7 and "give check" in q["text"]
    assert r["archetype"]["piece"] == "q"
    assert sum(v["evidence"] in ("supported", "confirmed") for v in r["regions"].values()) <= 2
    # The same games give the same print.
    assert chessprint.report(session, loaded) == r


def test_no_lean_is_called_typical(session, loaded, monkeypatch):
    monkeypatch.setattr(chessprint, "ensure", lambda *a: None)
    _fill(session, loaded, 0.0)
    r = chessprint.report(session, loaded)
    assert r["regions"]["queen"]["evidence"] in ("inconclusive", "emerging")
    assert r["evolution"]["ready"]


def test_measures_real_games(session, loaded, with_policy):  # noqa: F811
    games = chessprint._recent(session, loaded)[:3]
    chessprint.measure_games(session, games)
    assert not chessprint._missing(session, games)
    row = session.get(GameTraits, games[0].id)
    mine = np.array(row.data["mine"])
    assert mine.shape == (3, len(pf.NAMES)) and (mine[2] >= 0).all() and mine[1].sum() > 0
    session.delete(session.get(Game, games[0].id))
    session.commit()
    session.expire_all()
    assert session.get(GameTraits, games[0].id) is None  # deleted with the game


def test_endpoint_without_network_or_games(client, session):
    assert client.get("/players/unknown/chessprint").status_code == 404
    assert client.get("/players/TestPlayer/chessprint").json() == {"state": "unavailable"}
    assert client.get("/players/TestPlayer/chessprint", params={"versus": "never"}).status_code == 422
    assert chessprint.report(session, get_or_create_player(session, "newplayer"))["state"] == "few"


def test_streak_and_today(client):
    from datetime import date, timedelta
    d = date(2026, 12, 15)
    assert today.streak({d, d - timedelta(days=1), d - timedelta(days=3)}, d) == 2
    assert today.streak({d - timedelta(days=1)}, d) == 1  # today is still open
    assert today.streak({d - timedelta(days=2)}, d) == 0
    r = client.get("/players/TestPlayer/today").json()
    assert r["streak"] == 0 and not r["done_today"] and len(r["week"]) == 7 and 1 <= len(r["insights"]) <= 3
    drill = client.get("/players/TestPlayer/drills", params={"limit": 1}).json()[0]
    client.post("/players/TestPlayer/drills/attempt", json={"game_id": drill["game_id"], "ply": drill["ply"], "correct": True})
    r = client.get("/players/TestPlayer/today").json()
    assert r["streak"] == 1 and r["done_today"] and r["week"][-1]
