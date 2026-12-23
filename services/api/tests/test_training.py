import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import chess
import pytest
from sqlalchemy import select

from app.models import CoachGoal, DrillAttempt, EndgameAttempt, Game, Move, TwinModel, TwinVersion
from app.services import chessprint, endgames, goals, look, mistakes, search, spar, stats, study, today, twin, versions
from app.services.chat import offline_chat
from app.services.study import _now

TINY = Path(__file__).parent / "fixtures" / "policy-tiny.onnx"
FAKE = [sys.executable, str(Path(__file__).parent / "fake_uci.py")]


@pytest.fixture()
def engine(monkeypatch):
    monkeypatch.setattr("app.services.engine.engine_command", lambda: FAKE)


@pytest.fixture()
def policy(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "policy_path", str(TINY))


# --- sessions
def test_a_session_mixes_the_kinds_and_starts_with_what_is_due(client, session, loaded):
    items = client.get("/players/testplayer/session?limit=12").json()
    assert len(items) == 12 and len({(d["game_id"], d["ply"]) for d in items}) == 12
    assert len({d["kind"] for d in items[:4]}) >= 2 and {d["kind"] for d in items} <= set(study.KINDS)
    d = items[5]
    session.add(DrillAttempt(player_id=loaded.id, game_id=d["game_id"], ply=d["ply"], correct=False, attempted_at=_now() - timedelta(hours=1)))
    session.commit()
    again = study.balanced(session, loaded, 3)
    assert len(again) == 3 and (again[0]["game_id"], again[0]["status"]) == (d["game_id"], "review")


def test_the_week_counts_only_seven_days(session, loaded):
    g = session.scalars(select(Game).where(Game.player_id == loaded.id).order_by(Game.id)).all()
    for i, x in enumerate(g):
        x.played_at = _now() - timedelta(days=1 if i < 3 else 10 if i < 5 else 200)
    session.add(EndgameAttempt(player_id=loaded.id, key="rook", solved=True, created_at=_now()))
    session.commit()
    w = today.week(session, loaded)
    assert (w["now"]["games"], w["before"]["games"], w["practice_days"]) == (3, 2, 1)
    assert "Too few" in w["text"] and today.today(session, loaded)["done_today"]


# --- endgames
def test_every_lesson_is_a_legal_position_with_a_goal():
    for key, (_, _, goal, fen, teach) in endgames.LESSONS.items():
        assert chess.Board(fen).is_valid() and goal in ("win", "draw") and teach, key


def test_endgame_play_and_record(client, session, loaded, engine, monkeypatch):
    items = client.get("/players/testplayer/endgames").json()["items"]
    assert len(items) >= len(endgames.LESSONS)
    for it in items[len(endgames.LESSONS):]:
        m = session.scalar(select(Move).where(Move.game_id == it["game_id"], Move.ply == it["ply"]))
        assert m.by_player and m.phase == "endgame"
    post = lambda key, moves: client.post("/players/testplayer/endgames/move", json={"key": key, "moves": moves})  # noqa: E731
    assert post("nope", ["a1a2"]).status_code == 404 and post("game-999999-3", ["a1a2"]).status_code == 404
    assert post("two-rooks", ["a1b3"]).status_code == 422
    r = post("two-rooks", ["a1a4"]).json()  # the fake engine counts material, so two rooks up is winning
    assert r["status"] == "playing" and r["reply"] and chess.Board(r["fen"]).turn == chess.WHITE
    assert session.query(EndgameAttempt).count() == 0  # nothing is recorded until it ends
    # Mate ends it, without asking the engine.
    monkeypatch.setitem(endgames.LESSONS, "mate", ("x", "x", "win", "7k/8/6K1/8/8/8/8/R7 w - - 0 1", "x"))
    r = post("mate", ["a1a8"]).json()
    assert r["status"] == "solved" and client.get("/players/testplayer/endgames").json()["solved"] == 1
    # Stalemate throws a win away, and the same slip twice in a row counts once.
    monkeypatch.setitem(endgames.LESSONS, "stale", ("x", "x", "win", "7k/8/5K2/8/8/8/8/6Q1 w - - 0 1", "x"))
    for _ in range(2):
        r = post("stale", ["f6f7"]).json()
        assert r["status"] != "solved"
    assert session.query(EndgameAttempt).filter_by(key="stale").count() <= 1


