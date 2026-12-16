import time

import chess
import numpy as np
import pytest

from app.models import ArenaEvent, DrillAttempt, Game, Player
from app.services import arena, chessprint, coaching, mistakes, spar, twin
from app.services.importer import import_games
from app.services.study import _now
from tests.conftest import load_fixture
from tests.test_twin import with_policy  # noqa: F401


@pytest.fixture()
def second(session, loaded):
    p = Player(platform="chesscom", username="testplayer", display_name="Second")
    session.add(p)
    session.commit()
    import_games(session, p, load_fixture())
    return p


def wait(check, seconds=60):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        time.sleep(0.2)
    raise AssertionError("took too long")


def test_custom_twin_changes_what_it_was_asked_to(session, loaded, with_policy):  # noqa: F811
    model = twin.train(session, loaded)
    fen = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 2 3"
    b = chess.Board(fen)

    def share(m, kind):
        return sum(x["pct"] for x in twin.predict(m, fen, m.rating)["moves"] if kind(chess.Move.from_uci(x["uci"])))

    def made(**dials):
        return spar.custom_model(model, dials, 0)

    assert share(made(attack=2), b.gives_check) > share(made(), b.gives_check) > share(made(attack=-2), b.gives_check)

    def pawn(m):
        return b.piece_type_at(m.from_square) == chess.PAWN

    assert share(made(pawns=2), pawn) > share(made(pawns=-2), pawn)
    assert spar.custom_model(model, {}, 200).rating == model.rating + 200
    assert np.allclose(twin.personal(made())[0], twin.personal(model)[0])
    assert twin.personal(made())[1] == twin.personal(model)[1]  # the openings stay
    with pytest.raises(ValueError):
        made(wings=1)


def test_twin_is_tested_by_kind_of_position(session, loaded, with_policy):  # noqa: F811
    m = twin.train(session, loaded).metrics
    rows = {r["key"]: r for r in m["by_kind"]}
    assert len(rows) == 8
    for r in rows.values():
        assert ("twin_pct" in r) == (r["moves"] >= twin.MIN_KIND)
    assert rows["known_openings"]["moves"] + rows["new_openings"]["moves"] <= m["holdout_positions"]


def games_of(*results):
    """(white, black, result, round, match) as the arena keeps them."""
    return [{"white": w, "black": b, "result": r, "round": rd, "match": m, "moves": []} for w, b, r, rd, m in results]


def event(n, fmt="knockout", rounds=2, games=()):
    return {"format": fmt, "players": [{"name": str(i), "rating": 2000 - 100 * i} for i in range(n)], "rounds": rounds, "opening": [], "games": list(games)}


