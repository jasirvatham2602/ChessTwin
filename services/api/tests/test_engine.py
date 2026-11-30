import sys
from pathlib import Path

import chess.engine
import pytest
from sqlalchemy import select

from app.config import settings
from app.models import Game, Insight, Move
from app.services.engine import EngineUnavailable, analyze_player, engine_command, evaluate_game, open_engine, run_analysis
from app.services.importer import find_player

FAKE = [sys.executable, str(Path(__file__).parent / "fake_uci.py")]


def test_evaluate_game_handles_mate_and_captures():
    with open_engine(FAKE) as eng:
        evals = evaluate_game(eng, "e4 e5 Qh5 Nc6 Bc4 Nf6 Qxf7#".split(), chess.engine.Limit(depth=1))
    assert evals[0]["eval"] == 0 and "best" in evals[0]
    assert evals[-1]["mate"] == 1  # White just mated
    assert evals[-2]["eval"] == 0 and len(evals) == 7
    assert all(len(e["best"]) in (4, 5) for e in evals)


def test_analyze_fills_missing_evals(session, loaded):
    missing = list(session.scalars(select(Game).where(Game.player_id == loaded.id, Game.has_evals.is_(False))))
    assert len(missing) >= 20  # the fixture leaves 10% of games unanalyzed
    n = analyze_player(session, loaded, max_games=500, depth=1, command=FAKE)
    assert n == len(missing)
    assert session.scalar(select(Game).where(Game.player_id == loaded.id, Game.has_evals.is_(False))) is None
    g = session.get(Game, missing[0].id)
    moves = list(session.scalars(select(Move).where(Move.game_id == g.id).order_by(Move.ply)))
    assert all(m.eval_after_cp is not None for m in moves)
    assert g.avg_win_pct_loss is not None and g.exit_eval_cp is not None
    assert session.scalar(select(Insight).where(Insight.player_id == loaded.id)) is not None


def test_background_analysis_reports_progress(session_factory, session, loaded):
    run_analysis(session_factory, "testplayer", max_games=5, command=FAKE)
    s = session_factory()
    p = find_player(s, "testplayer")
    assert p.analysis_status == "done" and p.analysis_done == 5 and p.analysis_total == 5


def test_missing_engine_is_reported(monkeypatch):
    monkeypatch.setattr(settings, "stockfish_path", None)
    monkeypatch.setattr("shutil.which", lambda _: None)
    with pytest.raises(EngineUnavailable, match="brew install stockfish"):
        engine_command()


def test_analyze_endpoint_without_engine(client, monkeypatch):
    monkeypatch.setattr(settings, "stockfish_path", None)
    monkeypatch.setattr("shutil.which", lambda _: None)
    r = client.post("/players/testplayer/analyze", json={"max_games": 5})
    assert r.status_code == 503
    p = client.get("/players/testplayer").json()
    assert p["engine_available"] is False and p["games_without_evals"] >= 20
