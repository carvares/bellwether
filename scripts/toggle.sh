#!/bin/sh
# Stop the Bellwether widget when one runs, else start one. Linux and macOS (POSIX sh).
# It writes one word for the caller (the Herdr mod): "stopped" or "started".
# readlink -f follows a link to this script (for example from the Herdr mod folder) back to the repository.
root="$(dirname "$(dirname "$(readlink -f "$0")")")"
cd "$root" || exit 1
[ -x "$root/.venv/bin/python" ] || { echo "bellwether: $root/.venv/bin/python not found, run uv sync in $root" >&2; exit 1; }
# --stop tells the widget that runs to quit and waits for its end. Exit code 0: it stopped one. 3: none runs.
# Other codes: it did not stop the widget (4: a widget runs and does not answer). A start would then add nothing.
"$root/.venv/bin/python" -m bellwether --stop
case $? in
  0) echo stopped ;;
  3) "$root/scripts/start.sh" && echo started ;;
  *) echo "bellwether: the stop failed" >&2; exit 1 ;;
esac
