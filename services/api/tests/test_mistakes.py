import sys
from datetime import timedelta
from pathlib import Path

import chess
import httpx
import json
import pytest

from app.config import settings
from app.models import Conversation, ConversationMessage, Game, Move, SelfPrediction
from app.services import look, mistakes, predict, today
from app.services.chat import llm_chat, offline_chat
from app.services.chat_tools import run_tool
from app.services.study import _now, drills

FAKE = [sys.executable, str(Path(__file__).parent / "fake_uci.py")]


@pytest.fixture()
def engine(monkeypatch):
    monkeypatch.setattr("app.services.engine.engine_command", lambda: FAKE)


@pytest.fixture()
def no_engine(monkeypatch):
    def missing():
        raise look.EngineUnavailable("none")

    monkeypatch.setattr("app.services.engine.engine_command", missing)


@pytest.mark.parametrize(
    "fen,played,best,reply,last,phase,flags,key",
    [
        # 2...Qg5 walks into Bxg5
        ("rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq -", "d8g5", "e5d4", "c1g5", None, "opening", (False, False), "hung"),
        ("rnbqkbnr/pp2pppp/2p5/3p4/2B1P3/8/PPPP1PPP/RNBQK1NR w KQkq -", "b1c3", "e4d5", "d5c4", "c7c6", "opening", (False, False), "ignored_threat"),
        ("1r3rk1/pbR2ppp/1p3n2/3pN3/Pq3P2/3P2P1/6BP/3Q1RK1 b - -", "b4a4", "b4d6", "d1a4", None, "middlegame", (False, False), "bad_capture"),
        ("r2q1rk1/p2nb2p/1p3pp1/3pPP2/3P3n/P1NQ4/1PB4P/R1B2RK1 b - -", "h4f5", "f6e5", None, "g4f5", "middlegame", (False, False), "in_between"),
        ("6k1/5ppp/8/8/8/n7/5PPP/1R4K1 b - -", "a3c2", "h7h6", "b1b8", None, "endgame", (False, False), "back_rank"),
        ("6k1/5ppp/8/8/8/8/5PPP/1R4K1 w - -", "h2h3", "b1b8", None, None, "endgame", (True, False), "missed_mate"),
        ("r1bqk2r/1p1pbppp/p1n1pn2/2p5/2B1PB2/2NP1P2/PPP1Q1PP/R3K1NR w KQkq -", "c3a4", "e4e5", "b7b5", None, "opening", (False, False), "double_attack"),
        ("8/5k2/8/5p2/5P2/3K4/P7/8 w - -", "a2a3", "d3d4", None, None, "endgame", (False, False), "king_activity"),
        # The queen on d2 has to guard d4 and take back on h6.
        ("r2q1rk1/ppp2pbp/2np1npB/8/3pP3/5B2/PPPQNPPP/R3K2R w KQ -", "e2d4", "h6g7", "g7h6", None, "opening", (False, False), "overloaded"),
        # ...c6 gives up d6 for good and the knight goes there.
        ("r4rk1/1qp3b1/3p3p/1N1Ppbp1/p1P5/P3Q1P1/1P1N1PPR/2KR4 b - -", "c7c6", "a8b8", "b5d6", None, "middlegame", (False, False), "weak_square"),
        ("8/p7/2p1rkp1/4R2p/3P1P2/1P3K2/P4P2/8 b - -", "e6e5", "e6d6", "f4e5", None, "endgame", (False, False), "into_pawns"),
        ("8/8/4k3/8/4P3/3K4/8/8 w - -", "d3e3", "d3c4", "e6e5", None, "endgame", (False, False), "endgame"),
        ("8/8/4k3/8/8/4K3/4P3/8 w - -", "e3f3", "e3e4", "e6e5", None, "endgame", (False, False), "opposition"),
        ("8/5k2/6p1/1K1P3p/8/2P5/8/8 b - -", "h5h4", "f7e7", "d5d6", None, "endgame", (False, False), "pawn_race"),
        ("8/5k2/6R1/5Kp1/p6p/7r/7P/8 w - -", "f5g5", "g6a6", "h3h2", None, "endgame", (False, False), "passive_rook"),
    ],
)
def test_names_the_idea_behind_a_mistake(fen, played, best, reply, last, phase, flags, key):
    got, text = mistakes.classify(fen, played, best, reply, last, phase, *flags)
    assert got == key, (got, text)
    board = chess.Board(f"{fen} 0 1")
    assert board.san(chess.Move.from_uci(best)) in text or board.san(chess.Move.from_uci(played)) in text


def test_library_counts_every_mistake_once(session, loaded):
    lib = mistakes.library(session, loaded)
    assert lib["mistakes"] > 50 and sum(c["count"] for c in lib["concepts"]) == lib["mistakes"]
    for c in lib["concepts"]:
        assert c["verdict"] in ("more", "less", "unclear") and c["rate"] > 0
        assert c["verdict"] == "unclear" or (c["verdict"] == "more") == (c["rate"] > c["opponents"])
        for e in c["examples"]:
            assert session.get(Game, e["game_id"]).player_id == loaded.id


