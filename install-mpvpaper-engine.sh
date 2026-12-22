#!/usr/bin/env bash

set -euo pipefail

engine_locale="${LANGUAGE:-${LC_ALL:-${LC_MESSAGES:-${LANG:-en}}}}"
case "${engine_locale,,}" in fr*|fr_*|fr-*) ENGINE_LANGUAGE=fr ;; *) ENGINE_LANGUAGE=en ;; esac

# Translate the installer's printf format strings while keeping substitutions intact.
printf() {
    local format="${1-}"
    if [ "$ENGINE_LANGUAGE" = en ]; then
        case "$format" in
            'GNOME détecté : Engine utilise MPV; sous Wayland, activez l’extension Engine dans Réglages.\n') format='GNOME detected: Engine uses MPV; on Wayland, enable the Engine extension in Settings.\n' ;;
            'OK       HUD de bureau indépendant (GTK Layer Shell)\n') format='OK       Independent desktop HUD (GTK Layer Shell)\n' ;;
            'OPTIONNEL HUD : installer gir1.2-gtklayershell-0.1 et python3-gi-cairo\n') format='OPTIONAL HUD: install gir1.2-gtklayershell-0.1 and python3-gi-cairo\n' ;;
            'OPTIONNEL HUD : installer %s\n') format='OPTIONAL HUD: install %s\n' ;;
            'INFO     HUD Wayland layer-shell non pris en charge par GNOME/Mutter (Engine utilise ASS via MPV)\n') format='INFO     Wayland layer-shell HUD is not supported by GNOME/Mutter (Engine uses ASS via MPV)\n' ;;
            'OPTIONNEL ffmpegthumbnailer (miniatures vidéo)\n') format='OPTIONAL ffmpegthumbnailer (video thumbnails)\n' ;;
            'MANQUANT %s\n') format='MISSING %s\n' ;;
            'OK       hyprctl (Hyprland)\n') format='OK       hyprctl (Hyprland)\n' ;;
            'MANQUANT hyprctl (requis sous Hyprland pour détecter les écrans)\n') format='MISSING hyprctl (required on Hyprland to detect displays)\n' ;;
            'OPTIONNEL hyprctl absent (requis uniquement sous Hyprland)\n') format='OPTIONAL hyprctl not found (required only on Hyprland)\n' ;;
            'MANQUANT mpvpaper (requis pour les fonds d’écran sous Hyprland)\n') format='MISSING mpvpaper (required for wallpapers on Hyprland)\n' ;;
            'MANQUANT mpv (requis pour les fonds d’écran Engine sous GNOME)\n') format='MISSING mpv (required for Engine wallpapers on GNOME)\n' ;;
            'MANQUANT mpv (requis pour les fonds d’écran Engine sous %s)\n') format='MISSING mpv (required for Engine wallpapers on %s)\n' ;;
            'INFO     Distribution : %s (famille : %s, gestionnaire : %s)\n') format='INFO     Distribution: %s (family: %s, package manager: %s)\n' ;;
            'INFO     Outils de diagnostic X11 (optionnels, non requis) : %s\n') format='INFO     X11 diagnostic tools (optional, not required): %s\n' ;;
            'INFO     Session Wayland détectée sous XFCE : support expérimental (xfwm4 est strictement X11).\n') format='INFO     XFCE Wayland session detected: experimental support (xfwm4 is strictly X11).\n' ;;
            'INFO     Fedora : %s fourni par les dépôts officiels (RPM Fusion ffmpeg pour codecs propriétaires).\n') format='INFO     Fedora: %s from official repos (RPM Fusion ffmpeg for proprietary codecs).\n' ;;
            'ATTENTION aucun backend vidéo détecté (mpvpaper, mpv ou qdbus6)\n') format='WARNING no video backend detected (mpvpaper, mpv, or qdbus6)\n' ;;
            'OK       Runtime JavaScript compatible : %s\n') format='OK       Compatible JavaScript runtime: %s\n' ;;
            'RECOMMANDÉ Deno 2.3+ ou Node.js 22+ (requis pour les téléchargements yt-dlp)\n') format='RECOMMENDED Deno 2.3+ or Node.js 22+ (required for yt-dlp downloads)\n' ;;
            'OK       steamcmd (import forcé Steam Workshop)\n') format='OK       steamcmd (forced Steam Workshop import)\n' ;;
            'OPTIONNEL steamcmd (sinon API Steam, contenu local ou aperçu)\n') format='OPTIONAL steamcmd (otherwise Steam API, local content, or preview)\n' ;;
            'OK       GTK4 et Libadwaita\n') format='OK       GTK4 and Libadwaita\n' ;;
            'MANQUANT %s (liaisons GTK4 / Libadwaita)\n') format='MISSING %s (GTK4 / Libadwaita bindings)\n' ;;
            'OK       WebKitGTK 6.0 (navigateur intégré)\n') format='OK       WebKitGTK 6.0 (built-in browser)\n' ;;
            'MANQUANT WebKitGTK 6.0 (%s — navigateur intégré)\n') format='MISSING WebKitGTK 6.0 (%s — built-in browser)\n' ;;
            'OPTIONNEL WebKitGTK 6.0 absent; le navigateur intégré sera désactivé\n') format='OPTIONAL WebKitGTK 6.0 not found; the built-in browser will be disabled\n' ;;
            'Commande requise : %s\n') format='Required command: %s\n' ;;
            'Commande recommandée : %s\n') format='Recommended command: %s\n' ;;
            'Dépendances requises absentes — gestionnaire de paquets non détecté pour %s. Installez : %s\n') format='Required dependencies missing — no supported package manager detected for %s. Install: %s\n' ;;
            'Paquets hors dépôts officiels de base (installation manuelle) : %s\n') format='Packages outside base official repositories (manual install): %s\n' ;;
            'À installer manuellement pour Hyprland : %s\n') format='Install manually for Hyprland: %s\n' ;;
            'Aucun gestionnaire de paquets compatible détecté pour « %s » ; aucune commande automatique exécutée.\n') format='No supported package manager detected for "%s"; no automatic command executed.\n' ;;
            'Exécution : %s\n') format='Running: %s\n' ;;
            'AVERTISSEMENT certaines dépendances requises restent absentes après l’installation.\n') format='WARNING some required dependencies are still missing after installation.\n' ;;
            'il manque des dependance veiller choisir oui\n') format='Dependencies are missing; choose yes to install them.\n' ;;
            '\nDes dépendances manquent (%d requises, %d recommandées).\n') format='\nDependencies are missing (%d required, %d recommended).\n' ;;
            'Les téléchargements de fonds (y compris depuis le navigateur intégré) sont enregistrés dans : %s\n') format='Wallpaper downloads (including from the built-in browser) are saved to: %s\n' ;;
            'Voulez-vous installer les dépendances [1] manquantes, [2] recommandées, [3/oui] tout, ou [non] ? ') format='Install [1] missing dependencies, [2] recommended, [3/yes] all, or [no]? ' ;;
            'Exécution : sudo apt-get update && sudo apt-get install -y %s\n') format='Running: sudo apt-get update && sudo apt-get install -y %s\n' ;;
            'Updater absent : restauration sûre indisponible.\n') format='Updater not found: safe restore is unavailable.\n' ;;
            'MPVpaper Engine retiré ; fichiers personnalisés non suivis conservés.\n') format='MPVpaper Engine removed; untracked custom files were kept.\n' ;;
            'Usage : %s [check|install|restore]\n') format='Usage: %s [check|install|restore]\n' ;;
            'Installation interrompue : les commandes requises pour Hyprland sont absentes.\n') format='Installation stopped: required Hyprland commands are missing.\n' ;;
            'Configuration de l’environnement yt-dlp privé…\n') format='Configuring private yt-dlp environment…\n' ;;
            'OK       environnement yt-dlp privé\n') format='OK       private yt-dlp environment\n' ;;
            'AVERTISSEMENT environnement yt-dlp privé indisponible; les téléchargements yt-dlp sont désactivés jusqu’à réparation.\n') format='WARNING private yt-dlp environment unavailable; yt-dlp downloads are disabled until repaired.\n' ;;
            'MPVpaper Engine installé. Sauvegarde : %s\n') format='MPVpaper Engine installed. Backup: %s\n' ;;
            'Téléchargements (navigateur et URLs) enregistrés dans : %s\n') format='Downloads (browser and URLs) are saved to: %s\n' ;;
            'Lancez-le avec : %s\n') format='Launch it with: %s\n' ;;
            *) ;;
        esac
    fi
    builtin printf "$format" "${@:2}"
}

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source_dir="$repo_dir/apps/system-apps/mpvpaper-engine"
install_dir="$HOME/.local/lib/mpvpaper-engine"
bin_dir="$HOME/.local/bin"
desktop_dir="$HOME/.local/share/applications"
config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
systemd_dir="$config_home/systemd/user"
data_dir="${XDG_DATA_HOME:-$HOME/.local/share}/mpvpaper-engine"
timestamp="$(date +%Y%m%d-%H%M%S)"
backup_dir="$config_home/mpvpaper-engine-backup-$timestamp"
version_file="${XDG_STATE_HOME:-$HOME/.local/state}/deblestia/apps/mpvpaper-engine.version"
existing_install=0
if [ -e "$install_dir/mpvpaper-engine.py" ] || [ -L "$install_dir/mpvpaper-engine.py" ]; then
    existing_install=1
