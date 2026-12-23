#!/bin/sh
# Opens the app on your own iPhone through Expo Go, using the backend running on this Mac.
# The easiest network is your iPhone's Personal Hotspot: connect this Mac to it. Campus and public Wi-Fi often
# keep devices apart, and while it works, others on that Wi-Fi may be able to reach the backend too.
set -eu
cd "$(dirname "$0")/../apps/mobile"

iface=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
ip=$(ipconfig getifaddr "${iface:-en0}" 2>/dev/null || true)
[ -n "$ip" ] || { echo "This Mac isn't on a network. Connect it to your iPhone's hotspot or to Wi-Fi." >&2; exit 1; }
case $ip in
  10.*|192.168.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*) ;;
  *) echo "Note: $ip is not a private network address, so this looks like a campus or public network." >&2
     echo "Your phone may not be able to connect, and other people might. Your iPhone's hotspot is safer." >&2;;
esac
# What a newer version of the app needs and this Mac doesn't have yet.
if [ ! -d node_modules/expo-camera ] || [ ! -d node_modules/expo-haptics ] || [ ! -d node_modules/expo-audio ] || [ ! -d node_modules/qrcode-generator ]; then
  echo "Installing the app's new packages. This takes a few minutes the first time."
  npm install --no-audit --no-fund
fi
python="${CHESSTWIN_PYTHON:-$HOME/.chesstwin-venv/bin/python}"
[ -x "$python" ] || python="$PWD/../../services/api/.venv/bin/python"
server=
if ! curl -fs -m 5 "http://$ip:8000/health" >/dev/null; then
  [ -x "$python" ] || { echo "The backend's Python wasn't found. See docs for setting it up." >&2; exit 1; }
  "$python" -c 'import cryptography' 2>/dev/null || "$python" -m pip install -q 'cryptography>=42' || uv pip install -q --python "$python" 'cryptography>=42'
  echo "Starting the backend…"
  engine="$HOME/.chesstwin-engine/stockfish-engine"
  [ -x "$engine" ] && export CHESSAPP_STOCKFISH_PATH="${CHESSAPP_STOCKFISH_PATH:-$engine}"
  log="${TMPDIR:-/tmp}/chesstwin-backend.log"
  (cd ../../services/api && CHESSAPP_WEB_DIR=../../apps/mobile/dist exec "$python" -m uvicorn app.main:app --host 0.0.0.0 --port 8000) >"$log" 2>&1 &
  server=$!
  trap 'kill "$server" 2>/dev/null || true' EXIT INT TERM
  n=0
  until curl -fs -m 5 "http://$ip:8000/health" >/dev/null; do
    n=$((n + 1))
    if [ "$n" -gt 60 ] || ! kill -0 "$server" 2>/dev/null; then
      echo "The backend didn't start. The last lines it wrote:" >&2
      tail -15 "$log" >&2
      exit 1
    fi
    sleep 1
  done
fi
user=$(npx expo whoami 2>/dev/null | tail -1 || true)
case $user in
  ''|*'ot logged in'*) echo "Sign in first, with the same free Expo account as in Expo Go on your phone:  npx expo login" >&2; exit 1;;
esac
echo "Expo account: $user. Use the same one in Expo Go, then scan the code below with your iPhone's camera."
REACT_NATIVE_PACKAGER_HOSTNAME=$ip EXPO_PUBLIC_API_URL="http://$ip:8000" npx expo start --go --lan --port 8090
