import json
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from app.models import Game, GameDebrief, Move, Player
from app.services import debrief, watch
from app.services.study import _now


def move(ply, before, after, mine=True, **kw):
    return NS(ply=ply, by_player=mine, win_pct_before=before, win_pct_after=after, win_pct_loss=max(0, before - after), best_uci="e2e4", san="Nf3", time_pressure=False, clock_cs=None, **kw)


def game(result, status="resign", id=1):
    return NS(id=id, result=result, status=status)


def test_a_decisive_move_is_named_only_when_there_was_one():
    lost = [move(1, 55, 52), move(45, 60, 20), move(47, 22, 15)]
    m, decisive = debrief.turning_point(lost, "loss")
    assert (m.ply, decisive) == (45, True)
    assert debrief.message(game("loss"), lost, {}, {})["title"] == "You lost this at move 23."
    # Equal again afterwards: that move didn't decide it, a later slide did.
    back = [move(21, 60, 20), move(41, 55, 47), move(43, 47, 39), move(45, 39, 30)]
    assert debrief.turning_point(back, "loss") == (back[0], False)
    assert debrief.message(game("loss"), back, {}, {})["title"] == "No single move lost this one."
    quiet = [move(1, 50, 45), move(3, 45, 38), move(5, 38, 30)]
    out = debrief.message(game("loss"), quiet, {}, {})
    assert out["ply"] is None and "little at a time" in out["text"]


def test_wins_draws_and_the_clock():
    assert debrief.message(game("win"), [move(1, 50, 49)], {}, {})["title"].startswith("You won, and no single move")
    assert debrief.message(game("win"), [move(9, 70, 50)], {}, {})["title"] == "You won. Move 5 is the one to look at."
    assert debrief.message(game("draw"), [move(59, 95, 55)], {}, {})["title"] == "You had this won until move 30."
    assert "on time" in debrief.message(game("loss", "outoftime"), [move(59, 60, 58)], {}, {})["title"]


def test_a_pattern_needs_more_than_one_game():
    ms = [move(45, 60, 20)]
    named = {(1, 45): ("hung", "Nf3 leaves the rook to Bxa1.")}
    assert "day" not in debrief.message(game("loss"), ms, named, {"hung": 1})["text"]
    assert "It’s the third game in the last 30 days where you’ve left a piece hanging." in debrief.message(game("loss"), ms, named, {"hung": 3})["text"]
    # The catch-all groups say nothing about a habit.
    assert "day" not in debrief.message(game("loss"), ms, {(1, 45): ("placement", "x")}, {"placement": 9})["text"]
    often = debrief.message(game("loss"), ms, named, {"hung": 12}, 40)["text"]
    assert "in 12 of your 40 analyzed games in the last 30 days you’ve left a piece hanging" in often


def test_only_chosen_speeds_get_debriefs(session, loaded):
    speeds = {g.speed for g in session.query(Game).filter_by(player_id=loaded.id)}
    loaded.speeds = ["classical"]
    newest = session.query(Game).filter_by(player_id=loaded.id, has_evals=True).order_by(Game.played_at.desc(), Game.id.desc()).first()
    newest.speed = "classical"
    session.commit()
    assert "classical" not in speeds and [d["game_id"] for d in debrief.listing(session, loaded)] == [newest.id]


def test_debriefs_for_stored_games(client, session, loaded):
    newest = session.query(Game).filter_by(player_id=loaded.id, has_evals=True).order_by(Game.played_at.desc(), Game.id.desc()).first()
    newest.played_at = _now() - timedelta(hours=1)
    session.commit()
    r = client.get("/players/testplayer/debriefs").json()
    assert r["items"][0]["game_id"] == newest.id and r["items"][0]["seen"] is False
    assert all(i["seen"] for i in r["items"][1:])  # old games aren't news
    with_move = next(i for i in r["items"] if i["ply"])
    d = client.get(f"/players/testplayer/debriefs/{with_move['game_id']}").json()
    assert d["fix"][0]["game_id"] == with_move["game_id"] and d["fix"][0]["ply"] == with_move["ply"]
    assert len(d["fix"]) == 1 or d["fix"][1]["game_id"] != with_move["game_id"]
    assert client.post(f"/players/testplayer/debriefs/{newest.id}/seen").status_code == 204
    assert client.get("/players/testplayer/debriefs").json()["items"][0]["seen"] is True
    assert client.get("/players/testplayer/debriefs/999999").status_code == 404


@pytest.fixture()
def analyzed(monkeypatch):
    """Stockfish, replaced by: every unanalyzed game is fine except for the player's first move."""
    def run(factory, handle, n, command=None):
        with factory() as s:
            for g in s.query(Game).filter_by(has_evals=False).order_by(Game.played_at.desc()).limit(n):
                for m in s.query(Move).filter_by(game_id=g.id):
                    m.win_pct_before, m.win_pct_after, m.win_pct_loss = 50, 50, 0
                g.has_evals = True
            s.commit()

    monkeypatch.setattr(watch.engine, "run_analysis", run)


def test_watching_finds_a_new_game_once(session_factory, session, loaded, analyzed):
    from tests.conftest import load_fixture

    raw = json.loads(json.dumps(load_fixture()[0]))
    raw.pop("analysis", None)
    raw.update(id="brandnew", createdAt=int((_now() - timedelta(minutes=30) - __import__("datetime").datetime(1970, 1, 1)).total_seconds() * 1000))
    raw["lastMoveAt"] = raw["createdAt"]
    loaded.speeds = ["blitz"]
    session.commit()
    asked = {}

    def fetch(name, **kw):
        asked.update(kw)
        return [raw]

    before = loaded.latest_game_ms
    rows = watch.look(session_factory, session, loaded, fetch)
    assert len(rows) == 1 and rows[0].data["title"] and asked == {"max_games": watch.MAX_NEW, "since_ms": before, "perf_types": ["blitz"]}
    assert watch.look(session_factory, session, loaded, fetch) == []  # the same game again is no news
    loaded.import_status = "running"
    assert watch.look(session_factory, session, loaded, lambda *a, **k: pytest.fail("busy")) == []


def test_watching_before_the_history_is_imported_leaves_it_for_the_sync(session_factory, session, analyzed):
    p = Player(platform="lichess", username="testplayer2", display_name="t")
    session.add(p)
    session.commit()
    seen = {}
    watch.look(session_factory, session, p, lambda n, **kw: seen.update(kw) or [])
    assert seen["since_ms"] > 1_700_000_000_000 and p.latest_game_ms is None


def test_notification_text_is_never_code(monkeypatch):
    calls = []
    monkeypatch.setattr(watch.subprocess, "run", lambda a, **k: calls.append(a))
    watch.notify('You lost" & (do shell script "x")', "text")
    assert calls[0][-2] == 'You lost" & (do shell script "x")' and "do shell" not in calls[0][2]


def test_watch_switch(client, session, loaded):
    assert client.put("/players/testplayer/watch", json={"watch": True}).json() == {"watching": True}
    assert client.get("/players/testplayer").json()["watch"] is True
    assert session.query(GameDebrief).count() == 0
