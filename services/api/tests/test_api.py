from app.models import Game
from app.services.chessmath import START_KEY
from app.services.importer import get_or_create_player, import_games, run_lichess_import
from app.services.lichess import iter_user_games

from .conftest import load_fixture


def test_import_counts_and_is_idempotent(session, loaded):
    assert loaded.import_done == 241  # 240 generated + AI game; aborted + variant skipped
    assert loaded.import_skipped == 2
    stored, skipped = import_games(session, loaded, load_fixture())
    assert stored == 0 and skipped == 243
    assert session.query(Game).count() == 241


def test_background_job_records_errors(session_factory):
    def boom(*_a, **_k):
        raise RuntimeError("network down")

    run_lichess_import(session_factory, "someone", fetch=boom)
    s = session_factory()
    p = get_or_create_player(s, "someone")
    assert p.import_status == "error" and "network down" in p.import_error


def test_background_job_success(session_factory):
    run_lichess_import(session_factory, "TestPlayer", fetch=lambda *_a, **_k: iter(load_fixture()))
    s = session_factory()
    p = get_or_create_player(s, "testplayer")
    assert p.import_status == "done" and p.import_done == 241 and p.latest_game_ms


def test_lichess_client_retries_after_429():
    import httpx

    calls = {"n": 0}
    body = "\n".join(__import__("json").dumps(g) for g in load_fixture()[:3]) + "\n"

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.headers["accept"] == "application/x-ndjson"
        assert request.url.params["evals"] == "true"
        if calls["n"] == 1:
            return httpx.Response(429)
        return httpx.Response(200, text=body)

    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://lichess.org")
    waits = []
    games = list(iter_user_games("testplayer", max_games=3, client=client, sleep=waits.append))
    assert len(games) == 3 and calls["n"] == 2 and waits == [60.0]


def test_player_and_summary(client):
    r = client.get("/players/TestPlayer")
    assert r.status_code == 200 and r.json()["games_stored"] == 241
    s = client.get("/players/testplayer/summary").json()
    assert s["overall"]["games"] == 241
    assert s["by_color"]["white"]["games"] + s["by_color"]["black"]["games"] == 241
    assert s["games_with_evals"] > 200
    assert client.get("/players/nobody/summary").status_code == 404


def test_openings_find_the_planted_pattern(client):
    rows = client.get("/players/testplayer/openings", params={"group_by": "family"}).json()
    by = {(r["color"], r["name"]): r for r in rows}
    sicilian = by[("black", "Sicilian Defense")]["stats"]
    qgd = by[("white", "Queen's Gambit Declined")]["stats"]
    assert sicilian["delta_pct"] > 10 and sicilian["confidence"] == "significant"
    assert qgd["delta_pct"] < -10 and qgd["confidence"] == "significant"
    # Filters work.
    white_only = client.get("/players/testplayer/openings", params={"color": "white"}).json()
    assert {r["color"] for r in white_only} == {"white"}


def test_tree_from_start_and_transposition_input(client):
    t = client.get("/players/testplayer/tree", params={"color": "black"}).json()
    assert t["fen"] == START_KEY and t["player_to_move"] is False
    sans = {c["san"] for c in t["children"]}
    assert sans <= {"e4", "d4"} and "e4" in sans
    e4 = next(c for c in t["children"] if c["san"] == "e4")
    # Walk one ply deeper with a full FEN (move counters are ignored).
    t2 = client.get("/players/testplayer/tree", params={"color": "black", "fen": e4["fen_after"] + " 0 1"}).json()
    assert t2["games"] == e4["stats"]["games"] and t2["player_to_move"] is True
    assert {c["san"] for c in t2["children"]} >= {"c5"}


def test_games_list_and_detail(client):
    page = client.get("/players/testplayer/games", params={"eco": "d53", "limit": 5}).json()
    assert page["total"] > 5 and len(page["items"]) == 5
    assert all(g["eco"] == "D53" for g in page["items"])
    dates = [g["played_at"] for g in page["items"]]
    assert dates == sorted(dates, reverse=True)
    gid = page["items"][0]["id"]
    detail = client.get(f"/players/testplayer/games/{gid}").json()
    assert len(detail["moves"]) == detail["num_plies"]
    assert detail["lichess_url"].startswith("https://lichess.org/")


def test_import_endpoint_validates(client):
    r = client.post("/players/testplayer/import", json={"perf_types": ["hyperbullet"]})
    assert r.status_code == 422


def test_demo_endpoint(client):
    r = client.post("/demo")
    assert r.status_code == 200 and r.json()["games_stored"] == 241
    assert client.post("/demo").json()["games_stored"] == 241  # idempotent


def test_delete_player_removes_everything(client, session_factory):
    from sqlalchemy import func, select

    from app.models import Game, Insight, Move

    assert client.get("/players/testplayer/profile").status_code == 200  # creates insights
    assert client.delete("/players/testplayer").status_code == 204
    assert client.get("/players/testplayer").status_code == 404
    s = session_factory()
    assert s.scalar(select(func.count()).select_from(Game)) == 0
    assert s.scalar(select(func.count()).select_from(Move)) == 0
    assert s.scalar(select(func.count()).select_from(Insight)) == 0
    assert client.delete("/players/testplayer").status_code == 404


def test_timeline_and_recent_games_filter(client, loaded):
    t = client.get("/players/testplayer/timeline").json()
    assert t and sum(m["games"] for m in t) == client.get("/players/testplayer/summary").json()["overall"]["games"]
    starts = [m["start"] for m in t]
    assert starts == sorted(starts) and len(set(starts)) == len(starts)  # consecutive buckets, no repeats
    assert t[0]["unit"] == "day"  # the fixture spans less than two weeks, so days
    assert all(m["rolling_score_pct"] is not None for m in t if m["rolling_games"])
    # A days filter that excludes everything (fixture games are older than today) gives empty results.
    assert client.get("/players/testplayer/summary?days=1").json()["overall"]["games"] == 0
    assert client.get("/players/testplayer/timeline?days=1").json() == []
    assert client.get("/players/testplayer/summary?days=0").status_code == 422


def test_game_detail_has_review_fields(client, loaded):
    gid = client.get("/players/testplayer/games?limit=1").json()["items"][0]["id"]
    moves = client.get(f"/players/testplayer/games/{gid}").json()["moves"]
    assert {"best_uci", "structure", "time_pressure", "expected_mistake", "position_type"} <= set(moves[0])
    assert any(m["structure"] for m in moves)