def test_round_robin_rounds():
    for n in range(2, 9):
        rounds = arena.circle(n)
        assert len(rounds) == (n - 1 if n % 2 == 0 else n)
        assert all(len({x for p in r for x in p}) == 2 * (n // 2) for r in rounds)  # nobody plays twice in a round
        assert len({frozenset(p) for r in rounds for p in r}) == n * (n - 1) // 2  # everyone meets once
    shown = arena.board(event(5, "round_robin", 2, games_of((4, 1, "1-0", 0, 0))))
    assert len(shown) == 10 and all(len(r["sits_out"]) == 1 for r in shown)
    first, second = ({frozenset((m["a"], m["b"])): m["a"] for r in half for m in r["matches"]} for half in (shown[:5], shown[5:]))
    assert all(second[pair] != white for pair, white in first.items())  # colors swap the second time
    assert arena.next_game(event(5, "round_robin", 1)) == arena.board(event(5, "round_robin", 1))[0]["matches"][0]


def test_knockout_bracket():
    start = arena.board(event(6))
    assert [r["name"] for r in start] == ["Quarterfinals", "Semifinals", "Final"]
    assert sorted(m["winner"] for m in start[0]["matches"] if m["bye"]) == [0, 1]  # the two strongest wait in the next round
    assert all(m["winner"] is None and m["next"] is None for m in start[2]["matches"])
    # Player 0 beats 3, then the best two are in different halves.
    four = arena.board(event(4))
    assert [(m["a"], m["b"]) for m in four[0]["matches"]] == [(0, 3), (1, 2)]
    after = arena.board(event(4, games=games_of((0, 3, "1-0", 0, 0), (3, 0, "0-1", 0, 0))))
    assert after[0]["matches"][0]["winner"] == 0 and after[1]["matches"][0]["a"] == 0 and after[1]["matches"][0]["b"] is None


def test_a_tied_match_goes_on():
    tied = [(0, 1, "1/2-1/2", 0, 0)] * 2
    m = arena.board(event(2, games=games_of(*tied)))[0]["matches"][0]
    assert m["winner"] is None and m["next"] == (0, 1)
    decided = arena.board(event(2, games=games_of(*tied, (0, 1, "0-1", 0, 0))))[0]["matches"][0]
    assert decided["winner"] == 1 and not decided["tiebreak"]
    drawn = arena.board(event(2, games=games_of(*tied, (0, 1, "1/2-1/2", 0, 0), (1, 0, "1/2-1/2", 0, 0))))[0]["matches"][0]
    assert drawn["winner"] == 0 and drawn["tiebreak"]  # Black of the last game goes through
    # A match that is already decided stops early.
    assert arena.board(event(2, rounds=4, games=games_of((0, 1, "1-0", 0, 0), (1, 0, "0-1", 0, 0), (0, 1, "1-0", 0, 0))))[0]["matches"][0]["winner"] == 0


def test_events_from_before_rounds_still_open():
    old = event(3, "round_robin", 2, [{"white": w, "black": b, "result": "1-0", "moves": ["e4"]} for w, b in arena.pairings(3, 2)])
    del old["format"]
    shown = arena.board(old)
    assert len(shown) == 2 and [k for r in shown for m in r["matches"] for k in m["games"]] == list(range(6))
    assert all((m["a"], m["b"]) == (old["games"][m["games"][0]]["white"], old["games"][m["games"][0]]["black"]) for r in shown for m in r["matches"])
    assert arena.next_game(old) is None and arena._total(old) == 6


def test_pairings():
    ps = arena.pairings(4, 2)
    assert len(ps) == 12 and len(set(ps)) == 12  # colors are swapped in the second round
    assert all((b, a) in ps for a, b in ps)


def test_arena_plays_and_picks_up_after_a_restart(client, session, session_factory, loaded, second, with_policy, monkeypatch):  # noqa: F811
    monkeypatch.setattr(arena, "MAX_PLIES", 12)
    monkeypatch.setattr(arena, "_judge", lambda cp: ("1/2-1/2", "limit"))
    monkeypatch.setattr(arena, "_value", lambda b: (15, None))
    body = {"name": "", "handles": ["testplayer", "chesscom:testplayer"], "rounds": 2, "opening": ["e4", "e5"]}
    assert client.post("/players/testplayer/arena", json=body).status_code == 422  # no trained twins yet
    twin.train(session, loaded)
    twin.train(session, second)
    assert client.post("/players/testplayer/arena", json={**body, "opening": ["e5"]}).status_code == 422
    r = client.post("/players/testplayer/arena", json=body)
    assert r.status_code == 201, r.text
    url = f"/players/testplayer/arena/{r.json()['id']}"
    wait(lambda: client.get(url).json()["status"] == "done")
    done = client.get(url).json()
    assert done["played"] == 2 and [g["moves"][:2] for g in done["games"]] == [["e4", "e5"]] * 2
    assert all(len(g["evals"]) == len(g["moves"]) and g["evals"][0] == [15, None] for g in done["games"])
    assert [m["games"] for x in done["rounds"] for m in x["matches"]] == [[0], [1]] and done["live"] is None and done["total"] == 2
    assert client.get(f"{url}/evals?game=0").json() == done["games"][0]["evals"] and client.get(f"{url}/evals?game=9").status_code == 404
    assert sum(s["points"] for s in done["standings"]) == 2 and "simulated by ChessTwin" in done["games"][0]["pgn"]
    # Cut off after one game: looking at it starts the rest.
    session.expire_all()
    e = session.get(ArenaEvent, r.json()["id"])
    e.status, e.data = "running", {**e.data, "games": e.data["games"][:1]}
    session.commit()
    client.get(url)
    wait(lambda: client.get(url).json()["played"] == 2)
    wait(lambda: not arena._running)
    assert client.delete(url).status_code == 204 and client.get(url).status_code == 404
    # A knockout where every game is drawn: two games, two more, then Black of the last goes through.
    r = client.post("/players/testplayer/arena", json={**body, "format": "knockout"})
    url = f"/players/testplayer/arena/{r.json()['id']}"
    wait(lambda: client.get(url).json()["status"] == "done")
    done = client.get(url).json()
    assert done["played"] == 4 and done["total"] is None and done["rounds"][0]["matches"][0]["tiebreak"]
    assert done["champion"] == done["games"][3]["black"]


def test_a_hopeless_side_resigns(monkeypatch):
    monkeypatch.setattr(arena.twin, "choose", lambda m, fen, r, seed: {"move": {"uci": next(iter(chess.Board(fen).legal_moves)).uci()}})
    monkeypatch.setattr(arena, "_value", lambda b: (900, None))
    monkeypatch.setattr(arena, "RESIGN_FROM", 4)
    g = arena.play(type("M", (), {"rating": 1500})(), type("M", (), {"rating": 1500})(), [], 1)
    assert g["result"] == "1-0" and g["why"] == "Black resigned" and len(g["moves"]) == 7


def test_folders(client, session, loaded, second):
    body = {"name": "Club night", "date": "2027-01-09", "notes": "Round 1 at 6.", "opponents": [{"handle": "chesscom:testplayer", "note": "Plays fast", "surprise": "", "lines": ["1. e4 e5 2. Nf3"]}]}
    f = client.post("/players/testplayer/folders", json=body).json()
    assert f["opponents"][0]["lines"] == ["1. e4 e5 2. Nf3"] and f["opponents"][0]["imported"]
    bad = {**body, "opponents": [{"handle": "x", "lines": ["1. e5"]}]}
    r = client.put(f"/players/testplayer/folders/{f['id']}", json=bad)
    assert r.status_code == 422 and "legal" in r.json()["detail"]
    text = client.get(f"/players/testplayer/folders/{f['id']}/summary").json()["markdown"]
    assert "# Club night" in text and "Plays fast" in text and "When you have White" in text
    assert client.delete(f"/players/testplayer/folders/{f['id']}").status_code == 204
    assert client.get("/players/testplayer/folders").json() == []


def test_coach_workspace(client, session, loaded, second):
    assert client.post("/players/testplayer/students", json={"student": "nobody"}).status_code == 422
    assert client.post("/players/testplayer/students", json={"student": "testplayer"}).status_code == 422
    s = client.post("/players/testplayer/students", json={"student": "chesscom:testplayer"}).json()
    url = f"/players/testplayer/students/{s['id']}"
    assert s["mistakes"] and s["lesson"] and s["progress"]
    concept = s["mistakes"][0]["key"]
    assert client.post(url + "/homework", json={"concept": "nonsense"}).status_code == 422
    d = client.post(url + "/homework", json={"concept": concept, "count": 1, "due": "2020-01-01"}).json()
    assert d["homework"][0]["late"] and not d["homework"][0]["complete"]
    assert client.get("/players/chesscom:testplayer/homework").json()[0]["concept"] == concept
    # Solving one of those positions counts; another kind of position doesn't.
    names = mistakes.named(session, second)
    other = next(k for k, v in names.items() if v[0] != concept)
    right = next(k for k, v in names.items() if v[0] == concept)
    for g, ply in (other, right):
        assert coaching.listing(session, loaded)[0]["open_homework"] == 1
        session.add(DrillAttempt(player_id=second.id, game_id=g, ply=ply, correct=True, attempted_at=_now()))
        session.commit()
    assert coaching.listing(session, loaded)[0]["open_homework"] == 0
    assert client.get("/players/chesscom:testplayer/homework").json() == []
    mine = session.query(Game.id).filter_by(player_id=loaded.id).first()[0]
    assert client.post(url + "/notes", json={"text": "look", "game_id": mine, "ply": 3}).status_code == 422  # the coach's own game
    theirs = session.query(Game.id).filter_by(player_id=second.id).first()[0]
    n = client.post(url + "/notes", json={"text": "look", "game_id": theirs, "ply": 3}).json()["notes"][0]
    assert n["game"].startswith("vs ") and client.delete(f"{url}/notes/{n['id']}").status_code == 204
    assert client.delete(f"{url}/homework/1").status_code == 204 and client.delete(f"{url}/homework/1").status_code == 404
    assert client.delete(url).status_code == 204 and client.get("/players/testplayer/students").json() == []


def test_prints_can_be_compared(client, session, loaded, second, with_policy):  # noqa: F811
    for p in (loaded, second):
        chessprint.measure_games(session, chessprint._missing(session, chessprint._recent(session, p)))
    r = client.get("/players/testplayer/compare", params={"opponent": "chesscom:testplayer"}).json()
    assert r["state"] == "ready" and r["closeness"] == 1.0  # the same games
    assert all(x["kind"] in ("shared", "typical") for x in r["rows"])
    sim = client.get("/players/testplayer/similar").json()
    assert sim["state"] == "ready" and sim["players"] == []  # the same person on two sites isn't a match
    second.username = "someoneelse"
    session.commit()
    assert client.get("/players/testplayer/similar").json()["players"][0]["closeness"] == 1.0
    assert client.get("/players/testplayer/compare", params={"opponent": "testplayer"}).status_code == 422
    pair = client.get("/players/testplayer/chessprint/pair", params={"region": "queen"}).json()
    assert pair["title"] == "Attack" and {"then", "now"} <= pair.keys()
    assert client.get("/players/testplayer/chessprint/pair", params={"region": "x"}).status_code == 422


def test_interrupted_work_is_picked_up(session_factory, session, loaded, monkeypatch):
    from app import db
    from app.services import engine, importer, jobs

    monkeypatch.setattr(db, "SessionLocal", session_factory)
    loaded.analysis_status, loaded.analysis_total, loaded.analysis_done = "running", 30, 12
    session.commit()
    todo = jobs.interrupted()
    assert todo == [(loaded.id, "analysis")]
    ran = []
    monkeypatch.setattr(engine, "run_analysis", lambda f, h, n: ran.append((h, n)))
    monkeypatch.setattr(importer, "run_import", lambda f, h, *a: ran.append((h, "import", a[1])))
    jobs.resume(todo).join()
    assert ran == [("testplayer", 18)]
    loaded.import_status, loaded.speeds = "running", ["rapid"]
    session.commit()
    jobs.resume(jobs.interrupted()).join()
    assert ran[-1] == ("testplayer", "import", ["rapid"]) and jobs.resume([]) is None


# ------------------------------------------------------------------------------------------ learning, repertoire, twin
def test_learning_steps(client, session, loaded, monkeypatch):
    from app.services import learning

    names = mistakes.named(session, loaded)
    by_kind: dict = {}
    for pos, (kind, _) in names.items():
        by_kind.setdefault(kind, []).append(pos)
    kind, spots = max(by_kind.items(), key=lambda x: len(x[1]))
    assert learning.stages(session, loaded) == [] and len(spots) >= 2

    def attempt(pos, correct):
        session.add(DrillAttempt(player_id=loaded.id, game_id=pos[0], ply=pos[1], correct=correct, attempted_at=_now()))
        session.commit()
        return next(r for r in client.get("/players/testplayer/learning").json() if r["key"] == kind)

    assert attempt(spots[0], False)["stage"] is None
    assert attempt(spots[0], True)["stage"] == "recognized"
    assert attempt(spots[0], True)["stage"] == "recognized"  # the same position again proves nothing new
    assert attempt(spots[1], True)["stage"] == "applied"
    # All games were played before that. Move the newest ones after it, without this mistake in them.
    clean = [g for g in session.query(Game).filter_by(player_id=loaded.id, has_evals=True) if g.id not in {p[0] for p in spots}]
    assert client.get("/players/testplayer/learning").json()[0]["games_since"] == 0
    for g in clean:
        g.played_at = _now()
    session.commit()
    monkeypatch.setattr(learning, "MIN_GAMES", 1)
    monkeypatch.setattr(learning, "at_most", lambda k, expected: 0.01 if k == 0 and expected > 0 else 1.0)
    assert client.get("/players/testplayer/learning").json()[0]["stage"] == "demonstrated"


def test_chance_of_at_most():
    from app.services.learning import at_most

    assert at_most(0, 3) == pytest.approx(0.0498, abs=1e-3) and at_most(2, 2) == pytest.approx(0.6767, abs=1e-3) and at_most(50, 1) == pytest.approx(1)


def test_my_repertoire(client, loaded):
    def choose(name, chosen):
        return client.put("/players/testplayer/my-repertoire", json={"name": name, "chosen": chosen})

    assert choose("Alapin Sicilian", True).json() == {"openings": ["Alapin Sicilian"]}
    assert choose("Scotch Game", True).json() == {"openings": ["Scotch Game", "Alapin Sicilian"]}
    assert choose("Nonsense", True).status_code == 404
    assert [o["name"] for o in client.get("/players/testplayer/opening-library").json()["openings"] if o["chosen"]] == ["Scotch Game", "Alapin Sicilian"]
    assert client.get("/players/testplayer/opening-page?name=Scotch Game").json()["chosen"]
    assert choose("Scotch Game", False).json() == {"openings": ["Alapin Sicilian"]}


def test_delete_the_twin(client, session, loaded, with_policy):  # noqa: F811
    assert client.delete("/players/testplayer/twin").status_code == 404
    twin.train(session, loaded)
    assert client.delete("/players/testplayer/twin").status_code == 204
    assert client.get("/players/testplayer/twin").json()["model"] is None and session.query(Game).filter_by(player_id=loaded.id).count() > 0


def test_coach_tools_for_practice(session, loaded):
    from app.services.chat_tools import run_tool

    (game, ply), (kind, _) = next(iter(mistakes.named(session, loaded).items()))
    r = run_tool(session, loaded, "start_practice", {"concept": kind})
    assert r["practice"]["concept"] == kind and r["positions"] > 0
    same = run_tool(session, loaded, "find_similar_positions", {"game_id": game, "ply": ply})["positions"]
    assert all(p["game_id"] != game for p in same)
    with pytest.raises(ValueError):
        run_tool(session, loaded, "find_similar_positions", {"game_id": game, "ply": 9999})
    assert run_tool(session, loaded, "get_learning_history", {})["practiced"] == []


def test_search_by_strength_and_material(session, loaded):
    from sqlalchemy import select

    from app.services import search

    def found(text):
        w = search.parse(session, loaded, text)
        return w, session.scalars(search.apply(session, loaded, select(Game).where(Game.player_id == loaded.id), w)).all()

    ratings = sorted(g.opp_rating for g in found("")[1] if g.opp_rating)
    middle = ratings[len(ratings) // 2]
    w, games = found(f"losses against players over {middle}")
    assert w.opp_min == middle and w.result and not w.ignored and all(g.opp_rating >= middle and g.result == "loss" for g in games)
    assert all(g.opp_rating - g.player_rating >= 100 for g in found("stronger opponents")[1])
    w, games = found("up a piece")
    assert w.material == "up_piece" and not w.ignored and 0 < len(games) < len(ratings)
    start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
    for fen, kinds in ((start, set()), (start.replace("R", "1", 1), {"down_piece"}), (start.replace("Q", "1"), {"down_piece"}),
                       (start.replace("RN", "1N").replace("bn", "1n"), {"exchange_down", "imbalance"})):
        white, black = search._pieces(fen)
        assert {k for k, v in search.MATERIAL.items() if v[2](white, black)} == kinds, fen


def test_custom_twin_in_a_timed_match(client, session, loaded, with_policy, monkeypatch):  # noqa: F811
    ask = {"fen": chess.STARTING_FEN, "mode": "custom", "custom": {"rating": 300, "attack": 1}, "initial_s": 180, "increment_s": 2, "clock_ms": 170_000, "ply": 1, "seed": "g1"}
    assert client.post("/players/testplayer/twin/move", json=ask).status_code == 422  # nothing trained yet
    m = twin.train(session, loaded)
    usual, seen = twin.at_speed(m, "blitz").rating, []
    real = twin.choose
    monkeypatch.setattr(twin, "choose", lambda model, fen, rating, *a, **k: seen.append(rating) or real(model, fen, rating, *a, **k))
    first = client.post("/players/testplayer/twin/move", json=ask)
    assert first.status_code == 200, first.text
    assert seen == [usual + 300] and first.json()["think_ms"] >= 250
    assert client.post("/players/testplayer/twin/move", json=ask).json()["move"] == first.json()["move"]  # asking again can't change it


def test_boards_of_past_matches(client, loaded):
    moves = ["f3", "e5", "g4", "Qh4#"]
    game = {"color": "black", "opponent": {"handle": "testplayer", "name": "Custom Twin · Test", "kind": "twin", "rating": 1800}, "mode": "custom", "time_control": "3+2",
            "start_fen": None, "moves": moves, "clocks_ms": [], "result": "win", "termination": "checkmate", "source": "play", "source_game_id": None, "client_id": "w1"}
    assert client.post("/players/testplayer/twin-games", json=game).status_code == 201
    (b,) = client.get("/players/testplayer/twin-boards").json()
    assert (b["white"], b["black"], b["result"], b["moves"], b["orientation"]) == ("Custom Twin · Test", "You", "0-1", moves, "black")
