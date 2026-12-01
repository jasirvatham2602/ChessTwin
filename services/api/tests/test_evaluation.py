"""The coach evaluation set and the checks against live Lichess data (Lichess faked here)."""

import json

import httpx
import pytest

from app.config import settings
from app.services import coach_eval, live_checks
from app.services.chessmath import game_accuracy, move_accuracy


def test_coach_eval_builds_and_grades(session, loaded, monkeypatch):
    monkeypatch.setattr(settings, "openai_api_key", None)
    cases = coach_eval.build_cases(session, loaded)
    assert 30 <= len(cases) <= 50
    cats = {c.category for c in cases}
    assert {"overall", "openings", "false premise", "honesty", "style", "off topic"} <= cats
    assert all(c.required or c.honest for c in cases)
    r = coach_eval.run(session, loaded, limit=12)
    assert r["mode"] == "offline" and r["cases"] == 12 and r["pct"] >= 75


def test_grading_rules():
    c = coach_eval.Case("x", "openings", "Do I play the French well?", [["53.2", "53"], ["84"]])
    assert coach_eval.grade(c, "You score 53.2% over 84 games.", [])["passed"]
    assert not coach_eval.grade(c, "You score 53.2% over 841 games.", [])["passed"]  # 84 must be a whole number, not part of 841
    assert not coach_eval.grade(c, "You score 53.2% over 84 games.", ["61"])["passed"]  # unchecked number
    honest = coach_eval.Case("h", "honesty", "Grob?", honest=True)
    assert coach_eval.grade(honest, "You have no games in the Grob Attack.", [])["passed"]
    assert not coach_eval.grade(honest, "You play it brilliantly.", [])["passed"]
    premise = coach_eval.Case("p", "false premise", "I score 90%, right?", [["50"]], forbid=["that's right"])
    assert not coach_eval.grade(premise, "That's right, 50% is great.", [])["passed"]


def test_accuracy_formula():
    assert move_accuracy(60, 70) == 100 and move_accuracy(60, 60) == 100
    assert move_accuracy(60, 10) < 15 < move_accuracy(60, 50) < 100
    quiet = game_accuracy([20, 25, 18, 30, 22, 28] * 5)
    assert quiet["white"] > 95 and quiet["black"] > 95
    blunder = game_accuracy([20, 25, 18, 30, -400, -380, -900, -950, -1000, -1000] * 2)
    assert blunder["white"] < 70 < blunder["black"]  # White's blunder lowers only White's accuracy
    assert game_accuracy([20]) == {"white": None, "black": None}


def test_accuracy_check_against_fake_lichess(monkeypatch):
    evals = [{"eval": e} for e in [20, 25, 18, 30, -400, -380, -900, -950, -1000, -1000] * 2]
    ours = game_accuracy([e["eval"] for e in evals])
    games = [
        {"analysis": evals, "players": {"white": {"analysis": {"accuracy": ours["white"] + 1}}, "black": {"analysis": {"accuracy": ours["black"] - 1}}}},
        {"analysis": [{"eval": 20}, {"mate": 2}], "players": {"white": {"analysis": {"accuracy": 100}}, "black": {"analysis": {"accuracy": 50}}}},
        {"players": {"white": {}, "black": {}}},  # not analyzed: skipped
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["accuracy"] == "true" and request.url.params["analysed"] == "true"
        return httpx.Response(200, text="\n".join(json.dumps(g) for g in games))

    monkeypatch.setattr(live_checks, "_client", lambda: httpx.Client(base_url="https://lichess.test", transport=httpx.MockTransport(handler)))
    out = live_checks.accuracy_check(None, "someone", 10)
    assert out["player_games"] == 4
    assert out["within_2_points_pct"] >= 50


def test_accuracy_check_needs_analyzed_games(monkeypatch):
    monkeypatch.setattr(
        live_checks, "_client", lambda: httpx.Client(base_url="https://lichess.test", transport=httpx.MockTransport(lambda r: httpx.Response(200, text="")))
    )
    with pytest.raises(SystemExit):
        live_checks.accuracy_check(None, "someone", 10)
