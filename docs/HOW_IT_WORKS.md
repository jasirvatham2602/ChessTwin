# How it works

Back to the [README](../README.md).

## Chess twin

1. **Base network.** A policy network (64 channels × 6 residual blocks) trained on 1.5M positions from 187,500 Lichess games predicts the move a human of a given rating plays. On positions from games it never saw, it gets the exact move 37.7% of the time and has it in its top three 63.2% of the time.
2. **Personal layer.** One weight per move trait (captures, checks, retreats, which piece moves in which phase…) is fine-tuned on your moves on top of the network's scores.
3. **Opening memory.** It remembers the moves you chose in positions you've reached before.
4. **Blunder check.** The network can't calculate, so it overrates moves that simply hang material: for one 2386-rated player it put 13% of its probability on them, while the player makes one in under 1% of moves. A short capture search (`app/services/blunder.py`) finds those moves, and each twin learns from held-out games how often its player really gives material away, then scales them to match.
5. **Strength.** Before a twin plays, Stockfish (two searches of 60,000 nodes, about half a second) prices its likely moves and the engine's own best five. A move's cost is the win chance it gives away, or the material when the game is already decided. Each move then becomes exp(-cost / patience) times as likely, and patience comes from the rating the twin plays at (`app/services/twin_check.py`). So a Custom Twin set 400 points higher really plays fewer costly moves, and among moves of about equal value the network's preferences still decide. Without Stockfish, the twin plays as the network does.
6. **Honest check.** Your newest 15% of games are held out to measure how often the twin predicts your actual move, compared with the generic network.

**Playing other twins.** Every player you have imported can have a twin (`GET /players/-/twins` lists them). On the twin page, pick whose twin to play; in **Opponent prep**, "Spar against X's twin" opens a game against your next opponent's style, and "Watch your twin play theirs" plays the two twins against each other.