def test_drills_for_one_kind_of_mistake(session, loaded):
    names = mistakes.named(session, loaded)
    key = mistakes.library(session, loaded)["concepts"][0]["key"]
    ds = drills(session, loaded, "concept", key, limit=5)
    assert ds and all(names[(d["game_id"], d["ply"])][0] == key for d in ds)


def test_check_move(client, engine):
    # Black's queen takes a defended pawn.
    fen = "rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 2"
    r = client.post("/players/testplayer/check-move", json={"fen": fen, "move": "d8g5"}).json()
    assert r["verdict"] in ("mistake", "blunder") and r["san"] == "Qg5" and r["why"]
    best = client.post("/players/testplayer/check-move", json={"fen": fen, "move": r["best_uci"]}).json()
    assert best["verdict"] == "best" and best["why"] is None
    assert client.post("/players/testplayer/check-move", json={"fen": fen, "move": "d8d4"}).status_code == 422
    assert client.post("/players/testplayer/check-move", json={"fen": "nonsense", "move": "e2e4"}).status_code == 422


def test_explore_a_position(client, engine):
    look.explore.cache_clear()
    fen = "rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 2"
    r = client.post("/players/testplayer/explore", json={"fen": fen, "played": "d8g5"}).json()
    assert 1 <= len(r["lines"]) <= 4 and r["eval"] == r["lines"][0]["eval"] and r["lines"][0]["loss"] == 0
    assert [x["loss"] for x in r["lines"]] == sorted(x["loss"] for x in r["lines"])
    assert r["played"]["san"] == "Qg5" and r["played"]["loss"] >= r["lines"][0]["loss"]
    assert r["lines"][0]["line"].startswith("2...")
    mate = client.post("/players/testplayer/explore", json={"fen": "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"}).json()
    assert mate["game_over"] == "Checkmate" and mate["white_win"] == 0 and mate["lines"] == []
    assert client.post("/players/testplayer/explore", json={"fen": fen, "played": "e2e4"}).status_code == 422


def test_check_move_without_an_engine(client, no_engine):
    assert client.post("/players/testplayer/check-move", json={"fen": chess.STARTING_FEN, "move": "e2e4"}).status_code == 503


def test_predict_yourself_round(client, session, engine):
    r = client.get("/players/testplayer/predict").json()
    assert len(r["positions"]) == 5 and len({p["game_id"] for p in r["positions"]}) == 5 and r["twin"] is False
    assert r["record"]["answered"] == 0
    assert set(r["positions"][0]) == {"game_id", "ply", "fen", "color", "last"}  # nothing that gives the answer away
    assert client.get("/players/testplayer/predict").json()["positions"] == r["positions"]  # a reload keeps the round
    p = r["positions"][0]
    played = session.query(Move).filter_by(game_id=p["game_id"], ply=p["ply"]).one()
    other = next(m.uci() for m in chess.Board(p["fen"]).legal_moves if m.uci() != played.uci)
    a = client.post("/players/testplayer/predict", json={"game_id": p["game_id"], "ply": p["ply"], "today": other, "original": played.uci}).json()
    assert a["recalled"] is True and a["original"]["san"] == played.san and a["twin"] is None and a["explanation"]
    assert a["record"]["answered"] == 1 and a["record"]["recalled"] == 1
    assert p not in client.get("/players/testplayer/predict").json()["positions"]
    assert client.post("/players/testplayer/predict", json={"game_id": p["game_id"], "ply": p["ply"], "today": "a1a1", "original": played.uci}).status_code == 422
    assert client.post("/players/testplayer/predict", json={"game_id": 10**6, "ply": 1, "today": "e2e4", "original": "e2e4"}).status_code == 404
    assert client.get("/players/testplayer/today").json()["done_today"]


def test_predict_yourself_without_an_engine(session, loaded, no_engine):
    p = predict.positions(session, loaded, 1)[0]
    played = session.query(Move).filter_by(game_id=p["game_id"], ply=p["ply"]).one()
    best = played.best_uci or played.uci
    other = next(m.uci() for m in chess.Board(p["fen"]).legal_moves if m.uci() not in (played.uci, best))
    r = predict.answer(session, loaded, p["game_id"], p["ply"], other, other, None)
    assert r["today"]["loss"] is None and r["recalled"] is False  # unknown, not guessed
    assert r["record"]["judged"] == 0


def test_predictions_count_for_the_streak_and_go_with_the_player(session, loaded):
    g = session.query(Game).first()
    session.add(SelfPrediction(player_id=loaded.id, game_id=g.id, ply=20, today_uci="e2e4", original_guess="e2e4", recalled=False, created_at=_now() - timedelta(days=1)))
    session.commit()
    assert today.today(session, loaded)["streak"] == 1
    session.delete(loaded)
    session.commit()
    assert session.query(SelfPrediction).count() == 0


