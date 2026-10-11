#!/usr/bin/env bash
set -euo pipefail
config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
kitty_dir="$config_home/kitty"
session="$(mktemp "${XDG_RUNTIME_DIR:-/tmp}/kitty-audio-session.XXXXXX")"
trap 'rm -f "$session"' EXIT
# Build the full-width bottom pane first, then divide only the upper pane.
cat > "$session" <<SESSION
new_tab Studio
layout splits
launch --title Shell --var window=work
launch --location=hsplit --bias=23 --title Spectrum --allow-remote-control python3 "$kitty_dir/audio-dashboard.py" "${1:-README.md}"
focus_matching_window var:window=work
SESSION
kitty --class kitty-audio-dashboard --config "$kitty_dir/kitty.conf" --config "$kitty_dir/audio-dashboard.conf" --session "$session" --start-as=maximized
