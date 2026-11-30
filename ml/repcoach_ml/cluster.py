"""Group positions into types using the encoder's 128-number fingerprints.

  python -m repcoach_ml.cluster runs/enc-v1 data/ --k 24

Writes runs/enc-v1/clusters.json: the cluster centres plus, for each cluster, measurable traits
(phase, who is winning, material balance, check, pieces under attack, a king stuck in the centre,
locked centre pawns, open files, opposite-side kings), its mistake rate, a readable name built from
those traits, and a `group`: clusters with the same name form one position type. Names are a
starting point: check them against sample positions (`examples` in the file).
"""

import argparse
import json
from pathlib import Path

import chess
import numpy as np
import torch

from .encode import encode_rating
from .graph import board_from_planes
from .model import PositionEncoder
from .train import load

CENTER = (2, 3, 4, 5)  # c-f files


def kmeans(x: np.ndarray, k: int, iters: int = 50, seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """k-means with k-means++ seeding. Returns (centroids, labels)."""
    rng = np.random.default_rng(seed)
    centroids = [x[rng.integers(len(x))]]
    for _ in range(1, k):
        d = np.min(((x[:, None, :] - np.array(centroids)[None]) ** 2).sum(-1), axis=1)
        centroids.append(x[rng.choice(len(x), p=d / d.sum())])
    c = np.array(centroids)
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        labels = assign(x, c)
        new = np.array([x[labels == j].mean(0) if (labels == j).any() else c[j] for j in range(k)])
        if np.allclose(new, c):
            break
        c = new
    return c, labels


def assign(x: np.ndarray, centroids: np.ndarray) -> np.ndarray:
    return ((x[:, None, :] - centroids[None]) ** 2).sum(-1).argmin(1)


_VALUE = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def _material(board: chess.Board, color: bool) -> int:
    return sum(_VALUE[p.piece_type] for p in board.piece_map().values() if p.color == color)


def _hanging(board: chess.Board, color: bool) -> int:
    """Pieces of `color` that are attacked and either undefended or attacked by something cheaper."""
    n = 0
    for sq, p in board.piece_map().items():
        if p.color != color or p.piece_type in (chess.KING, chess.PAWN):
            continue
        attackers = board.attackers(not color, sq)
        if not attackers:
            continue
        cheapest = min(_VALUE[board.piece_type_at(a)] or 100 for a in attackers)
        if not board.attackers(color, sq) or cheapest < _VALUE[p.piece_type]:
            n += 1
    return n


def traits(board: chess.Board) -> dict:
    """Measurable traits, from the side to move's point of view (boards from planes have White to move)."""
    us = board.turn
    pieces = len(board.piece_map()) - 2
    queens = bool(board.pieces(chess.QUEEN, chess.WHITE) or board.pieces(chess.QUEEN, chess.BLACK))
    locked = sum(
        1
        for sq in board.pieces(chess.PAWN, chess.WHITE)
        if chess.square_file(sq) in CENTER and sq + 8 < 64 and board.piece_at(sq + 8) == chess.Piece(chess.PAWN, chess.BLACK)
    )
    pawn_files = {chess.square_file(s) for s in board.pieces(chess.PAWN, chess.WHITE) | board.pieces(chess.PAWN, chess.BLACK)}
    wk, bk = board.king(chess.WHITE), board.king(chess.BLACK)
    opposite = wk is not None and bk is not None and abs(chess.square_file(wk) - chess.square_file(bk)) >= 4
    k = board.king(us)
    # King on the d/e file that can no longer castle, with queens still on.
    king_center = bool(queens and k is not None and chess.square_file(k) in (3, 4) and not board.has_castling_rights(us))
    return {
        "pieces": pieces,
        "queens_on": queens,
        "locked_center": locked,
        "open_files": 8 - len(pawn_files),
        "opposite_kings": opposite,
        "material_diff": _material(board, us) - _material(board, not us),
        "in_check": board.is_check(),
        "hanging": min(_hanging(board, us), 3),
        "king_in_center": king_center,
        "legal_moves": board.legal_moves.count(),
    }


def name_cluster(t: dict) -> str:
    """A readable name from a cluster's average traits. `win` (the mover's win chance, 0-1) is optional."""
    if t["pieces"] <= 10:
        base = "Endgame"
    elif t["pieces"] <= 20:
        base = "Middlegame" if t["queens_on"] > 0.5 else "Queenless middlegame"
    elif t["pieces"] >= 27 and t["open_files"] < 0.5:
        base = "Opening"
    else:
        base = "Early middlegame"
    # How hard the type is for players in general, when its mistake rate is far from the average.
    rate, overall = t.get("mistake_rate"), t.get("overall_mistake_rate")
    if rate is not None and overall:
        if rate >= 1.6 * overall:
            base = "Sharp " + base[0].lower() + base[1:]
        elif rate <= 0.4 * overall and t.get("win", 0.5) > 0.15 and t.get("win", 0.5) < 0.85:
            base = "Quiet " + base[0].lower() + base[1:]
    q: list[str] = []
    win = t.get("win")
    if win is not None and win >= 0.85:
        q.append("clearly winning")
    elif win is not None and win <= 0.15:
        q.append("clearly losing")
    elif t.get("material_diff", 0) >= 1.5:
        q.append("material up")
    elif t.get("material_diff", 0) <= -1.5:
        q.append("material down")
    if t.get("in_check", 0) >= 0.5:
        q.append("in check")
    elif t.get("hanging", 0) >= 0.25:
        q.append("pieces under attack")
    if t.get("king_in_center", 0) >= 0.6 and base != "Endgame":
        q.append("king stuck in the center")
    if t["locked_center"] >= 1.5:
        q.append("closed center")
    elif t["open_files"] >= 2:
        q.append("open files")
    if t["opposite_kings"] > 0.5 and t["queens_on"] > 0.5:
        q.append("kings on opposite wings")
    if win is not None and 0.35 <= win <= 0.65 and len(q) == 0:
        q.append("balanced")
    return base + (", " + ", ".join(q[:2]) if q else "")


@torch.no_grad()
def embed(model: PositionEncoder, planes: np.ndarray, ratings: np.ndarray, bs: int = 1024) -> np.ndarray:
    model.eval()
    out = []
    rf = np.stack([encode_rating(r) for r in ratings])
    for i in range(0, len(planes), bs):
        e, _, _ = model(torch.from_numpy(planes[i : i + bs].astype(np.float32)), torch.from_numpy(rf[i : i + bs]))
        out.append(e.numpy())
    return np.concatenate(out)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path, help="training run folder containing encoder.pt (CNN)")
    ap.add_argument("data", type=Path)
    ap.add_argument("--k", type=int, default=24)
    ap.add_argument("--max-positions", type=int, default=200_000)
    a = ap.parse_args()

    ckpt = torch.load(a.run / "encoder.pt")
    if ckpt.get("arch", "cnn") != "cnn":
        raise SystemExit("Clustering uses the CNN encoder (the one the API runs).")
    model = PositionEncoder(ckpt["channels"], ckpt["blocks"])
    model.load_state_dict(ckpt["state_dict"])
    d = load(a.data, "train")
    n = min(a.max_positions, len(d["win"]))
    idx = np.random.default_rng(0).permutation(len(d["win"]))[:n]
    planes, ratings, mistakes, wins = d["planes"][idx], d["rating"][idx], d["mistake"][idx], d["win"][idx]
    emb = embed(model, planes, ratings)
    centroids, labels = kmeans(emb, a.k)

    overall = float(mistakes.mean())
    clusters = []
    for j in range(a.k):
        members = np.nonzero(labels == j)[0]
        if not len(members):
            continue
        sample = members[:400]
        ts = [traits(board_from_planes(planes[i])) for i in sample]
        t = {key: float(np.mean([x[key] for x in ts])) for key in ts[0]}
        t["win"] = float(wins[members].mean())
        t["mistake_rate"] = float(mistakes[members].mean())
        t["overall_mistake_rate"] = overall
        clusters.append(
            {
                "id": j,
                "name": name_cluster(t),
                "size": int(len(members)),
                "mistake_rate": t["mistake_rate"],
                "traits": t,
                "examples": [board_from_planes(planes[i]).fen() for i in members[:5]],
            }
        )
    # Clusters that get the same name are one position type to the user: "group" is the id of the
    # largest cluster with that name, and the API stores and reports groups.
    first: dict[str, int] = {}
    for c in sorted(clusters, key=lambda c: -c["size"]):
        c["group"] = first.setdefault(c["name"], c["id"])
    out = {"k": a.k, "positions": int(n), "centroids": centroids.round(5).tolist(), "clusters": clusters}
    (a.run / "clusters.json").write_text(json.dumps(out))
    by_group: dict[int, list[dict]] = {}
    for c in clusters:
        by_group.setdefault(c["group"], []).append(c)
    print(f"{len(by_group)} position types from {len(clusters)} clusters (overall mistake rate {100 * overall:.1f}%)")
    for g, cs in sorted(by_group.items(), key=lambda kv: -sum(c["size"] for c in kv[1])):
        size = sum(c["size"] for c in cs)
        rate = sum(c["mistake_rate"] * c["size"] for c in cs) / size
        print(f"{g:3} {size:7,}  mistakes {100 * rate:4.1f}%  {cs[0]['name']}  ({len(cs)} cluster{'s' if len(cs) > 1 else ''})")
    print(f"saved {a.run / 'clusters.json'}")


if __name__ == "__main__":
    main()
