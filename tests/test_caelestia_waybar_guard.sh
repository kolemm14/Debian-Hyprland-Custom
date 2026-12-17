#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
cleanup() { rm -rf "$tmp"; }
trap cleanup EXIT
mkdir -p "$tmp/bin" "$tmp/state/deblestia"
cat >"$tmp/bin/hyprctl" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$HYPRCTL_LOG"
STUB
cat >"$tmp/bin/notify-send" <<'STUB'
#!/usr/bin/env bash
exit 0
STUB
chmod +x "$tmp/bin/hyprctl" "$tmp/bin/notify-send"
export PATH="$tmp/bin:$PATH"
export HOME="$tmp/home"
export XDG_STATE_HOME="$tmp/state"
export HYPRCTL_LOG="$tmp/hyprctl.log"
mkdir -p "$HOME"
script="$repo/config/hypr/scripts/caelestia-v2-dashboard.sh"

# Selecting or running a Waybar profile must not wake Caelestia while another
# Desktop Shell (or no shell) is active.
printf 'none\n' >"$XDG_STATE_HOME/deblestia/active_desktop"
"$script"
test ! -e "$HYPRCTL_LOG"
printf 'nova-shell\n' >"$XDG_STATE_HOME/deblestia/active_desktop"
"$script"
test ! -e "$HYPRCTL_LOG"

# Preserve the dashboard control when Caelestia V2 is the selected Desktop Shell.
printf 'debian-v2\n' >"$XDG_STATE_HOME/deblestia/active_desktop"
"$script"
grep -qx 'dispatch global caelestia:dashboard' "$HYPRCTL_LOG"

# Legacy migration remains supported only while the canonical state is absent.
rm "$XDG_STATE_HOME/deblestia/active_desktop"
printf 'debian-v2\n' >"$XDG_STATE_HOME/deblestia/ui-mode"
: >"$HYPRCTL_LOG"
"$script"
grep -qx 'dispatch global caelestia:dashboard' "$HYPRCTL_LOG"
echo 'Caelestia Waybar action guard: OK'
