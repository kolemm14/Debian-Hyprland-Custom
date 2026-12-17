#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
backup="$config_home/kitty/audio-backup-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$backup" "$config_home/hypr/scripts"
for name in kitty.conf tab_bar.py audio-meter.conf audio-dashboard.py audio-dashboard.conf dashboard-pane.sh open-audio-dashboard.sh; do
    if [[ -f "$config_home/kitty/$name" ]]; then
        cp -a "$config_home/kitty/$name" "$backup/"
    fi
done
if [[ -f "$config_home/hypr/scripts/WaybarCava.sh" ]]; then
    cp -a "$config_home/hypr/scripts/WaybarCava.sh" "$backup/"
fi
install -m 644 "$root/config/kitty/tab_bar.py" "$root/config/kitty/audio-meter.conf" "$config_home/kitty/"
install -m 755 "$root/config/hypr/scripts/WaybarCava.sh" "$root/config/hypr/scripts/waybar-cava-relay.py" "$config_home/hypr/scripts/"
if ! grep -Fqx 'include audio-meter.conf' "$config_home/kitty/kitty.conf" 2>/dev/null; then
    printf '\ninclude audio-meter.conf\n' >> "$config_home/kitty/kitty.conf"
fi
install -m 644 "$root/config/kitty/audio-dashboard.conf" "$config_home/kitty/"
install -m 755 "$root/config/kitty/audio-dashboard.py" "$root/config/kitty/dashboard-pane.sh" "$root/config/kitty/open-audio-dashboard.sh" "$config_home/kitty/"
shortcut="map ctrl+shift+f8 launch --type=background $config_home/kitty/open-audio-dashboard.sh"
if ! grep -Fqx "$shortcut" "$config_home/kitty/kitty.conf"; then
    printf '%s\n' "$shortcut" >> "$config_home/kitty/kitty.conf"
fi
printf 'Installé. Sauvegarde : %s\nOuvrir un nouveau terminal et recharger Waybar pour activer.\n' "$backup"
install -m 755 "$root/config/kitty/terminal-welcome.sh" "$config_home/kitty/"
if [[ -f "$HOME/.zshrc" ]]; then
    cp -a "$HOME/.zshrc" "$backup/zshrc"
    python3 - "$HOME/.zshrc" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
s = s.replace('fastfetch -c $HOME/.config/fastfetch/config-compact.jsonc',
              'bash "${XDG_CONFIG_HOME:-$HOME/.config}/kitty/terminal-welcome.sh"')
p.write_text(s)
PY
fi
