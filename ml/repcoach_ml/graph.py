"""Graph-network variant of the encoder (the plan's comparison experiment).

A position becomes a graph: pieces are nodes, and directed edges say which piece attacks or
defends which. Message passing lets each piece "see" what it threatens and what protects it,
which a CNN has to infer from local patterns. Written in plain PyTorch (dense adjacency over at
most 32 pieces), so no extra graph library is needed.

The graph is rebuilt from the stored board planes, so the same dataset shards serve both models.
"""

import chess
import numpy as np
import torch
from torch import nn

MAX_PIECES = 32
NODE_FEATS = 12 + 64 + 2  # piece type × side, square one-hot, (is_pinned, attacked_count/8)
RELATIONS = 2  # 0: attacks an enemy piece, 1: defends an own piece
_ORDER = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN, chess.KING)


def board_from_planes(planes: np.ndarray) -> chess.Board:
    """Rebuild the (side-to-move = White) board from encode_board's planes."""
    b = chess.Board(None)
    for i, pt in enumerate(_ORDER):
        for color, offset in ((chess.WHITE, 0), (chess.BLACK, 6)):
            rows, cols = np.nonzero(planes[offset + i])
            for r, c in zip(rows, cols, strict=True):
                b.set_piece_at(r * 8 + c, chess.Piece(pt, color))
    b.turn = chess.WHITE
    rights = ""
    if planes[12].any():
        rights += "K"
    if planes[13].any():
        rights += "Q"
    if planes[14].any():
        rights += "k"
    if planes[15].any():
        rights += "q"
    b.set_castling_fen(rights or "-")
    return b


def encode_graph(board: chess.Board) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(nodes (32, F), adjacency (2, 32, 32), mask (32,)) for a board with the side to move as White."""
    nodes = np.zeros((MAX_PIECES, NODE_FEATS), dtype=np.float32)
    adj = np.zeros((RELATIONS, MAX_PIECES, MAX_PIECES), dtype=np.float32)
    mask = np.zeros(MAX_PIECES, dtype=np.float32)
    squares = sorted(board.piece_map())[:MAX_PIECES]
    index = {sq: i for i, sq in enumerate(squares)}
    for i, sq in enumerate(squares):
        p = board.piece_at(sq)
        nodes[i, _ORDER.index(p.piece_type) + (0 if p.color == chess.WHITE else 6)] = 1
        nodes[i, 12 + sq] = 1
        nodes[i, 76] = float(board.is_pinned(p.color, sq))
        nodes[i, 77] = len(board.attackers(not p.color, sq)) / 8
        mask[i] = 1
        for target in board.attacks(sq):
            j = index.get(target)
            if j is None:
                continue
            same = board.piece_at(target).color == p.color
            adj[1 if same else 0, j, i] = 1  # message flows from attacker i to target j
    return nodes, adj, mask


class GraphLayer(nn.Module):
    def __init__(self, dim: int):
        super().__init__()
        self.self_lin = nn.Linear(dim, dim)
        self.rel_lin = nn.ModuleList([nn.Linear(dim, dim, bias=False) for _ in range(RELATIONS)])
        self.norm = nn.LayerNorm(dim)

    def forward(self, h: torch.Tensor, adj: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        out = self.self_lin(h)
        for r, lin in enumerate(self.rel_lin):
            a = adj[:, r]
            deg = a.sum(-1, keepdim=True).clamp(min=1)
            out = out + (a @ lin(h)) / deg
        return self.norm(torch.relu(out) + h) * mask.unsqueeze(-1)


class GraphEncoder(nn.Module):
    """Same outputs as PositionEncoder: (embedding, win_logit, mistake_logit)."""

    def __init__(self, dim: int = 96, layers: int = 4, embed_dim: int = 128):
        super().__init__()
        self.inp = nn.Linear(NODE_FEATS, dim)
        self.layers = nn.ModuleList([GraphLayer(dim) for _ in range(layers)])
        self.embed = nn.Sequential(nn.Linear(2 * dim, embed_dim), nn.ReLU())
        self.win_head = nn.Linear(embed_dim, 1)
        self.mistake_head = nn.Sequential(nn.Linear(embed_dim + 2, 64), nn.ReLU(), nn.Linear(64, 1))

    def forward(self, nodes: torch.Tensor, adj: torch.Tensor, mask: torch.Tensor, rating: torch.Tensor):
        h = torch.relu(self.inp(nodes)) * mask.unsqueeze(-1)
        for layer in self.layers:
            h = layer(h, adj, mask)
        n = mask.sum(-1, keepdim=True).clamp(min=1)
        mean = h.sum(1) / n
        mx = (h + (mask.unsqueeze(-1) - 1) * 1e4).max(1).values
        e = self.embed(torch.cat([mean, mx], -1))
        return e, self.win_head(e).squeeze(-1), self.mistake_head(torch.cat([e, rating], -1)).squeeze(-1)


def graphs_from_planes(planes: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    out = [encode_graph(board_from_planes(p)) for p in planes]
    return np.stack([o[0] for o in out]), np.stack([o[1] for o in out]), np.stack([o[2] for o in out])
