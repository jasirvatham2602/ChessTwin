"""Move-prediction (policy) network: the base for a player's Chess twin.

Given a position and the mover's rating, the network predicts which move a human of that rating
plays (in the spirit of Maia). It has two outputs:

- `logits` (4096): one score per from-square x to-square, from the side to move's point of view
  (boards are mirrored for Black, as in `encode_board`). Promotions are treated as queen moves.
- `embedding` (128): a summary of the position. The API fine-tunes a player-specific linear layer on
  top of it (embedding -> 4096 logits) from that player's own moves: that layer is the "twin".

Build data:  python -m repcoach_ml.policy data   games.pgn.zst out/ --max-positions 1500000
Train:       python -m repcoach_ml.policy train  out/ runs/policy-v1 --epochs 3
"""

from __future__ import annotations

import argparse
import io
import json
import math
import random
import time
from pathlib import Path

import chess
import chess.pgn
import numpy as np

from .dataset import _open_text, pgn_texts
from .encode import encode_board

N_MOVES = 4096


def move_index(move: chess.Move, turn: bool) -> int:
    """from*64 + to, with squares mirrored when Black is to move (matching `encode_board`)."""
    f, t = move.from_square, move.to_square
    if turn == chess.BLACK:
        f, t = chess.square_mirror(f), chess.square_mirror(t)
    return f * 64 + t


def legal_indices(board: chess.Board) -> list[int]:
    return sorted({move_index(m, board.turn) for m in board.legal_moves})


def rating_planes(rating: float) -> np.ndarray:
    r = (float(rating) - 1500.0) / 400.0
    return np.array([r, r * r], dtype=np.float32)


# ------------------------------------------------------------------------------------------ data
def build(inputs: list[Path], out: Path, max_positions: int, per_game: int, val_fraction: float, seed: int, progress_every: int) -> dict:
    """Sample up to `per_game` positions from each rated standard game with both ratings."""
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    planes, ratings, moves, val = [], [], [], []
    games = 0
    t0 = time.time()
    for path in inputs:
        with _open_text(path) as fh:
            for text in pgn_texts(fh):
                game = chess.pgn.read_game(io.StringIO(text))
                if game is None:
                    continue
                h = game.headers
                if h.get("Variant", "Standard") != "Standard" or "Rated" not in h.get("Event", "Rated"):
                    continue
                try:
                    we, be = int(h["WhiteElo"]), int(h["BlackElo"])
                    base = int(h.get("TimeControl", "600+0").split("+")[0])
                except (KeyError, ValueError):
                    continue
                if base < 60:  # skip bullet faster than 1 minute: too noisy
                    continue
                nodes = list(game.mainline())
                if len(nodes) < 10:
                    continue
                games += 1
                is_val = rng.random() < val_fraction
                picks = rng.sample(range(len(nodes)), min(per_game, len(nodes)))
                board = game.board()
                for i, node in enumerate(nodes):
                    if i in picks:
                        planes.append(encode_board(board).astype(np.uint8))
                        ratings.append(we if board.turn == chess.WHITE else be)
                        moves.append(move_index(node.move, board.turn))
                        val.append(is_val)
                    board.push(node.move)
                if progress_every and games % progress_every == 0:
                    print(f"  {games:,} games, {len(moves):,} positions, {time.time() - t0:.0f}s", flush=True)
                if len(moves) >= max_positions:
                    break
        if len(moves) >= max_positions:
            break
    np.savez(
        out / "policy.npz",
        planes=np.stack(planes),
        rating=np.array(ratings, dtype=np.float32),
        move=np.array(moves, dtype=np.int16),
        val=np.array(val, dtype=bool),
    )
    meta = {"inputs": [str(p) for p in inputs], "games": games, "positions": len(moves), "val_positions": int(sum(val)), "per_game": per_game}
    (out / "meta.json").write_text(json.dumps(meta, indent=2))
    return meta


# ------------------------------------------------------------------------------------------ model
def make_model(channels: int = 48, blocks: int = 4, embed_dim: int = 128):
    import torch
    from torch import nn

    from .model import ResBlock

    class PolicyNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.stem = nn.Sequential(nn.Conv2d(18 + 2, channels, 3, padding=1), nn.BatchNorm2d(channels), nn.ReLU())
            self.blocks = nn.Sequential(*[ResBlock(channels) for _ in range(blocks)])
            # from-to head: channel = to-square, spatial position = from-square.
            self.policy = nn.Conv2d(channels, 64, 1)
            self.embed = nn.Sequential(nn.Linear(channels, embed_dim), nn.ReLU())

        def forward(self, planes: torch.Tensor, rating: torch.Tensor):
            b = planes.shape[0]
            r = rating.view(b, 2, 1, 1).expand(b, 2, 8, 8)
            x = self.blocks(self.stem(torch.cat([planes, r], dim=1)))
            # logits[from, to]: policy output is (b, to, rank, file) -> (b, from=rank*8+file, to)
            p = self.policy(x).view(b, 64, 64).transpose(1, 2).reshape(b, N_MOVES)
            e = self.embed(x.mean(dim=(2, 3)))
            return p, e

    return PolicyNet()


