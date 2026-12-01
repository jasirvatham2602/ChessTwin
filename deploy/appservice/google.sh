#!/bin/bash
# Turns on Google sign-in for a site made with create.sh. Run it in Azure Cloud Shell (Bash):
#
#   bash google.sh SITE_NAME
#
# First make a Google client (docs/APPSERVICE.md, "Google sign-in"). This asks for its id and secret; the secret
# isn't shown as you type and goes only into your site's settings.
set -euo pipefail
[ $# -eq 1 ] || { sed -n '2,8p' "$0"; exit 1; }
name=$1 group=repertoire
sub=$(az account show --query name -o tsv)
if [ "$sub" != "${SUBSCRIPTION:-Azure for Students}" ]; then
  echo "This is the subscription \"$sub\". Switch with:  az account set --subscription \"${SUBSCRIPTION:-Azure for Students}\"" >&2
  exit 1
fi
host=$(az webapp show -g "$group" -n "$name" --query defaultHostName -o tsv)
echo "Site: https://$host"
echo "In Google, the client's authorized redirect URI must be exactly:"
echo "  https://$host/auth/google/callback"
read -rp "Client ID: " id
[[ $id =~ ^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$ ]] || { echo "That doesn't look like a Google client ID (…apps.googleusercontent.com)." >&2; exit 1; }
read -rsp "Client secret: " secret; echo
[ ${#secret} -ge 20 ] || { echo "That doesn't look like a client secret." >&2; exit 1; }
umask 077
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
# Through a file, so the secret is never on a command line.
printf '%s\n' "$secret" | ID=$id URL="https://$host" python3 -c '
import json, os, sys
values = {"CHESSAPP_GOOGLE_CLIENT_ID": os.environ["ID"], "CHESSAPP_GOOGLE_CLIENT_SECRET": sys.stdin.readline().strip(), "CHESSAPP_PUBLIC_URL": os.environ["URL"]}
json.dump([{"name": k, "value": v, "slotSetting": False} for k, v in values.items()], sys.stdout)
' > "$tmp/settings.json"
az webapp config appsettings set -g "$group" -n "$name" --settings "@$tmp/settings.json" -o none
echo "Saved. The site is restarting; in a few minutes this should say \"google\":true:"
echo "  curl -s https://$host/session"
