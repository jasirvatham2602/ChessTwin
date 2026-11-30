# Position encoder (Phase 4)

A small residual CNN that looks at a position (from the side to move) plus a player's rating and predicts:

- **mistake head:** the chance that a player of that rating makes a mistake (drops ≥ 10 win-chance points) here. The API uses this as the "players at your rating" baseline;
- **win head:** the side to move's win probability, which teaches the network what positions mean;
- **embedding:** a 128-number fingerprint of the position, for clustering positions into types later.

## Pipeline

```bash
cd ml
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r requirements.txt
pytest -q                                   # 10 tests, under a minute

# 1. Data: one month of rated Lichess games (several GB, .pgn.zst) from https://database.lichess.org
#    Only games with [%eval] comments are used (roughly 6–10% of games).
python -m repcoach_ml.dataset lichess_db_standard_rated_2026-10.pgn.zst data/ --max-positions 2000000

# 2. Train (CPU works for a first model; a GPU is much faster)
python -m repcoach_ml.train data/ runs/enc-v1 --epochs 4 --channels 64 --blocks 6

# 3. Optional: the graph-network comparison (same data, same metrics; slower, as graphs are built in Python)
python -m repcoach_ml.train data/ runs/gnn-v1 --arch gnn --epochs 4 --channels 96 --blocks 4

# 4. Learned position types: cluster the CNN's fingerprints and name each cluster from measurable traits
python -m repcoach_ml.cluster runs/enc-v1 data/ --k 24      # writes runs/enc-v1/clusters.json

# 5. Use them in the API
CHESSAPP_ENCODER_PATH=$PWD/runs/enc-v1/encoder.onnx
CHESSAPP_CLUSTERS_PATH=$PWD/runs/enc-v1/clusters.json
```

With both set, the Profile gains "vs. players at your rating" findings and a "learned position type" breakdown.
Check the cluster names against the example positions in `clusters.json` before showing them to users.

`runs/enc-v1/metrics.json` reports, on games held out by game:

- mistake AUC of the network vs. a rating-only baseline (does the board add information?);
- calibration error of the mistake probabilities. This must be low, because the API compares players against these numbers directly. The loss is deliberately unweighted for this reason;
- win-head Brier score vs. predicting the average.

## Status: first real model (enc-v1)

Trained in November 2026 and shipped with the API in `services/api/models/enc-v1/`; the PyTorch checkpoint is in `ml/models/enc-v1/`.

- **Data:** the first 1 GB of `lichess_db_standard_rated_2026-10.pgn.zst`: 1,000,000 games read, 100,294 with engine evals, 1.5M positions (25% of each game's positions after the first 8 plies), 77k of them held out by game.
- **Model:** CNN, 48 channels × 4 residual blocks (576k parameters), 4 epochs on 2 CPU cores (~40 minutes).

```bash
python -m repcoach_ml.dataset part.pgn.zst data/ --max-positions 1500000   # a partial download works
python -m repcoach_ml.train data/ runs/enc-v1 --epochs 4 --channels 48 --blocks 4
python -m repcoach_ml.cluster runs/enc-v1 data/ --k 24
```

| Held-out metric | Epoch 1 | Epoch 4 |
|---|---|---|
| Mistake AUC (rating alone: 0.547) | 0.706 | **0.749** |
| Mistake calibration error | 1.9 pts | **0.5 pts** |
| Win Brier (predicting the average: 0.085) | 0.035 | **0.022** |

The board adds a lot beyond rating: rating alone barely beats guessing at who will blunder, while the network ranks positions well and its probabilities match observed rates closely, which is what the API needs to compare players against them.

**Learned position types:** k-means (k = 24) on the fingerprints gives clusters whose mistake rates range from 0.1% to 27%. Each is named from its average traits: phase, who is winning (engine eval), material balance, check, pieces under attack, a king stuck in the center, structure. Clusters far from the overall mistake rate (12.6%) are marked "Sharp" or "Quiet", and clusters with the same name are merged into one type (the `group` field), giving 17 types. Examples: "Sharp early middlegame, pieces under attack" (26.6% of moves are mistakes), "Quiet opening, balanced" (3.6%), "Middlegame, clearly losing, open files" (2.2%; when the game is decided, little win chance is left to lose). A cluster can mix positions, so check `examples` in `clusters.json` before relying on a name.

**Next steps:** a bigger network (64 × 6 or more) and several months of data on a GPU; train the graph network on the same data and compare (it is built and tested, but slower in pure PyTorch); per-time-control models.

On the synthetic demo data (a smoke test only): CNN mistake AUC 0.76, graph network 0.77, rating alone 0.54.

## Move-prediction network (Chess twin)

`repcoach_ml/policy.py` trains a policy network: given a position and the mover's rating, the probability of every move a human of that rating would choose (the idea behind Maia). It powers the app's **Chess twin**.

- **Input:** the 18 board planes (side to move) plus 2 rating planes.
- **Outputs:** `logits`, 4,096 numbers (from-square × to-square, mirrored for Black; promotions count as queen moves), and `embedding`, a 128-number summary of the position.
- **Architecture:** a ResNet trunk, a 1×1-convolution from-to policy head, and a pooled embedding.

```bash
python -m repcoach_ml.policy data part.pgn.zst policy-data/ --max-positions 1500000   # 8 positions per game
python -m repcoach_ml.policy train policy-data/ runs/policy-v2 --epochs 3 --channels 64 --blocks 6
```

| Network | Parameters | Training (2 CPU cores) | Exact move (held out) | In top 3 |
| --- | --- | --- | --- | --- |
| policy-v1: 48 × 4 | 185k | 38 min | 34.5% | 59.1% |
| **policy-v2: 64 × 6** (shipped) | 468k | 78 min | **37.7%** | **63.2%** |

For comparison, Maia (the research model built for this task) reaches about 50%, after training on hundreds of millions of positions on GPUs. More data and a bigger network are the obvious next step.

**Personal fine-tuning happens in the API**, not here, in `services/api/app/services/twin.py`. It needs no PyTorch and takes seconds on a laptop. The network stays frozen, and two things are learned per player:

1. **A personal layer:** 28 weights, one per move trait (checks, captures, retreats, which piece moves in which phase…), added to the network's move scores and trained with numpy and Adam.
2. **An opening memory:** the moves the player chose in positions they've reached before.

The player's newest 15% of games are held out for an honest score. An earlier version fine-tuned a 0.5M-number layer on the embedding instead; on real players it gained only about 1 point, so it was replaced.