def test_losing_the_win_is_a_slip(client, loaded, monkeypatch):
    from contextlib import contextmanager

    import chess.engine as ce

    class Stub:
        """Sees a win before the move and a draw after it."""

        def analyse(self, board, limit, **_):
            white = board.turn == chess.WHITE
            return {"score": ce.PovScore(ce.Cp(500 if white else 0), chess.WHITE), "pv": [chess.Move.from_uci("b2b5" if white else "e6f6")]}

    @contextmanager
    def stub():
        yield Stub()

    monkeypatch.setattr(endgames, "open_engine", stub)
    monkeypatch.setitem(endgames.LESSONS, "hang", ("x", "x", "win", "8/8/4k3/8/8/8/1Q6/K7 w - - 0 1", "x"))
    for _ in range(2):  # trying the same wrong move again isn't a second failure
        r = client.post("/players/testplayer/endgames/move", json={"key": "hang", "moves": ["b2f6"]}).json()
        assert r["status"] == "slipped" and r["best"]["san"] == "Qb5" and "Kxf6 is the answer" in r["text"]
    item = next(i for i in client.get("/players/testplayer/endgames").json()["items"] if i["key"] == "hang")
    assert (item["tries"], item["solved"]) == (1, False)


# --- versions
def test_versions_from_a_period_and_a_copy(client, session, loaded, policy):
    o = client.get("/players/testplayer/twin/versions").json()
    assert o["versions"] == [] and sum(m["games"] for m in o["months"]) == o["games"]
    url = "/players/testplayer/twin/versions"
    assert client.post(url, json={"kind": "snapshot"}).status_code == 422  # no twin yet
    assert client.post(url, json={"kind": "period", "start": "1999-01-01", "end": "1999-02-01"}).status_code == 422
    v = client.post(url, json={"kind": "period", "start": o["first"], "end": o["last"], "name": "Old me"}).json()
    assert v["name"] == "Old me" and v["games"] == o["games"]
    assert session.query(TwinModel).count() == 0  # never touches the live twin
    twin.train(session, loaded)
    assert client.post(url, json={"kind": "snapshot"}).json()["kind"] == "snapshot"
    r = client.post("/players/testplayer/spar/past", json={"fen": chess.STARTING_FEN, "version": v["id"]}).json()
    assert r["move"]["uci"] and r["history"]["games"] == v["games"]
    assert client.post("/players/testplayer/spar/past", json={"fen": chess.STARTING_FEN, "version": 999}).status_code == 422
    assert client.delete(f"{url}/{v['id']}").status_code == 204 and client.delete(f"{url}/{v['id']}").status_code == 404


def test_a_period_uses_only_its_own_games(session, loaded, policy, monkeypatch):
    games = session.scalars(select(Game).where(Game.player_id == loaded.id).order_by(Game.id)).all()
    for i, g in enumerate(games):
        g.played_at = datetime(2020, 1, 31, 23, 30) if i < 25 else datetime(2020, 2, 1, 0, 30)
    session.commit()
    seen = {}
    real = spar.fit_games
    monkeypatch.setattr(spar, "fit_games", lambda s, p, rows: seen.update(ids={r.id for r in rows}) or real(s, p, rows))
    versions.make(session, loaded, "period", None, date(2020, 1, 1), date(2020, 1, 31))
    assert seen["ids"] == {g.id for g in games[:25]}


def test_practice_report(client, session, loaded, policy, engine):
    twin.train(session, loaded)
    v = client.post("/players/testplayer/twin/versions", json={"kind": "snapshot"}).json()
    moves = ["e2e4", "e7e5", "d1h5", "b8c6", "h5f7", "e8f7"]  # White gives the queen away
    r = client.post("/players/testplayer/spar-report", json={"moves": moves, "version": v["id"], "aim": ["closed", "calm"]}).json()
    assert r["decisions"] == 3 and r["costly"][0]["san"] == "Qxf7+" and r["costly"][0]["text"]
    assert [a["key"] for a in r["aim"]] == ["closed", "calm"] and all(a["loss"] is None for a in r["aim"])  # too few moves to say
    assert r["past"]["same"] + r["past"]["different"] <= 3
    assert client.post("/players/testplayer/spar-report", json={"moves": ["e2e5"]}).status_code == 422


def test_anti_twin_aim_and_future_focus(client, session, loaded, policy, engine):
    twin.train(session, loaded)
    post = lambda variant, **k: client.post(f"/players/testplayer/spar/{variant}", json={"fen": chess.STARTING_FEN, **k})  # noqa: E731
    r = post("anti", focus="closed", level="hard").json()
    assert r["aim_keys"] == ["closed"] and r["move"]
    assert post("anti", focus="nonsense").status_code == 422 and post("future", focus="nonsense").status_code == 422
    assert post("future", focus="endgames").json()["move"] and post("future").json()["move"]


# --- search
def count(session, player, text, now=None):
    w = search.parse(session, player, text, now)
    return w, session.scalars(search.apply(session, player, stats.filtered_games(player.id, stats.Filters()), w)).all()


