#!/usr/bin/env bash

# Gestionnaire Waybar ; son démarrage arrête le Desktop Shell actif.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
waybar_dir="$config_home/waybar"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/deblestia"
state_file="$state_dir/active_waybar"
runtime_root="${XDG_RUNTIME_DIR:-/tmp}/deblestia/waybar-manager"
owner_file="$runtime_root/owner"
controller="$waybar_dir/nova-mini/controller.py"
mini_launcher="$waybar_dir/nova-mini/launch.sh"
mkdir -p "$runtime_root"
selection_lock="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/deblestia/ui-selection.lock"
if [ "${DEBLESTIA_UI_SELECTION_LOCK_HELD:-0}" != 1 ]; then
    mkdir -p "$(dirname "$selection_lock")"
    exec 8>"$selection_lock"
    flock -x 8
    export DEBLESTIA_UI_SELECTION_LOCK_HELD=1
fi

# Single serialized session startup: restore a selected Desktop Shell first;
# otherwise keep the shell at none and restore only the chosen Waybar profile.
if [ "${1:-}" = --session-start ]; then
    desktop_manager="$config_home/hypr/scripts/desktop-shell-mode.sh"
    desktop_selection="$(cat "$state_dir/active_desktop" 2>/dev/null || cat "$state_dir/ui-mode" 2>/dev/null || true)"
    case "$desktop_selection" in
        ''|none|off|'no panel'|'Aucun Desktop Shell')
            "$desktop_manager" none || exit $?
            exec "$0" --start
            ;;
        *)
            "$desktop_manager"
            exit $?
            ;;
    esac
fi

exec 9>"$runtime_root/manager.lock"
flock -x 9

profile_paths() {
    case "$1" in
        bar) config_name='[Deblestia] Bar'; style_name='[Deblestia] Bar.css' ;;
        nova2) config_name='[Deblestia] Nova 2'; style_name='[Deblestia] Nova 2.css' ;;
        *) return 1 ;;
    esac
    config_path="$waybar_dir/configs/$config_name"
    style_path="$waybar_dir/styles/$style_name"
}

start_time() {
    local stat rest
    [ -r "/proc/$1/stat" ] || return 1
    stat="$(cat "/proc/$1/stat")"
    rest="${stat##*) }"
    # /proc/PID/stat is a space-delimited kernel record; intentional field split.
    # shellcheck disable=SC2086
    set -- $rest
    printf '%s\n' "${20:-}"
}

process_running() {
    local stat rest state
    stat="$(cat "/proc/$1/stat" 2>/dev/null)" || return 1
    rest="${stat##*) }"
    read -r state _ <<<"$rest"
    [ "$state" != Z ] && [ "$state" != X ]
}

waybar_process_count() {
    local count
    count="$(pgrep -u "$UID" -x waybar 2>/dev/null | wc -l)"
    printf '%s\n' "${count//[[:space:]]/}"
}

managed_waybar_count() {
    python3 "$controller" status 2>/dev/null | jq 'length' 2>/dev/null || printf '0\n'
}

owner_valid() {
    local pid profile expected actual cmd
    [ -r "$owner_file" ] || return 1
    read -r pid profile expected <"$owner_file" || return 1
    [[ "$pid" =~ ^[0-9]+$ && "$expected" =~ ^[0-9]+$ ]] || return 1
    process_running "$pid" || return 1
    actual="$(start_time "$pid" 2>/dev/null || true)"
    [ -n "$actual" ] && [ "$actual" = "$expected" ] || return 1
    cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null || true)"
    if [[ "$profile" == nova2 || "$profile" == bar ]]; then
        [[ "$cmd" == *"$controller run --module"* ]]
    else
        [[ "$cmd" == *"waybar -c $waybar_dir/configs/"*" -s $waybar_dir/styles/"* ]]
    fi
}

write_owner() {
    local pid="$1" profile="$2" expected
    expected="$(start_time "$pid" 2>/dev/null || true)"
    [[ "$expected" =~ ^[0-9]+$ ]] || return 1
    printf '%s %s %s\n' "$pid" "$profile" "$expected" >"$owner_file"
    owner_valid
}

adopt_nova2_controller() {
    local pid cmd started profile
    while read -r pid cmd; do
        [ -n "$pid" ] || continue
        cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null || true)"
        [[ "$cmd" == *"$controller run --module"* ]] || continue
        profile=nova2
        [[ "$cmd" != *"--profile bar"* ]] || profile=bar
        started="$(start_time "$pid" 2>/dev/null || true)"
        [ -n "$started" ] || continue
        write_owner "$pid" "$profile" && return 0
    done < <(ps -C python3 -o pid=,comm= 2>/dev/null)
    return 1
}

