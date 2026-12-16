"""Chess.com import, PGN upload and opening naming."""

import io
import json

import chess
import chess.pgn
import httpx
import pytest

from app.services import chesscom
from app.services.chessmath import position_key
from app.services.importer import find_player, run_import
from app.services.lichess import UserNotFound
from app.services.openings import name_opening
from app.services.pgn_convert import iter_pgn, pgn_to_raw, speed_from_time_control
from app.services.processing import process_lichess_game


def keys_after(moves: str) -> list[str]:
    b = chess.Board()
    out = []
    for san in moves.split():
        b.push_san(san)
        out.append(position_key(b))
    return out


def make_pgn(white: str, black: str, moves: str, result: str, tc: str = "180+2", date: str = "2026.10.05",
             clocks: bool = True, evals: list[float] | None = None, extra: dict | None = None) -> str:
    g = chess.pgn.Game()
    g.headers.update({"Event": "Rated Blitz game", "White": white, "Black": black, "Result": result,
                      "WhiteElo": "1500", "BlackElo": "1550", "TimeControl": tc, "UTCDate": date, "UTCTime": "12:00:00"})
    g.headers.update(extra or {})
    node = g
    clock = 180.0
    for i, san in enumerate(moves.split()):
        node = node.add_variation(node.board().parse_san(san))
        parts = []
        if evals and i < len(evals):
            parts.append(f"[%eval {evals[i]:.2f}]")
        if clocks:
            clock -= 3.5
            h, m, s = int(clock // 3600), int(clock % 3600 // 60), clock % 60
            parts.append(f"[%clk {h}:{m:02d}:{s:04.1f}]")
        node.comment = " ".join(parts)
    return str(g)


NAJDORF = "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5"


def test_opening_names_by_position():
    eco, name, ply = name_opening(keys_after(NAJDORF))
    assert eco.startswith("B9") and name.startswith("Sicilian Defense: Najdorf Variation")
    # Different move orders reaching the same position get the same name.
    a = name_opening(keys_after("d4 Nf6 c4 e6 Nc3 Bb4"))[1]
    b = name_opening(keys_after("c4 e6 d4 Nf6 Nc3 Bb4"))[1]
    assert a == b and a.startswith("Nimzo-Indian Defense")


@pytest.mark.parametrize("tc,speed", [("60", "bullet"), ("180+2", "blitz"), ("600", "rapid"), ("1800", "classical"), ("1/86400", "correspondence"), ("-", "unknown")])
def test_speed_buckets(tc, speed):
    assert speed_from_time_control(tc) == speed


def test_pgn_conversion_with_clocks_and_evals():
    pgn = make_pgn("Alice", "Bob", NAJDORF, "0-1", evals=[0.2, 0.3, 0.25, 0.3, 0.2, 0.3, 0.2, 0.3, 0.2, 0.3, 0.1, 0.4])
    raw = pgn_to_raw(next(iter_pgn(pgn)))
    assert raw["speed"] == "blitz" and raw["clock"] == {"initial": 180, "increment": 2}
    assert raw["winner"] == "black" and raw["status"] == "resign"
    assert raw["clocks"][0] == 17650 and len(raw["clocks"]) == 12
    assert raw["analysis"][0] == {"eval": 20}
    assert raw["opening"]["name"].startswith("Sicilian Defense: Najdorf")
    pg = process_lichess_game(raw, "alice")
    assert pg.game.color == "white" and pg.game.result == "loss" and pg.game.has_evals
    assert pg.game.clock_initial_s == 180 and pg.moves[0].time_pressure is False


def _cc_game(i: int, white: str, black: str, moves: str, result: str, end: int, rules: str = "chess", tc: str = "180+2", tclass: str = "blitz") -> dict:
    wres, bres = {"1-0": ("win", "resigned"), "0-1": ("checkmated", "win"), "1/2-1/2": ("agreed", "agreed")}[result]
    return {
        "url": f"https://www.chess.com/game/live/{1000 + i}",
        "pgn": make_pgn(white, black, moves, result, tc=tc),
        "time_control": tc,
        "end_time": end,
        "rated": True,
        "time_class": tclass,
        "rules": rules,
        "white": {"username": white, "rating": 1600, "result": wres},
        "black": {"username": black, "rating": 1580, "result": bres},
    }


def _chesscom_client(months: dict[str, list[dict]], calls: list[str], first_429: bool = False) -> httpx.Client:
    state = {"429": first_429}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        if state["429"]:
            state["429"] = False
            return httpx.Response(429)
        if req.url.path == "/pub/player/nobody/games/archives":
            return httpx.Response(404)
        if req.url.path.endswith("/archives"):
            return httpx.Response(200, json={"archives": [f"https://api.chess.com/pub/player/magnus_fan/games/{m}" for m in sorted(months)]})
        m = req.url.path.split("/games/")[1]
        return httpx.Response(200, json={"games": months[m]})

    return httpx.Client(transport=httpx.MockTransport(handler), base_url="https://api.chess.com")


def _months():
    return {
        "2026/09": [_cc_game(1, "Magnus_Fan", "x1", NAJDORF, "1-0", 1_757_000_000)],
        "2026/10": [
            _cc_game(2, "y2", "Magnus_Fan", "d4 d5 c4 e6 Nc3 Nf6", "0-1", 1_760_000_000),
            _cc_game(3, "Magnus_Fan", "z3", "e4 e5 Nf3 Nc6 Bb5 a6", "1/2-1/2", 1_760_100_000, tc="1/86400", tclass="daily"),
            _cc_game(4, "Magnus_Fan", "v4", "e4 e5", "1-0", 1_760_200_000, rules="chess960"),
        ],
    }


def test_chesscom_client_newest_first_and_skips_variants():
    calls: list[str] = []
    games = list(chesscom.iter_user_games("Magnus_Fan", client=_chesscom_client(_months(), calls, first_429=True), sleep=lambda s: None))
    assert [g["id"] for g in games] == ["cc1003", "cc1002", "cc1001"]  # newest first; chess960 skipped
    assert games[0]["speed"] == "correspondence" and games[0]["status"] == "draw"
    assert games[1]["winner"] == "black" and games[1]["status"] == "mate"
    assert games[1]["url"] == "https://www.chess.com/game/live/1002"
    assert games[1]["opening"]["name"].startswith("Queen's Gambit Declined")
    assert calls[0] == calls[1]  # retried after the 429


def test_chesscom_incremental_and_limits():
    calls: list[str] = []
    newest_only = list(chesscom.iter_user_games("Magnus_Fan", since_ms=1_760_000_000_000, client=_chesscom_client(_months(), calls), sleep=lambda s: None))
    assert [g["id"] for g in newest_only] == ["cc1003"]
    assert not any("2026/09" in c for c in calls)  # stopped before older months
    two = list(chesscom.iter_user_games("Magnus_Fan", max_games=2, client=_chesscom_client(_months(), []), sleep=lambda s: None))
    assert len(two) == 2
    with pytest.raises(UserNotFound):
        list(chesscom.iter_user_games("nobody", client=_chesscom_client({}, []), sleep=lambda s: None))


def test_chesscom_full_import_pipeline(session_factory):
    fetch = lambda *a, **k: chesscom.iter_user_games("Magnus_Fan", client=_chesscom_client(_months(), []), sleep=lambda s: None)  # noqa: E731
    run_import(session_factory, "chesscom:Magnus_Fan", fetch=fetch)
    s = session_factory()
    p = find_player(s, "chesscom:magnus_fan")
    assert p.platform == "chesscom" and p.import_status == "done" and p.import_done == 3
    assert p.handle == "chesscom:magnus_fan"
    assert {g.url for g in p.games} >= {"https://www.chess.com/game/live/1002"}


def test_pgn_upload_endpoint(client):
    pgn = "\n\n".join([
        make_pgn("Alice", "Bob", NAJDORF, "1-0"),
        make_pgn("Carol", "Alice", "d4 d5 c4 e6 Nc3 Nf6", "1/2-1/2", date="2026.10.06"),
        make_pgn("Dave", "Erin", "e4 e5", "1-0", date="2026.10.07"),  # Alice isn't playing: skipped
    ])
    r = client.post("/players/pgn:Alice/pgn", json={"pgn": pgn})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["stored"] == 2 and body["skipped"] == 1 and body["player"]["handle"] == "pgn:alice"
    again = client.post("/players/pgn:Alice/pgn", json={"pgn": pgn}).json()
    assert again["stored"] == 0  # idempotent
    games = client.get("/players/pgn:alice/games").json()
    assert games["total"] == 2
    assert client.post("/players/pgn:Alice/pgn", json={"pgn": "not a pgn"}).status_code == 422
    assert client.post("/players/pgn:Alice/import", json={}).status_code == 422


def test_chesscom_game_from_a_custom_position_is_skipped():
    from app.services.chesscom import convert_game

    pgn = (
        '[Event "Live Chess"]\n[White "a"]\n[Black "b"]\n[Result "1-0"]\n[SetUp "1"]\n'
        '[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n\n1. e4 Kd7 1-0'
    )
    side = {"username": "a", "rating": 1500, "result": "win"}
    game = {"url": "https://www.chess.com/game/live/1", "uuid": "x", "rules": "chess", "pgn": pgn, "time_class": "rapid", "time_control": "600",
            "end_time": 1700000000, "rated": True, "white": side, "black": {**side, "username": "b", "result": "resigned"}}
    assert convert_game(game) is None


def test_older_games_at_one_speed(session_factory, session, loaded):
    from app.services.importer import run_import

    loaded.latest_game_ms = 123
    session.commit()
    asked = {}

    def fetch(username, **kw):
        asked.update(kw)
        return []

    run_import(session_factory, loaded.handle, 500, ["rapid"], fetch, older=True)
    session.refresh(loaded)
    assert asked["since_ms"] is None and asked["perf_types"] == ["rapid"] and loaded.latest_game_ms == 123