def test_search_reads_plain_words(session, loaded):
    w, games = count(session, loaded, "Games I lost with Black in blitz")
    assert (w.result, w.color, w.speeds, w.ignored) == (["loss"], "black", ["blitz"], [])
    assert all(g.result == "loss" and g.color == "black" and g.speed == "blitz" for g in games)
    w, games = count(session, loaded, "threw away a winning position")
    assert w.slipped and not w.result and all(g.result != "win" for g in games)
    w, _ = count(session, loaded, "wins in March", datetime(2026, 2, 10))
    assert (w.since, w.until) == (datetime(2025, 3, 1), datetime(2025, 4, 1))
    w, _ = count(session, loaded, "draws in december 2025")
    assert (w.since, w.until) == (datetime(2025, 12, 1), datetime(2026, 1, 1))
    w, games = count(session, loaded, "games where I hung a piece")
    assert w.mistake == "hung" and {g.id for g in games} == {g for (g, _), (k, _) in mistakes.named(session, loaded).items() if k == "hung"}
    w, _ = count(session, loaded, "purple elephants")
    assert not w.labels and w.ignored == ["purple", "elephants"]


def test_search_finds_openings_and_opponents(client, session, loaded):
    g = session.scalars(select(Game).where(Game.player_id == loaded.id, Game.opening_name.is_not(None))).first()
    g.opening_name, g.opp_name = "Queen's Gambit Declined: Exchange Variation", "SomeRival"
    session.commit()
    r = client.get("/players/testplayer/games", params={"q": "queens gambit"}).json()
    assert r["understood"] == ["Opening: Queens Gambit"] and g.id in {x["id"] for x in r["items"]}
    r = client.get("/players/testplayer/games", params={"q": "against somerival"}).json()
    assert [x["id"] for x in r["items"]] == [g.id]
    r = client.get("/players/testplayer/games", params={"mistake": "hung", "structure": "closed"})
    assert r.status_code == 200


# --- goals and lessons
def test_goals_are_kept_shown_and_deleted(client, session, loaded):
    g = client.post("/players/testplayer/goals", json={"text": "  Reach   1500 "}).json()
    assert g["text"] == "Reach 1500" and client.post("/players/testplayer/goals", json={"text": "reach 1500"}).json()["id"] == g["id"]
    r = offline_chat(session, loaded, [{"role": "user", "content": "Remember that I want to play more endgames"}])
    assert "Saved" in r.answer and len(goals.listing(session, loaded)) == 2
    assert client.delete(f"/players/testplayer/goals/{g['id']}").status_code == 204 and session.query(CoachGoal).count() == 1
    session.delete(loaded)
    session.commit()
    assert session.query(CoachGoal).count() == 0 and session.query(TwinVersion).count() == 0


def test_the_model_sees_goals_as_data(session, loaded):
    import json

    import httpx

    from app.services.chat import llm_chat

    goals.add(session, loaded, "Reach 1873 by spring")
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"output": [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Toward 1873 then."}]}]})

    with httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)) as c:
        r = llm_chat(session, loaded, [{"role": "user", "content": "hi"}], c)
    assert "Reach 1873 by spring" in bodies[0]["instructions"] and not r.unverified_numbers


def test_offline_lesson_on_one_kind_of_mistake(session, loaded):
    c = next(x for x in mistakes.library(session, loaded)["concepts"] if x["count"] >= 3)
    r = offline_chat(session, loaded, [{"role": "user", "content": f"Teach me about this mistake of mine: {c['title'].lower()}."}])
    assert r.answer.startswith(c["title"]) and [b["ask"] for b in r.boards] == [False, True]


# --- evolution
def test_evolution_by_date_and_peak(client, session, loaded):
    assert client.get("/players/testplayer/chessprint", params={"versus": "2026-99-99"}).status_code in (200, 422)
    assert client.get("/players/testplayer/chessprint", params={"versus": "yesterday"}).status_code == 422
    from types import SimpleNamespace as N

    t = datetime(2026, 1, 1)
    rows = [N(player_rating=1400 + (i if i < 60 else 120 - i), speed="blitz", played_at=t + timedelta(days=i)) for i in range(120)][::-1]
    peak = chessprint._peak(rows)
    assert 60 <= (peak - t).days <= 80
    assert chessprint._peak(rows[:30]) is None


def test_look_lock_is_free_after_an_endgame(client, loaded, engine):
    client.post("/players/testplayer/endgames/move", json={"key": "rook", "moves": ["e1d2"]})
    assert look._lock.acquire(timeout=1)
    look._lock.release()


