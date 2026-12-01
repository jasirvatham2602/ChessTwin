# Development

Back to the [README](../README.md).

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

Re-import or re-analyze a player to add the peer cards. The Docker image (and so the Render deploy) turns it on automatically. To train your own, see [ml/README.md](../ml/README.md).

### 5. Chess twin

The base move-prediction network ships in `services/api/models/policy-v2/` (1.9 MB) and is found automatically. It needs the same `onnxruntime` as the peer model (`requirements-encoder.txt`). To use a different network, set `CHESSAPP_POLICY_PATH`; to turn the twin off, set it to an empty value.

Then open **Chess twin** in the app and press **Train my twin** (6 to 30 seconds on a laptop).

### 6. On your iPhone

Free and without the App Store, as a home screen app or through Expo Go: see [IPHONE.md](IPHONE.md).

## Tests

```bash
cd services/api && pytest -q          # backend
cd apps/mobile && npx tsc --noEmit    # app types
cd ml && pytest -q                    # training code
```

GitHub runs the backend tests, the app's type check and a web build on every push.
