#!/bin/sh
set -eu
cd "$(dirname "$0")/../services/api"
export CHESSAPP_WEB_DIR=../../apps/mobile/dist
test -f "$CHESSAPP_WEB_DIR/index.html" || { echo 'Run EXPO_PUBLIC_API_URL="" npm run build:web in apps/mobile first'; exit 1; }
export CHESSAPP_CORS_ORIGINS='["http://127.0.0.1:8766","http://localhost:8766"]'
export CHESSAPP_OFFLINE_IMPORTS="${CHESSAPP_OFFLINE_IMPORTS:-false}"
exec "${CHESSTWIN_PYTHON:-.venv/bin/python}" -m uvicorn app.main:app --host 127.0.0.1 --port 8766
