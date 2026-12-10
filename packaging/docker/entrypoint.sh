#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# (after Emu Tracker 1.11.0's packaging/docker/entrypoint.sh, see docs/copied-from-emutracker.md)
# Runs OS Tracker's command line on /data as the user PUID:PGID (so the files on your share
# belong to you, not root).
#   no arguments:   ostracker update (what a scheduled run does)
#   arguments:      that command, e.g.  follow debian,  list,  explain,  verify
set -eu
APP=${OSTRACKER_APP:-/app}          # (both changeable for the tests, not meant to be set)
DATA=${OSTRACKER_DATA:-/data}

if [ "$(id -u)" = 0 ] && [ "$PUID" != 0 ]; then
    mkdir -p "${XDG_CONFIG_HOME:-/config}"
    chown "$PUID:$PGID" "${XDG_CONFIG_HOME:-/config}" "$DATA" 2>/dev/null || true
    exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups "$0" "$@"
fi
umask "${UMASK:-022}"

# The collection is always /data in here: the main download folder setting says so
if ! python3 - "$DATA" <<'PY'
import json, os, sys
from pathlib import Path
path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ostracker" / "settings.json"
try:
    settings = json.loads(path.read_text(encoding="utf-8"))
except (OSError, ValueError):
    settings = {}
sys.exit(0 if settings.get("root") == sys.argv[1] else 1)
PY
then
    python3 "$APP/ostracker.py" folder "$DATA" >/dev/null
fi

if [ $# = 0 ]; then
    # A scheduled run with nothing followed would do nothing, silently: say what to do instead
    if ! python3 - <<'PY'
import json, os, sys
from pathlib import Path
path = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "ostracker" / "settings.json"
try:
    sys.exit(0 if json.loads(path.read_text(encoding="utf-8")).get("follow") else 1)
except (OSError, ValueError):
    sys.exit(1)
PY
    then
        echo "OS Tracker: you don't follow anything yet. Choose what to download first, e.g.:"
        echo "    docker run --rm -v <your collection>:/data -v <your config>:/config \\"
        echo "        ghcr.io/decimus476/ostracker follow debian --edition netinst"
        echo "('list' shows every system, 'explain <id> --all' its editions.) Scheduled runs"
        echo "then download what you follow."
        exit 2
    fi
    exec python3 "$APP/ostracker.py" update --no-progress
fi
exec python3 "$APP/ostracker.py" "$@"
