#!/usr/bin/env bash
set -euo pipefail

action="${1:-toggle}"
waybar_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
island_script="$waybar_dir/deblestia-island/island.py"
runtime_dir="${XDG_RUNTIME_DIR:-/tmp}/deblestia"
sock="$runtime_dir/island.sock"
lock="$runtime_dir/island.lock"
mkdir -p "$runtime_dir"

send_cmd() {
    python3 - "$sock" "$1" <<'PY' 2>/dev/null
import socket, sys
sock_path, cmd = sys.argv[1], sys.argv[2]
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
    s.settimeout(0.8)
    s.connect(sock_path)
    s.sendall(cmd.encode() + b"\n")
PY
}

if [ "$action" = "quit" ] || [ "$action" = "stop" ]; then
    if [ -S "$sock" ]; then
        send_cmd "quit" || true
    fi
    exit 0
fi

if [ -S "$sock" ] && send_cmd "$action"; then
    exit 0
fi

exec 9>"$lock"
flock -n 9 || exit 0

if [ -S "$sock" ] && send_cmd "$action"; then
    exit 0
fi

[ -f "$island_script" ] || { printf 'Dynamic Island introuvable : %s\n' "$island_script" >&2; exit 1; }
initial_state="expanded"
[ "$action" = "glance" ] && initial_state="glance"
[ "$action" = "peek" ] && initial_state="peek"

setsid python3 "$island_script" --dock-host --state "$initial_state" 9>&- >/dev/null 2>&1 &
