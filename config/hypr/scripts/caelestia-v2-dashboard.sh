#!/usr/bin/env bash

set -u

state_file="${XDG_STATE_HOME:-$HOME/.local/state}/deblestia/active_desktop"
desktop="$(cat "$state_file" 2>/dev/null || true)"
if [ ! -f "$state_file" ]; then
    desktop="$(cat "${XDG_STATE_HOME:-$HOME/.local/state}/deblestia/ui-mode" 2>/dev/null || true)"
fi
case "$desktop" in
    debian-v2|immersive|'[CUSTOM] Debian Glass V2 - Immersive'|'Custom Debian V2 · Caelestia') ;;
    *)
        if command -v notify-send >/dev/null 2>&1; then
            notify-send "Caelestia non active" \
                "Ce bouton ne réveille pas Caelestia lorsque le Desktop Shell sélectionné est différent." \
                >/dev/null 2>&1 || true
        fi
        exit 0
        ;;
esac

exec hyprctl dispatch global caelestia:dashboard