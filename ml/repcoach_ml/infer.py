"""Run an exported encoder with ONNX Runtime (no PyTorch needed). Used by the API server."""

from collections.abc import Sequence
from pathlib import Path

import chess
import numpy as np

from .encode import encode_board, encode_rating


class Encoder:
    def __init__(self, path: str | Path):
        import onnxruntime as ort

        self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])

    def run(self, boards: Sequence[chess.Board], ratings: Sequence[float]) -> dict[str, np.ndarray]:
        """Returns embedding (N, 128), win probability (N,) and mistake probability (N,) for the side to move."""
        if not boards:
            return {"embedding": np.zeros((0, 128), np.float32), "win": np.zeros(0), "mistake": np.zeros(0)}
        planes = np.stack([encode_board(b) for b in boards]).astype(np.float32)
        rating = np.stack([encode_rating(r) for r in ratings]).astype(np.float32)
        emb, win, mistake = self.session.run(None, {"planes": planes, "rating": rating})
        sig = lambda x: 1 / (1 + np.exp(-x))  # noqa: E731
        return {"embedding": emb, "win": sig(win), "mistake": sig(mistake)}
