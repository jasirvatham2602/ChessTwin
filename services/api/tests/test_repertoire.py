from types import SimpleNamespace as NS

from app.services import repertoire
from app.services.chat import offline_chat


def _mv(ply, by_player, uci, san, fen_before, fen_after, loss=None):
    return NS(ply=ply, by_player=by_player, uci=uci, san=san, fen_before=fen_before, fen_after=fen_after, win_pct_loss=loss)


def _white_game(gid, first, reply="e7e5", second="g1f3"):
    """A tiny White game: 1.<first> <reply> 2.<second>; positions are labels, not real FENs."""
    return NS(id=gid, color="white"), [
        _mv(1, True, first, first, "start", f"after-{first}"),
        _mv(2, False, reply, reply, f"after-{first}", f"after-{first}-{reply}"),
        _mv(3, True, second, second, f"after-{first}-{reply}", "later", loss=7.0),
    ]


def _book(games):
    return repertoire.build_book([g for g, _ in games], {g.id: ms for g, ms in games})


def test_book_and_each_way_of_leaving_it():
    older = [_white_game(i, "e2e4") for i in range(6)] + [_white_game(6, "d2d4")]
    book, seen = _book(older)
    assert book[("white", "start")]["uci"] == "e2e4"
    assert book[("white", "start")]["share_pct"] == round(100 * 6 / 7, 1)
    assert book[("white", "after-e2e4-e7e5")]["uci"] == "g1f3"
    assert ("white", "after-d2d4-e7e5") not in book  # one game is too few for a usual move after 1.d4

    g, ms = _white_game(100, "e2e4")
    assert repertoire.check_game(g, ms, book, seen) == {"left_by": None, "ply": None, "followed_plies": 3}

    g, ms = _white_game(101, "e2e4", second="f1c4")
    r = repertoire.check_game(g, ms, book, seen)
    assert r["left_by"] == "you" and r["ply"] == 3 and r["book_san"] == "g1f3" and r["followed_plies"] == 2
    assert r["win_pct_loss"] == 7.0

    g, ms = _white_game(102, "e2e4", reply="c7c5")
    r = repertoire.check_game(g, ms, book, seen)
    assert r["left_by"] == "opponent" and r["ply"] == 2 and r["followed_plies"] == 1

    g, ms = _white_game(103, "d2d4")  # d4 is not the usual first move
    assert repertoire.check_game(g, ms, book, seen)["left_by"] == "you"


def test_rare_positions_are_not_in_the_book():
    older = [_white_game(i, "e2e4", second=s) for i, s in enumerate(["g1f3", "f1c4", "b1c3", "d2d4"])]
    book, _ = _book(older)
    assert ("white", "start") in book  # 4 games, all e4
    assert ("white", "after-e2e4-e7e5") not in book  # no move reaches 50%


def test_check_on_fixture(session, loaded):
    r = repertoire.check(session, loaded, recent=30)
    assert r["enough_games"] and r["recent_games"] == 30
    s = r["summary"]
    assert s["you_left"] + s["opponent_left"] + s["book_ended"] + s["stayed"] == 30
    assert r["lines"]["white"]["text"].startswith("1. d4 d5 2. c4")
    assert r["lines"]["black"]["text"].startswith("1. e4 c5")
    assert sum(d["times"] for d in r["deviations"]) == s["you_left"]
    for d in r["deviations"]:
        assert d["usual_san"] not in [p["san"] for p in d["played"]]
    # Games are newest first and every left-by-you row names the usual move.
    dates = [g["played_at"] for g in r["games"]]
    assert dates == sorted(dates, reverse=True)
    assert all(g["book_san"] for g in r["games"] if g["left_by"] == "you")


def test_too_few_games(session, loaded):
    from app.models import Game

    for g in session.query(Game).order_by(Game.played_at).all()[20:]:
        session.delete(g)
    session.commit()
    r = repertoire.check(session, loaded)
    assert r == {"enough_games": False, "reference_games": 20, "recent_games": 0, "needed": 25}
    assert "Not enough games" in repertoire.describe(r)


def test_endpoint_and_offline_coach(client, session, loaded):
    r = client.get("/players/testplayer/repertoire?recent=20")
    assert r.status_code == 200 and r.json()["recent_games"] == 20
    assert client.get("/players/nobody/repertoire").status_code == 404
    assert client.get("/players/testplayer/repertoire?recent=1").status_code == 422

    res = offline_chat(session, loaded, [{"role": "user", "content": "Do I stick to my repertoire?"}])
    assert "stayed in your lines" in res.answer
    assert "instead of your usual" in " ".join(c["label"] for c in res.citations)