# --- tablebases
def test_shipped_tables_know_small_endings():
    from app.services import tablebase

    def value(fen):
        return tablebase.result(chess.Board(fen))

    assert value("4k3/8/4K3/4P3/8/8/8/8 w - - 0 1") == 1 and value("4k3/8/4K3/4P3/8/8/8/8 b - - 0 1") == -1
    assert value("4k3/8/4P3/4K3/8/8/8/8 b - - 0 1") == 0
    assert value("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1") == 0  # stalemate
    known = tablebase.moves(chess.Board("8/8/8/8/1Q6/8/1kp5/7K b - - 0 1"))
    assert known["b2a1"] == 0 and known["b2c1"] == -1
    assert value("r3k3/8/8/8/8/8/8/4K3 b q - 0 1") is None  # tables don't cover castling
    assert value(chess.STARTING_FEN) is None


def test_lessons_up_to_four_pieces_match_the_tables():
    from app.services import tablebase

    checked = 0
    for key, (_, _, goal, fen, _) in endgames.LESSONS.items():
        v = tablebase.local(chess.Board(fen))
        if v is not None:
            checked += 1
            assert v == (1 if goal == "win" else 0), key
    assert checked >= 15


def test_larger_endings_ask_lichess_once_and_fall_back(monkeypatch):
    import httpx

    from app.config import settings
    from app.services import tablebase

    board = chess.Board("1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1")
    asked = []

    def answer(fen):
        asked.append(fen)
        return {"category": "win", "moves": [{"uci": m.uci(), "category": "loss" if m.uci() == "c1d1" else "cursed-win" if m.uci() == "c1c2" else "win"} for m in board.legal_moves]}

    monkeypatch.setattr(settings, "tablebase_url", "https://tables.test")
    monkeypatch.setattr(tablebase, "_ask", answer)
    monkeypatch.setattr(tablebase, "_known", {})
    monkeypatch.setattr(tablebase, "_quiet_until", 0.0)
    for _ in range(2):
        known = tablebase.moves(board)
        assert (known["c1d1"], known["c1c2"], known["b8a8"] if "b8a8" in known else -1) == (1, 0, -1)
    assert len(asked) == 1 and tablebase.result(board) == 1

    def down(fen):
        asked.append(fen)
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(tablebase, "_ask", down)
    other = chess.Board("3k4/R7/8/2KP4/8/7r/8/8 b - - 0 1")
    assert tablebase.result(other) is None and tablebase.moves(other) is None
    assert len(asked) == 2  # after one failure it stops asking for a while
    monkeypatch.setattr(tablebase, "_quiet_until", 0.0)
    monkeypatch.setattr(tablebase, "_ask", lambda fen: {"moves": [{"uci": "h3h1", "category": "something new"}]})
    assert tablebase.result(other) is None


def test_the_table_overrules_the_engine(client, loaded, engine):
    post = lambda key, moves: client.post("/players/testplayer/endgames/move", json={"key": key, "moves": moves}).json()  # noqa: E731
    # The fake engine only counts material, so it can't know that this loses the draw.
    r = post("queen-stalemate", ["b2c1"])
    assert r["status"] == "slipped" and r["exact"] and r["best"]["uci"] in ("b2a1", "b2a2")
    r = post("queen-stalemate", ["b2a1"])
    assert r["status"] == "playing" and r["exact"] and r["reply"]
    # A piece down and judged exactly, not by the count.
    assert post("wrong-bishop", ["f7g7"])["status"] == "playing"
    assert post("key-squares", ["e6d6"])["exact"]


# --- the filter buttons
def test_game_filters(client, session, loaded):
    def games(**kw):
        return client.get("/players/testplayer/games", params={"limit": 200, **kw}).json()

    everything = games()["total"]
    ended = [games(ended=p) for p in ("opening", "middlegame", "endgame")]
    assert sum(g["total"] for g in ended) == everything and all(g["total"] for g in ended[1:])
    short, long, none = (games(castling=c)["total"] for c in ("short", "long", "none"))
    assert short + long + none == everything and short > 0
    same, opposite = (games(castling=c)["items"] for c in ("same", "opposite"))
    assert not {g["id"] for g in same} & {g["id"] for g in opposite}
    for g in opposite[:5]:
        sans = [(m.by_player, m.san.rstrip("+#")) for m in session.query(Move).filter_by(game_id=g["id"]) if m.san.startswith("O-O")]
        assert {s for _, s in sans} == {"O-O", "O-O-O"}
    mid = sorted(g["opp_rating"] for g in games()["items"] if g["opp_rating"])[everything // 2]
    assert all(g["opp_rating"] >= mid for g in games(opp_min=mid)["items"]) and all(g["opp_rating"] <= mid for g in games(opp_max=mid)["items"])
    day = games()["items"][3]["played_at"][:10]
    one = games(since=day, until=day)["items"]
    assert one and all(g["played_at"].startswith(day) for g in one)
    assert games(material="up_piece", result="win")["total"] <= games(material="up_piece")["total"]
    for bad in ({"castling": "x"}, {"ended": "x"}, {"material": "x"}, {"since": "soon"}):
        assert client.get("/players/testplayer/games", params=bad).status_code == 422
