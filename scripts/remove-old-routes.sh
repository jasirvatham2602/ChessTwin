#!/bin/sh
# One-time cleanup after the Nov 30 redesign: these pages moved into apps/mobile/src/app/(tabs)/,
# and the old copies would clash with the new routes. Run once from anywhere: sh scripts/remove-old-routes.sh
cd "$(dirname "$0")/../apps/mobile/src/app" || exit 1
rm -f prep.tsx drill.tsx repertoire.tsx "game/[id].tsx"
rmdir game 2>/dev/null
echo "Old route files removed."
