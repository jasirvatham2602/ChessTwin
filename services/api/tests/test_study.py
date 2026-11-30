import chess

from app.services.insights import rebuild_insights
from app.services.study import drills, study_plan


def test_study_plan_sections(session, loaded):
    rebuild_insights(session, loaded)
    plan = study_plan(session, loaded)
    keep = {k["key"] for k in plan["keep"]}
    assert "opening:black:Sicilian Defense" in keep
    review = {r["key"]: r for r in plan["review"]}
    qgd = review["opening:white:Queen's Gambit Declined"]
    assert qgd["line"] and qgd["line"]["games"] >= 6 and qgd["line"]["moves"].startswith("1. d4")
    assert qgd["line"]["delta_pct"] < 0
    chess.Board(qgd["line"]["fen"])  # a valid position to open on the board
    train = {t["key"]: t for t in plan["train"]}
    assert "structure:closed" in train and train["structure:closed"]["drills"] == {"dimension": "structure", "value": "closed"}
    assert "time_pressure:True" in train and train["time_pressure:True"]["drills"]["value"] == "true"
    assert plan["drills_available"] > 50


def test_drills_are_real_positions_with_a_better_move(session, loaded):
    ds = drills(session, loaded, "structure", "closed", limit=10)
    assert len(ds) == 10 and len({d["game_id"] for d in ds}) == 10  # one per game
    losses = [d["win_pct_loss"] for d in ds]
    assert losses == sorted(losses, reverse=True) and losses[-1] >= 10
    for d in ds:
        board = chess.Board(d["fen"])
        assert chess.Move.from_uci(d["best_uci"]) in board.legal_moves
        assert board.parse_san(d["played_san"]).uci() == d["played_uci"] != d["best_uci"]
        assert (board.turn == chess.WHITE) == (d["color"] == "white")  # it's the player's move
    tp = drills(session, loaded, "time_pressure", "true", limit=5)
    assert tp and all(d["win_pct_loss"] >= 10 for d in tp)


def test_study_endpoints(client):
    plan = client.get("/players/testplayer/study").json()
    assert plan["review"] and plan["train"] and plan["keep"]
    ds = client.get("/players/testplayer/drills", params={"dimension": "structure", "value": "closed", "limit": 3}).json()
    assert len(ds) == 3 and ds[0]["best_san"]


def test_spaced_repetition(session, loaded):
    from datetime import timedelta

    from app.services.study import _now, drill_summary, record_attempt

    first = drills(session, loaded, limit=3)
    a, b = first[0], first[1]
    now = _now()
    # a: answered right twice (box 2 -> next review in 3 days); b: missed (due again right away).
    record_attempt(session, loaded, a["game_id"], a["ply"], True, now - timedelta(days=2))
    r = record_attempt(session, loaded, a["game_id"], a["ply"], True, now)
    assert r["box"] == 2 and not r["mastered"]
    record_attempt(session, loaded, b["game_id"], b["ply"], False, now - timedelta(minutes=5))

    nxt = drills(session, loaded, limit=5)
    keys = [(d["game_id"], d["ply"]) for d in nxt]
    assert (a["game_id"], a["ply"]) not in keys  # not due for 3 days
    assert nxt[0]["game_id"] == b["game_id"] and nxt[0]["status"] == "review"  # due review first
    assert nxt[1]["status"] == "new"

    s = drill_summary(session, loaded)
    assert s["practiced"] == 2 and s["due"] == 1 and s["mastered"] == 0

    # A miss resets the streak.
    assert record_attempt(session, loaded, a["game_id"], a["ply"], False)["box"] == 0


def test_attempt_endpoint(client):
    d = client.get("/players/testplayer/drills", params={"limit": 1}).json()[0]
    r = client.post("/players/testplayer/drills/attempt", json={"game_id": d["game_id"], "ply": d["ply"], "correct": True})
    assert r.status_code == 200 and r.json()["box"] == 1
    plan = client.get("/players/testplayer/study").json()
    assert plan["drill_progress"]["practiced"] == 1
    assert client.post("/players/testplayer/drills/attempt", json={"game_id": 999999, "ply": 1, "correct": True}).status_code == 404
