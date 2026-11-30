import chess
import pytest

from app.services.chessmath import START_KEY, expected_score, opening_family, phase_of, position_key, win_pct
from app.services.processing import SkipGame, process_lichess_game

from .conftest import load_fixture


def test_win_pct_curve():
    assert win_pct(0) == pytest.approx(50)
    assert 65 < win_pct(200) < 70  # +2 pawns is roughly a two-thirds win chance
    assert win_pct(5000) == win_pct(1000)  # clamped
    assert win_pct(-300) == pytest.approx(100 - win_pct(300))


def test_expected_score():
    assert expected_score(1500, 1500) == pytest.approx(0.5)
    assert expected_score(1900, 1500) == pytest.approx(0.909, abs=1e-3)
    assert expected_score(None, 1500) is None


def test_transpositions_share_a_key():
    a, b = chess.Board(), chess.Board()
    for san in "Nf3 d5 d4".split():
        a.push_san(san)
    for san in "d4 d5 Nf3".split():
        b.push_san(san)
    assert position_key(a) == position_key(b)
    assert START_KEY.startswith("rnbqkbnr/pppppppp")


def test_phase_never_goes_backwards():
    board = chess.Board("8/8/4k3/8/8/4K3/4P3/8 w - - 0 60")
    assert phase_of(board, 119, "middlegame") == "endgame"
    assert phase_of(chess.Board(), 1, "middlegame") == "middlegame"


def test_opening_family():
    assert opening_family("Sicilian Defense: Najdorf Variation, English Attack") == "Sicilian Defense"
    assert opening_family(None) is None


def _raw(game_id: str) -> dict:
    return next(g for g in load_fixture() if g["id"] == game_id)


def test_process_game_from_players_pov():
    raw = next(
        g for g in load_fixture()
        if g["players"]["white"].get("user", {}).get("id") == "testplayer" and "analysis" in g
    )
    pg = process_lichess_game(raw, "TestPlayer")
    g = pg.game
    assert g.color == "white"
    assert g.result in {"win", "draw", "loss"}
    assert g.num_plies == len(raw["moves"].split()) == len(pg.moves)
    assert g.has_evals and g.exit_eval_cp is not None
    assert pg.moves[0].fen_before == START_KEY
    assert pg.moves[0].by_player is True and pg.moves[1].by_player is False
    assert all(m.win_pct_loss is None or m.win_pct_loss >= 0 for m in pg.moves)
    assert pg.moves[0].clock_cs == raw["clocks"][0]
    # Positions chain: each move starts where the previous ended.
    assert all(pg.moves[i].fen_after == pg.moves[i + 1].fen_before for i in range(len(pg.moves) - 1))


def test_game_without_analysis():
    raw = next(g for g in load_fixture() if "analysis" not in g)
    pg = process_lichess_game(raw, "testplayer")
    assert not pg.game.has_evals
    assert pg.game.exit_eval_cp is None and pg.game.avg_win_pct_loss is None


def test_mate_scores_are_handled():
    raw = {
        "id": "mate1",
        "variant": "standard",
        "status": "mate",
        "speed": "blitz",
        "createdAt": 1,
        "players": {"white": {"user": {"id": "me"}, "rating": 1500}, "black": {"user": {"id": "you"}, "rating": 1500}},
        "winner": "black",
        "moves": "f3 e5 g4 Qh4#",
        "analysis": [{"eval": -50}, {"eval": -40}, {"mate": -1}, {"mate": 0}],
    }
    pg = process_lichess_game(raw, "me")
    assert pg.game.result == "loss"
    assert pg.moves[2].mate_after == -1
    assert pg.moves[2].win_pct_loss > 40  # g4?? throws the game away


@pytest.mark.parametrize("game_id", ["aborted01", "variant01"])
def test_skips_unusable_games(game_id):
    with pytest.raises(SkipGame):
        process_lichess_game(_raw(game_id), "testplayer")


def test_ai_opponent_name():
    pg = process_lichess_game(_raw("aivsme01"), "testplayer")
    assert pg.game.opp_name.startswith("Stockfish level")


def test_exit_eval_summary_is_robust_to_blowouts():
    from app.services.stats import describe_exit, exit_eval_summary

    # Most games level or slightly better; two early blunders by the opponent (+9, mate).
    e = exit_eval_summary([10, -20, 60, 30, -70, 900, 10000, 0])
    assert e == {"median_cp": 20, "better": 3, "equal": 4, "worse": 1, "games": 8}
    assert describe_exit(e) == "After move 12 you were better in 3 of 8 games and worse in 1 (median +0.2 pawns)."
    assert exit_eval_summary([]) is None and describe_exit(None) == ""


def test_rating_gap_explains_the_expected_score():
    from types import SimpleNamespace as NS

    from app.services.stats import ResultStats

    games = [NS(result="win", score=1.0, expected_score=0.56, player_rating=2050, opp_rating=2005)] * 3 + [
        NS(result="loss", score=0.0, expected_score=0.56, player_rating=2050, opp_rating=None)
    ]
    s = ResultStats.from_games(games)
    assert s.avg_rating_gap == 45
