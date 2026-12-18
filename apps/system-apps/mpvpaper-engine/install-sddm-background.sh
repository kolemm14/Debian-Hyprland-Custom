#!/usr/bin/env bash

set -euo pipefail

sddm_locale="${LANGUAGE:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}}"
case "${sddm_locale,,}" in fr*|fr_*|fr-*) SDDM_LANGUAGE=fr ;; *) SDDM_LANGUAGE=en ;; esac
printf() {
    local format="${1-}"
    if [ "$SDDM_LANGUAGE" = en ]; then
        case "$format" in
            'Cette commande doit être exécutée avec sudo ou pkexec.\n') format='Run this command with sudo or pkexec.\n' ;;
            'Image extraite introuvable : %s\n') format='Extracted image not found: %s\n' ;;
            'Thème SDDM simple_sddm_2 introuvable.\n') format='SDDM theme simple_sddm_2 not found.\n' ;;
            'Fond de connexion installé : %s\n') format='Login screen background installed: %s\n' ;;
        esac
    fi
    builtin printf "$format" "${@:2}"
}

image="${1:-}"
theme_dir="/usr/share/sddm/themes/simple_sddm_2"
theme_file="$theme_dir/Main.qml"
target="$theme_dir/login-background.jpeg"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
patch_file="$script_dir/sddm-background.patch"

if [ "$(id -u)" -ne 0 ]; then
    printf 'Cette commande doit être exécutée avec sudo ou pkexec.\n' >&2
    exit 1
fi
if [ ! -f "$image" ]; then
    printf 'Image extraite introuvable : %s\n' "$image" >&2
    exit 1
fi
if [ ! -f "$theme_file" ]; then
    printf 'Thème SDDM simple_sddm_2 introuvable.\n' >&2
    exit 1
fi

backup="$theme_file.before-mpvpaper-engine"
[ -f "$backup" ] || cp -a "$theme_file" "$backup"

if ! rg -q '^[[:space:]]*source: "login-background.jpeg"' "$theme_file"; then
    patch --forward -p1 -d / <"$patch_file"
fi

install -m 0644 "$image" "$target"
printf 'Fond de connexion installé : %s\n' "$target"
