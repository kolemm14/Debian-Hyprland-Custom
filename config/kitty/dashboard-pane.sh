#!/usr/bin/env bash
set -eu
case "${1:-shell}" in
    editor)
        for editor in nvim vim vi; do
            if command -v "$editor" >/dev/null; then
                exec "$editor" -R -c 'set number laststatus=2' -c 'syntax on' "${2:-README.md}"
            fi
        done
        ;;
    manual) man kitty || true ;;
    cli)
        if [[ -x "$HOME/.local/bin/debian-custom-manager" ]]; then
            exec "$HOME/.local/bin/debian-custom-manager" --cli
        elif command -v debian-custom-manager >/dev/null 2>&1; then
            exec debian-custom-manager --cli
        fi
        printf 'HyprDebian CLI est introuvable. Installez debian-custom-manager.\n' >&2
        ;;
esac
exec "${SHELL:-/bin/bash}" -l
