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
if ! curl -fs -m 5 "http://$ip:8000/health" >/dev/null; then
  echo "The backend isn't reachable at http://$ip:8000. In another Terminal tab, from services/api:" >&2
  echo "  source .venv/bin/activate && uvicorn app.main:app --host 0.0.0.0" >&2
  exit 1
fi
user=$(npx expo whoami 2>/dev/null | tail -1 || true)
case $user in
  ''|*'ot logged in'*) echo "Sign in first, with the same free Expo account as in Expo Go on your phone:  npx expo login" >&2; exit 1;;
esac
echo "Expo account: $user. Use the same one in Expo Go, then scan the code below with your iPhone's camera."
REACT_NATIVE_PACKAGER_HOSTNAME=$ip EXPO_PUBLIC_API_URL="http://$ip:8000" exec npx expo start --go --lan --port 8090
