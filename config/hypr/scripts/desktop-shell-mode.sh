#!/usr/bin/env bash

# Gestionnaire Desktop Shell ; un shell actif exclut Waybar.
set -u

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/deblestia"
state_file="$state_dir/active_desktop"
legacy_state_file="$state_dir/ui-mode"
waybar_manager="$config_home/waybar/deblestia-waybar-switch.sh"
selection_lock="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}/deblestia/ui-selection.lock"
if [ "${DEBLESTIA_UI_SELECTION_LOCK_HELD:-0}" != 1 ]; then
    mkdir -p "$(dirname "$selection_lock")"
    exec 8>"$selection_lock"
    flock -x 8
    export DEBLESTIA_UI_SELECTION_LOCK_HELD=1
fi
hypr_scripts="$config_home/hypr/scripts"
suite="$config_home/waybar/debian-glass-suite.sh"
mode="${1:-}"
explicit_selection=0
[ -n "$mode" ] && explicit_selection=1
if [ "$mode" = menu ] || [ -z "$mode" ]; then
    if [ "$mode" = menu ]; then
        mode="$(printf '%s\n' 'Aucun Desktop Shell' 'Custom Debian V2 · Caelestia' \
            'Nova Shell Custom Debian · Quickshell' 'HyprScape · Dynamic Island' |
            rofi -dmenu -i -p 'Desktop Shell' -theme "$config_home/rofi/DebianGlass.rasi")"
        [ -n "$mode" ] || exit 0
    else
        mode="$(cat "$state_file" 2>/dev/null || cat "$legacy_state_file" 2>/dev/null || true)"
    fi
fi
persist_state="$explicit_selection"
if [ ! -f "$state_file" ] && [ -f "$legacy_state_file" ]; then
    persist_state=1
fi
v2_layout="[CUSTOM] Debian Glass V2 - Immersive"
caelestia_launcher="$hypr_scripts/caelestia-v2-launch.sh"
nova_launcher="$hypr_scripts/deblestia-nova-shell-launch.sh"
hyprscape_launcher="$HOME/.local/bin/hyprscape"
hyprscape_script="$HOME/.local/lib/hyprscape/shell.qml"

set_hypr_keyword() {
    hyprctl keyword "$1" "$2" >/dev/null 2>&1 || true
}

apply_caelestia_windows() {
    set_hypr_keyword general:layout dwindle
    set_hypr_keyword general:gaps_in 5
    set_hypr_keyword general:gaps_out 8
    set_hypr_keyword general:border_size 2
    set_hypr_keyword decoration:rounding 16
    set_hypr_keyword decoration:active_opacity 0.98
    set_hypr_keyword decoration:inactive_opacity 0.92
    set_hypr_keyword dwindle:preserve_split true
    set_hypr_keyword dwindle:smart_split true
    set_hypr_keyword dwindle:smart_resizing true
    set_hypr_keyword dwindle:use_active_for_splits true
}

restore_debian_windows() {
    set_hypr_keyword general:layout dwindle
    set_hypr_keyword general:gaps_in 6
    set_hypr_keyword general:gaps_out 12
    set_hypr_keyword general:border_size 2
    set_hypr_keyword decoration:rounding 8
    set_hypr_keyword decoration:active_opacity 1.0
    set_hypr_keyword decoration:inactive_opacity 1.0
}

