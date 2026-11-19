#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
module="${XDG_CACHE_HOME:-$HOME/.cache}/deblestia/nova-mini.so"
if [[ ! -f "$module" || "$root/module.c" -nt "$module" || "$root/liquid.h" -nt "$module" || "$root/compact.h" -nt "$module" || "$root/clock.h" -nt "$module" ]]; then
    if ! "$root/build.sh" "$module"; then
        printf 'Nova Mini : compilation impossible ; lancement annulé pour éviter une Waybar non gérée.\n' >&2
        exit 1
    fi
fi
exec python3 "$root/controller.py" run --module "$module"