fi

systemctl_state() {
    local unit="$1" state="$2"
    [ "${MPVPAPER_ENGINE_SKIP_SYSTEMD:-0}" = 1 ] && { printf 'inactive\n'; return; }
    command -v systemctl >/dev/null 2>&1 || { printf 'inactive\n'; return; }
    systemctl --user "$state" "$unit" 2>/dev/null | head -n 1 || true
}

MISSING_REQUIRED_PKGS=()
MISSING_RECOMMENDED_PKGS=()
MISSING_REQUIRED_COMMANDS=()
MISSING_EXTERNAL_PKGS=()
OS_RELEASE_FILE="${MPVPAPER_ENGINE_OS_RELEASE:-/etc/os-release}"
DISTRO_ID=""
DISTRO_ID_LIKE=""
DISTRO_VERSION=""
DISTRO_NAME=""
DISTRO_FAMILY=""
PKG_MANAGER=""
PKG_MANAGER_PATH=""

add_unique_pkg() {
    local -n _target_array="$1"
    local pkg="$2" existing
    [ -n "$pkg" ] || return 0
    for existing in "${_target_array[@]:-}"; do
        [ "$existing" = "$pkg" ] && return 0
    done
    _target_array+=("$pkg")
}

detect_distro() {
    DISTRO_ID=""
    DISTRO_ID_LIKE=""
    DISTRO_VERSION=""
    DISTRO_NAME=""
    DISTRO_FAMILY=""
    PKG_MANAGER=""
    PKG_MANAGER_PATH=""

    local line key raw_val token
    if [ -r "$OS_RELEASE_FILE" ]; then
        while IFS= read -r line || [ -n "$line" ]; do
            line="${line%$'\r'}"
            case "$line" in
                ""|\#*) continue ;;
                *=*)
                    key="${line%%=*}"
                    raw_val="${line#*=}"
                    raw_val="${raw_val#\"}"
                    raw_val="${raw_val%\"}"
                    raw_val="${raw_val#\'}"
                    raw_val="${raw_val%\'}"
                    case "$key" in
                        ID) DISTRO_ID="${raw_val,,}" ;;
                        ID_LIKE) DISTRO_ID_LIKE="${raw_val,,}" ;;
                        VERSION_ID) DISTRO_VERSION="$raw_val" ;;
                        PRETTY_NAME) DISTRO_NAME="$raw_val" ;;
                    esac
                    ;;
            esac
        done <"$OS_RELEASE_FILE"
    fi

    for token in $DISTRO_ID $DISTRO_ID_LIKE; do
        case "$token" in
            debian|ubuntu|linuxmint|pop|kali|zorin|elementary|raspbian|neon)
                DISTRO_FAMILY="debian"
                break
                ;;
            fedora|rhel|centos|nobara|bazzite|almalinux|rocky|ol)
                DISTRO_FAMILY="fedora"
                break
                ;;
            arch|manjaro|endeavouros|cachyos|garuda|arcolinux|artix)
                DISTRO_FAMILY="arch"
                break
                ;;
        esac
    done

    case "$DISTRO_FAMILY" in
        debian)
            if command -v apt-get >/dev/null 2>&1; then
                PKG_MANAGER="apt-get"
                PKG_MANAGER_PATH="$(command -v apt-get)"
            elif command -v apt >/dev/null 2>&1; then
                PKG_MANAGER="apt"
                PKG_MANAGER_PATH="$(command -v apt)"
            fi
            ;;
        fedora)
            if command -v dnf >/dev/null 2>&1; then
                PKG_MANAGER="dnf"
                PKG_MANAGER_PATH="$(command -v dnf)"
            elif command -v dnf5 >/dev/null 2>&1; then
                PKG_MANAGER="dnf5"
                PKG_MANAGER_PATH="$(command -v dnf5)"
            fi
            ;;
        arch)
            if command -v pacman >/dev/null 2>&1; then
                PKG_MANAGER="pacman"
                PKG_MANAGER_PATH="$(command -v pacman)"
            fi
            ;;
    esac
}

