"""Train the position encoder, report honest validation metrics, export ONNX.

  python -m repcoach_ml.train data/ runs/enc-v1 --epochs 4 --channels 64 --blocks 6

Metrics (on games held out by game, never by position):
- mistake AUC of the network vs. a rating-only baseline: does the board add information?
- win head Brier score vs. predicting the average.
"""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from .encode import encode_rating
from .graph import GraphEncoder, graphs_from_planes
from .model import PositionEncoder


def run_model(model, planes: np.ndarray, rating: torch.Tensor, device: str = "cpu"):
    """Forward pass for either architecture from stored board planes."""
    if isinstance(model, GraphEncoder):
        nodes, adj, mask = (torch.from_numpy(x).to(device) for x in graphs_from_planes(planes))
        return model(nodes, adj, mask, rating.to(device))
    return model(torch.from_numpy(planes.astype(np.float32)).to(device), rating.to(device))


def load(data: Path, split: str) -> dict[str, np.ndarray]:
    shards = sorted(data.glob(f"{split}-*.npz"))
    if not shards:
        raise SystemExit(f"No {split} shards in {data}")
    parts = [np.load(s) for s in shards]
    return {k: np.concatenate([p[k] for p in parts]) for k in ("planes", "rating", "win", "mistake")}


def rating_features(r: np.ndarray) -> np.ndarray:
    return np.stack([encode_rating(x) for x in r]) if len(r) else np.zeros((0, 2), np.float32)


