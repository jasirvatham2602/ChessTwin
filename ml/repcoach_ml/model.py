"""The position encoder: a small residual CNN with two heads.

- embedding (128-d): the position fingerprint used to cluster positions into types;
- win head: the mover's win probability (teaches the network what positions mean);
- mistake head: P(a player of this rating makes a ≥10-point mistake here). This is the
  rating-conditioned baseline the insight engine compares each player against.
"""

import torch
from torch import nn

from .encode import PLANES


class ResBlock(nn.Module):
    def __init__(self, ch: int):
        super().__init__()
        self.c1 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b1 = nn.BatchNorm2d(ch)
        self.c2 = nn.Conv2d(ch, ch, 3, padding=1, bias=False)
        self.b2 = nn.BatchNorm2d(ch)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        y = torch.relu(self.b1(self.c1(x)))
        y = self.b2(self.c2(y))
        return torch.relu(x + y)


class PositionEncoder(nn.Module):
    def __init__(self, channels: int = 64, blocks: int = 6, embed_dim: int = 128):
        super().__init__()
        self.stem = nn.Sequential(nn.Conv2d(PLANES, channels, 3, padding=1, bias=False), nn.BatchNorm2d(channels), nn.ReLU())
        self.tower = nn.Sequential(*[ResBlock(channels) for _ in range(blocks)])
        self.embed = nn.Sequential(nn.Flatten(), nn.Linear(channels * 64, embed_dim), nn.ReLU())
        self.win_head = nn.Linear(embed_dim, 1)
        self.mistake_head = nn.Sequential(nn.Linear(embed_dim + 2, 64), nn.ReLU(), nn.Linear(64, 1))

    def forward(self, planes: torch.Tensor, rating: torch.Tensor):
        """planes: (N, 18, 8, 8) float; rating: (N, 2) encoded. Returns (embedding, win_logit, mistake_logit)."""
        e = self.embed(self.tower(self.stem(planes)))
        win = self.win_head(e).squeeze(-1)
        mistake = self.mistake_head(torch.cat([e, rating], dim=-1)).squeeze(-1)
        return e, win, mistake
