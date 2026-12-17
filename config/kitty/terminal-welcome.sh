#!/usr/bin/env bash
# Keep the full Debian welcome; stack the logo in narrow panes.
command -v fastfetch >/dev/null || exit 0
width="${COLUMNS:-$(tput cols 2>/dev/null || echo 80)}"
[[ "$width" =~ ^[0-9]+$ ]] || width=80
config="${XDG_CONFIG_HOME:-$HOME/.config}/fastfetch/config-compact.jsonc"
options=(--logo debian --disable-linewrap false)
[[ -f "$config" ]] && options=(-c "$config" "${options[@]}")
if (( width < 110 )); then
    options+=(--logo-position top)
fi
exec fastfetch "${options[@]}"
