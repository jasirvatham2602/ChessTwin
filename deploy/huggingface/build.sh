#!/bin/sh
# Assembles the files for the Hugging Face Space in build/huggingface. Uploads nothing.
# Takes only files git would accept, so .env, databases and node_modules are never included.
set -eu
cd "$(dirname "$0")/../.."
out=build/huggingface
rm -rf "$out"
mkdir -p "$out"
cp deploy/huggingface/README.md deploy/huggingface/Dockerfile "$out/"

copy() { # copy FROM TO PATH...
  from=$1; to=$2; shift 2
  (cd "$from" && git ls-files -co --exclude-standard -- "$@") | while IFS= read -r f; do
    [ -f "$from/$f" ] || continue
    mkdir -p "$out/$to/$(dirname "$f")"
    cp "$from/$f" "$out/$to/$f"
  done
}
copy services/api api app migrations models alembic.ini requirements.txt requirements-encoder.txt
copy apps/mobile mobile src assets public app.json package.json package-lock.json tsconfig.json
echo "Ready: $out ($(find "$out" -type f | wc -l | tr -d ' ') files, $(du -sh "$out" | cut -f1))"
