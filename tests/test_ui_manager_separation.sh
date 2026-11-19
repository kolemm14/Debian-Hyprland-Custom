#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
cleanup() {
    "$tmp/config/waybar/deblestia-waybar-switch.sh" --stop >/dev/null 2>&1 || true
    "$tmp/config/hypr/scripts/desktop-shell-mode.sh" none >/dev/null 2>&1 || true
    while read -r pid; do kill "$pid" 2>/dev/null || true; done <"$tmp/runtime/waybar.pids"
    duplicate_pid="$(cat "$tmp/runtime/hyprscape-extra.pid" 2>/dev/null || true)"
    [[ -n "$duplicate_pid" ]] && kill "$duplicate_pid" 2>/dev/null || true
    rm -rf "$tmp"
}
trap cleanup EXIT

mkdir -p "$tmp/bin" "$tmp/home/.local/bin" "$tmp/home/.local/lib/hyprscape" \
    "$tmp/config/hypr/scripts" "$tmp/config/waybar/configs" "$tmp/config/waybar/styles" \
    "$tmp/config/waybar/nova-mini" "$tmp/state/deblestia" "$tmp/runtime"
cp "$repo/config/hypr/scripts/desktop-shell-mode.sh" "$tmp/config/hypr/scripts/"
cp "$repo/config/waybar/deblestia-waybar-switch.sh" "$tmp/config/waybar/"
cp "$repo/config/waybar/configs/[Deblestia] Bar" "$tmp/config/waybar/configs/"
cp "$repo/config/waybar/configs/[Deblestia] Nova" "$tmp/config/waybar/configs/"
cp "$repo/config/waybar/styles/[Deblestia] Bar.css" "$tmp/config/waybar/styles/"
cp "$repo/config/waybar/styles/[Deblestia] Nova.css" "$tmp/config/waybar/styles/"
touch "$tmp/home/.local/lib/hyprscape/shell.qml"
cat >"$tmp/home/.local/bin/hyprscape" <<'SH'
#!/usr/bin/env bash
exec qs --path "$HOME/.local/lib/hyprscape/shell.qml" "$@"
SH
cat >"$tmp/bin/waybar" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$$" >>"$XDG_RUNTIME_DIR/waybar.pids"
exec -a "waybar -c $2 -s $4" /bin/sleep 120
SH
cat >"$tmp/bin/pgrep" <<'SH'
#!/usr/bin/env bash
if [[ " $* " == *" -x waybar "* ]]; then
    active=0
    while read -r pid; do
        if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
            printf '%s\n' "$pid"
            active=1
        fi
    done <"$XDG_RUNTIME_DIR/waybar.pids"
    exit "$((1-active))"
fi
exec /usr/bin/pgrep "$@"
SH
cat >"$tmp/bin/hyprctl" <<'SH'
#!/usr/bin/env bash
if [[ "${1:-}" == dispatch && "${2:-}" == exec ]]; then
    "$HOME/.local/bin/hyprscape" 8>&- >/dev/null 2>&1 &
fi
exit 0
SH
cat >"$tmp/bin/qs" <<'SH'
#!/usr/bin/env bash
if [[ "${1:-}" == list ]]; then
    for state in "$XDG_RUNTIME_DIR/hyprscape.pid" "$XDG_RUNTIME_DIR/hyprscape-extra.pid"; do
        pid="$(cat "$state" 2>/dev/null || true)"
        if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
            printf 'Process ID: %s\nConfig path: %s\n' "$pid" "$HOME/.local/lib/hyprscape/shell.qml"
        fi
    done
    exit 0
fi
if [[ "${1:-}" == kill ]]; then
    target="${3:-}"
    for state in "$XDG_RUNTIME_DIR/hyprscape.pid" "$XDG_RUNTIME_DIR/hyprscape-extra.pid"; do
        if [[ "$(cat "$state" 2>/dev/null || true)" == "$target" ]]; then
            kill "$target" 2>/dev/null || true
            rm -f "$state"
        fi
    done
    exit 0
fi
printf '%s\n' "$$" >"$XDG_RUNTIME_DIR/hyprscape.pid"
exec -a "qs --path $HOME/.local/lib/hyprscape/shell.qml" /bin/sleep 120
SH
cat >"$tmp/bin/caelestia" <<'SH'
#!/usr/bin/env bash
exit 0
SH
chmod +x "$tmp/bin/waybar" "$tmp/bin/pgrep" "$tmp/bin/hyprctl" "$tmp/bin/qs" \
    "$tmp/bin/caelestia" "$tmp/home/.local/bin/hyprscape"
export PATH="$tmp/bin:$PATH"
export HOME="$tmp/home"
export XDG_CONFIG_HOME="$tmp/config"
export XDG_STATE_HOME="$tmp/state"
export XDG_RUNTIME_DIR="$tmp/runtime"
manager="$tmp/config/waybar/deblestia-waybar-switch.sh"
desktop_manager="$tmp/config/hypr/scripts/desktop-shell-mode.sh"
ui_bindings="$repo/config/hypr/deblestia-ui.conf"

grep -qx 'exec-once = ~/.config/waybar/deblestia-waybar-switch.sh --session-start' "$ui_bindings"
test "$(grep -c '^exec-once' "$ui_bindings")" -eq 1
grep -Eq '^bind = CTRL SHIFT, B, exec, ~/.config/waybar/deblestia-waybar-switch\.sh --menu$' "$ui_bindings"
grep -Eq '^bind = CTRL SHIFT, D, exec, ~/.config/hypr/scripts/desktop-shell-mode\.sh menu$' "$ui_bindings"