resolve_pkg() {
    local key="$1"
    case "${DISTRO_FAMILY}:${key}" in
        fedora:ffmpeg) printf 'ffmpeg-free' ;;
        fedora:python3) printf 'python3' ;;
        fedora:pygobject) printf 'python3-gobject' ;;
        fedora:cairo) printf 'python3-cairo' ;;
        fedora:gtk4) printf 'gtk4' ;;
        fedora:libadwaita) printf 'libadwaita' ;;
        fedora:gtklayershell) printf 'gtk-layer-shell' ;;
        fedora:webkit) printf 'webkitgtk6.0' ;;
        fedora:xprop) printf 'xprop' ;;
        arch:ffmpeg) printf 'ffmpeg' ;;
        arch:python3) printf 'python' ;;
        arch:pygobject) printf 'python-gobject' ;;
        arch:cairo) printf 'python-cairo' ;;
        arch:gtk4) printf 'gtk4' ;;
        arch:libadwaita) printf 'libadwaita' ;;
        arch:gtklayershell) printf 'gtk-layer-shell' ;;
        arch:webkit) printf 'webkitgtk-6.0' ;;
        arch:xprop) printf 'xorg-xprop' ;;
        debian:ffmpeg) printf 'ffmpeg' ;;
        debian:python3) printf 'python3' ;;
        debian:pygobject) printf 'python3-gi' ;;
        debian:cairo) printf 'python3-gi-cairo' ;;
        debian:gtk4) printf 'gir1.2-gtk-4.0' ;;
        debian:libadwaita) printf 'gir1.2-adw-1' ;;
        debian:gtklayershell) printf 'gir1.2-gtklayershell-0.1' ;;
        debian:webkit) printf 'gir1.2-webkit-6.0' ;;
        debian:xprop) printf 'x11-utils' ;;
        *:ffmpegthumbnailer|*:systemd|*:mpv|*:hyprland|*:mpvpaper|*:wmctrl) printf '%s' "$key" ;;
        *) printf '%s' "$key" ;;
    esac
}

format_install_command() {
    local pkgs="$1"
    local prefix="sudo "
    if [ "${EUID:-1000}" -eq 0 ]; then
        prefix=""
    fi
    case "$PKG_MANAGER" in
        apt-get) printf '%sapt-get update && %sapt-get install --no-install-recommends -y -- %s' "$prefix" "$prefix" "$pkgs" ;;
        apt) printf '%sapt update && %sapt install --no-install-recommends -y -- %s' "$prefix" "$prefix" "$pkgs" ;;
        dnf) printf '%sdnf install -y -- %s' "$prefix" "$pkgs" ;;
        dnf5) printf '%sdnf5 install -y -- %s' "$prefix" "$pkgs" ;;
        pacman) printf '%spacman -S --needed -- %s' "$prefix" "$pkgs" ;;
        *) printf '' ;;
    esac
}

