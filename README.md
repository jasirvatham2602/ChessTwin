# Repertoire Coach

Analyzes anyone's games from Lichess, Chess.com or a PGN file: what they play, how they score against what their ratings predict, which kinds of positions they handle well or badly compared with players at their rating, and a coach chat that answers questions from that evidence.

Portfolio project. Web, iOS and Android from one Expo codebase; Python backend.

## What's built

| Area | Features |
| --- | --- |
| Import | Lichess (with its evals), Chess.com (monthly archives), or pasted PGN; incremental refresh; demo data that works offline |
| Engine | Stockfish worker fills in evals for games without analysis (all Chess.com games, unanalyzed Lichess games) |
| Openings naming | One position-based naming scheme for every source, from the public-domain Lichess opening list |
| Overview | Results vs. Elo expectation overall, by color and by time control, with 95% ranges |
| Openings | Every opening family or variation: score vs. expected, confidence label, eval when leaving the opening |
| Tree | Opening tree on a board, keyed by position (transpositions merged), with results for every move |
| Games | Filterable list; game review with board, win-probability graph, flagged mistakes, clocks, keyboard navigation |
| Profile | Strengths and weaknesses by pawn structure, phase, tension, time pressure and learned position type, each with the positions behind it; compared with players at the same rating when the model is loaded; a held-out check of whether findings hold up in newer games |
| Study | A plan built from the verified findings: openings to keep, openings to review (with the line where results drop most), kinds of positions to train; drills from your own costliest moves, solved on the board, with spaced repetition (missed positions come back first; solved ones after 1, 3, 7, 21, 60 days) |
| Repertoire check | Learns your usual opening moves from your older games, then checks your latest games against them: where you left your own line (with your earlier score for the usual move vs. others), where opponents surprised you, and where your line ran out |
| Prepare | Opponent preparation: what they play against your color, your record in those openings, the expected line until your games and theirs diverge, and their weakest kinds of positions |
| Accounts (optional) | Username and password or Google sign-in, with an optional invite code; private players, drills, twins and saved coach chats per account; recovery codes instead of email |
| Privacy | No email addresses; one-tap deletion of a player's stored data; in-app privacy policy; consent before anything goes to OpenAI |
| Coach | Chat grounded in the verified findings; cites games; offline mode without an API key, OpenAI tool-calling with a key; can describe your playing style and suggest openings |
| Chess twin | A neural network fine-tuned on your own moves: play against it ("like you" or "your best version"), see what you'd likely play in any position, your signature moves, and how often it predicts your moves in games it never saw. Play anyone else's twin too (spar against your next opponent), watch your twin play theirs, and copy any game as PGN |
| Style report | Your style in words (AI-written with every number checked, or written offline): openings, pawn structures, sharpness, castling, endgames; plus an improvement plan: new openings that lean into tested strengths, and openings, structures and endgames to practise for weak spots |
| Habit or slip? | In game review, the twin tells whether a costly move is typical of you (a habit worth studying) or out of character (a lapse in focus or time) |
| Opening battle forecast | In opponent prep, your twin plays your opponent's twin through the opening 240 times: the openings you're most likely to reach, with your record in each |
| Design | Sidebar layout on wide screens and bottom tabs on phones; every result explained in a plain sentence; time-range filter; results-over-time chart |

## Layout

| Path | What |
| --- | --- |
| `services/api` | FastAPI backend: import, processing, statistics, insight engine, chat |
| `apps/mobile` | Expo app (Expo Router) for web, iOS and Android |
| `ml/` | Neural networks: position encoder (mistake model, position types) and the move-prediction network behind the Chess twin; dataset builders, training, ONNX export (see `ml/README.md`) |
| `docker-compose.yml` | Postgres (with pgvector) + API, for local runs |
| `render.yaml` | One-click deployment: API (Docker, with Stockfish), Postgres, web app |
| `deploy/huggingface` | The web app and API as one Hugging Face Docker Space, with database backups (see `docs/HUGGINGFACE.md`) |
| `deploy/appservice` | The web app and API as one container on Azure App Service, built by GitHub, with accounts and backups (see `docs/APPSERVICE.md`) |
| `deploy/azure` | The web app and API on one Azure virtual machine, with HTTPS, a shared password and backups (see `docs/AZURE.md`) |
| `docs/` | `RELEASE.md` (deploy and app store steps), `PRIVACY.md` |
| `.github/workflows/ci.yml` | API, ML and app checks on every push (also in `docs/github-ci.yml`) |

## Run it

### 1. Backend (needs Python 3.11+)

