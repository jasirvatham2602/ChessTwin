# How it works

Back to the [README](../README.md).

## Chess twin

1. **Base network.** A policy network (64 channels × 6 residual blocks) trained on 1.5M positions from 187,500 Lichess games predicts the move a human of a given rating plays. On positions from games it never saw, it gets the exact move 37.7% of the time and has it in its top three 63.2% of the time.
2. **Personal layer.** One weight per move trait (captures, checks, retreats, which piece moves in which phase…) is fine-tuned on your moves on top of the network's scores.
3. **Opening memory.** It remembers the moves you chose in positions you've reached before.
4. **Blunder check.** The network can't calculate, so it overrates moves that simply hang material: for one 2386-rated player it put 13% of its probability on them, while the player makes one in under 1% of moves. A short capture search (`app/services/blunder.py`) finds those moves, and each twin learns from held-out games how often its player really gives material away, then scales them to match.
5. **Engine check.** The capture search can't see a queen lost to a fork, a pin or a mating threat, and sampling from the network's long tail of unlikely moves adds more of those. So before the twin plays, Stockfish (30,000 nodes, about a quarter of a second) scores its likely candidate moves in win-chance points (`app/services/twin_check.py`). Each candidate is weighted by how often the player makes a move that costs that much: under 10 points, a 10–25 point mistake, a 25+ point blunder, or an unchecked unlikely move. The weights are learned per player on 300 held-out positions, so a player who blunders more keeps a twin that blunders more. Without Stockfish, the twin plays as before.
6. **Honest check.** Your newest 15% of games are held out to measure how often the twin predicts your actual move, compared with the generic network.

**Playing other twins.** Every player you have imported can have a twin (`GET /players/-/twins` lists them). On the twin page, pick whose twin to play; in **Opponent prep**, "Spar against X's twin" opens a game against your next opponent's style, and "Watch your twin play theirs" plays the two twins against each other.