check_dependencies() {
    local command_name failed=0
    local primary_desktop="${XDG_CURRENT_DESKTOP:-}"
    local primary_desktop_lower="${primary_desktop,,}"
    local fallback_desktop="${XDG_SESSION_DESKTOP:-} ${DESKTOP_SESSION:-}"
    local fallback_desktop_lower="${fallback_desktop,,}"
    local session_type="${XDG_SESSION_TYPE:-}"
    session_type="${session_type,,}"
    if [ -z "$session_type" ]; then
        if [ -n "${WAYLAND_DISPLAY:-}" ]; then
            session_type="wayland"
        elif [ -n "${DISPLAY:-}" ]; then
            session_type="x11"
        fi
    fi
    local desktop_kind="other"
    local is_hyprland=0
    local is_gnome=0
    local is_kde=0
    local is_xfce=0
    MISSING_REQUIRED_PKGS=()
    MISSING_RECOMMENDED_PKGS=()
    MISSING_REQUIRED_COMMANDS=()
    MISSING_EXTERNAL_PKGS=()

    detect_distro
    printf 'INFO     Distribution : %s (famille : %s, gestionnaire : %s)\n' \
        "${DISTRO_NAME:-${DISTRO_ID:-inconnue}}" \
        "${DISTRO_FAMILY:-inconnue}" \
        "${PKG_MANAGER:-aucun}"

    local desktop_source
    for desktop_source in "$primary_desktop_lower" "$fallback_desktop_lower"; do
        [ -n "$desktop_source" ] || continue
        if [[ "$desktop_source" == *hyprland* ]] || [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
            is_hyprland=1
            desktop_kind="hyprland"
            break
        elif [[ "$desktop_source" == *gnome* ]]; then
            is_gnome=1
            desktop_kind="gnome"
            printf 'GNOME détecté : Engine utilise MPV; sous Wayland, activez l’extension Engine dans Réglages.\n'
            break
        elif [[ "$desktop_source" == *plasma* ]] || [[ "$desktop_source" == *kde* ]]; then
            is_kde=1
            desktop_kind="plasma"
            break
        elif [[ "$desktop_source" == *xfce* ]]; then
            is_xfce=1
            desktop_kind="xfce"
            if [ "$session_type" = "wayland" ]; then
                printf 'INFO     Session Wayland détectée sous XFCE : support expérimental (xfwm4 est strictement X11).\n'
            fi
            break
        elif [[ "$desktop_source" == *sway* ]] || [ -n "${SWAYSOCK:-}" ]; then
            desktop_kind="sway"
            break
        elif [[ "$desktop_source" == *niri* ]] || [ -n "${NIRI_SOCKET:-}" ]; then
            desktop_kind="niri"
            break
        fi
    done
    if [ "$desktop_kind" = "other" ] && [ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
        is_hyprland=1
        desktop_kind="hyprland"
    fi

    if [ "$is_gnome" -eq 1 ] && [ "$session_type" = "wayland" ]; then
        printf 'INFO     HUD Wayland layer-shell non pris en charge par GNOME/Mutter (Engine utilise ASS via MPV)\n'
    elif python3 -c "import gi, cairo; gi.require_version('Gtk', '3.0'); gi.require_version('GtkLayerShell', '0.1'); gi.require_version('PangoCairo', '1.0')" 2>/dev/null; then
        printf 'OK       HUD de bureau indépendant (GTK Layer Shell)\n'
    else
        local hud_layer_pkg hud_cairo_pkg hud_gobject_pkg
        hud_layer_pkg="$(resolve_pkg gtklayershell)"
        hud_cairo_pkg="$(resolve_pkg cairo)"
        hud_gobject_pkg="$(resolve_pkg pygobject)"
        if [ "$DISTRO_FAMILY" = "fedora" ] || [ "$DISTRO_FAMILY" = "arch" ]; then
            printf 'OPTIONNEL HUD : installer %s\n' "$hud_layer_pkg $hud_gobject_pkg $hud_cairo_pkg"
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$hud_layer_pkg"
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$hud_gobject_pkg"
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$hud_cairo_pkg"
        else
            printf 'OPTIONNEL HUD : installer %s\n' "$hud_layer_pkg $hud_cairo_pkg"
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$hud_layer_pkg"
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$hud_cairo_pkg"
        fi
    fi

    bash "$source_dir/install-hud-fonts.sh" check || true
    for command_name in ffmpeg ffprobe python3 systemctl systemd-run; do
        if command -v "$command_name" >/dev/null 2>&1; then
            printf 'OK       %s\n' "$command_name"
        else
            printf 'MANQUANT %s\n' "$command_name" >&2
            failed=1
            case "$command_name" in
                ffmpeg|ffprobe)
                    local ffmpeg_pkg
                    ffmpeg_pkg="$(resolve_pkg ffmpeg)"
                    add_unique_pkg MISSING_REQUIRED_PKGS "$ffmpeg_pkg"
                    if [ "$DISTRO_FAMILY" = "fedora" ]; then
                        printf 'INFO     Fedora : %s fourni par les dépôts officiels (RPM Fusion ffmpeg pour codecs propriétaires).\n' "$ffmpeg_pkg"
                    fi
                    ;;
                python3) add_unique_pkg MISSING_REQUIRED_PKGS "$(resolve_pkg python3)" ;;
                systemctl|systemd-run) add_unique_pkg MISSING_REQUIRED_PKGS "$(resolve_pkg systemd)" ;;
            esac
        fi
    done

    if command -v ffmpegthumbnailer >/dev/null 2>&1; then
        printf 'OK       ffmpegthumbnailer\n'
    else
        printf 'OPTIONNEL ffmpegthumbnailer (miniatures vidéo)\n'
        add_unique_pkg MISSING_RECOMMENDED_PKGS "$(resolve_pkg ffmpegthumbnailer)"
    fi

    local has_video_backend=0
    for command_name in mpvpaper mpv qdbus6 qdbus; do
        if command -v "$command_name" >/dev/null 2>&1; then
            printf 'OK       %s\n' "$command_name"
            has_video_backend=1
        fi
    done
    if command -v hyprctl >/dev/null 2>&1; then
        printf 'OK       hyprctl (Hyprland)\n'
    elif [ "$is_hyprland" -eq 1 ]; then
        printf 'MANQUANT hyprctl (requis sous Hyprland pour détecter les écrans)\n' >&2
        failed=1
        add_unique_pkg MISSING_REQUIRED_COMMANDS "hyprctl"
    else
        printf 'OPTIONNEL hyprctl absent (requis uniquement sous Hyprland)\n'
    fi
    if [ "$is_hyprland" -eq 1 ] && ! command -v mpvpaper >/dev/null 2>&1; then
        printf 'MANQUANT mpvpaper (requis pour les fonds d’écran sous Hyprland)\n' >&2
        failed=1
        add_unique_pkg MISSING_REQUIRED_COMMANDS "mpvpaper"
        if [ "$DISTRO_FAMILY" = "fedora" ]; then
            add_unique_pkg MISSING_EXTERNAL_PKGS "mpvpaper (COPR)"
        elif [ "$DISTRO_FAMILY" = "arch" ]; then
            add_unique_pkg MISSING_EXTERNAL_PKGS "mpvpaper (AUR)"
        fi
    fi
    if [ "$is_gnome" -eq 1 ] && ! command -v mpv >/dev/null 2>&1; then
        printf 'MANQUANT mpv (requis pour les fonds d’écran Engine sous GNOME)\n' >&2
        failed=1
        add_unique_pkg MISSING_REQUIRED_PKGS "$(resolve_pkg mpv)"
    elif [ "$session_type" = "x11" ] && { [ "$is_kde" -eq 1 ] || [ "$is_xfce" -eq 1 ] || [ "$desktop_kind" = "other" ]; } && ! command -v mpv >/dev/null 2>&1; then
        printf 'MANQUANT mpv (requis pour les fonds d’écran Engine sous %s)\n' "${desktop_kind} X11" >&2
        failed=1
        add_unique_pkg MISSING_REQUIRED_PKGS "$(resolve_pkg mpv)"
    fi
    if [ "$has_video_backend" -eq 0 ]; then
        printf 'ATTENTION aucun backend vidéo détecté (mpvpaper, mpv ou qdbus6)\n' >&2
        local mpv_pkg
        mpv_pkg="$(resolve_pkg mpv)"
        local already_req=0 existing_req
        for existing_req in "${MISSING_REQUIRED_PKGS[@]:-}"; do
            [ "$existing_req" = "$mpv_pkg" ] && already_req=1 && break
        done
        if [ "$already_req" -eq 0 ]; then
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$mpv_pkg"
        fi
    fi
    if [ "$session_type" = "x11" ] || [ "$DISTRO_FAMILY" != "" ]; then
        local diag_pkgs=""
        if ! command -v wmctrl >/dev/null 2>&1; then
            diag_pkgs="$(resolve_pkg wmctrl)"
        fi
        if ! command -v xprop >/dev/null 2>&1; then
            local xprop_pkg
            xprop_pkg="$(resolve_pkg xprop)"
            diag_pkgs="${diag_pkgs:+${diag_pkgs} }${xprop_pkg}"
        fi
        if [ -n "$diag_pkgs" ]; then
            printf 'INFO     Outils de diagnostic X11 (optionnels, non requis) : %s\n' "$diag_pkgs"
        fi
    fi
    local engine_js_runtime
    engine_js_runtime="$(PYTHONPATH="$source_dir" python3 -c 'from mpvpaper_download import javascript_runtime; name, path = javascript_runtime(); print(f"{name}:{path}" if name and path else "")' 2>/dev/null || true)"
    if [ -n "$engine_js_runtime" ]; then
        printf 'OK       Runtime JavaScript compatible : %s\n' "$engine_js_runtime"
    else
        printf 'RECOMMANDÉ Deno 2.3+ ou Node.js 22+ (requis pour les téléchargements yt-dlp)\n'
    fi
    if command -v steamcmd >/dev/null 2>&1; then
        printf 'OK       steamcmd (import forcé Steam Workshop)\n'
    else
        printf 'OPTIONNEL steamcmd (sinon API Steam, contenu local ou aperçu)\n'
    fi

    if python3 -c "import gi; gi.require_version('Adw', '1'); gi.require_version('Gtk', '4.0')" \
        2>/dev/null; then
        printf 'OK       GTK4 et Libadwaita\n'
    else
        local pygobj_pkg gtk4_pkg adw_pkg
        pygobj_pkg="$(resolve_pkg pygobject)"
        gtk4_pkg="$(resolve_pkg gtk4)"
        adw_pkg="$(resolve_pkg libadwaita)"
        printf 'MANQUANT %s (liaisons GTK4 / Libadwaita)\n' "$pygobj_pkg $gtk4_pkg $adw_pkg" >&2
        failed=1
        add_unique_pkg MISSING_REQUIRED_PKGS "$pygobj_pkg"
        add_unique_pkg MISSING_REQUIRED_PKGS "$gtk4_pkg"
        add_unique_pkg MISSING_REQUIRED_PKGS "$adw_pkg"
    fi
    if python3 -c "import gi; gi.require_version('WebKit', '6.0'); from gi.repository import WebKit" 2>/dev/null; then
        printf 'OK       WebKitGTK 6.0 (navigateur intégré)\n'
    else
        local webkit_pkg
        webkit_pkg="$(resolve_pkg webkit)"
        if [ "${MPVPAPER_ENGINE_MINIMAL:-0}" = 1 ]; then
            printf 'OPTIONNEL WebKitGTK 6.0 absent; le navigateur intégré sera désactivé\n'
            add_unique_pkg MISSING_RECOMMENDED_PKGS "$webkit_pkg"
        else
            printf 'MANQUANT WebKitGTK 6.0 (%s — navigateur intégré)\n' "$webkit_pkg"
            add_unique_pkg MISSING_REQUIRED_PKGS "$webkit_pkg"
            failed=1
        fi
    fi

    if [ "${#MISSING_REQUIRED_PKGS[@]}" -gt 0 ]; then
        local req_cmd
        req_cmd="$(format_install_command "${MISSING_REQUIRED_PKGS[*]}")"
        if [ -n "$req_cmd" ]; then
            printf 'Commande requise : %s\n' "$req_cmd"
        else
            printf 'Dépendances requises absentes — gestionnaire de paquets non détecté pour %s. Installez : %s\n' \
                "${DISTRO_NAME:-${DISTRO_ID:-distribution inconnue}}" "${MISSING_REQUIRED_PKGS[*]}" >&2
        fi
    fi
    if [ "${#MISSING_RECOMMENDED_PKGS[@]}" -gt 0 ]; then
        local rec_cmd
        rec_cmd="$(format_install_command "${MISSING_RECOMMENDED_PKGS[*]}")"
        if [ -n "$rec_cmd" ]; then
            printf 'Commande recommandée : %s\n' "$rec_cmd"
        fi
    fi
    if [ "${#MISSING_EXTERNAL_PKGS[@]}" -gt 0 ]; then
        printf 'Paquets hors dépôts officiels de base (installation manuelle) : %s\n' "${MISSING_EXTERNAL_PKGS[*]}" >&2
    fi
    if [ "${#MISSING_REQUIRED_COMMANDS[@]}" -gt 0 ]; then
        printf 'À installer manuellement pour Hyprland : %s\n' "${MISSING_REQUIRED_COMMANDS[*]}" >&2
    fi
    return "$failed"
}