def auc(y: np.ndarray, s: np.ndarray) -> float:
    """ROC AUC via the rank-sum formula (no sklearn needed)."""
    y = y.astype(bool)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    # average ranks for ties
    _, inv, cnt = np.unique(s, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, weights=ranks)
    ranks = (sums / cnt)[inv]
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error: average gap between predicted and observed rates, by bin."""
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, bins - 1)
    err = 0.0
    for b in range(bins):
        m = idx == b
        if m.any():
            err += m.mean() * abs(p[m].mean() - y[m].mean())
    return float(err)


def rating_only_baseline(train: dict, val: dict) -> float:
    """Logistic regression on rating features alone, fitted by a few Newton steps."""
    X = np.c_[np.ones(len(train["rating"])), rating_features(train["rating"])]
    y = train["mistake"].astype(float)
    w = np.zeros(X.shape[1])
    for _ in range(25):
        p = 1 / (1 + np.exp(-X @ w))
        g = X.T @ (p - y)
        H = X.T @ (X * (p * (1 - p))[:, None]) + 1e-6 * np.eye(X.shape[1])
        w -= np.linalg.solve(H, g)
    Xv = np.c_[np.ones(len(val["rating"])), rating_features(val["rating"])]
    return auc(val["mistake"], Xv @ w)


def batches(d: dict, rf: np.ndarray, bs: int, shuffle: bool, rng: np.random.Generator):
    idx = rng.permutation(len(d["win"])) if shuffle else np.arange(len(d["win"]))
    for i in range(0, len(idx), bs):
        j = idx[i : i + bs]
        yield (
            d["planes"][j],
            torch.from_numpy(rf[j]),
            torch.from_numpy(d["win"][j]),
            torch.from_numpy(d["mistake"][j].astype(np.float32)),
        )


@torch.no_grad()
def evaluate(model: PositionEncoder, val: dict, rf: np.ndarray, bs: int) -> dict:
    model.eval()
    wins, mists = [], []
    for planes, r, _, _ in batches(val, rf, bs, False, np.random.default_rng(0)):
        _, w, m = run_model(model, planes, r)
        wins.append(torch.sigmoid(w).numpy())
        mists.append(torch.sigmoid(m).numpy())
    pw, pm = np.concatenate(wins), np.concatenate(mists)
    return {
        "mistake_auc": auc(val["mistake"], pm),
        "mistake_rate": float(val["mistake"].mean()),
        "mean_predicted_mistake": float(pm.mean()),
        "mistake_calibration_error": calibration_error(val["mistake"].astype(float), pm),
        "win_brier": float(np.mean((pw - val["win"]) ** 2)),
        "win_brier_baseline": float(np.mean((val["win"].mean() - val["win"]) ** 2)),
    }


def export_onnx(model: PositionEncoder, path: Path) -> None:
    """Export the CNN (the API's input format is board planes)."""
    model.eval()
    planes = torch.zeros(1, 18, 8, 8)
    rating = torch.zeros(1, 2)
    batch = torch.export.Dim("batch", min=1, max=4096)
    torch.onnx.export(
        model,
        (planes, rating),
        str(path),
        input_names=["planes", "rating"],
        output_names=["embedding", "win_logit", "mistake_logit"],
        dynamic_shapes={"planes": {0: batch}, "rating": {0: batch}},
        dynamo=True,
    )
    # Fold the weights into one self-contained file, which is easier to ship to the API server.
    import onnx

    m = onnx.load(str(path), load_external_data=True)
    data = path.with_name(path.name + ".data")
    onnx.save_model(m, str(path), save_as_external_data=False)
    if data.exists():
        data.unlink()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--batch-size", type=int, default=512)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--arch", choices=["cnn", "gnn"], default="cnn", help="CNN (exported for the API) or graph network (experiment)")
    ap.add_argument("--channels", type=int, default=64, help="CNN channels / GNN hidden size")
    ap.add_argument("--blocks", type=int, default=6, help="CNN residual blocks / GNN message-passing layers")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    torch.manual_seed(a.seed)
    rng = np.random.default_rng(a.seed)
    train, val = load(a.data, "train"), load(a.data, "val")
    rf_train, rf_val = rating_features(train["rating"]), rating_features(val["rating"])
    print(f"train {len(train['win']):,} positions · val {len(val['win']):,} · mistake rate {train['mistake'].mean():.3f}")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = (PositionEncoder(a.channels, a.blocks) if a.arch == "cnn" else GraphEncoder(a.channels, a.blocks)).to(device)
    print(f"{a.arch}: {sum(p.numel() for p in model.parameters()):,} parameters")
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
    steps = a.epochs * ((len(train["win"]) + a.batch_size - 1) // a.batch_size)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=a.lr, total_steps=max(1, steps))
    # No class re-weighting: the API compares players against these probabilities directly, so they
    # must be calibrated (a re-weighted loss inflates them). Calibration is checked in evaluate().
    bce_win = nn.BCEWithLogitsLoss()
    bce_mistake = nn.BCEWithLogitsLoss()

    history = []
    for epoch in range(a.epochs):
        model.train()
        t0, total = time.time(), 0.0
        for planes, r, win, mistake in batches(train, rf_train, a.batch_size, True, rng):
            win, mistake = win.to(device), mistake.to(device)
            _, w_logit, m_logit = run_model(model, planes, r, device)
            loss = bce_win(w_logit, win) + bce_mistake(m_logit, mistake)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            total += loss.item() * len(win)
        model.cpu()
        metrics = evaluate(model, val, rf_val, a.batch_size)
        model.to(device)
        metrics.update(epoch=epoch + 1, train_loss=total / len(train["win"]), seconds=round(time.time() - t0, 1))
        history.append(metrics)
        print(json.dumps(metrics))

    a.out.mkdir(parents=True, exist_ok=True)
    model.cpu()
    torch.save({"state_dict": model.state_dict(), "arch": a.arch, "channels": a.channels, "blocks": a.blocks}, a.out / "encoder.pt")
    baseline = rating_only_baseline(train, val)
    report = {"final": history[-1], "rating_only_mistake_auc": baseline, "history": history, "args": {k: str(v) for k, v in vars(a).items()}}
    (a.out / "metrics.json").write_text(json.dumps(report, indent=2))
    print(f"mistake AUC: {a.arch} {history[-1]['mistake_auc']:.3f} vs rating-only {baseline:.3f}")
    if a.arch == "cnn":
        export_onnx(model, a.out / "encoder.onnx")
        print(f"saved {a.out / 'encoder.onnx'}")
    else:
        print("graph model saved as encoder.pt (compare its metrics.json with the CNN's; the API uses the CNN)")


if __name__ == "__main__":
    main()