stop_caelestia() {
    local config_path
    if [ -x "$HOME/.nix-profile/bin/caelestia" ]; then
        config_path="$(find "$HOME/.nix-profile" -path '*/caelestia-shell/shell.qml' -print -quit 2>/dev/null || true)"
    fi
    if [ -n "${config_path:-}" ] && [ -x "$HOME/.nix-profile/bin/caelestia" ]; then
        "$HOME/.nix-profile/bin/caelestia" shell -k >/dev/null 2>&1 || true
    elif command -v caelestia >/dev/null 2>&1; then
        caelestia shell -k >/dev/null 2>&1 || true
    fi
    if command -v qs >/dev/null 2>&1; then
        while read -r caelestia_pid; do
            [ -n "$caelestia_pid" ] || continue
            qs kill --pid "$caelestia_pid" >/dev/null 2>&1 || true
            for _ in {1..20}; do
                if ! kill -0 "$caelestia_pid" 2>/dev/null; then break; fi
                sleep 0.05
            done
            if kill -0 "$caelestia_pid" 2>/dev/null; then
                local actual_cmd
                actual_cmd="$(tr '\0' ' ' <"/proc/$caelestia_pid/cmdline" 2>/dev/null || true)"
                [[ "$actual_cmd" == *quickshell* ]] && kill "$caelestia_pid" >/dev/null 2>&1 || true
            fi
        done < <(
            qs list --all 2>/dev/null | awk '
                /Process ID:/ { pid = $3 }
                /Config path:.*caelestia-shell/ { print pid }
            '
        )
    fi
}

caelestia_running() {
    command -v qs >/dev/null 2>&1 || return 1
    qs list --all 2>/dev/null | grep -Eq 'Config path:.*caelestia-shell'
}

desktop_instance_count() {
    local pattern="$1"
    command -v qs >/dev/null 2>&1 || { printf '0\n'; return; }
    qs list --all 2>/dev/null | awk -v pattern="$pattern" '
        /Config path:/ && index($0, pattern) { count++ }
        END { print count+0 }
    '
}

nova_running() {
    command -v qs >/dev/null 2>&1 || return 1
    qs list --all 2>/dev/null | grep -Eq 'Config path:.*/deblestia-nova/shell\.qml'
}

hyprscape_running() {
    command -v qs >/dev/null 2>&1 || return 1
    qs list --all 2>/dev/null | grep -Fq "Config path: $hyprscape_script"
}

stop_hyprscape() {
    local pid
    command -v qs >/dev/null 2>&1 || return 0
    while read -r pid; do
        [ -n "$pid" ] || continue
        qs kill --pid "$pid" >/dev/null 2>&1 || true
    done < <(
        qs list --all 2>/dev/null | awk -v path="$hyprscape_script" '
            /Process ID:/ { pid = $3 }
            index($0, "Config path: " path) { print pid }
        '
    )
}

stop_auxiliary_panels() {
    # Preserve the installed Debian Glass auxiliary-panel cleanup. Its `off`
    # action stops only the dock/settings controllers and leaves Waybar intact.
    if [ -x "$suite" ]; then
        "$suite" off >/dev/null 2>&1 || true
    fi
}

stop_nova() {
    local nova_pid

    command -v qs >/dev/null 2>&1 || return 0
    while read -r nova_pid; do
        [ -n "$nova_pid" ] || continue
        qs kill --pid "$nova_pid" >/dev/null 2>&1 || true
        # Un démon Quickshell persistant peut recréer la même interface après
        # `qs kill`; terminer uniquement le PID associé à la configuration Nova.
        kill "$nova_pid" >/dev/null 2>&1 || true
    done < <(
        qs list --all 2>/dev/null | awk '
            /Process ID:/ { pid = $3 }
            /Config path:.*\/deblestia-nova\/shell\.qml/ { print pid }
        '
    )
}

resume_previous() {
    local failure_status="$1"
    if [ "${DEBLESTIA_NO_ROLLBACK:-0}" != 1 ] && [ "$previous_mode" != "$canonical_mode" ]; then
        printf 'Restauration du Desktop Shell precedent : %s\n' "$previous_mode" >&2
        DEBLESTIA_NO_ROLLBACK=1 "$0" "$previous_mode" || \
            printf 'Echec de la restauration du Desktop Shell precedent.\n' >&2
    fi
    return "$failure_status"
}