run_pkg_install() {
    local -a pkgs=("$@")
    local -a elevate=()
    if [ "${EUID:-1000}" -ne 0 ] && command -v sudo >/dev/null 2>&1; then
        elevate=("sudo")
    fi
    case "$PKG_MANAGER" in
        apt-get)
            "${elevate[@]}" "$PKG_MANAGER_PATH" update \
                && "${elevate[@]}" "$PKG_MANAGER_PATH" install --no-install-recommends -y -- "${pkgs[@]}"
            ;;
        apt)
            "${elevate[@]}" "$PKG_MANAGER_PATH" update \
                && "${elevate[@]}" "$PKG_MANAGER_PATH" install --no-install-recommends -y -- "${pkgs[@]}"
            ;;
        dnf|dnf5)
            "${elevate[@]}" "$PKG_MANAGER_PATH" install -y -- "${pkgs[@]}"
            ;;
        pacman)
            "${elevate[@]}" "$PKG_MANAGER_PATH" -S --needed -- "${pkgs[@]}"
            ;;
        *)
            printf 'Aucun gestionnaire de paquets compatible détecté pour « %s » ; aucune commande automatique exécutée.\n' \
                "${DISTRO_NAME:-${DISTRO_ID:-distribution inconnue}}" >&2
            return 1
            ;;
    esac
}

