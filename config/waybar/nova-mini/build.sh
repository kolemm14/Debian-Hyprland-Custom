#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
target="${1:-${XDG_CACHE_HOME:-$HOME/.cache}/deblestia/nova-mini.so}"
mkdir -p "$(dirname "$target")"
# Compile to a temporary file so a running bar can keep its mapped old module.
temp="$(mktemp "${target}.XXXXXX")"
trap 'rm -f "$temp"' EXIT
cc -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-parameter -fPIC -shared \
    "$root/module.c" -o "$temp" $(pkg-config --cflags --libs gtk+-3.0 gtk-layer-shell-0) -lm
chmod 755 "$temp"
mv "$temp" "$target"
