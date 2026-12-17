#!/usr/bin/env bash
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
state_home="${XDG_STATE_HOME:-$HOME/.local/state}"
settings="$config_home/waybar/clipboard-settings.json"
state_dir="$state_home/deblestia"
mkdir -p "$config_home/waybar" "$state_dir"
chmod 700 "$state_dir"

enabled=0
if [[ -f "$settings" ]]; then
    enabled="$(python3 - "$settings" <<'PY'
import json, sys
try:
    value = json.load(open(sys.argv[1], encoding="utf-8"))
    print("1" if value.get("capture_enabled") is True else "0")
except (OSError, ValueError, AttributeError):
    print("0")
PY
)"
fi

case "${1:-menu}" in
    enable|disable)
        python3 - "$settings" "$([[ ${1} == enable ]] && printf true || printf false)" <<'PY'
import json, os, sys, tempfile
path, enabled = sys.argv[1:]
os.makedirs(os.path.dirname(path), exist_ok=True)
try:
    with open(path, encoding="utf-8") as stream:
        current = json.load(stream)
    if not isinstance(current, dict): current = {}
except (OSError, ValueError):
    current = {}
current["capture_enabled"] = enabled == "true"
fd, temporary = tempfile.mkstemp(prefix=".clipboard-settings-", dir=os.path.dirname(path), text=True)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(current, stream, indent=2)
        stream.write("\n")
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)
finally:
    if os.path.exists(temporary): os.unlink(temporary)
PY
        if [[ ${1} == enable ]]; then
            notify-send "Nova 2" "Suivi du presse-papiers activé" 2>/dev/null || true
            if command -v wl-paste >/dev/null && command -v cliphist >/dev/null; then
                wl-paste --watch cliphist store >/dev/null 2>&1 &
                echo $! > "$state_dir/clipboard-watcher.pid"
            fi
        else
            if [[ -f "$state_dir/clipboard-watcher.pid" ]]; then
                watcher_pid="$(cat "$state_dir/clipboard-watcher.pid")"
                kill "$watcher_pid" 2>/dev/null || true
                rm -f "$state_dir/clipboard-watcher.pid"
            fi
            notify-send "Nova 2" "Suivi du presse-papiers désactivé" 2>/dev/null || true
        fi
        ;;
    menu)
        if [[ "$enabled" != 1 ]]; then
            choice="$(printf 'Activer le suivi du presse-papiers\nAnnuler' | rofi -dmenu -i -p 'Nova · Presse-papiers')" || exit 0
            [[ "$choice" == "Activer le suivi du presse-papiers" ]] && exec "$0" enable
            exit 0
        fi
        command -v cliphist >/dev/null && command -v wl-copy >/dev/null || {
            notify-send "Nova 2" "Installez cliphist et wl-clipboard pour utiliser le presse-papiers" 2>/dev/null || true
            exit 1
        }
        selection="$(cliphist list | rofi -dmenu -i -p 'Nova · Presse-papiers')" || exit 0
        [[ -n "$selection" ]] && cliphist decode <<< "$selection" | wl-copy
        ;;
    *)
        printf 'Usage: %s {menu|enable|disable}\n' "$0" >&2
        exit 2
        ;;
esac