prompt_missing_dependencies() {
    local req_count="${#MISSING_REQUIRED_PKGS[@]}"
    local rec_count="${#MISSING_RECOMMENDED_PKGS[@]}"
    if [ "$req_count" -eq 0 ] && [ "$rec_count" -eq 0 ]; then
        return 0
    fi
    if [ ! -t 0 ] && [ "${MPVPAPER_ENGINE_PROMPT_DEPS:-0}" != 1 ]; then
        if [ "$req_count" -gt 0 ]; then
            printf 'il manque des dependance veiller choisir oui\n' >&2
            return 1
        fi
        return 0
    fi

    printf '\nDes dépendances manquent (%d requises, %d recommandées).\n' "$req_count" "$rec_count"
    printf 'Les téléchargements de fonds (y compris depuis le navigateur intégré) sont enregistrés dans : %s\n' "$HOME/Pictures/Wallpapers/Live"
    printf 'Voulez-vous installer les dépendances [1] manquantes, [2] recommandées, [3/oui] tout, ou [non] ? '
    local answer=""
    read -r answer || answer="non"
    local to_install=()
    case "${answer,,}" in
        oui|o|y|yes|3|tout|all)
            to_install=("${MISSING_REQUIRED_PKGS[@]}" "${MISSING_RECOMMENDED_PKGS[@]}")
            ;;
        1|manquantes|requises)
            to_install=("${MISSING_REQUIRED_PKGS[@]}")
            ;;
        2|recommandees|recommandées)
            to_install=("${MISSING_RECOMMENDED_PKGS[@]}")
            ;;
        non|n|no|"")
            printf 'il manque des dependance veiller choisir oui\n' >&2
            [ "$req_count" -gt 0 ] && return 1
            return 0
            ;;
        *)
            printf 'il manque des dependance veiller choisir oui\n' >&2
            [ "$req_count" -gt 0 ] && return 1
            return 0
            ;;
    esac

    if [ "${#to_install[@]}" -gt 0 ]; then
        local cmd_preview
        cmd_preview="$(format_install_command "${to_install[*]}")"
        if [ -z "$cmd_preview" ] || [ -z "$PKG_MANAGER_PATH" ]; then
            printf 'Aucun gestionnaire de paquets compatible détecté pour « %s » ; aucune commande automatique exécutée.\n' \
                "${DISTRO_NAME:-${DISTRO_ID:-distribution inconnue}}" >&2
            return 1
        fi
        printf 'Exécution : %s\n' "$cmd_preview"
        run_pkg_install "${to_install[@]}"
        if ! check_dependencies; then
            printf 'AVERTISSEMENT certaines dépendances requises restent absentes après l’installation.\n' >&2
            return 1
        fi
    fi
}

action="install"
MPVPAPER_ENGINE_MINIMAL="${MPVPAPER_ENGINE_MINIMAL:-0}"
for arg in "$@"; do
    case "$arg" in
        --minimal)
            MPVPAPER_ENGINE_MINIMAL=1
            ;;
        check|install|restore)
            action="$arg"
            ;;
        *)
            printf 'Usage : %s [check|install|restore] [--minimal]\n' "$0" >&2
            exit 2
            ;;
    esac
done
if [ "$action" = check ]; then
    check_dependencies
    exit
