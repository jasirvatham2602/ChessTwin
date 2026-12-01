from app.services.importer import get_or_create_player, import_games
from app.services.validation import validate

from .conftest import load_fixture


def test_planted_findings_hold_up_on_newer_games(session, loaded):
    r = validate(session, loaded)
    assert r["status"] == "ok" and r["train_games"] > r["test_games"] > 0
    by_key = {f["key"]: f for f in r["findings"]}
    for key in ("structure:closed", "time_pressure:True"):
        assert by_key[key]["kind"] == "weakness" and by_key[key]["holds_up"] is True
    assert r["held_up"] <= r["checked"]


def test_too_few_games(session):
    p = get_or_create_player(session, "fewgames")
    games = [dict(g, players={**g["players"]}) for g in load_fixture()[:30]]
    for g in games:  # rename the test player so these games belong to "fewgames"
        for side in ("white", "black"):
            u = g["players"][side].get("user", {})
            if u.get("id") == "testplayer":
                g["players"][side] = {**g["players"][side], "user": {"id": "fewgames", "name": "fewgames"}}
    import_games(session, p, games)
    r = validate(session, p)
    assert r["status"] == "insufficient" and "50" in r["message"]


def test_validation_endpoint(client):
    body = client.get("/players/testplayer/validation").json()
    assert body["status"] == "ok" and body["checked"] >= 2
    # Baseline: raw differences with no statistical filters, checked the same way.
    b = body["baseline"]
    assert b["checked"] >= body["checked"] and 0 <= b["held_up"] <= b["checked"] and b["chance_pct"] == 50
