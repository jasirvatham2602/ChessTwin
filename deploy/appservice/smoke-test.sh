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

invite="smoke test only $(od -An -N8 -tx8 /dev/urandom | tr -d ' ')"
pw="pawn takes $(od -An -N8 -tx8 /dev/urandom | tr -d ' ')"
env_file=$(mktemp)
printf '%s\n' "$invite" | docker run --rm -i "$image" python -m app.auth > "$env_file"

docker run --rm --env-file "$env_file" "$image" >/dev/null 2>&1 && fail "started without permanent storage"
docker volume create $vol >/dev/null
docker run --rm -v $vol:/home "$image" >/dev/null 2>&1 && fail "started without an invite code"

run() { docker run -d --name smoke --memory 1700m -p 8000:8000 -v $vol:/home --env-file "$env_file" "$image" >/dev/null; wait_up; }
run
[ "$(docker exec smoke sh -c 'ps -o user= -p 1 2>/dev/null || stat -c %U /proc/1')" = app ] || fail "not running as the app user"
[ "$(curl -s -o /dev/null -w '%{http_code}' localhost:8000/players/x)" = 401 ] || fail "open without signing in"
jar=$(mktemp); jar2=$(mktemp)
sign_up() { curl -s -o /dev/null -w '%{http_code}' -c "$1" -H 'content-type: application/json' -d "{\"username\":\"$2\",\"password\":\"$pw\",\"invite\":\"$3\"}" localhost:8000/auth/signup; }
[ "$(sign_up "$jar" smoke wrong)" = 403 ] || fail "signed up without the invite code"
[ "$(sign_up "$jar" smoke "$invite")" = 200 ] || fail "sign-up"
[ "$(sign_up "$jar2" other "$invite")" = 200 ] || fail "second sign-up"
curl -fs localhost:8000/ | grep -q 'id="root"' || fail "web app"
curl -fs -b "$jar" -X POST localhost:8000/demo >/dev/null || fail "demo import"
curl -fs -b "$jar" -X POST localhost:8000/players/testplayer/twin/train >/dev/null || fail "twin training"
for _ in $(seq 1 120); do s=$(curl -fs -b "$jar" localhost:8000/players/testplayer/twin); case $s in *'"state":"done"'*) break;; *'"state":"error"'*) fail "twin training";; esac; sleep 1; done
case $s in *'"state":"done"'*) ;; *) fail "twin training took too long";; esac
[ "$(curl -s -o /dev/null -w '%{http_code}' -b "$jar2" localhost:8000/players/testplayer)" = 404 ] || fail "one account can see another's player"
curl -fs -b "$jar" -H 'content-type: application/json' -d '{"messages":[{"role":"user","content":"How am I doing overall?"}],"save":true}' localhost:8000/players/testplayer/chat | grep -q conversation_id || fail "coach chat"
docker exec smoke sh -c 'echo quit | /usr/games/stockfish' | grep -qi stockfish || fail "stockfish"
# A restart on App Service gives a new container with the same /home.
docker stop -t 60 smoke >/dev/null
docker rm smoke >/dev/null
run
curl -fs -b "$jar" localhost:8000/players/testplayer/twin | grep -q '"trained_at"' || fail "the account or its twin was lost in a restart"
curl -fs -b "$jar" localhost:8000/players/testplayer/conversations | grep -q 'How am I doing' || fail "the chat was lost in a restart"
rm -f "$env_file" "$jar" "$jar2"
echo "All good."