fi
if [ "$action" = restore ]; then
    if [ ! -f "$repo_dir/update.sh" ]; then
        printf 'Updater absent : restauration sûre indisponible.\n' >&2
        exit 1
    fi
    bash "$repo_dir/update.sh" --restore-component mpvpaper-engine || exit $?
    rm -rf -- "$install_dir/.venv"
    update-desktop-database "$desktop_dir" >/dev/null 2>&1 || true
    printf 'MPVpaper Engine retiré ; fichiers personnalisés non suivis conservés.\n'
    exit 0
fi

if [ "${MPVPAPER_ENGINE_SKIP_DEPENDENCY_CHECK:-0}" != 1 ]; then
    check_dependencies || true
    if [ "${#MISSING_REQUIRED_COMMANDS[@]}" -gt 0 ]; then
        printf 'Installation interrompue : les commandes requises pour Hyprland sont absentes.\n' >&2
        exit 1
    fi
    prompt_missing_dependencies
fi

if [ "${RAIN_CLOCK_SKIP_FONT_INSTALL:-0}" != 1 ]; then
    bash "$source_dir/install-hud-fonts.sh"
fi

mkdir -p "$backup_dir" "$install_dir" "$bin_dir" "$desktop_dir" "$systemd_dir" "$data_dir/scenes"
for path in "$install_dir" "$bin_dir/mpvpaper-engine" "$bin_dir/mpvpaper-enginectl" \
    "$bin_dir/mpvpaper-engine-toggle" \
    "$bin_dir/mpvpaper-engine-waybar" \
    "$bin_dir/mpvpaper-engine-quick-menu" \
    "$bin_dir/mpvpaper-workshop" \
    "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop" \
    "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.V2.desktop" \
    "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop" \
    "$systemd_dir/mpvpaper-engine-prefetch.service" \
    "$systemd_dir/mpvpaper-engine-prefetch.timer"; do
    if [ -e "$path" ] || [ -L "$path" ]; then
        cp -a --parents "$path" "$backup_dir/"
    fi
done

if [ "${MPVPAPER_ENGINE_SKIP_DOWNLOADER_SETUP:-0}" != 1 ]; then
    printf "Configuration de l'environnement yt-dlp privé…\n"
    if python3 -m venv "$install_dir/.venv" \
        && "$install_dir/.venv/bin/python" -m pip install -U pip \
        && "$install_dir/.venv/bin/python" -m pip install -U \
            'yt-dlp[default,curl-cffi]' yt-dlp-ejs; then
        printf 'OK       environnement yt-dlp privé\n'
    else
        printf 'AVERTISSEMENT environnement yt-dlp privé indisponible; les téléchargements yt-dlp sont désactivés jusqu’à réparation.\n' >&2
    fi
fi

