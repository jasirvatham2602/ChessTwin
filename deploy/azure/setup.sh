#!/bin/sh
# Runs on the server, once (or again to change the password): asks for the site's address, its password and a
# contact for Lichess. Only a hash of the password is stored. Changing it signs everyone out.
set -eu
[ "$(id -u)" = 0 ] || { echo "Run with sudo." >&2; exit 1; }
dir=/opt/repertoire/config

ask() { printf '%s' "$1" >&2; IFS= read -r answer; printf '%s' "$answer"; }

site=$(ask "Site address (like myname.eastus2.cloudapp.azure.com): ")
case $site in ''|*[!A-Za-z0-9.-]*) echo "That isn't a plain host name (no https://, no slash)." >&2; exit 1;; esac
contact=$(ask "Contact for Lichess and Chess.com (email or username; sent with every import): ")
case $contact in ''|*[!A-Za-z0-9@._+-]*) echo "Use a plain email address or username." >&2; exit 1;; esac

trap 'stty echo 2>/dev/null || true' EXIT INT TERM
stty -echo 2>/dev/null || true
pw=$(ask "Password (12 characters or more): "); echo >&2
pw2=$(ask "Again: "); echo >&2
stty echo 2>/dev/null || true
[ "$pw" = "$pw2" ] || { echo "The passwords differ." >&2; exit 1; }
[ "${#pw}" -ge 12 ] || { echo "Too short." >&2; exit 1; }

# Through a pipe, so the password is never on a command line.
auth=$(printf '%s\n' "$pw" | docker run --rm -i --network none repertoire-app python -m app.auth)
case $auth in CHESSAPP_SITE_PASSWORD_HASH=scrypt:*) ;; *) echo "Could not hash the password." >&2; exit 1;; esac

umask 077
mkdir -p "$dir/caddy"
cat > "$dir/caddy/Caddyfile.new" <<EOF
$site {
	encode zstd gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		X-Frame-Options DENY
		Referrer-Policy same-origin
	}
	reverse_proxy app:8000
}
EOF
docker run --rm -v "$dir/caddy:/etc/caddy:ro" caddy:2-alpine caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new >/dev/null
mv "$dir/caddy/Caddyfile.new" "$dir/caddy/Caddyfile"
printf 'CHESSAPP_USER_AGENT=RepertoireCoach (contact: %s)\n%s\n' "$contact" "$auth" > "$dir/app.env"
echo "Saved."
# Already running: restart with the new settings.
if [ -n "$(docker ps -q --filter name=repertoire-web)" ]; then
  cd "$(dirname "$0")"
  docker compose up -d --force-recreate app
  docker compose restart web
  echo "Password updated."
fi
