#!/bin/sh
# Checks a built image the way App Service will run it. Usage: sh smoke-test.sh IMAGE
set -eu
image=$1
vol=repertoire-smoke
cleanup() { docker rm -f smoke >/dev/null 2>&1 || true; docker volume rm -f $vol >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
fail() { echo "FAILED: $1" >&2; docker logs smoke 2>&1 | tail -40 >&2 || true; exit 1; }
wait_up() { for _ in $(seq 1 60); do curl -fs localhost:8000/health >/dev/null 2>&1 && return 0; sleep 1; done; fail "didn't start"; }

pw="smoke test only $(od -An -N8 -tx8 /dev/urandom | tr -d ' ')"
env_file=$(mktemp)
printf '%s\n' "$pw" | docker run --rm -i "$image" python -m app.auth > "$env_file"

docker run --rm --env-file "$env_file" "$image" >/dev/null 2>&1 && fail "started without permanent storage"
docker volume create $vol >/dev/null
docker run --rm -v $vol:/home "$image" >/dev/null 2>&1 && fail "started without a password"

run() { docker run -d --name smoke --memory 1700m -p 8000:8000 -v $vol:/home --env-file "$env_file" "$image" >/dev/null; wait_up; }
run
[ "$(docker exec smoke sh -c 'ps -o user= -p 1 2>/dev/null || stat -c %U /proc/1')" = app ] || fail "not running as the app user"
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8000/players/x)" = 401 ] || fail "open without signing in"
jar=$(mktemp)
curl -fs -c "$jar" -o /dev/null --data-urlencode "password=$pw" localhost:8000/login || fail "sign-in"
curl -fs -b "$jar" localhost:8000/ | grep -q 'id="root"' || fail "web app"
curl -fs -b "$jar" -X POST localhost:8000/demo >/dev/null || fail "demo import"
curl -fs -b "$jar" -X POST localhost:8000/players/testplayer/twin/train >/dev/null || fail "twin training"
for _ in $(seq 1 120); do s=$(curl -fs -b "$jar" localhost:8000/players/testplayer/twin); case $s in *'"state":"done"'*) break;; *'"state":"error"'*) fail "twin training";; esac; sleep 1; done
case $s in *'"state":"done"'*) ;; *) fail "twin training took too long";; esac
docker exec smoke sh -c 'echo quit | /usr/games/stockfish' | grep -qi stockfish || fail "stockfish"
# A restart on App Service gives a new container with the same /home.
docker stop -t 60 smoke >/dev/null
docker rm smoke >/dev/null
run
curl -fs -b "$jar" localhost:8000/players/testplayer/twin | grep -q '"trained_at"' || fail "data was lost in a restart"
rm -f "$env_file" "$jar"
echo "All good."
