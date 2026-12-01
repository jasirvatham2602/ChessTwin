#!/bin/bash
# Creates the site on Azure App Service. Run it in Azure Cloud Shell (Bash). THIS STARTS USING YOUR CREDIT:
# the B1 plan was about $12.41 a month in December 2026.
#
#   bash create.sh NAME REGION IMAGE       for example: bash create.sh repertoire-ab12 eastus2 ghcr.io/me/repertoire-coach:latest
set -euo pipefail
[ $# -eq 3 ] || { sed -n '2,6p' "$0"; exit 1; }
name=$1 region=$2 image=$3 group=repertoire plan=repertoire-plan
[[ $name =~ ^[a-z0-9][a-z0-9-]{1,48}[a-z0-9]$ ]] || { echo "NAME: lowercase letters, digits and dashes." >&2; exit 1; }
[[ $image =~ ^ghcr\.io/[a-z0-9._/-]+:[A-Za-z0-9._-]+$ ]] || { echo "IMAGE should look like ghcr.io/me/repertoire-coach:latest" >&2; exit 1; }

# Azure downloads the image without signing in, so check that this works before creating anything.
repo=${image#ghcr.io/}; tag=${repo##*:}; repo=${repo%:*}
token=$(curl -fs "https://ghcr.io/token?scope=repository:$repo:pull" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])' || true)
accept="Accept: application/vnd.oci.image.index.v1+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
curl -fsI -H "Authorization: Bearer $token" -H "$accept" "https://ghcr.io/v2/$repo/manifests/$tag" >/dev/null || {
  echo "Can't download $image without signing in. Has the GitHub build finished, and is the package public?" >&2; exit 1; }

sub=$(az account show --query name -o tsv)
echo "Subscription: $sub"
# Cloud Shell can start in a subscription that isn't yours (a university's, for example).
if [ "$sub" != "${SUBSCRIPTION:-Azure for Students}" ]; then
  echo "That isn't \"${SUBSCRIPTION:-Azure for Students}\". Nothing created. Switch with:" >&2
  echo "  az account set --subscription \"${SUBSCRIPTION:-Azure for Students}\"" >&2
  echo "To use another one on purpose, put SUBSCRIPTION=\"its name\" before the command." >&2
  exit 1
fi
echo "Will create: resource group '$group', a B1 plan (about \$12.41 a month) and the site '$name' in $region."
read -rp "Type yes to create them: " ok
[ "$ok" = yes ] || { echo "Nothing created."; exit 1; }

read -rp "Contact for Lichess and Chess.com (email or username; sent with every import): " contact
[[ $contact =~ ^[A-Za-z0-9@._+-]+$ ]] || { echo "Use a plain email address or username." >&2; exit 1; }
echo "Choose an owner code. It is the invite code if you ever make the site invite-only."
read -rsp "Owner code (12 characters or more): " pw; echo
read -rsp "Again: " pw2; echo
[ "$pw" = "$pw2" ] || { echo "The codes differ." >&2; exit 1; }
[ ${#pw} -ge 12 ] || { echo "Too short." >&2; exit 1; }

umask 077
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
# Same format as services/api/app/auth.py. The password goes through a pipe, never onto a command line.
printf '%s\n' "$pw" | CONTACT=$contact python3 -c '
import hashlib, json, os, secrets, sys
pw, salt = sys.stdin.readline().rstrip("\n"), secrets.token_bytes(16)
h = hashlib.scrypt(pw.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 2**20, dklen=32)
settings = {
    "CHESSAPP_SITE_PASSWORD_HASH": f"scrypt:{2**15}:8:1:{salt.hex()}:{h.hex()}",
    "CHESSAPP_SESSION_SECRET": secrets.token_urlsafe(32),
    "CHESSAPP_USER_AGENT": "RepertoireCoach (contact: %s)" % os.environ["CONTACT"],
    "WEBSITES_ENABLE_APP_SERVICE_STORAGE": "true",   # permanent storage for backups
    "WEBSITES_PORT": "8000",
    "WEBSITES_CONTAINER_START_TIME_LIMIT": "600",
    "WEBSITES_CONTAINER_STOP_TIME_LIMIT": "60",      # time for a last backup
    "WEBSITE_DISABLE_OVERLAPPED_RECYCLING": "1",     # no overlap on ordinary restarts
}
json.dump([{"name": k, "value": v, "slotSetting": False} for k, v in settings.items()], sys.stdout)
' > "$tmp/settings.json"

az group create -n "$group" -l "$region" -o none
az appservice plan create -g "$group" -n "$plan" -l "$region" --is-linux --sku B1 -o none
# Safe in this order: until the settings below are in, the container refuses to start.
az webapp create -g "$group" -p "$plan" -n "$name" --container-image-name "$image" --https-only true -o none
az webapp config appsettings set -g "$group" -n "$name" --settings "@$tmp/settings.json" -o none
az webapp config set -g "$group" -n "$name" --always-on true --ftps-state Disabled --min-tls-version 1.2 -o none
az webapp update -g "$group" -n "$name" --client-affinity-enabled false -o none
az webapp log config -g "$group" -n "$name" --docker-container-logging filesystem -o none
az webapp restart -g "$group" -n "$name"

url="https://$(az webapp show -g "$group" -n "$name" --query defaultHostName -o tsv)"
echo "Created. Waiting for $url (the first start can take several minutes)..."
for _ in $(seq 1 60); do
  body=$(curl -fs -m 10 "$url/health" || true)
  if [[ $body == *'"ok":true'* ]]; then echo "$body"; echo "Open $url"; exit 0; fi
  sleep 10
done
echo "Not up yet. See why with:  az webapp log tail -g $group -n $name" >&2
echo "To remove everything and stop charges:  az group delete -n $group" >&2
exit 1