install -m 0755 "$source_dir/mpvpaper-engine.py" "$install_dir/mpvpaper-engine.py"
install -m 0755 "$source_dir/mpvpaper-engine-v2.py" "$install_dir/mpvpaper-engine-v2.py"
install -m 0755 "$source_dir/mpvpaper-engine-service.py" "$install_dir/mpvpaper-engine-service.py"
install -m 0755 "$source_dir/mpvpaper-engine-launcher" "$install_dir/mpvpaper-engine-launcher"
install -m 0755 "$source_dir/mpvpaper_download.py" "$install_dir/mpvpaper_download.py"
install -m 0755 "$source_dir/mpvpaper-enginectl.py" "$install_dir/mpvpaper-enginectl.py"
install -m 0755 "$source_dir/mpvpaper-engine-toggle" "$install_dir/mpvpaper-engine-toggle"
install -m 0755 "$source_dir/mpvpaper-engine-waybar.py" "$install_dir/mpvpaper-engine-waybar.py"
install -m 0755 "$source_dir/mpvpaper-engine-quick-menu" "$install_dir/mpvpaper-engine-quick-menu"
install -m 0755 "$source_dir/install-hud-fonts.sh" "$install_dir/install-hud-fonts.sh"
# The integrated React Hub is retired. The full install_dir was backed up above,
# so remove its old bundled source, dependencies, and build output from upgrades.
rm -rf -- "$install_dir/hub"
mkdir -p "$install_dir/mpvpaper_engine"
for module in "$source_dir"/mpvpaper_engine/*.py; do
    install -m 0644 "$module" "$install_dir/mpvpaper_engine/$(basename "$module")"
done
# Runtime adapters are a nested Python package.
mkdir -p "$install_dir/mpvpaper_engine/runtimes"
for module in "$source_dir"/mpvpaper_engine/runtimes/*.py; do
    install -m 0644 "$module" "$install_dir/mpvpaper_engine/runtimes/$(basename "$module")"
done
# Keep the GNOME Shell bridge with the app. Engine offers installation only after
# an explicit user choice from its Settings page; this installer does not enable it.
if [ -d "$source_dir/integrations" ]; then
    rm -rf -- "$install_dir/integrations"
    cp -a "$source_dir/integrations" "$install_dir/integrations"
fi
install -m 0755 "$source_dir/install-sddm-background.sh" "$install_dir/install-sddm-background.sh"
install -m 0644 "$source_dir/sddm-background.patch" "$install_dir/sddm-background.patch"
sed \
    -e "s|^Exec=mpvpaper-engine$|Exec=\"$bin_dir/mpvpaper-engine\"|" \
    -e "s|^Exec=mpvpaper-engine --colors$|Exec=\"$bin_dir/mpvpaper-engine\" --colors|" \
    "$source_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop" \
    > "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop"
chmod 0644 "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop"
install -m 0644 "$source_dir/io.github.kebemouhamet08.MPVpaperEngine.V2.desktop" \
    "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.V2.desktop"
sed "s|^Exec=mpvpaper-enginectl |Exec=\"$bin_dir/mpvpaper-enginectl\" |" \
    "$source_dir/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop" \
    > "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop"
chmod 0644 "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.Hub.desktop"
install -m 0644 "$source_dir/mpvpaper-engine-prefetch.service" \
    "$systemd_dir/mpvpaper-engine-prefetch.service"
install -m 0644 "$source_dir/mpvpaper-engine-prefetch.timer" \
    "$systemd_dir/mpvpaper-engine-prefetch.timer"
install -m 0644 "$source_dir/mpvpaper-engine.service" \
    "$systemd_dir/mpvpaper-engine.service"
# GTK, Waybar, and Rofi resolve application icons from hicolor & pixmaps.
mkdir -p "$HOME/.local/share/icons" "$HOME/.local/share/pixmaps"
install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$HOME/.local/share/icons/mpvpaper-engine.png"
install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$HOME/.local/share/icons/io.github.kebemouhamet08.MPVpaperEngine.V2.png"
install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$HOME/.local/share/pixmaps/mpvpaper-engine.png"
for icon_size in 16 24 32 48 64 128 256 512; do
    icon_dir="$HOME/.local/share/icons/hicolor/${icon_size}x${icon_size}/apps"
    mkdir -p "$icon_dir"
    if command -v ffmpeg >/dev/null 2>&1; then
        ffmpeg -hide_banner -loglevel error -y -i "$source_dir/icons/mpvpaper-engine.png" \
            -vf "scale=${icon_size}:${icon_size}:flags=lanczos" "$icon_dir/mpvpaper-engine.png" 2>/dev/null \
            || install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$icon_dir/mpvpaper-engine.png"
    else
        install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$icon_dir/mpvpaper-engine.png"
    fi
    cp -f "$icon_dir/mpvpaper-engine.png" "$icon_dir/io.github.kebemouhamet08.MPVpaperEngine.V2.png"
    cp -f "$icon_dir/mpvpaper-engine.png" "$icon_dir/io.github.kebemouhamet08.MPVpaperEngine.png"
done
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi
ln -sfn "$install_dir/mpvpaper-engine-launcher" "$bin_dir/mpvpaper-engine"
ln -sfn "$install_dir/mpvpaper-enginectl.py" "$bin_dir/mpvpaper-enginectl"
ln -sfn "$install_dir/mpvpaper-engine-toggle" "$bin_dir/mpvpaper-engine-toggle"
ln -sfn "$install_dir/mpvpaper_download.py" "$bin_dir/mpvpaper-workshop"
ln -sfn "$install_dir/mpvpaper-engine-waybar.py" "$bin_dir/mpvpaper-engine-waybar"
ln -sfn "$install_dir/mpvpaper-engine-quick-menu" "$bin_dir/mpvpaper-engine-quick-menu"

mkdir -p "$HOME/Pictures/Wallpapers/Live"
update-desktop-database "$desktop_dir" 2>/dev/null || true
if [ "${MPVPAPER_ENGINE_SKIP_SYSTEMD:-0}" != 1 ]; then
    service_active="$(systemctl_state mpvpaper-engine.service is-active)"
    service_enabled="$(systemctl_state mpvpaper-engine.service is-enabled)"
    timer_active="$(systemctl_state mpvpaper-engine-prefetch.timer is-active)"
    timer_enabled="$(systemctl_state mpvpaper-engine-prefetch.timer is-enabled)"
    prefetch_active="$(systemctl_state mpvpaper-engine-prefetch.service is-active)"
    prefetch_enabled="$(systemctl_state mpvpaper-engine-prefetch.service is-enabled)"

    systemctl --user daemon-reload
    if [ "$existing_install" = 1 ]; then
        if [ "$service_enabled" = enabled ]; then
            systemctl --user enable mpvpaper-engine.service >/dev/null 2>&1 || true
        fi
        if [ "$service_active" = active ] || [ "$service_active" = activating ] || [ "$service_active" = reloading ]; then
            systemctl --user restart mpvpaper-engine.service >/dev/null || true
        fi
        if [ "$timer_enabled" = enabled ]; then
            systemctl --user enable mpvpaper-engine-prefetch.timer >/dev/null 2>&1 || true
        fi
        if [ "$timer_active" = active ] || [ "$timer_active" = activating ]; then
            systemctl --user start mpvpaper-engine-prefetch.timer >/dev/null 2>&1 || true
        fi
        if [ "$prefetch_enabled" = enabled ]; then
            systemctl --user enable mpvpaper-engine-prefetch.service >/dev/null 2>&1 || true
        fi
        if [ "$prefetch_active" = active ] || [ "$prefetch_active" = activating ]; then
            systemctl --user start mpvpaper-engine-prefetch.service >/dev/null 2>&1 || true
        fi
    else
        systemctl --user enable --now mpvpaper-engine.service >/dev/null
        systemctl --user disable mpvpaper-engine-prefetch.service >/dev/null 2>&1 || true
        systemctl --user enable --now mpvpaper-engine-prefetch.timer >/dev/null
    fi
fi

printf 'MPVpaper Engine installé. Sauvegarde : %s\n' "$backup_dir"
printf 'Téléchargements (navigateur et URLs) enregistrés dans : %s\n' "$HOME/Pictures/Wallpapers/Live"
printf 'Lancez-le avec : %s\n' "$bin_dir/mpvpaper-engine"

mkdir -p "$(dirname "$version_file")"
sed -n 's/^  "version": "\([^"]*\)"[,]\?$/\1/p' "$repo_dir/apps/system-apps/mpvpaper-engine/manifest.yaml" | head -n 1 >"$version_file"
chmod 0644 "$version_file"

# Record exact ownership for subsequent incremental updates.
source "$repo_dir/core/update/record.sh"
deblestia_update_record "mpvpaper-engine"