case "$mode" in
    debian-v2|'[CUSTOM] Debian Glass V2 - Immersive') mode="$v2_layout" ;;
    nova-shell) mode='nova-shell' ;;
    hyprscape) mode='hyprscape' ;;
    ''|none|off|'no panel'|nova2|bar|nova-lite|'[Deblestia] Nova 2') mode='none' ;;
    'Aucun Desktop Shell') mode='none' ;;
    'Custom Debian V2 · Caelestia') mode="$v2_layout" ;;
    'Nova Shell Custom Debian · Quickshell') mode='nova-shell' ;;
    'HyprScape · Dynamic Island') mode='hyprscape' ;;
    *) printf 'Desktop Shell inconnu : %s\n' "$mode" >&2; exit 2 ;;
esac

case "$mode" in
    "$v2_layout") canonical_mode=debian-v2 ;;
    nova-shell|hyprscape|none) canonical_mode="$mode" ;;
    *) canonical_mode=none ;;
esac
previous_mode="$(cat "$state_file" 2>/dev/null || cat "$legacy_state_file" 2>/dev/null || true)"
previous_waybar="$(cat "$state_dir/active_waybar" 2>/dev/null || true)"
case "$previous_mode" in
    debian-v2|immersive|'[CUSTOM] Debian Glass V2 - Immersive'|'Custom Debian V2 · Caelestia') previous_mode=debian-v2 ;;
    nova-shell|'Nova Shell Custom Debian · Quickshell') previous_mode=nova-shell ;;
    hyprscape|'HyprScape · Dynamic Island') previous_mode=hyprscape ;;
    *) previous_mode=none ;;
esac

save_state() {
    local temporary
    mkdir -p "$state_dir"
    temporary="$(mktemp "$state_dir/.active-desktop.XXXXXX")"
    printf '%s\n' "$1" >"$temporary"
    mv -f "$temporary" "$state_file"
}

rollback_previous() {
    local failure_status="$1"
    if [ "${DEBLESTIA_NO_ROLLBACK:-0}" != 1 ] && [ "$previous_mode" != "$canonical_mode" ]; then
        printf 'Restauration du Desktop Shell précédent : %s\n' "$previous_mode" >&2
        DEBLESTIA_NO_ROLLBACK=1 "$0" "$previous_mode" || \
            printf 'Échec de la restauration du Desktop Shell précédent.\n' >&2
    fi
    if [ "$previous_mode" = none ] && [ -n "$previous_waybar" ] && [ "$previous_waybar" != none ] &&
       [ -x "$waybar_manager" ]; then
        DEBLESTIA_UI_SELECTION_LOCK_HELD=1 "$waybar_manager" "$previous_waybar" || \
            printf 'Échec de la restauration du profil Waybar précédent.\n' >&2
    fi
    return "$failure_status"
}

if [ -z "${1:-}" ]; then
    case "$mode" in
        "$v2_layout")
            if caelestia_running && [ "$(desktop_instance_count caelestia-shell)" -eq 1 ]; then exit 0; fi
            ;;
        nova-shell)
            if nova_running && [ "$(desktop_instance_count /deblestia-nova/shell.qml)" -eq 1 ]; then exit 0; fi
            ;;
        hyprscape)
            if hyprscape_running && [ "$(desktop_instance_count "$hyprscape_script")" -eq 1 ]; then exit 0; fi
            ;;
    esac
fi
if [ -z "${1:-}" ] && [ "$mode" = none ]; then
    if [ ! -f "$legacy_state_file" ] || [ -f "$state_file" ]; then
        exit 0
    fi
    # Continue once to close the legacy shell and commit its migrated state.
fi
if [ "$mode" = hyprscape ] && [ ! -x "$hyprscape_launcher" ]; then
    if command -v notify-send >/dev/null 2>&1; then
        notify-send "Deblestia UI" \
            "Installez HyprScape depuis Debian Custom Manager avant de le sélectionner." || true
    fi
    exit 1
fi

