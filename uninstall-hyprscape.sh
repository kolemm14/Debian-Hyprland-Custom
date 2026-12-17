#!/usr/bin/env bash
set -euo pipefail

install_dir="$HOME/.local/lib/hyprscape"
bin_dir="$HOME/.local/bin"
desktop_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
rm -rf -- "$install_dir"
rm -f -- "$bin_dir/hyprscape" "$desktop_dir/io.github.deblestia.HyprScape.desktop"
update-desktop-database "$desktop_dir" >/dev/null 2>&1 || true
printf 'HyprScape retiré. La configuration utilisateur ~/.config/hyprscape est conservée.\n'

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$repo_dir/core/update/record.sh"
deblestia_update_record "hyprscape" forget
