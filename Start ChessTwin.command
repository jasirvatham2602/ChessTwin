#!/bin/sh
set -eu
cd "$(dirname "$0")"
if curl -fsS --max-time 3 http://127.0.0.1:8766/health >/dev/null 2>&1; then
  echo "A server is already running at http://127.0.0.1:8766/play"
  exit 0
fi
echo "Keep this Terminal window open while using ChessTwin."
echo "Once startup completes, visit http://127.0.0.1:8766/play"
echo "Press Control-C to stop."
exec sh scripts/local-preview.sh