macOS's built-in `python3` is 3.9 and won't work. [uv](https://docs.astral.sh/uv/) installs the right Python for you:

```bash
brew install uv
cd services/api
uv venv --python 3.12
source .venv/bin/activate
uv pip install -r requirements-dev.txt
pytest -q
uvicorn app.main:app --reload --host 0.0.0.0
```

`pytest -q` should report all tests passing (a few that need the optional model runtime are skipped until you install `requirements-encoder.txt`). The API docs are at http://localhost:8000/docs.

Command-line equivalents:

```bash
python -m app.cli lichess YOUR_USERNAME --max 500
python -m app.cli chesscom YOUR_USERNAME --max 500
python -m app.cli pgn my_games.pgn "Your Name"
python -m app.cli analyze chesscom:YOUR_USERNAME --games 200     # Stockfish
python -m app.cli validate YOUR_USERNAME                         # do findings hold up in newer games?
```

For engine analysis, install Stockfish. `brew install stockfish` works where Homebrew has a build for your macOS version; otherwise download it from [stockfishchess.org](https://stockfishchess.org/download/) (macOS → Apple Silicon) and:

```bash
cd ~/Downloads && mkdir -p sf && tar -xzf stockfish-macos-universal.tar.gz -C sf
mkdir -p ~/bin && cp "$(find sf -type f -name 'stockfish*' ! -name '*.*' | head -1)" ~/bin/stockfish
chmod +x ~/bin/stockfish && xattr -d com.apple.quarantine ~/bin/stockfish 2>/dev/null
echo quit | ~/bin/stockfish          # prints "Stockfish ... by the Stockfish developers"
```

Then set `CHESSAPP_STOCKFISH_PATH=/Users/you/bin/stockfish` in `services/api/.env` and restart the server.

### 2. App

```bash
cd apps/mobile
npm install
npx expo start
```

Press `w` for the web version. For a phone, install **Expo Go**, make sure the phone is on the same Wi-Fi, and start the app with your computer's local IP so the phone can reach the API:

```bash
EXPO_PUBLIC_API_URL=http://192.168.1.20:8000 npx expo start
```

(Find your IP with `ipconfig getifaddr en0`.) In the app, tap **Try demo data** or enter a Lichess username.

### 3. Coach chat with OpenAI (optional)

Without a key, the offline coach answers common questions straight from the statistics. For free-form questions, put an [OpenAI API key](https://platform.openai.com/api-keys) in `services/api/.env`:

```
OPENAI_API_KEY=sk-...
CHESSAPP_OPENAI_MODEL=gpt-6.2-sol
CHESSAPP_CHAT_DAILY_LIMIT=50
```

API usage is billed separately from a ChatGPT subscription; set a monthly spending limit in the OpenAI dashboard. The app asks each user to agree before anything is sent to OpenAI.

### 4. Rating-peer model

A trained model ships in `services/api/models/enc-v1/`. It was trained on 1.5 million positions from about 100,000 Lichess games with engine analysis (October 2026). It powers the "vs. players at your rating" findings and the learned position types. To turn it on locally:

```bash
uv pip install -r requirements-encoder.txt     # adds onnxruntime
cp .env.example .env                           # already points at models/enc-v1/
uvicorn app.main:app --reload
```

Re-import or re-analyze a player to add the peer cards. The Docker image (and so the Render deploy) turns it on automatically. To train your own, see `ml/README.md`.

| Held-out check (77,000 positions from games it never saw) | Result |
|---|---|
| Mistake prediction AUC (0.5 = guessing) | **0.749** (rating alone: 0.547) |
| Calibration error of the mistake probabilities | **0.5 points** |
| Win-chance Brier score | **0.022** (predicting the average: 0.085) |

### 5. Chess twin

The base move-prediction network ships in `services/api/models/policy-v2/` (1.9 MB) and is found automatically. It needs the same `onnxruntime` as the peer model (`requirements-encoder.txt`). To use a different network, set `CHESSAPP_POLICY_PATH`; to turn the twin off, set it to an empty value.

Then open **Chess twin** in the app and press **Train my twin** (6 to 30 seconds on a laptop).

How it works:
1. **Base network.** A policy network (64 channels × 6 residual blocks) trained on 1.5M positions from 187,500 Lichess games predicts the move a human of a given rating plays. On positions from games it never saw, it gets the exact move 37.7% of the time and has it in its top three 63.2% of the time.
2. **Personal layer.** One weight per move trait (captures, checks, retreats, which piece moves in which phase…) is fine-tuned on your moves on top of the network's scores.
3. **Opening memory.** It remembers the moves you chose in positions you've reached before.
4. **Blunder check.** The network can't calculate, so it overrates moves that simply hang material: for one 2386-rated player it put 13% of its probability on them, while the player makes one in under 1% of moves. A short capture search (`app/services/blunder.py`) finds those moves, and each twin learns from held-out games how often its player really gives material away, then scales them to match.
5. **Honest check.** Your newest 15% of games are held out to measure how often the twin predicts your actual move, compared with the generic network.

**Playing other twins.** Every player imported on the server can have a twin (`GET /players/-/twins` lists them). On the twin page, pick whose twin to play; in **Opponent prep**, "Spar against X's twin" opens a game against your next opponent's style, and "Watch your twin play theirs" plays the two twins against each other.

On real Lichess players (from the same month's database):

| Player | Moves | Generic network | Chess twin |
| --- | --- | --- | --- |
| 2386-rated, 504 games | 25,256 | 23.4% | **29.3%** |
| 2054-rated, 412 games | 15,030 | 36.3% | **39.7%** |

An earlier design fine-tuned a 0.5M-parameter layer on the network's position embedding. It gained only about 1 point on these players, so it was replaced by the design above (see `services/api/app/services/twin.py`).

## How the analysis works

- **Results vs. expectation:** each game's expected score comes from the Elo formula and both ratings. `delta_pct` is the average of (actual − expected) in percentage points.
- **Move quality:** the drop in win probability caused by each move, using Lichess's eval-to-win% curve. Only games with Lichess computer analysis count.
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

The plan set a measurable "done" check for each part. Status:

| Check | How | Result |
| --- | --- | --- |
| Findings predict newer games, better than a baseline | `scripts/holdout_benchmark.py`: 20 real players from the Lichess database, findings from each player's older 80% of games re-measured on their newest 20% | Findings that passed the statistical checks held up **85.5%** of the time (53 of 62; 95% range 75–92%). Raw differences with no checks: **69.8%** (118 of 169; 62–76%). Chance: 50%. Details: `docs/evaluation/holdout-benchmark.json` |
| Coach answers are correct and grounded | `python -m app.cli coach-eval <player>`: about 50 questions per player built from their own statistics (overall, colors, time controls, openings, variations, false premises, thin data, never-played openings, weak spots, kinds of positions, repertoire, style, example games, off-topic), graded on the right numbers, honesty about thin data, and no unchecked numbers | Offline coach: 287 of 288 (99.7%) on 8 players it wasn't tuned on. These questions follow templates the offline coach's keyword matching handles well; free-form questions are what the AI coach is for. **AI coach: run it with your key** (plan: 90%+) |
| Import speed, no duplicates, totals match Lichess | `python -m app.cli bench-import <lichess user>` (needs lichess.org) | Run locally |
| Accuracy matches Lichess | `python -m app.cli accuracy-check <lichess user>`: accuracy computed from Lichess's own evals with this app's win-chance curve, against the accuracy Lichess reports | Run locally (plan: within a few points) |

To rerun the held-out benchmark (needs `pip install zstandard` and a monthly file from [database.lichess.org](https://database.lichess.org); a partial download works):

```bash
python scripts/holdout_benchmark.py lichess_db_standard_rated_2026-10.pgn.zst --players 60 --min-games 80
```

### 6. On your iPhone

Free and without the App Store, as a home screen app or through Expo Go: see [docs/IPHONE.md](docs/IPHONE.md).

## Upgrading from before Nov 30

Four pages moved into the tab group. Run `sh scripts/remove-old-routes.sh` once to remove the old copies (`apps/mobile/src/app/prep.tsx`, `drill.tsx`, `repertoire.tsx`, `game/[id].tsx`). Otherwise Expo Router reports conflicting routes.

## Known limitations

- Without the trained model, comparisons are against the player's own other moves. Win-chance loss is naturally larger in level positions, so "opening phase" often shows up as a weakness; the peer model corrects this.
- The bundled model is a first version: a mid-size network (576k parameters, 4 epochs on CPU) trained on one month's slice of Lichess games. A larger network on more data would do better; `ml/README.md` has the commands.
- Learned position types are named automatically from each cluster's average traits (phase, who is winning, material, pieces under attack, structure) and its overall mistake rate. A cluster can still mix positions, so a few example positions may not match the name.
- The graph-network variant is built and tested but has not been trained on real data yet; the API uses the CNN.
- The demo player is synthetic: its "vs. players at your rating" results show many strengths because the fake games contain few mistakes outside the planted weaknesses.
- Chess.com and Lichess imports were tested against recorded API responses; the first live run happens on your machine.
- Imports run as FastAPI background tasks (fine for one server process; a job queue is the next step for scale).
- Schema changes are Alembic migrations, applied automatically on startup. After changing `app/models.py`, run `alembic revision --autogenerate -m "what changed"` in `services/api` (a test fails if you forget). A database made by a version from before migrations existed must be deleted once.
- The bundled demo player is synthetic, with planted patterns that the tests check for.