def train(data_dir: Path, out: Path, epochs: int, channels: int, blocks: int, batch: int, lr: float, seed: int) -> dict:
    import torch
    from torch import nn

    torch.manual_seed(seed)
    out.mkdir(parents=True, exist_ok=True)
    d = np.load(data_dir / "policy.npz")
    planes, rating, move, val = d["planes"], d["rating"], d["move"].astype(np.int64), d["val"]
    tr, va = np.nonzero(~val)[0], np.nonzero(val)[0]
    r2 = np.stack([rating_planes(r) for r in rating])
    model = make_model(channels, blocks)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    steps = epochs * math.ceil(len(tr) / batch)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=steps)
    loss_fn = nn.CrossEntropyLoss()
    history = []

    def evaluate() -> dict:
        model.eval()
        hits1 = hits3 = 0
        nll = 0.0
        with torch.no_grad():
            for i in range(0, len(va), 2048):
                idx = va[i : i + 2048]
                logits, _ = model(torch.from_numpy(planes[idx].astype(np.float32)), torch.from_numpy(r2[idx]))
                y = torch.from_numpy(move[idx])
                nll += float(loss_fn(logits, y)) * len(idx)
                top = logits.topk(3, dim=1).indices
                hits1 += int((top[:, 0] == y).sum())
                hits3 += int((top == y[:, None]).any(dim=1).sum())
        model.train()
        return {"top1": round(hits1 / len(va), 4), "top3": round(hits3 / len(va), 4), "nll": round(nll / len(va), 4)}

    t0 = time.time()
    for ep in range(epochs):
        rng = np.random.default_rng(seed + ep)
        order = rng.permutation(tr)
        for i in range(0, len(order), batch):
            idx = np.sort(order[i : i + batch])
            logits, _ = model(torch.from_numpy(planes[idx].astype(np.float32)), torch.from_numpy(r2[idx]))
            loss = loss_fn(logits, torch.from_numpy(move[idx]))
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
        m = {"epoch": ep + 1, **evaluate(), "minutes": round((time.time() - t0) / 60, 1)}
        history.append(m)
        print(json.dumps(m), flush=True)

    torch.save(model.state_dict(), out / "policy.pt")
    model.eval()
    torch.onnx.export(
        model,
        (torch.zeros(1, 18, 8, 8), torch.zeros(1, 2)),
        str(out / "policy.onnx"),
        input_names=["planes", "rating"],
        output_names=["logits", "embedding"],
        dynamic_axes={"planes": {0: "n"}, "rating": {0: "n"}, "logits": {0: "n"}, "embedding": {0: "n"}},
        opset_version=17,
        dynamo=False,
    )
    metrics = {"history": history, "final": history[-1], "train_positions": int(len(tr)), "val_positions": int(len(va)),
               "channels": channels, "blocks": blocks, "params": sum(p.numel() for p in model.parameters())}
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    return metrics


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("data")
    a.add_argument("inputs", nargs="+", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--max-positions", type=int, default=1_500_000)
    a.add_argument("--per-game", type=int, default=8)
    a.add_argument("--val-fraction", type=float, default=0.05)
    a.add_argument("--seed", type=int, default=0)
    a.add_argument("--progress-every", type=int, default=20_000)
    t = sub.add_parser("train")
    t.add_argument("data", type=Path)
    t.add_argument("out", type=Path)
    t.add_argument("--epochs", type=int, default=3)
    t.add_argument("--channels", type=int, default=48)
    t.add_argument("--blocks", type=int, default=4)
    t.add_argument("--batch", type=int, default=512)
    t.add_argument("--lr", type=float, default=2e-3)
    t.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    if args.cmd == "data":
        print(json.dumps(build(args.inputs, args.out, args.max_positions, args.per_game, args.val_fraction, args.seed, args.progress_every), indent=2))
    else:
        print(json.dumps(train(args.data, args.out, args.epochs, args.channels, args.blocks, args.batch, args.lr, args.seed)["final"], indent=2))


if __name__ == "__main__":
    main()
