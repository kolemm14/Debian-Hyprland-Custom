#!/usr/bin/env bash
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
build="$(mktemp -d)"
trap 'rm -rf "$build"' EXIT
cd "$root"
python3 -m unittest discover -s tests/nova-mini -v
bash config/waybar/nova-mini/build.sh "$build/nova-mini.so"
cc -std=c11 -O2 -Wall -Wextra -Werror tests/nova-mini/test_liquid.c -lm -o "$build/motion"
"$build/motion"
cc -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-parameter \
    tests/nova-mini/test_geometry.c -o "$build/geometry" \
    $(pkg-config --cflags --libs gtk+-3.0 gtk-layer-shell-0) -lm
"$build/geometry"
cc -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-parameter \
    tests/nova-mini/test_clock.c -o "$build/clock" \
    $(pkg-config --cflags --libs gtk+-3.0 gtk-layer-shell-0) -lm
"$build/clock"
if [[ -n "${NOVA_TEST_RUNTIME:-}" ]]; then
    cc -std=c11 -O2 -Wall -Wextra -Werror -Wno-unused-parameter \
        tests/nova-mini/test_interactions.c -o "$build/interactions" \
        $(pkg-config --cflags --libs gtk+-3.0 gtk-layer-shell-0) -lm
    python3 tests/nova-mini/native_driver.py --runtime "$NOVA_TEST_RUNTIME" --executable "$build/interactions"
    python3 tests/nova-mini/integration_supervisor.py --runtime "$NOVA_TEST_RUNTIME" --module "$build/nova-mini.so"
    python3 tests/nova-mini/integration.py --virtual-output --runtime "$NOVA_TEST_RUNTIME" --module "$build/nova-mini.so"
fi
