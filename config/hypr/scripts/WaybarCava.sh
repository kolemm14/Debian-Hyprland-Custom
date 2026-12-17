#!/usr/bin/env bash
# WaybarCava.sh — instances indépendantes par barre/sortie.
# Original concept by JaKooLit; cette variante sécurise le multi-écran.

set -euo pipefail

# Ensure cava exists
if ! command -v cava >/dev/null 2>&1; then
  echo "cava not found in PATH" >&2
  exit 1
fi

# 0..7 → ▁▂▃▄▅▆▇█
bar="▁▂▃▄▅▆▇█"
dict="s/;//g"
bar_length=${#bar}
for ((i = 0; i < bar_length; i++)); do
  dict+=";s/$i/${bar:$i:1}/g"
done

# Une clé différente empêche une barre de tuer le visualiseur d'une autre.
instance="${1:-default}"
instance="$(printf '%s' "$instance" | tr -c '[:alnum:]_.-' '_')"
runtime_root="${XDG_RUNTIME_DIR:-/tmp}/deblestia/waybar-cava"
mkdir -p "$runtime_root"
pidfile="$runtime_root/${instance}.pid"

proc_start_time() {
  local stat rest
  stat="$(cat "/proc/$1/stat" 2>/dev/null)" || return 1
  rest="${stat##*) }"
  local -a fields
  read -r -a fields <<<"$rest"
  printf '%s\n' "${fields[19]:-}"
}

if [[ -f "$pidfile" ]]; then
  read -r oldpid old_start <"$pidfile" || true
  current_old_start="$(proc_start_time "${oldpid:-}" 2>/dev/null || true)"
  if [[ "${oldpid:-}" =~ ^[0-9]+$ ]] && kill -0 "$oldpid" 2>/dev/null &&
      { [[ -z "${old_start:-}" ]] || [[ "$current_old_start" = "$old_start" ]]; } && \
      tr '\0' ' ' <"/proc/$oldpid/cmdline" 2>/dev/null | grep -Fq 'WaybarCava.sh'; then
    kill "$oldpid" 2>/dev/null || true
    for _ in {1..40}; do
      current_old_start="$(proc_start_time "$oldpid" 2>/dev/null || true)"
      [[ "$current_old_start" = "$old_start" ]] || break
      sleep 0.05
    done
    current_old_start="$(proc_start_time "$oldpid" 2>/dev/null || true)"
    if [[ "$current_old_start" = "$old_start" ]]; then
      printf 'Ancienne instance Cava non arrêtée pour %s ; aucune nouvelle instance lancée.\n' \
        "$instance" >&2
      exit 1
    fi
    # Legacy scripts left Cava as a direct child. After the exact script PID is
    # gone, stop only matching Cava commands that still consume this instance's
    # temporary config; never scan or signal unrelated Cava processes.
    while read -r legacy_cava; do
      [[ "$legacy_cava" =~ ^[0-9]+$ ]] || continue
      legacy_cmd="$(tr '\0' ' ' <"/proc/$legacy_cava/cmdline" 2>/dev/null || true)"
      legacy_cmd="${legacy_cmd% }"
      [[ "$legacy_cmd" == "cava -p $runtime_root/${instance}."*.conf ]] || continue
      legacy_start="$(proc_start_time "$legacy_cava" 2>/dev/null || true)"
      [[ -n "$legacy_start" ]] || continue
      kill -TERM "$legacy_cava" 2>/dev/null || true
      for _ in {1..20}; do
        [[ "$(proc_start_time "$legacy_cava" 2>/dev/null || true)" = "$legacy_start" ]] || break
        sleep 0.05
      done
      if [[ "$(proc_start_time "$legacy_cava" 2>/dev/null || true)" = "$legacy_start" ]]; then
        kill -KILL "$legacy_cava" 2>/dev/null || true
      fi
    done < <(pgrep -u "$UID" -x cava 2>/dev/null || true)
  fi
fi

# Unique temp config + cleanup on exit
config_file="$(mktemp "$runtime_root/${instance}.XXXXXX.conf")"
pipeline_pid=''
parent_pid="$(awk '{print $4}' "/proc/$$/stat" 2>/dev/null || true)"
parent_start=''
if [[ "$parent_pid" =~ ^[0-9]+$ ]]; then
  parent_stat="$(cat "/proc/$parent_pid/stat" 2>/dev/null || true)"
  parent_rest="${parent_stat##*) }"
  read -r -a parent_fields <<<"$parent_rest"
  parent_start="${parent_fields[19]:-}"
fi

proc_parent_pid() {
  local stat rest
  stat="$(cat "/proc/$1/stat" 2>/dev/null)" || return 1
  rest="${stat##*) }"
  local -a fields
  read -r -a fields <<<"$rest"
  printf '%s\n' "${fields[1]:-}"
}

cleanup() {
  local current_pid current_start
  if [[ "$pipeline_pid" =~ ^[0-9]+$ ]] && kill -0 "$pipeline_pid" 2>/dev/null; then
    kill -TERM -- "-$pipeline_pid" 2>/dev/null || true
    for _ in {1..30}; do
      kill -0 "$pipeline_pid" 2>/dev/null || break
      sleep 0.1
    done
    kill -KILL -- "-$pipeline_pid" 2>/dev/null || true
    wait "$pipeline_pid" 2>/dev/null || true
  fi
  rm -f "$config_file"
  current_pid="$(cat "$pidfile" 2>/dev/null || true)"
  current_start="$(proc_start_time "$$" 2>/dev/null || true)"
  if [[ "$current_pid" = "$$ $current_start" ]]; then
    rm -f "$pidfile"
  fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

relay="$(dirname "${BASH_SOURCE[0]}")/waybar-cava-relay.py"
bars=8
if command -v python3 >/dev/null 2>&1 && [[ -f "$relay" ]]; then bars=40; fi

cat >"$config_file" <<EOF
[general]
framerate = 30
bars = $bars

[input]
method = pulse
source = auto

[output]
method = raw
raw_target = /dev/stdout
data_format = ascii
ascii_max_range = 7
EOF

# The pipeline has its own process group so a Waybar shutdown cannot orphan
# Cava, sed, or the relay process.
relay="$(dirname "${BASH_SOURCE[0]}")/waybar-cava-relay.py"
has_relay=0
if command -v python3 >/dev/null 2>&1 && [[ -f "$relay" ]]; then has_relay=1; fi
# shellcheck disable=SC2016
setsid bash -o pipefail -c '
  config_file=$1 dict=$2 relay=$3 bars_file=$4 has_relay=$5
  if [[ "$has_relay" = 1 ]]; then
    cava -p "$config_file" | sed -u "$dict" | python3 "$relay" "$bars_file"
  else
    cava -p "$config_file" | sed -u "$dict"
  fi
' _ "$config_file" "$dict" "$relay" "$runtime_root/${instance}.bars" "$has_relay" &
pipeline_pid=$!
started="$(proc_start_time "$pipeline_pid" 2>/dev/null || true)"
if [[ "$started" =~ ^[0-9]+$ ]]; then
  printf '%s %s\n' "$$" "$(proc_start_time "$$")" >"$pidfile"
fi

while kill -0 "$pipeline_pid" 2>/dev/null; do
  current_parent="$(proc_parent_pid "$$" 2>/dev/null || true)"
  current_parent_start=''
  if [[ "$current_parent" =~ ^[0-9]+$ ]]; then
    current_parent_start="$(proc_start_time "$current_parent" 2>/dev/null || true)"
  fi
  if [[ "$parent_pid" =~ ^[0-9]+$ ]] && \
      { [[ "$current_parent" != "$parent_pid" ]] || [[ "$current_parent_start" != "$parent_start" ]]; }; then
    printf "Le processus appelant Cava a disparu; arret de l'instance %s.\n" "$instance" >&2
    exit 0
  fi
  sleep 0.25
done
wait "$pipeline_pid"
