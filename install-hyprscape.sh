#!/usr/bin/env bash
set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source_dir="$repo_dir/apps/workspaces/aurora/hyprscape"
install_dir="$HOME/.local/lib/hyprscape"
bin_dir="$HOME/.local/bin"
desktop_dir="${XDG_DATA_HOME:-$HOME/.local/share}/applications"

missing_packages() {
    local package
    for package in python3 playerctl pipewire-bin; do
        if ! dpkg-query -W -f='${Status}' "$package" 2>/dev/null | grep -q 'install ok installed'; then
            printf '%s\n' "$package"
        fi
    done
}

action="${1:-install}"
case "$action" in
    check)
        mapfile -t missing < <(missing_packages)
        if ! command -v qs >/dev/null 2>&1; then
            missing+=("quickshell (commande qs)")
        fi
        if ((${#missing[@]})); then
            printf 'Dépendances manquantes :\n%s\n' "$(printf '%s\n' "${missing[@]}")"
            exit 1
        fi
        printf 'Dépendances HyprScape disponibles.\n'
        ;;
    install)
        if ! command -v qs >/dev/null 2>&1; then
            printf 'Quickshell (qs) est requis. Installez-le depuis les instructions officielles de votre distribution, puis relancez cet installateur.\n' >&2
            exit 1
        fi
        mapfile -t missing < <(missing_packages)
        if ((${#missing[@]})); then
            printf 'Installation des dépendances : %s\n' "${missing[*]}"
            # Intentional system package installation initiated from the manager's Install action.
            sudo apt-get install -y "${missing[@]}"
        fi
        install -d "$install_dir" "$install_dir/database/migrations" "$install_dir/services" "$bin_dir" "$desktop_dir"
        install -m 0644 "$source_dir/shell.qml" "$install_dir/shell.qml"
        install -m 0644 "$source_dir/README.md" "$install_dir/README.md"
        install -m 0644 "$source_dir/services/qmldir" "$install_dir/services/qmldir"
        install -m 0644 "$source_dir/services/StorageService.qml" "$install_dir/services/StorageService.qml"
        install -m 0644 "$source_dir/database/storage_service.py" "$install_dir/database/storage_service.py"
        install -m 0644 "$source_dir/database/migrations/001_initial.sql" \
            "$install_dir/database/migrations/001_initial.sql"
        cat > "$bin_dir/hyprscape" <<EOF
#!/bin/sh
runtime_dir=\${XDG_RUNTIME_DIR:-\${XDG_CACHE_HOME:-\$HOME/.cache}}
mkdir -p "\$runtime_dir"
command -v qs >/dev/null 2>&1 || { printf 'HyprScape requiert Quickshell (commande qs).\\n' >&2; exit 127; }
exec flock -n "\$runtime_dir/hyprscape.lock" qs --no-duplicate --path "$install_dir/shell.qml" "\$@"
EOF
        chmod 0755 "$bin_dir/hyprscape"
        install -m 0644 "$source_dir/io.github.deblestia.HyprScape.desktop" \
            "$desktop_dir/io.github.deblestia.HyprScape.desktop"
        update-desktop-database "$desktop_dir" >/dev/null 2>&1 || true
        printf 'HyprScape installé. Lancez-le depuis le menu ou avec : hyprscape\n'
        printf 'Pour le démarrage automatique, copiez la ligne exec-once de apps/workspaces/aurora/hyprscape/README.md.\n'
        source "$repo_dir/core/update/record.sh"
        deblestia_update_record "hyprscape"
        ;;
    *)
        printf 'Usage : %s [check|install]\n' "$0" >&2
        exit 2
        ;;
esac