On real Lichess players (from the same month's database):

| Player | Moves | Generic network | Chess twin |
| --- | --- | --- | --- |
| 2386-rated, 504 games | 25,256 | 23.4% | **29.3%** |
| 2054-rated, 412 games | 15,030 | 36.3% | **39.7%** |

**How the strength was set.** Twins at three settings of patience played 24 games each against Stockfish limited to a fixed level (its `UCI_Elo`). Patience 12 performed at about 1055, 6 at 1796 and 3 at 2511. Those levels are not human ratings, so a second measurement ties them together: on 500 positions from the rapid games of a player rated about 1950, the player gave away 3.5 win-chance points a move, about as much as Stockfish limited to 1600 (3.3). Hence the twin's rating is taken as that level plus 375.

Then the finished version played 24 new games in each of three pairings (the twin is rated 2003 in rapid):

| Twin | Opponent | Score | Intended |
| --- | --- | --- | --- |
| Own level | Stockfish limited to 1600 | 52% | 54% |
| 400 higher | Stockfish limited to 2000 | 67% | 54% |
| 400 higher | The same twin at its own level | 83% | 91% |

This rests on one player and few games. Read a twin's rating as an estimate, good to a couple of hundred points. The method before this one tuned blunders to the player's own rate whatever level was asked for, and scored 0 of 24 against Stockfish limited to 1500.

## Practice opponents

- **Past self** (`services/versions.py`): a separate model fitted only on the games of the chosen months (at least 20 games, at most the newest 500), or a saved copy of the current twin. Neither touches the live twin.
- **Future self** and **Anti-Twin** (`services/spar.py`): the twin's likely moves, filtered by a short engine search. Measured on 110 middlegame and endgame positions of one 1400-rated player, the plain twin gave away 5.6 win-chance points per move, the future self 1.1, and the Anti-Twin 1.7 / 1.1 / 0.65 on easy / normal / hard. They are stronger than the player by that measure; no rating was estimated. A future self limited to one phase plays as the plain twin elsewhere.
- **Practice report** (`services/spar_report.py`): every decision gets about 0.1 s of engine time. A past self's choice is compared only where it has a real favorite (30% or more).

## Endgame trainer

Thirty-one set positions in seven groups, and endgame moves from the player's own games that gave up a win or a draw.

With up to 7 pieces on the board a tablebase is the judge (`services/tablebase.py`): it holds the result of every position with best play, so "the win is gone" is a fact there and not an engine's opinion. The tables for up to 4 pieces come with the app (`models/syzygy`, 4.4 MB, the Syzygy files). For 5 to 7 pieces the position is sent to the public Lichess tablebase, because those files would take gigabytes; `CHESSAPP_TABLEBASE_URL=""` turns that off. A win the fifty-move rule would stop counts as a draw. With more pieces, or when Lichess doesn't answer within 3 seconds, Stockfish judges (0.5 s): below +1.2 a win has slipped, below -1.5 a draw has. The page says which of the two judged.

Stockfish always picks the defender's answer, but only among moves the tablebase calls best. Wins end at mate, when the other king is alone against a queen or rook, or when a decisive amount of material is won safely; draws when the game is drawn or after 15 moves without a slip.

## Game search

The filter buttons and the typed search use the same rules, and can be combined. "Castling" looks at the castling moves both sides made, and "where it ended" is the phase of the last move.

Plain words are read by a fixed list of patterns (`services/search.py`), not by a language model. The page shows what a search was read as and which words were not used. Material searches ("down a piece", "exchange sacrifice", "queen for pieces") read every position of every game and need the imbalance to last six half-moves, so a trade in progress doesn't count.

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
- **Coach:** the LLM only sees tool results (insight cards, stats, example games). Every number in its answer is checked against those results; an answer with an unmatched number is sent back for a rewrite and flagged if it still fails. It looks at concrete positions with the engine (`look_at_position`) and can show boards with arrows, a line to step through, or a question answered by moving a piece (`show_board`); illegal moves and squares are refused, and numbers in captions are checked too. The moves it names in its text are not checked.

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

## Speeds and ratings

A rating at one speed says little about another, so ChessTwin keeps them apart.

- **Which games are used.** The speeds picked when importing are saved on the player and reused by every later sync, including the automatic one. "Games ChessTwin uses" on My Twin changes them. Removing a speed deletes its stored games after a confirmation; they can be imported again.
- **Each speed's rating** is the median of the ten newest rated games at that speed.
- **The twin** compares every move with players of the rating the player had in that game. Each speed with at least 20 games and 500 moves gets its own rating, style and test. "All speeds" uses the average of the ratings, weighted by moves, and is the default when several speeds are imported. With one speed chosen, that speed is the default.
- **The test** holds out the newest 15% of games at each speed. Under 1,000 test moves, the page says the numbers are rough.
- **Timed matches** use the twin of that clock's speed when there is one.

The base network was trained on Lichess games. Chess.com ratings are on a different scale and are passed in unchanged, so "typical 2000 player" means a Lichess 2000.

## After-game debriefs

- **Finding a game** (`services/watch.py`): with debriefs on, the server asks Chess.com or Lichess for finished games every three minutes (`CHESSAPP_WATCH_INTERVAL_S`, 0 turns it off), at the chosen speeds only. Both sites publish a game only once it is over. Nothing is found while the server is off; the next look catches up.
- **The message** (`services/debrief.py`): a decisive move is named only if the player still had 40% win chance before it and was never level again. In a draw, only if they were winning (80%) and never again after it. Otherwise the costliest move is shown without saying it decided the game.
- **"The third game in 30 days"** counts analyzed games with the same kind of mistake. Above five, it gives the share of games instead.
- **Delivery**: a card on Home, and a macOS notification when the server runs on a Mac (`CHESSAPP_DESKTOP_NOTIFY`), otherwise a browser notification while the site is open. Email and phone notifications need the live site.

## Opening pages

The text and the plan questions are written by hand (`services/opening_notes.py`). Stockfish checked all 25 questions: the recommended move was within half a pawn of its best, and the other two at least 0.3 pawns worse than the recommended one. "Something new" suggests openings the player hasn't had, with the same kind of center as ones they often get.

## Drawing on a board

Arrows, rings and highlights (`src/lib/marks.ts`, `src/components/BoardMarks.tsx`) belong to a position, so they come back when you do. On a game of yours they are kept on this device; everywhere else they last as long as the page. Knight arrows bend. Yours look engraved and the engine's stay plain, and each meaning (idea, danger, key square) has its own engraving as well as its color. "Copy the game with your drawings" writes them as the `%cal` and `%csl` notes that Lichess, Chess.com and ChessBase read. In a timed match you can draw with the mouse or keyboard, and nothing checks what you drew.

## Sharing, friends and the monthly report

- **A shared twin** (`services/shares.py`) is a frozen copy. The public page under `/t/CODE` is answered from that copy alone. The server keeps a guest's moves and plays the twin's side itself, so results are real and the page can't be used as an engine for other positions. `CHESSAPP_GUEST_GAMES_PER_DAY` (20) and `CHESSAPP_GUEST_MOVES_AT_ONCE` (2) keep a small server usable. The QR code holds an 8-character code that lasts ten minutes; the link has 12 characters and lasts until it is turned off.
- **Whose twin it is.** With accounts on, sharing needs a code in the player's public Lichess or Chess.com profile. Chess.com refreshes that data at most every 12 hours.
- **Friends** (`services/friends.py`) need accounts. Asking for someone by username gives the same answer whether or not they exist, have ignored you or have blocked you.
- **Guess the human** (`services/guess.py`) trains a separate twin without the games its clips come from. Answers stay on the server until every round has a guess. Below about 500 guesses the app says the number is too small to judge the twin by.
- **Alerts** (`services/alerts.py`, `services/push.py`): one per playing session, 15 minutes after its last debrief, outside quiet hours and under a daily limit. Push needs no account with anyone; the server makes its own key on first use. Only the known push services are ever contacted. Email needs `CHESSAPP_SMTP_HOST`, `CHESSAPP_MAIL_FROM` and `CHESSAPP_PUBLIC_URL` (and usually `CHESSAPP_SMTP_USER` and `CHESSAPP_SMTP_PASSWORD`).
- **The Twin Report** (`services/reports.py`) covers a finished month with at least 20 games. A result, habit or style is called changed only when chance is an unlikely explanation; otherwise it says steady. The "earlier twin" is trained on up to 400 games from before the month.

## Comparing players

Two ChessPrints are compared by the direction of their six leanings (cosine, -1 to 1) with a range from resampled games. If the range includes zero it says "No clear match". The measures are relative to each player's own rating, so this is about style, not strength.

## Arena

Twins play on the server with the same move choice as a practice game, up to eight of them. In a **round-robin** everyone meets once per round trip (the circle method; with an odd number one sits out), and colors swap the next time. In a **knockout** the bracket is seeded by rating, the strongest get the byes, and a match stops once it is decided. A tied match gets up to two more games; if the last is drawn too, Black goes through, as in an armageddon game. Stockfish's evaluation is kept after every move (40,000 nodes). Games from before that are evaluated when they are opened.

A side more than eight pawns behind resigns, and a game stopped at 120 moves is judged by Stockfish. Results are simulations, not predictions of who would win.

## Custom twin

Four dials add to the twin's learned trait weights (`spar.DIALS`). The level changes the rating given to the network and the strength described above. The opening memory stays. In a timed match it plays at the rating the player has at that speed, plus the level.

## Did it stick?

`services/learning.py` follows each kind of mistake a player practices. *Recognized*: they solved one of their own positions. *Applied*: they later solved a different one at the first try. *Demonstrated*: in at least 15 analyzed games since, they made it less often than chance would explain at their earlier rate (a Poisson probability under 5%).

## Offline

Opening pages that were opened once stay readable when the server isn't running: `public/sw.js` keeps a copy and uses it only when a request fails. It is off wherever people sign in, so nothing of an account stays on a shared computer.

## Coach's workspace

Students are players the coach has imported. Homework counts attempts at positions with that kind of mistake since it was set. With accounts on, a coach only sees their own copy of a student's public games. There is no sharing between accounts yet.

## Restarts

On a server without accounts, imports and analyses cut off by a restart start again by themselves (`services/jobs.py`), and arena events carry on at the next game when the arena is opened.