def _mistake(session, player):
    (gid, ply), (key, text) = next(iter(mistakes.named(session, player).items()))
    return gid, ply, key, text


def test_boards_are_checked(session, loaded):
    gid, ply, _, _ = _mistake(session, loaded)
    ok = run_tool(session, loaded, "show_board", {"fen": chess.STARTING_FEN, "moves": ["e4", "e5", "Nf3"], "arrows": ["g1f3"], "squares": ["e5"], "caption": "Attack e5."})["board"]
    assert [s["san"] for s in ok["line"]] == ["1. e4", "1... e5", "2. Nf3"] and ok["line"][-1]["uci"] == "g1f3"
    assert run_tool(session, loaded, "show_board", {"game_id": gid, "ply": ply, "caption": "", "ask": True})["board"]["ask"]
    for bad in ({"moves": ["e5"]}, {"arrows": ["e2e9"]}, {"squares": ["i1"]}, {"fen": "8/8/8/8/8/8/8/8 w - - 0 1"}, {"ask": True, "arrows": ["e2e4"]}):
        with pytest.raises(ValueError):
            run_tool(session, loaded, "show_board", {"fen": chess.STARTING_FEN, "caption": "", **bad})
    with pytest.raises(ValueError):
        run_tool(session, loaded, "look_at_position", {"game_id": 10**6, "ply": 1})


def test_offline_coach_teaches_on_the_board(session, loaded, no_engine):
    gid, ply, _, text = _mistake(session, loaded)
    ask = lambda q: offline_chat(session, loaded, [{"role": "user", "content": q}])  # noqa: E731
    r = ask(f"Explain my move on the board (game {gid}, ply {ply})")
    assert text in r.answer and len(r.boards[0]["arrows"]) == 2
    assert ask("Quiz me on a position from my games").boards[0]["ask"]
    r = ask("What mistakes do I make most?")
    assert r.boards and r.citations and "Next time" in r.answer
    assert not ask("Explain my move (game 999999, ply 3)").boards


def test_offline_coach_judges_the_move_made_on_a_board(session, loaded, engine):
    r = offline_chat(session, loaded, [{"role": "user", "content": "In the position rnbqkbnr/pppp1ppp/8/4p3/3P4/8/PPP1PPPP/RNBQKBNR b KQkq - 0 2 I would play Qg5. What do you think of it?"}])
    assert "Qg5" in r.answer and ("mistake" in r.answer or "blunder" in r.answer) and r.boards[0]["line"]
    r = offline_chat(session, loaded, [{"role": "user", "content": f"In the position {chess.STARTING_FEN} I would play Ke5. Good?"}])
    assert "legal" in r.answer


def test_llm_coach_shows_boards_and_checks_captions(session, loaded, engine):
    def call(name, args):
        return {"type": "function_call", "id": "f", "call_id": "c", "name": name, "arguments": json.dumps(args)}

    def say(text):
        return [{"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}]

    board = {"game_id": None, "ply": None, "fen": chess.STARTING_FEN, "moves": ["e4"], "arrows": None, "squares": None, "ask": False}
    script = [
        [call("look_at_position", {"game_id": None, "ply": None, "fen": chess.STARTING_FEN, "moves": ["e4"]}), call("show_board", {**board, "caption": "This scores 87.3%."})],
        say("Look at the center."),
        [call("show_board", {**board, "caption": "Take the center."})],
        say("Look at the center."),
    ]
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"output": script[len(bodies) - 1]})

    with httpx.Client(base_url="http://x", transport=httpx.MockTransport(handler)) as c:
        r = llm_chat(session, loaded, [{"role": "user", "content": "Teach me"}], c)
    assert "87.3" in json.dumps(bodies[2]["input"][-1])  # the invented number in a caption was sent back
    assert [b["caption"] for b in r.boards] == ["Take the center."] and not r.unverified_numbers
    tool = next(x for x in bodies[1]["input"] if x.get("type") == "function_call_output")
    assert json.loads(tool["output"])["engine"]["lines"]


def test_saved_chats_keep_their_boards(client, session, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
    r = client.post("/players/testplayer/chat", json={"messages": [{"role": "user", "content": "quiz me"}], "save": True}).json()
    assert r["boards"][0]["ask"]
    saved = client.get(f"/players/testplayer/conversations/{r['conversation_id']}").json()
    assert saved["messages"][1]["reply"]["boards"] == r["boards"]
    from app.routers.chat import _with_boards

    m = session.query(ConversationMessage).join(Conversation).filter(ConversationMessage.role == "assistant").one()
    assert r["boards"][0]["fen"] in _with_boards(m)