stop_owned() {
    local pid profile expected
    if [ -x "$waybar_dir/deblestia-bar-island.sh" ]; then
        "$waybar_dir/deblestia-bar-island.sh" quit >/dev/null 2>&1 || true
    fi
    if ! owner_valid; then rm -f "$owner_file"; return 0; fi
    read -r pid profile expected <"$owner_file"
    if [[ "$profile" == nova2 || "$profile" == bar ]]; then
        if command -v python3 >/dev/null 2>&1; then
            python3 "$controller" stop >/dev/null 2>&1 || true
        fi
    else
        kill -TERM "$pid" 2>/dev/null || true
    fi
    for _ in {1..60}; do
        if ! process_running "$pid"; then rm -f "$owner_file"; return 0; fi
        sleep 0.1
    done
    if process_running "$pid" && owner_valid; then
        read -r pid profile expected <"$owner_file"
        if [[ "$profile" == nova2 || "$profile" == bar ]]; then
            printf "Le controleur Nova Mini %s ne repond pas a la demande d'arret; aucun enfant n'est tue.\n" \
                "$pid" >&2
            return 1
        fi
        kill -KILL "$pid" 2>/dev/null || true
    fi
    for _ in {1..20}; do
        if ! process_running "$pid"; then rm -f "$owner_file"; return 0; fi
        sleep 0.1
    done
    printf "Le proprietaire Waybar %s (%s) ne s'est pas arrete; etat conserve.\n" \
        "$pid" "$profile" >&2
    return 1
}

save_state() {
    local temporary
    mkdir -p "$state_dir"
    temporary="$(mktemp "$state_dir/.active-waybar.XXXXXX")"
    printf '%s\n' "$1" >"$temporary"
    mv -f "$temporary" "$state_file"
}

start_profile() {
    local profile="$1" rollback="${2:-0}" pid started='' previous_profile owned_profile
    local local_processes managed_processes
    local previous_desktop='' desktop_manager="$config_home/hypr/scripts/desktop-shell-mode.sh"
    if [ "$profile" = none ]; then stop_owned; save_state none; return 0; fi
    profile_paths "$profile" || { printf 'Profil Waybar inconnu : %s\n' "$profile" >&2; return 2; }
    if [ ! -r "$config_path" ] || [ ! -r "$style_path" ]; then
        printf 'Configuration ou style Waybar absent pour %s.\n' "$profile" >&2; return 1;
    fi
    jq -e . "$config_path" >/dev/null 2>&1 || {
        printf 'Configuration JSON invalide : %s\n' "$config_path" >&2; return 1;
    }
    if [[ "$profile" == nova2 || "$profile" == bar ]] && { [ ! -x "$mini_launcher" ] || [ ! -f "$controller" ]; }; then
        printf 'Lanceur Nova Mini incomplet : %s\n' "$mini_launcher" >&2; return 1
    fi
    if pgrep -u "$UID" -x waybar >/dev/null 2>&1 && ! owner_valid; then
        if [[ "$profile" != nova2 && "$profile" != bar ]] || ! adopt_nova2_controller; then
            printf 'Une Waybar non gérée est déjà active ; elle est laissée intacte.\n' >&2
            return 1
        fi
    fi
    previous_desktop="$(cat "$state_dir/active_desktop" 2>/dev/null || true)"
    if [ -x "$desktop_manager" ]; then
        if ! "$desktop_manager" none; then
            printf 'Impossible d’arrêter le Desktop Shell ; Waybar non démarrée.\n' >&2
            return 1
        fi
    elif [ -n "$previous_desktop" ] && [ "$previous_desktop" != none ]; then
        printf 'Gestionnaire Desktop Shell absent ; Waybar non démarrée.\n' >&2
        return 1
    fi
    previous_profile="$(cat "$state_file" 2>/dev/null || true)"
    if owner_valid; then
        read -r _ owned_profile _ <"$owner_file"
        previous_profile="$owned_profile"
        if [ "$owned_profile" = "$profile" ]; then
            local_processes="$(waybar_process_count)"
            managed_processes=1
            if [[ "$profile" == nova2 || "$profile" == bar ]]; then
                managed_processes="$(managed_waybar_count)"
            fi
            if [ "$local_processes" -gt "$managed_processes" ]; then
                stop_owned || return 1
                save_state none
                printf 'Plusieurs Waybar étaient actives; seule l’instance gérée a été arrêtée. Fermez les autres avant de relancer le profil.\n' >&2
                return 1
            fi
            save_state "$profile"
            return 0
        fi
        stop_owned || return 1
    fi
    if [[ "$profile" == nova2 || "$profile" == bar ]] && adopt_nova2_controller; then
        save_state "$profile"
        return 0
    fi
    if pgrep -u "$UID" -x waybar >/dev/null 2>&1; then
        printf 'Une Waybar non gérée est déjà active ; elle est laissée intacte.\n' >&2
        return 1
    fi
    if [[ "$profile" == nova2 || "$profile" == bar ]]; then
        if [ "$profile" = bar ]; then
            setsid "$mini_launcher" --profile bar 8>&- 9>&- >>"$runtime_root/bar-controller.log" 2>&1 &
        else
            setsid "$mini_launcher" --profile nova2 8>&- 9>&- >>"$runtime_root/nova2-controller.log" 2>&1 &
        fi
    else
        waybar -c "$config_path" -s "$style_path" 8>&- 9>&- >/dev/null 2>&1 &
    fi
    pid=$!
    for _ in {1..30}; do
        if [[ "$profile" == nova2 || "$profile" == bar ]]; then
            while read -r candidate; do
                cmd="$(tr '\0' ' ' <"/proc/$candidate/cmdline" 2>/dev/null || true)"
                if [[ "$cmd" == *"$controller run --module"* ]] && write_owner "$candidate" "$profile"; then
                    pid="$candidate"
                    started="$(start_time "$pid" 2>/dev/null || true)"
                    break
                fi
            done < <(ps -C python3 -o pid=,comm= 2>/dev/null | awk '{print $1}')
        else
            started="$(start_time "$pid" 2>/dev/null || true)"
            if [ -n "$started" ]; then write_owner "$pid" "$profile" || started=''; fi
        fi
        [ -n "$started" ] && break
        sleep 0.1
    done
    if [ -z "$started" ]; then
        printf 'Échec du démarrage Waybar (%s).\n' "$profile" >&2
        if [ "$rollback" = 0 ] && [ -n "$previous_profile" ] && [ "$previous_profile" != none ]; then
            printf 'Restauration du profil Waybar précédent : %s\n' "$previous_profile" >&2
            start_profile "$previous_profile" 1 9>&- || true
        fi
        return 1
    fi
    save_state "$profile"
}

