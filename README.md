<div align="center">

<img src="apps/mobile/public/icon-192.png" width="96" alt="ChessTwin logo">

# ChessTwin

**A neural network that learns to play chess like you, and an honest look at how you really play.**

[**Try it live**](https://repertoire-coach-ji.azurewebsites.net) · [How it works](docs/HOW_IT_WORKS.md) · [Run it yourself](docs/DEVELOPMENT.md) · [Privacy](docs/PRIVACY.md)

[![CI](https://github.com/jasirvatham2602/ChessTwin/actions/workflows/ci.yml/badge.svg)](https://github.com/jasirvatham2602/ChessTwin/actions/workflows/ci.yml)

</div>

![The Chess twin page: how often the twin guesses the player's move, and what it learned about their style](docs/images/twin.png)

Import your games from Lichess, Chess.com or a PGN file. ChessTwin trains a twin on your moves that you can play against, finds where you do better or worse than players at your rating, and turns that into things to study.

Sign up with a username and password or with Google, then press **Try demo data** if you don't have games to import. The site runs on one small server, so training and analysis can take a while.

## What it does

- **Play your twin.** Bullet, blitz or rapid, with no hints. It plays like you, mistakes included, or like you on a good day. Play another imported player's twin to prepare for them.
- **Review afterwards.** Stockfish analysis, win-chance graph, the moves that cost you, and PGN export. The twin says whether a mistake is a habit of yours or a one-off slip. **Second Chance** lets you go back and try again.
- **See where you stand.** Results against what your ratings predict, by opening, color and time control, and strengths and weaknesses by kind of position.
- **Study what matters.** A plan and spaced-repetition drills built from your own costliest moves, plus a check of where you leave your own opening lines.
- **Prepare for an opponent.** What they play, where you score well, and a forecast that plays your twin against theirs through the opening.
- **Ask the coach.** Answers come from your own statistics and link to your games. With an OpenAI key it uses tool calls, and every number is checked against the data; without one, an offline coach answers.

Web, iOS and Android come from one codebase, and the site installs on a phone's home screen.

| Play a timed game | Find weak spots |
| --- | --- |
| ![Choosing an opponent and time control](docs/images/play.png) | ![Weak spots compared with players at the same rating](docs/images/profile.png) |
| **Review a game** | |
| ![Game review with board, moves and win-chance graph](docs/images/game.png) | *Screenshots show the built-in demo player, whose games are made up.* |

## Does it work?

All measured on games the models or findings had never seen:

| Question | Result | Compared with |
| --- | --- | --- |
| Does a twin predict its player better? | **29.3%** of exact moves (2386-rated player, 504 games) | 23.4% for the generic network |
| | **39.7%** (2054-rated player, 412 games) | 36.3% |
| Do findings hold up in newer games? | **85.5%** (53 of 62, 20 real players; 95% range 75–92%) | 69.8% for raw differences with no statistical checks |
| Can it tell which positions lead to mistakes? | AUC **0.749** (77,000 positions) | 0.547 from rating alone |
| Base network: predicting a human's exact move | **37.7%**, and 63.2% in its top three | about 50% for Maia, a research model trained on far more data |

The twin result covers two players so far, so treat it as a first sign rather than an average. Methods and limits are in [How it works](docs/HOW_IT_WORKS.md).

## How it's built

```mermaid
flowchart LR
  A["Expo app<br/>web, iOS, Android"] --> B["FastAPI backend"]
  B --> C[("SQLite or Postgres")]
  B --> D["Stockfish<br/>move evaluation"]
  B --> E["ONNX networks<br/>twin and rating peers"]
  B -. optional .-> F["OpenAI<br/>coach"]
  G["Lichess, Chess.com, PGN"] --> B
```

- **The twin:** a 468k-parameter policy network trained on 1.5M positions stays frozen. A small personal layer, an opening memory and a blunder rate are learned from your games in seconds on a laptop CPU.
- **The statistics:** findings use whole-game bootstrap ranges, false-discovery control and minimum sample sizes, then are tested again on your newest games.
- **Accounts and privacy:** private data per account, Google sign-in or a password with a recovery code, no email addresses stored, and consent before anything goes to OpenAI.
- **Operations:** one container on Azure App Service, built, tested and published by GitHub Actions, with database snapshots every minute.

| Path | What's there |
| --- | --- |
| [`apps/mobile`](apps/mobile) | Expo app (React Native, Expo Router, TypeScript) |
| [`services/api`](services/api) | FastAPI backend: imports, statistics, twins, coach, accounts |
| [`ml`](ml/README.md) | PyTorch training and ONNX export for both networks |
| [`deploy`](deploy) | Azure App Service (used by the live site), Azure VM, Hugging Face |

## Run it

Needs Python 3.11+ and Node. Stockfish is needed for engine analysis.

```bash
git clone https://github.com/jasirvatham2602/ChessTwin.git
cd ChessTwin/services/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-encoder.txt
uvicorn app.main:app --reload
```

In a second terminal, from the `ChessTwin` folder:

```bash
cd apps/mobile
npm install
npx expo start --web
```

Full setup, including Stockfish, the OpenAI coach and phones: [Development](docs/DEVELOPMENT.md). Hosting: [App Service](docs/APPSERVICE.md), [Azure VM](docs/AZURE.md), [Hugging Face](docs/HUGGINGFACE.md), [app stores](docs/RELEASE.md).

## Credits

Games and opening names from [Lichess](https://lichess.org)'s open data, analysis by [Stockfish](https://stockfishchess.org), and the twin's approach was inspired by [Maia](https://maiachess.com). ChessTwin isn't affiliated with Lichess, Chess.com or Maia.
