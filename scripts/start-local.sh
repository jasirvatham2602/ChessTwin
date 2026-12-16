#!/bin/sh
# Rebuild shared web client and run it with a loopback-only API.
set -eu
cd "$(dirname "$0")/.."
root="$PWD"
export UV_CACHE_DIR="$root/services/api/.venv-cache"
export UV_PYTHON_INSTALL_DIR="$UV_CACHE_DIR/python"
export npm_config_cache="${TMPDIR:-/tmp}/chesstwin-npm-cache"
cd services/api
if ! .venv/bin/python -c 'import sys; assert sys.version_info >= (3,11)' 2>/dev/null; then
  if [ -d .venv ]; then mv .venv ".venv-backup-$(date +%s)"; fi
  uv venv --python 3.12
fi
uv pip install -r requirements-encoder.txt 'httpx[socks]'
cd "$root/apps/mobile"
if [ ! -x node_modules/.bin/expo ]; then npm ci --no-audit --no-fund; fi
EXPO_PUBLIC_API_URL='' npm run build:web
cd "$root"
exec sh scripts/local-preview.sh