# Choosing Waybar stops the selected Desktop Shell and persists that choice.
printf 'hyprscape\n' >"$tmp/state/deblestia/active_desktop"
"$manager" bar
grep -qx none "$tmp/state/deblestia/active_desktop"
grep -qx bar "$tmp/state/deblestia/active_waybar"
waybar_owner="$(cat "$tmp/runtime/deblestia/waybar-manager/owner")"
waybar_pid="${waybar_owner%% *}"
kill -0 "$waybar_pid"

# A manager-owned Waybar plus a manually started duplicate must not persist.
"$tmp/bin/waybar" -c "$tmp/config/waybar/configs/[Deblestia] Bar" \
    -s "$tmp/config/waybar/styles/[Deblestia] Bar.css" &
manual_waybar_pid=$!
sleep 0.1
if "$manager" bar >/dev/null 2>&1; then
    echo 'Le gestionnaire a accepté deux Waybar simultanées.' >&2
    exit 1
fi
grep -qx none "$tmp/state/deblestia/active_waybar"
test "$(pgrep -u "$UID" -x waybar | wc -l)" -eq 1
kill "$manual_waybar_pid" 2>/dev/null || true
wait "$manual_waybar_pid" 2>/dev/null || true

# Choosing a Desktop Shell stops managed Waybar before launching the shell.
"$desktop_manager" hyprscape
grep -qx hyprscape "$tmp/state/deblestia/active_desktop"
grep -qx none "$tmp/state/deblestia/active_waybar"
if kill -0 "$waybar_pid" 2>/dev/null; then
    echo 'Waybar reste active avec un Desktop Shell.' >&2
    exit 1
fi
shell_pid="$(qs list --all | awk '/Process ID:/ { print $3; exit }')"
test -n "$shell_pid"

# Session restoration collapses duplicate instances of the same Desktop Shell.
exec -a "qs --path $HOME/.local/lib/hyprscape/shell.qml" /bin/sleep 120 &
duplicate_shell_pid=$!
printf '%s\n' "$duplicate_shell_pid" >"$tmp/runtime/hyprscape-extra.pid"
sleep 0.1
test "$(qs list --all | awk '/Process ID:/ { count++ } END { print count+0 }')" -eq 2
"$desktop_manager"
test "$(qs list --all | awk '/Process ID:/ { count++ } END { print count+0 }')" -eq 1
if kill -0 "$duplicate_shell_pid" 2>/dev/null; then
    echo 'La restauration a laissé un doublon de Desktop Shell.' >&2
    exit 1
fi
shell_pid="$(qs list --all | awk '/Process ID:/ { print $3; exit }')"

# Returning to no Desktop Shell stops the shell; the selected Waybar can run alone.
"$manager" nova
grep -qx none "$tmp/state/deblestia/active_desktop"
grep -qx nova "$tmp/state/deblestia/active_waybar"
if kill -0 "$shell_pid" 2>/dev/null; then
    echo 'Le Desktop Shell est resté actif après sélection Waybar.' >&2
    exit 1
fi
"$desktop_manager" none
grep -qx none "$tmp/state/deblestia/active_desktop"
waybar_owner="$(cat "$tmp/runtime/deblestia/waybar-manager/owner")"
kill -0 "${waybar_owner%% *}"

# Startup honors a stored none choice instead of restoring an old Desktop Shell.
"$manager" --session-start
grep -qx none "$tmp/state/deblestia/active_desktop"
grep -qx nova "$tmp/state/deblestia/active_waybar"

# If stale state names both, Desktop Shell wins and Waybar is stopped.
printf 'hyprscape\n' >"$tmp/state/deblestia/active_desktop"
printf 'bar\n' >"$tmp/state/deblestia/active_waybar"
"$manager" --session-start
grep -qx hyprscape "$tmp/state/deblestia/active_desktop"
grep -qx none "$tmp/state/deblestia/active_waybar"
if pgrep -u "$UID" -x waybar >/dev/null; then
    echo 'Waybar reste active pendant la restauration du Desktop Shell.' >&2
    exit 1
fi

# Simultaneous selector invocations serialize on the shared lock and settle
# into one valid state, regardless of which request acquires the lock first.
"$desktop_manager" none
"$manager" none
"$manager" bar &
waybar_request=$!
"$desktop_manager" hyprscape &
desktop_request=$!
wait "$waybar_request"
wait "$desktop_request"
desktop_state="$(cat "$tmp/state/deblestia/active_desktop")"
waybar_state="$(cat "$tmp/state/deblestia/active_waybar")"
shell_count="$(qs list --all | awk '/Process ID:/ { count++ } END { print count+0 }')"
if [ "$desktop_state" = hyprscape ]; then
    if [ "$waybar_state" != none ] || [ "$shell_count" -ne 1 ] ||
       [ -e "$tmp/runtime/deblestia/waybar-manager/owner" ]; then
        echo "État concurrent invalide : desktop=$desktop_state waybar=$waybar_state shells=$shell_count owner=$(cat "$tmp/runtime/deblestia/waybar-manager/owner" 2>/dev/null || true)" >&2
        exit 1
    fi
elif [ "$desktop_state" = none ]; then
    if [ "$waybar_state" != bar ] || [ "$shell_count" -ne 0 ] ||
       [ ! -s "$tmp/runtime/deblestia/waybar-manager/owner" ]; then
        echo "État concurrent invalide : desktop=$desktop_state waybar=$waybar_state shells=$shell_count owner=$(cat "$tmp/runtime/deblestia/waybar-manager/owner" 2>/dev/null || true)" >&2
        exit 1
    fi
else
    echo "État concurrent invalide : desktop=$desktop_state waybar=$waybar_state" >&2
    exit 1
fi

echo 'Desktop Shell / Waybar exclusivity and persistent none selection: OK'
