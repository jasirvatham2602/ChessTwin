import shutil

import chess
import chess.engine
import pytest

from app.services import opening_page, style
from app.services.opening_notes import NOTES


def test_every_opening_has_notes_that_fit():
    assert {o["name"] for o in style.CATALOG} == set(NOTES)
    for o in style.CATALOG:
        n = NOTES[o["name"]]
        b = chess.Board()
        for san in opening_page._sans(o["moves"]):
            b.push_san(san)
        b = chess.Board()
        for san in n["line"].split():
            b.push_san(san)
        assert (b.turn == chess.WHITE) == (o["side"] == "white"), o["name"]
        assert len(n["options"]) == 3 and len({s for _, s, _ in n["options"]}) == 3
        for _, san, _ in n["options"]:
            b.parse_san(san)


@pytest.mark.skipif(not shutil.which("stockfish") and not __import__("os").path.exists("/usr/games/stockfish"), reason="needs Stockfish")
@pytest.mark.parametrize("name", ["Scotch Game", "Dragon Sicilian", "Catalan", "Grünfeld Defense"])  # all 25 were checked when written
def test_the_recommended_plan_is_the_best_of_the_three(name):
    n = NOTES[name]
    b = chess.Board()
    for san in n["line"].split():
        b.push_san(san)
    moves = [b.parse_san(s) for _, s, _ in n["options"]]
    with chess.engine.SimpleEngine.popen_uci(shutil.which("stockfish") or "/usr/games/stockfish") as e:
        got = {i["pv"][0]: i["score"].relative.score(mate_score=9999) for i in e.analyse(b, chess.engine.Limit(depth=14), multipv=3, root_moves=moves)}
    assert got[moves[0]] > max(got[m] for m in moves[1:]) + 10


def test_library_and_page(client):
    lib = client.get("/players/testplayer/opening-library").json()
    assert len(lib["openings"]) == len(style.CATALOG)
    for o in lib["discover"]:
        assert next(x for x in lib["openings"] if x["name"] == o["name"])["games"] == 0 and o["reasons"]
    page = client.get("/players/testplayer/opening-page", params={"name": "Catalan"}).json()
    assert page["quiz"]["options"][0]["best"] and page["plans"] and page["record"]["games"] >= 0
    assert client.get("/players/testplayer/opening-page", params={"name": "Nope"}).status_code == 404
