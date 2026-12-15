#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
RUNTIME_DIR=${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}
mkdir -p "$RUNTIME_DIR"
command -v qs >/dev/null 2>&1 || {
    printf 'HyprScape requiert Quickshell (commande qs).\n' >&2
    exit 127
}
exec flock -n "$RUNTIME_DIR/hyprscape.lock" qs --no-duplicate --path "$SCRIPT_DIR/shell.qml" "$@"
