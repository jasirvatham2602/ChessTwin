"""Rating-peer baseline from the trained position encoder (Phase 4).

For every move the analyzed player made, the encoder predicts how likely a player of *their rating*
is to make a mistake (≥10 win-chance points) in that exact position. Comparing the player's actual
mistake rate with that expectation, group by group, answers "am I worse than my peers in closed
positions?", which the self-comparison in insights.py can't, because some positions are simply
harder for everyone.

Optional: set CHESSAPP_ENCODER_PATH to an ONNX file exported by ml/repcoach_ml/train.py and install
onnxruntime. Without it, these cards are simply not produced.

The board/rating encoding below must match ml/repcoach_ml/encode.py exactly (tests check this).
"""

import logging
from functools import lru_cache
from pathlib import Path

import chess
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Game, Move, Player

log = logging.getLogger(__name__)
MISTAKE_LOSS = 10.0
_ORDER = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)


def encode_board(board: chess.Board) -> np.ndarray:
    b = board if board.turn == chess.WHITE else board.mirror()
    planes = np.zeros((18, 8, 8), dtype=np.float32)
    for i, pt in enumerate(_ORDER):
        for sq in b.pieces(pt, chess.WHITE):
            planes[i, sq // 8, sq % 8] = 1
        for sq in b.pieces(pt, chess.BLACK):
            planes[6 + i, sq // 8, sq % 8] = 1
    planes[12] = b.has_kingside_castling_rights(chess.WHITE)
    planes[13] = b.has_queenside_castling_rights(chess.WHITE)
    planes[14] = b.has_kingside_castling_rights(chess.BLACK)
    planes[15] = b.has_queenside_castling_rights(chess.BLACK)
    if b.ep_square is not None and b.has_legal_en_passant():
        planes[16, b.ep_square // 8, b.ep_square % 8] = 1
    planes[17] = 1
    return planes


def encode_rating(rating: float) -> np.ndarray:
    r = (float(rating) - 1500.0) / 400.0
    return np.array([r, r * r], dtype=np.float32)


@lru_cache(maxsize=2)
def _session(path: str):
    import onnxruntime as ort

    return ort.InferenceSession(path, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=2)
def _clusters(path: str) -> tuple[np.ndarray, dict[int, str], dict[int, int]]:
    """(centroids, {group id: name}, {cluster id: group id}).

    Clusters that share a name form one group (one position type for the user). Files written before
    groups existed have none: each cluster is its own group.
    """
    import json

    d = json.loads(Path(path).read_text())
    group_of = {c["id"]: c.get("group", c["id"]) for c in d["clusters"]}
    names = {group_of[c["id"]]: c["name"] for c in d["clusters"]}
    return np.array(d["centroids"], dtype=np.float32), names, group_of


def cluster_names() -> dict[int, str]:
    """Learned position types {group id: name}, or {} when not configured."""
    if not (settings.clusters_path and settings.encoder_path):
        return {}
    try:
        return _clusters(settings.clusters_path)[1]
    except Exception as exc:
        log.warning("clusters unavailable: %s", exc)
        return {}


def encoder_available() -> bool:
    if not settings.encoder_path:
        return False
    try:
        _session(settings.encoder_path)
        return True
    except Exception as exc:  # missing file or onnxruntime: run without peer cards
        log.warning("encoder unavailable: %s", exc)
        return False


def predict(boards: list[chess.Board], ratings: list[float]) -> tuple[np.ndarray, np.ndarray]:
    """(mistake probability, embedding) for each position."""
    sess = _session(settings.encoder_path)
    planes = np.stack([encode_board(b) for b in boards])
    rating = np.stack([encode_rating(r) for r in ratings])
    emb, _win, mistake_logit = sess.run(None, {"planes": planes, "rating": rating})
    return 1 / (1 + np.exp(-mistake_logit)), emb


def predict_mistake(boards: list[chess.Board], ratings: list[float]) -> np.ndarray:
    return predict(boards, ratings)[0]


def comparison_rating(session: Session, player: Player) -> int | None:
    recent = session.execute(
        select(Game.speed, Game.player_rating).where(
            Game.player_id == player.id, Game.player_rating.is_not(None),
            Game.speed.in_(("blitz", "rapid")),
        ).order_by(Game.played_at.desc(), Game.id.desc())
    )
    ratings = {}
    for speed, rating in recent:
        ratings.setdefault(speed, rating)
    return max(ratings.values(), default=None)


def annotate_expected(session: Session, player: Player, batch: int = 1024) -> int:
    """Fill Move.expected_mistake for the player's analyzed moves that don't have it yet."""
    if not encoder_available():
        return 0
    baseline = comparison_rating(session, player)
    rows = session.execute(
        select(Move, Game.player_rating)
        .join(Game, Move.game_id == Game.id)
        .where(
            Game.player_id == player.id,
            Move.by_player.is_(True),
            Move.win_pct_loss.is_not(None),
            Game.player_rating.is_not(None),
        )
    ).all()
    centroids, group_of = (None, {})
    if cluster_names():
        centroids, _, group_of = _clusters(settings.clusters_path)
    for i in range(0, len(rows), batch):
        chunk = rows[i : i + batch]
        boards = [chess.Board(f"{m.fen_before} 0 1") for m, _ in chunk]
        probs, emb = predict(boards, [baseline if baseline is not None else r for _, r in chunk])
        nearest = ((emb[:, None, :] - centroids[None]) ** 2).sum(-1).argmin(1) if centroids is not None else None
        for k, ((m, _), p) in enumerate(zip(chunk, probs, strict=True)):
            m.expected_mistake = float(p)
            if nearest is not None:
                j = int(nearest[k])
                m.position_cluster = group_of.get(j, j)
    session.commit()
    return len(rows)
