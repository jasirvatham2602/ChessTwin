from app.services.importer import get_or_create_player, import_games
from app.services.prep import prepare

from .conftest import load_fixture


def _rival(session):
    """A second player with the same games as testplayer (renamed): Sicilian/French as Black, QGD/Ruy as White."""
    rival = get_or_create_player(session, "rival")
    games = []
    for g in load_fixture():
        g = {**g, "id": "r" + g["id"], "players": {k: dict(v) for k, v in g["players"].items()}}
        for side in ("white", "black"):
            if g["players"][side].get("user", {}).get("id") == "testplayer":
                g["players"][side]["user"] = {"id": "rival", "name": "Rival"}
        games.append(g)
    import_games(session, rival, games)
    return rival


def test_prep_report(session, loaded):
    rival = _rival(session)
    r = prepare(session, loaded, rival)
    w = r["as_white"]
    names = [o["name"] for o in w["their_openings"]]
    assert names[0] == "Sicilian Defense" and "French Defense" in names  # what Rival plays as Black
    sic = w["their_openings"][0]
    assert sic["their_share_pct"] > 50 and sic["your_stats"] is None  # testplayer never faces the Sicilian as White
    line = w["expected_line"]
    assert line["steps"][0]["who"] == "you" and line["steps"][1]["who"] == "them"
    assert line["moves"].startswith("1. e4 c5")  # 1.d4 is testplayer's main move, but Rival never faced it
    assert "never faced your usual d4" in line["steps"][0]["note"]
    assert [a["san"] for a in line["steps"][0]["alternatives"]][0] == "d4"  # the move not followed is listed
    assert "e4" not in [a["san"] for a in line["steps"][0]["alternatives"]]
    assert "haven't reached this position" in line["stop_reason"]
    b = r["as_black"]
    assert b["their_openings"][0]["name"] == "Queen's Gambit Declined"
    assert b["their_openings"][0]["your_stats"] is None
    keys = {x["key"] for x in r["their_weaknesses"]}
    assert "structure:closed" in keys  # same games, same weakness
    assert all(not k.startswith("opening") for k in keys)


def test_prep_endpoint(client, session_factory):
    s = session_factory()
    _rival(s)
    s.close()
    body = client.get("/players/testplayer/prep", params={"opponent": "rival"}).json()
    assert body["opponent"].lower() == "rival" and body["as_white"]["expected_line"]["steps"]
    assert client.get("/players/testplayer/prep", params={"opponent": "nobody"}).status_code == 404
    assert client.get("/players/testplayer/prep", params={"opponent": "testplayer"}).status_code == 422



def test_findings_are_reworded_about_the_opponent():
    from app.services.prep import about_them

    t = about_them("You lose more win chance per move in time trouble (4.0 points) than in your other positions (1.6).")
    assert t == "They lose more win chance per move in time trouble (4.0 points) than in their other positions (1.6)."
