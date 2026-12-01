#!/bin/sh
# Builds the app, copies it to your server and (re)starts it there. The database, backups and settings on
# the server are kept.
#
#   sh deploy/azure/deploy.sh azureuser@myname.eastus2.cloudapp.azure.com ~/.ssh/repertoire.pem
set -eu
[ $# -eq 2 ] || { echo "Usage: sh deploy/azure/deploy.sh USER@HOST SSH_KEY_FILE" >&2; exit 1; }
host=$1; key=$2
[ -f "$key" ] || { echo "No key file at $key" >&2; exit 1; }
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."

remote() { ssh -i "$key" -o IdentitiesOnly=yes "$@"; }
remote "$host" 'test -f /opt/repertoire/.ready' || { echo "Can't reach the server, or it isn't prepared yet (first-time setup takes a few minutes)." >&2; exit 1; }
sh deploy/azure/build.sh
remote "$host" 'mkdir -p ~/repertoire-release'
rsync -az --delete -e "ssh -i '$key' -o IdentitiesOnly=yes" build/azure/ "$host:repertoire-release/"
remote "$host" 'sudo docker build -t repertoire-app ~/repertoire-release'
if ! remote "$host" 'sudo test -f /opt/repertoire/config/caddy/Caddyfile'; then
  echo "First deploy: choose your site password."
  remote -t "$host" 'sudo sh ~/repertoire-release/setup.sh'
fi
remote "$host" 'cd ~/repertoire-release && sudo docker compose up -d --no-build && sudo docker image prune -f >/dev/null
for i in $(seq 1 60); do
  if sudo docker compose exec -T app python -c "import urllib.request,sys; b=urllib.request.urlopen(\"http://localhost:8000/health\").read().decode(); print(b); sys.exit(\"true\" not in b)" 2>/dev/null; then exit 0; fi
  sleep 2
done
echo "The app did not start. Its log:" >&2; sudo docker compose logs --tail 40 app >&2; exit 1'
echo "Deployed. Open https://${host#*@}"