selected="${1:-}"
case "$selected" in
    --session-start) ;; # Handled before taking the per-Waybar lock above.
    --start)
        if [ -f "$state_file" ]; then
            selected="$(cat "$state_file" 2>/dev/null || true)"
        else
            case "$(basename "$(readlink -f "$waybar_dir/config" 2>/dev/null || true)")" in
                '[Deblestia] Bar') selected=bar ;;
                '[Deblestia] Nova 2') selected=nova2 ;;
                *) selected=none ;;
            esac
            if [ "$selected" = none ]; then
                selected="$(cat "$state_dir/ui-mode" 2>/dev/null || true)"
            fi
        fi
        case "$selected" in
            nova2|'[Deblestia] Nova 2') selected=nova2 ;;
            bar|'[Deblestia] Bar') selected=bar ;;
            *) selected=none ;;
        esac
        start_profile "$selected"
        ;;
    --stop) stop_owned; save_state none ;;
    --reload)
        if owner_valid; then
            read -r pid profile _ <"$owner_file"
            if [[ "$profile" == nova2 || "$profile" == bar ]]; then
                python3 "$controller" status 2>/dev/null | jq -r '.[].pid // empty' |
                    while read -r pid; do
                        if [[ "$pid" =~ ^[0-9]+$ ]]; then kill -USR2 "$pid" 2>/dev/null || true; fi
                    done
            else
                kill -USR2 "$pid" 2>/dev/null || true
            fi
        fi
        ;;
    --status) if owner_valid; then cat "$owner_file"; else printf 'none\n'; fi ;;
    ''|--menu)
        selected="$(printf '%s\n' 'Deblestia Bar — Dock + Dynamic Island' \
            'Nova 2 — Waybar + Mini' 'Aucune Waybar' | rofi -dmenu -i -p 'Profil Waybar uniquement')"
        case "$selected" in
            'Deblestia Bar — Dock + Dynamic Island') selected=bar ;;
            'Nova 2 — Waybar + Mini') selected=nova2 ;;
            'Aucune Waybar') selected=none ;;
            *) exit 0 ;;
        esac
        start_profile "$selected"
        ;;
    *)
        case "$selected" in bar|nova2|none|off) [ "$selected" != off ] || selected=none ;;
            *) printf 'Usage: %s [--start|--stop|--reload|--status|--menu|bar|nova|nova2|none]\n' "$0" >&2; exit 2 ;;
        esac
        start_profile "$selected"
        ;;
esac
