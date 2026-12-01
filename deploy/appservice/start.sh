#!/bin/sh
# Starts as root only to prepare the permanent storage, then runs the app as an ordinary user.
set -eu
# Without permanent storage /home is part of the container and is wiped on every restart.
if ! grep -q ' /home ' /proc/mounts; then
  echo "Permanent storage is off. Set WEBSITES_ENABLE_APP_SERVICE_STORAGE=true in the app's settings." >&2
  exit 1
fi
mkdir -p /home/repertoire/backups
# App Service's storage usually ignores ownership (and lets everyone in the container write).
chown app:app /home/repertoire /home/repertoire/backups 2>/dev/null || true
if ! setpriv --reuid=app --regid=app --clear-groups sh -c 't=/home/repertoire/backups/.write-test && echo ok > $t && rm $t'; then
  echo "The app can't write to /home/repertoire/backups." >&2
  exit 1
fi
# One process: imports and training status live in memory.
exec setpriv --reuid=app --regid=app --clear-groups --no-new-privs \
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --timeout-graceful-shutdown 5
