#!/bin/sh
# Assembles what the server needs in build/azure. Uploads nothing.
# Takes only files git would accept, so .env, databases and node_modules are never included.
set -eu
cd "$(dirname "$0")/../.."
root=$PWD
out=$root/build/azure
rm -rf "$out"
mkdir -p "$out/api"
cp deploy/azure/Dockerfile deploy/azure/compose.yaml deploy/azure/setup.sh "$out/"
(cd services/api && git ls-files -co --exclude-standard -- app migrations models alembic.ini requirements.txt requirements-encoder.txt) |
  while IFS= read -r f; do
    [ -f "services/api/$f" ] || continue
    mkdir -p "$out/api/$(dirname "$f")"
    cp "services/api/$f" "$out/api/$f"
  done
cd apps/mobile
[ -d node_modules ] || npm ci
# An empty API address means "the same address the page came from".
# Expo would let a .env file in apps/mobile override this, so ignore those.
EXPO_NO_DOTENV=1 EXPO_PUBLIC_API_URL= npx expo export --platform web --output-dir "$out/web" --clear
if grep -rqs "localhost:8000" "$out/web"; then echo "The web app still points at localhost; not continuing." >&2; exit 1; fi
[ -f "$out/web/index.html" ] || { echo "The web app didn't build." >&2; exit 1; }
echo "Ready: $out ($(du -sh "$out" | cut -f1))"
