#!/usr/bin/env bash

set -euo pipefail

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
    systemctl --user "$state" "$unit" 2>/dev/null | head -n 1
}

check_dependencies() {
    local command_name failed=0
    if python3 -c "import gi, cairo; gi.require_version('Gtk', '3.0'); gi.require_version('GtkLayerShell', '0.1'); gi.require_version('PangoCairo', '1.0')" 2>/dev/null; then
        printf 'OK       HUD de bureau indépendant (GTK Layer Shell)\n'
    else
        printf 'OPTIONNEL HUD : installer gir1.2-gtklayershell-0.1 et python3-gi-cairo\n'
    fi
    bash "$source_dir/install-hud-fonts.sh" check || true
    for command_name in ffmpeg ffmpegthumbnailer ffprobe python3 systemctl systemd-run; do
        if command -v "$command_name" >/dev/null 2>&1; then
            printf 'OK       %s\n' "$command_name"
        else
            printf 'MANQUANT %s\n' "$command_name" >&2
            failed=1
        fi
    done
    local has_video_backend=0
    for command_name in mpvpaper mpv qdbus6 qdbus; do
        if command -v "$command_name" >/dev/null 2>&1; then
            printf 'OK       %s\n' "$command_name"
            has_video_backend=1
        fi
    done
    if command -v hyprctl >/dev/null 2>&1; then
        printf 'OK       hyprctl (Hyprland)\n'
    else
        printf 'OPTIONNEL hyprctl absent (requis uniquement sous Hyprland)\n'
    fi
    if [ "$has_video_backend" -eq 0 ]; then
        printf 'ATTENTION aucun backend vidéo détecté (mpvpaper, mpv ou qdbus6)\n' >&2
    fi
    if command -v deno >/dev/null 2>&1 || [ -x "$HOME/.local/bin/deno" ]; then
        printf 'OK       deno (défis JavaScript YouTube)\n'
    else
        printf 'RECOMMANDÉ deno (la méthode yt-dlp classique reste disponible)\n'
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
        printf 'MANQUANT python3-gi, gir1.2-gtk-4.0 ou gir1.2-adw-1\n' >&2
        failed=1
    fi
    if python3 -c "import gi; gi.require_version('WebKit', '6.0')" 2>/dev/null; then
        printf 'OK       WebKitGTK 6.0 (navigateur intégré)\n'
    else
        printf 'OPTIONNEL WebKitGTK 6.0 absent; le navigateur intégré sera désactivé\n'
    fi
    return "$failed"
}

action="${1:-install}"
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
if [ "$action" != install ]; then
    printf 'Usage : %s [check|install|restore]\n' "$0" >&2
    exit 2
fi

if [ "${MPVPAPER_ENGINE_SKIP_DEPENDENCY_CHECK:-0}" != 1 ]; then
    check_dependencies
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
        && "$install_dir/.venv/bin/python" -m pip install -U --pre \
            'yt-dlp[default,curl-cffi]' yt-dlp-ejs; then
        printf 'OK       environnement yt-dlp privé\n'
    else
        printf 'AVERTISSEMENT environnement privé indisponible; yt-dlp utilisateur utilisé.\n' >&2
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
# Desktop integrations (GNOME Shell extension + KDE Plasma 6 wallpaper plugin).
if [ -d "$source_dir/integrations" ]; then
    rm -rf -- "$install_dir/integrations"
    cp -a "$source_dir/integrations" "$install_dir/integrations"
    gnome_ext_src="$source_dir/integrations/gnome-shell/mpvpaper-engine-bg@kebemouhamet08.github.io"
    gnome_ext_dst="$HOME/.local/share/gnome-shell/extensions/mpvpaper-engine-bg@kebemouhamet08.github.io"
    if [ -d "$gnome_ext_src" ]; then
        mkdir -p "$gnome_ext_dst"
        cp -a "$gnome_ext_src/." "$gnome_ext_dst/"
        if command -v gsettings >/dev/null 2>&1; then
            gsettings set org.gnome.shell disable-user-extensions false >/dev/null 2>&1 || true
            python3 -c '
import ast, subprocess
uuid = "mpvpaper-engine-bg@kebemouhamet08.github.io"
raw = subprocess.check_output(["gsettings", "get", "org.gnome.shell", "enabled-extensions"], text=True).strip()
if raw.startswith("@as "):
    raw = raw[4:]
items = list(ast.literal_eval(raw)) if raw else []
if uuid not in items:
    items.append(uuid)
    subprocess.run(["gsettings", "set", "org.gnome.shell", "enabled-extensions", str(items)], check=False)
' >/dev/null 2>&1 || true
        fi
        if command -v gnome-extensions >/dev/null 2>&1; then
            gnome-extensions enable mpvpaper-engine-bg@kebemouhamet08.github.io >/dev/null 2>&1 || true
        fi
    fi
    plasma_src="$source_dir/integrations/plasma/io.github.kebemouhamet08.mpvpaper"
    plasma_dst="$HOME/.local/share/plasma/wallpapers/io.github.kebemouhamet08.mpvpaper"
    if [ -d "$plasma_src" ]; then
        mkdir -p "$plasma_dst"
        cp -a "$plasma_src/." "$plasma_dst/"
    fi
fi
install -m 0755 "$source_dir/install-sddm-background.sh" "$install_dir/install-sddm-background.sh"
install -m 0644 "$source_dir/sddm-background.patch" "$install_dir/sddm-background.patch"
sed \
    -e "s|^Exec=mpvpaper-engine$|Exec=\"$bin_dir/mpvpaper-engine\"|" \
    -e "s|^Exec=mpvpaper-engine --colors$|Exec=\"$bin_dir/mpvpaper-engine\" --colors|" \
    "$source_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop" \
    > "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop"
chmod 0644 "$desktop_dir/io.github.kebemouhamet08.MPVpaperEngine.desktop"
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
# GTK resolves application icons from the user icon search path.
mkdir -p "$HOME/.local/share/icons"
install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$HOME/.local/share/icons/mpvpaper-engine.png"
install -m 0644 "$source_dir/icons/mpvpaper-engine.png" "$HOME/.local/share/icons/io.github.kebemouhamet08.MPVpaperEngine.V2.png"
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
printf 'Lancez-le avec : %s\n' "$bin_dir/mpvpaper-engine"

mkdir -p "$(dirname "$version_file")"
sed -n 's/^  "version": "\([^"]*\)"[,]\?$/\1/p' "$repo_dir/apps/system-apps/mpvpaper-engine/manifest.yaml" | head -n 1 >"$version_file"
chmod 0644 "$version_file"

# Record exact ownership for subsequent incremental updates.
source "$repo_dir/core/update/record.sh"
deblestia_update_record "mpvpaper-engine"