On real Lichess players (from the same month's database):

| Player | Moves | Generic network | Chess twin |
| --- | --- | --- | --- |
| 2386-rated, 504 games | 25,256 | 23.4% | **29.3%** |
| 2054-rated, 412 games | 15,030 | 36.3% | **39.7%** |

**What the engine check changed**, on two real players' held-out games (300 positions each, analysed with Stockfish; "blunder" means losing 25 or more win-chance points). Each figure is the share of moves that fall into that band:

| | Chess.com, about 1700 | Lichess, about 1900 |
| --- | --- | --- |
| Player's own blunders | 3.3% | 3.3% |
| Twin before the engine check | 9.1% | 6.7% |
| Twin with the engine check | **3.7%** | **2.7%** |
| Player's own mistakes (10–25 points) | 5.7% | 7.7% |
| Twin before / with the check | 10.6% / **4.9%** | 11.8% / **6.4%** |
| Exact move predicted, before / with | 42.3% / **47.0%** | 45.0% / 45.0% |
| Average probability given to the move played, before / with | 14.1% / **16.1%** | 15.1% / **16.1%** |

The check's weights were learned on half of the positions and measured on the other half. Before it, the twin blundered two to three times as often as the player; with it, about as often. Two players is a first result, not an average.

An earlier design fine-tuned a 0.5M-parameter layer on the network's position embedding. It gained only about 1 point on these players, so it was replaced by the design above (see `services/api/app/services/twin.py`).

## Rating-peer model

Trained on 1.5 million positions from about 100,000 Lichess games with engine analysis.

| Held-out check (77,000 positions from games it never saw) | Result |
|---|---|
| Mistake prediction AUC (0.5 = guessing) | **0.749** (rating alone: 0.547) |
| Calibration error of the mistake probabilities | **0.5 points** |
| Win-chance Brier score | **0.022** (predicting the average: 0.085) |

## How the analysis works

- **Results vs. expectation:** each game's expected score comes from the Elo formula and both ratings. `delta_pct` is the average of (actual − expected) in percentage points.
- **Move quality:** the drop in win probability caused by each move, using Lichess's eval-to-win% curve. Only games with engine evals count (from Lichess or the Stockfish worker).
- **Position types:** for each move the player made, the position is labelled by pawn structure (closed / semi-open / open / opposite-side castling), tension (forcing moves available), game phase, and time pressure (under 10% of the starting clock).
- **The statistical gate** (`app/services/insights.py`):
  - each group is compared with the player's other moves *within matching strata* (structure within the same phase, and the reverse), so one finding isn't another in disguise;
  - 95% ranges come from a bootstrap that resamples whole games, because moves in one game are correlated;
  - a Benjamini–Hochberg correction across all comparisons controls false discoveries;
  - minimums: 20 games, 80 moves and a 0.75-point effect;
  - apparent strengths are re-tested with the flagged weaknesses left out, so "good in open positions" can't just mean "bad in closed ones".
- **Rating peers (with the model):** for each of the player's moves the encoder predicts the chance that a player of their rating makes a mistake (≥10 points) in that exact position. Actual vs. expected mistake rate, per kind of position, goes through the same bootstrap and false-discovery gate. When it's available it overrides self-comparison findings it doesn't confirm.
- **Held-out check:** findings are recomputed from the player's older 80% of games and re-measured on the newest 20%, which that analysis never saw. The Profile shows how many hold up.
- **Coach:** the LLM only sees tool results (insight cards, stats, example games). Every number in its answer is checked against those results; an answer with an unmatched number is sent back for a rewrite and flagged if it still fails.

## Evaluation

Each part has a measurable check:

| Check | How | Result |
| --- | --- | --- |
| Findings predict newer games, better than a baseline | `services/api/scripts/holdout_benchmark.py`: 20 real players from the Lichess database, findings from each player's older 80% of games re-measured on their newest 20% | Findings that passed the statistical checks held up **85.5%** of the time (53 of 62; 95% range 75–92%). Raw differences with no checks: **69.8%** (118 of 169; 62–76%). Chance: 50%. |
| Coach answers are correct and grounded | `python -m app.cli coach-eval <player>`: about 50 questions per player built from their own statistics (overall, colors, time controls, openings, variations, false premises, thin data, never-played openings, weak spots, kinds of positions, repertoire, style, example games, off-topic), graded on the right numbers, honesty about thin data, and no unchecked numbers | Offline coach: 287 of 288 (99.7%) on 8 players it wasn't tuned on. These questions follow templates the offline coach's keyword matching handles well; free-form questions are what the AI coach is for. **AI coach: run it with your key** (plan: 90%+) |
| Import speed, no duplicates, totals match Lichess | `python -m app.cli bench-import <lichess user>` (needs lichess.org) | Run locally |
| Accuracy matches Lichess | `python -m app.cli accuracy-check <lichess user>`: accuracy computed from Lichess's own evals with this app's win-chance curve, against the accuracy Lichess reports | Run locally (plan: within a few points) |

To rerun the held-out benchmark from `services/api` (needs `pip install zstandard` and a monthly file from [database.lichess.org](https://database.lichess.org); a partial download works):

```bash
python scripts/holdout_benchmark.py lichess_db_standard_rated_2026-10.pgn.zst --players 60 --min-games 80
```

## Known limitations

- Without the trained model, comparisons are against the player's own other moves. Win-chance loss is naturally larger in level positions, so "opening phase" often shows up as a weakness; the peer model corrects this.
- The bundled model is a first version: a mid-size network (576k parameters, 4 epochs on CPU) trained on one month's slice of Lichess games. A larger network on more data would do better; [ml/README.md](../ml/README.md) has the commands.
- Learned position types are named automatically from each cluster's average traits (phase, who is winning, material, pieces under attack, structure) and its overall mistake rate. A cluster can still mix positions, so a few example positions may not match the name.
- The graph-network variant is built and tested but has not been trained on real data yet; the API uses the CNN.
- The demo player is synthetic: its "vs. players at your rating" results show many strengths because the fake games contain few mistakes outside the planted weaknesses.
- Imports run as FastAPI background tasks (fine for one server process; a job queue is the next step for scale).
- Schema changes are Alembic migrations, applied automatically on startup. After changing `app/models.py`, run `alembic revision --autogenerate -m "what changed"` in `services/api` (a test fails if you forget). A database made by a version from before migrations existed must be deleted once.
- The bundled demo player is synthetic, with planted patterns that the tests check for.
