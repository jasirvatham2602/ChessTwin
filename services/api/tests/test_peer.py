import sys
from pathlib import Path

import chess
import numpy as np
import pytest
from sqlalchemy import func, select

from app.config import settings
from app.models import Game, Insight, Move
from app.services import peer
from app.services.insights import rebuild_insights

TINY = Path(__file__).parent / "fixtures" / "encoder-tiny.onnx"
ML = Path(__file__).resolve().parents[3] / "ml"


@pytest.fixture()
def with_encoder(monkeypatch):
    pytest.importorskip("onnxruntime")
    monkeypatch.setattr(settings, "encoder_path", str(TINY))
    peer._session.cache_clear()
    yield
    peer._session.cache_clear()


def test_encoding_matches_the_training_code():
    sys.path.insert(0, str(ML))
    try:
        from repcoach_ml.encode import encode_board, encode_rating
    finally:
        sys.path.pop(0)
    for fen in (chess.STARTING_FEN, "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQ1RK1 b kq - 5 4", "8/8/8/3pP3/8/8/k7/7K w - d6 0 1"):
        b = chess.Board(fen)
        assert np.array_equal(peer.encode_board(b), encode_board(b).astype(np.float32))
    assert np.allclose(peer.encode_rating(1720), encode_rating(1720))


def test_peer_cards_with_encoder(session, loaded, with_encoder):
    cards = {c.key: c for c in rebuild_insights(session, loaded)}
    annotated = session.scalar(
        select(func.count()).select_from(Move).join(Game).where(Game.player_id == loaded.id, Move.expected_mistake.is_not(None))
    )
    analyzed = session.scalar(
        select(func.count()).select_from(Move).join(Game).where(Game.player_id == loaded.id, Move.by_player.is_(True), Move.win_pct_loss.is_not(None))
    )
    assert annotated == analyzed > 1000
    overall = cards["peer:True"]
    assert overall.dimension == "peer" and "players at your rating" in overall.claim
    assert overall.data["ci95"] is not None and overall.kind in ("weakness", "strength", "neutral")
    assert "peer_structure:closed" in cards
    # Without the model, "opening phase" is a weakness (win-chance loss is larger in level positions).
    # Players at the same rating struggle there too, so with the model it's downgraded, with the reason.
    if cards["peer_phase:opening"].kind == "neutral":
        assert cards["phase:opening"].kind == "neutral"
        assert "players at your benchmark rating" in cards["phase:opening"].claim


def test_no_peer_cards_without_encoder(session, loaded, monkeypatch):
    monkeypatch.setattr(settings, "encoder_path", None)
    cards = rebuild_insights(session, loaded)
    assert not any(c.dimension.startswith("peer") for c in cards)


def test_missing_model_file_is_tolerated(session, loaded, monkeypatch):
    monkeypatch.setattr(settings, "encoder_path", "/nope/encoder.onnx")
    peer._session.cache_clear()
    assert peer.encoder_available() is False
    assert rebuild_insights(session, loaded)  # still works, just without peer cards


def test_learned_position_types(session, loaded, with_encoder, monkeypatch):
    monkeypatch.setattr(settings, "clusters_path", str(Path(__file__).parent / "fixtures" / "clusters-tiny.json"))
    peer._clusters.cache_clear()
    cards = rebuild_insights(session, loaded)
    typed = session.scalar(
        select(func.count()).select_from(Move).join(Game).where(Game.player_id == loaded.id, Move.position_cluster.is_not(None))
    )
    assert typed > 1000
    cluster_cards = [c for c in cards if c.dimension == "cluster"]
    names = set(peer.cluster_names().values())
    assert cluster_cards and all(c.label in names for c in cluster_cards)
    assert any(c.dimension == "peer_cluster" for c in cards)
    assert all("positions" in c.claim for c in cluster_cards if c.kind != "insufficient")


def test_clusters_with_the_same_name_are_stored_as_one_type(session, loaded, with_encoder, monkeypatch, tmp_path):
    import json

    d = json.loads((Path(__file__).parent / "fixtures" / "clusters-tiny.json").read_text())
    ids = [c["id"] for c in d["clusters"]]
    for c in d["clusters"]:  # merge every cluster into the first
        c["group"], c["name"] = ids[0], "Everything"
    path = tmp_path / "clusters.json"
    path.write_text(json.dumps(d))
    monkeypatch.setattr(settings, "clusters_path", str(path))
    peer._clusters.cache_clear()
    assert peer.cluster_names() == {ids[0]: "Everything"}
    rebuild_insights(session, loaded)
    stored = set(session.scalars(select(Move.position_cluster).join(Game).where(Game.player_id == loaded.id, Move.position_cluster.is_not(None))))
    assert stored == {ids[0]}
    peer._clusters.cache_clear()


def test_breakdown_bars_follow_downgraded_cards(session, loaded, with_encoder):
    from app.services.insights import profile

    pr = profile(session, loaded)
    cards = {c.key: c.kind for c in pr["insights"]}
    for row in pr["breakdowns"]["phase"]:
        assert row["kind"] == cards.get(f"phase:{row['value']}", row["kind"])