if [ "$mode" = "$v2_layout" ] && [ ! -x "$caelestia_launcher" ]; then
    printf 'Lanceur Caelestia indisponible : %s\n' "$caelestia_launcher" >&2
    exit 1
fi
if [ "$mode" = "$v2_layout" ] && [ ! -x "$HOME/.nix-profile/bin/caelestia" ] &&
   ! command -v caelestia >/dev/null 2>&1 && ! command -v qs >/dev/null 2>&1; then
    printf 'Caelestia/Quickshell indisponible ; Desktop Shell inchangé.\n' >&2
    exit 1
fi
if [ "$mode" = nova-shell ] && [ ! -x "$nova_launcher" ]; then
    printf 'Lanceur Nova Shell indisponible : %s\n' "$nova_launcher" >&2
    exit 1
fi
if [ "$mode" = nova-shell ] && ! command -v qs >/dev/null 2>&1; then
    printf 'Quickshell (qs) indisponible ; Desktop Shell inchangé.\n' >&2
    exit 1
fi

# Arrêter Waybar avant tout lancement de Desktop Shell pour éviter leur
# chevauchement. Une instance Waybar non gérée fait échouer le changement.
if [ "$mode" != none ]; then
    if [ -x "$waybar_manager" ] && ! "$waybar_manager" --stop; then
        printf 'Impossible d’arrêter Waybar ; Desktop Shell non démarré.\n' >&2
        exit 1
    fi
    if pgrep -u "$UID" -x waybar >/dev/null 2>&1; then
        printf 'Une Waybar non gérée reste active ; Desktop Shell non démarré.\n' >&2
        exit 1
    fi
fi

# HyprScape est une interface à part entière : ferme toute ancienne instance
# avant d'arrêter le shell actuellement sélectionné.
stop_auxiliary_panels
stop_hyprscape

if [ "$mode" = nova-shell ]; then
    stop_caelestia
    restore_debian_windows
    if ! "$nova_launcher" --force 8>&-; then
        rollback_previous 1
        exit $?
    fi
    sleep 0.3
    if ! nova_running; then
        printf "Nova Shell n'a pas confirme son demarrage.\n" >&2
        rollback_previous 1
        exit $?
    fi
    [ "$persist_state" -eq 0 ] || save_state "$canonical_mode"
    exit 0
fi

# Tous les autres profils retirent ensemble la barre, l'horloge et le dock Nova.
stop_nova

if [ "$mode" = hyprscape ]; then
    stop_caelestia
    restore_debian_windows
    sleep 0.20
    hyprctl dispatch exec "\"$hyprscape_launcher\"" 8>&- >/dev/null 2>&1 || \
        setsid -f "$hyprscape_launcher" 8>&-
    sleep 0.3
    if ! hyprscape_running; then
        printf "HyprScape n'a pas confirme son demarrage.\n" >&2
        rollback_previous 1
        exit $?
    fi
    [ "$persist_state" -eq 0 ] || save_state "$canonical_mode"
    exit 0
fi

if [ "$mode" = "$v2_layout" ]; then
    apply_caelestia_windows
    if ! "$caelestia_launcher"; then
        rollback_previous 1
        exit $?
    fi
    sleep 0.3
    if ! qs list --all 2>/dev/null | grep -Eq 'Config path:.*caelestia-shell'; then
        printf "Caelestia n'a pas confirme son demarrage.\n" >&2
        rollback_previous 1
        exit $?
    fi
    if [ -x "$hypr_scripts/caelestia-wallpaper-sync.sh" ]; then
        "$hypr_scripts/caelestia-wallpaper-sync.sh" 8>&- || true
    fi
    [ "$persist_state" -eq 0 ] || save_state "$canonical_mode"
    exit 0
fi

stop_caelestia
restore_debian_windows

if [ "$mode" = none ]; then
    [ "$persist_state" -eq 0 ] || save_state none
    exit 0
fi

printf 'Aucune action Desktop Shell définie pour : %s\n' "$mode" >&2
exit 2
