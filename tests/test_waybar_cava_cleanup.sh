#!/usr/bin/env bash
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tmp="$(mktemp -d)"
cleanup() {
    if [[ -n "${wrapper_pid:-}" ]]; then
        kill -TERM "$wrapper_pid" 2>/dev/null || true
        wait "$wrapper_pid" 2>/dev/null || true
    fi
    if [[ -f "$tmp/cava.pid" ]]; then
        kill -KILL "$(cat "$tmp/cava.pid")" 2>/dev/null || true
    fi
    rm -rf "$tmp"
}
trap cleanup EXIT

mkdir -p "$tmp/bin" "$tmp/runtime"
cat >"$tmp/bin/cava" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$$" >"$TEST_CAVA_PID"
trap 'exit 0' TERM INT
while :; do
    printf '00000000\n'
    sleep 1
done
STUB
chmod +x "$tmp/bin/cava"

export HOME="$tmp/home"
export TEST_CAVA_PID="$tmp/cava.pid"
export XDG_RUNTIME_DIR="$tmp/runtime"
export PATH="$tmp/bin:/usr/bin:/bin"
mkdir -p "$HOME"

bash -c '"$1" cleanup-test' _ "$repo/config/hypr/scripts/WaybarCava.sh" \
    >"$tmp/wrapper.log" 2>&1 &
wrapper_pid=$!
pidfile="$XDG_RUNTIME_DIR/deblestia/waybar-cava/cleanup-test.pid"
for _ in {1..100}; do
    [[ -s "$pidfile" && -s "$TEST_CAVA_PID" ]] && break
    sleep 0.05
done
[[ -s "$pidfile" && -s "$TEST_CAVA_PID" ]] || {
    cat "$tmp/wrapper.log" >&2
    echo 'La simulation Cava ne s est pas initialisee.' >&2
    exit 1
}
script_pid="$(awk '{print $1}' "$pidfile")"
cava_pid="$(cat "$TEST_CAVA_PID")"

# Simulate Waybar's launcher disappearing without forwarding a signal to its
# child module script; the script must notice reparenting and clean its group.
kill -TERM "$wrapper_pid"
wait "$wrapper_pid" 2>/dev/null || true
wrapper_pid=''

for _ in {1..100}; do
    if [[ ! -e "/proc/$script_pid" && ! -e "/proc/$cava_pid" ]]; then break; fi
    sleep 0.05
done
if [[ -e "/proc/$script_pid" || -e "/proc/$cava_pid" ]]; then
    ps -p "$script_pid,$cava_pid" -o pid,ppid,pgid,stat,args >&2 || true
    echo 'Un processus Cava ou son superviseur a survécu à la fermeture du wrapper.' >&2
    exit 1
fi
[[ ! -e "$pidfile" ]] || {
    echo 'Le pidfile Cava n a pas ete nettoye.' >&2
    exit 1
}
echo 'Waybar Cava owner cleanup: OK'
