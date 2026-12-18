# MPVpaper Engine

[Français](README.md) · [English](README.en.md)

MPVpaper Engine is a GTK4 and Libadwaita Linux desktop application for managing a local library of video and image wallpapers, assigning playback per display, and controlling playback.

## Version and compatibility

Stable version `1.3.0` adds playback profile adaptation to detected hardware and media, cached media analysis, and optional background conversion that preserves the original. It also improves library scanning, AUTO download limits, GNOME Wayland playback without the MPV OSC, and the rounded transparent application icon. The performance report describes backend limits; video compatibility still depends on the codec, driver, and desktop session.

**GNOME Wayland uses Engine's native MPV player and dedicated Shell extension.** A single MPV actor is placed in GNOME's background group, without a competing clone; MPV's OSC is disabled to keep playback controls off the wallpaper. Install and enable the extension from Settings → Engine GNOME Wayland integration. Engine asks before installing, writes only to the user extension directory, preserves existing extensions, then asks `gnome-extensions` to enable it. It uses internal GNOME Shell APIs and may require signing in again after a major GNOME update. GNOME X11 also uses the dedicated MPV player. Plasma uses the Engine plugin when installed, otherwise WalPE when available, and MPV as the Plasma X11 fallback. WalPE cannot stop one output through its CLI, so Engine refuses to stop only one display when that runtime is active. Sway, Niri, and other Wayland compositors are not claimed as supported unless WalPE and compatible outputs are detected.

Hyprland playback requires `mpvpaper`, `hyprctl`, `systemd --user`/`systemd-run`, and `ffmpeg`. `ffmpegthumbnailer` improves thumbnails but is optional. `./install-mpvpaper-engine.sh check` checks common dependencies and checks for `mpvpaper`/`hyprctl` when it detects a Hyprland session. GTK4 and Libadwaita are required for the GUI; WebKitGTK and the HUD are optional.

At startup, Engine also checks for missing runtime dependencies and lets you choose whether to install required packages or all detected options. On supported APT, DNF, and Pacman systems, graphical installation uses Polkit (`pkexec`); nothing is installed without your choice and system authorization. If Polkit is unavailable, Engine shows a command to run yourself. Repeat the check from **Settings → System dependencies**.

## Download and install

The standalone Engine release is triggered by a `mpvpaper-engine-v*` tag, independently of the Debian installer `v*` release. GitHub provides source ZIP and tar.gz archives. To get the source with a sparse checkout:

```bash
git clone --depth 1 --filter=blob:none --sparse \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git mpvpaper-engine
cd mpvpaper-engine
git sparse-checkout set install-mpvpaper-engine.sh update.sh core/update manifests \
  apps/system-apps/mpvpaper-engine
./install-mpvpaper-engine.sh check
./install-mpvpaper-engine.sh install
```

The `check` action lists missing system dependencies before installation. Launch Engine with:

```bash
mpvpaper-engine
```

The installer places Engine in `~/.local/lib/mpvpaper-engine`, creates commands in `~/.local/bin`, installs the user systemd service, and saves a backup before replacing owned files. To remove Engine and restore files managed by the installer:

```bash
./install-mpvpaper-engine.sh restore
```

Keep the sparse checkout for updates and restoration. It contains `update.sh` and the ownership rules needed for those operations. Review and apply updates with:

```bash
./update.sh --dry-run
./update.sh
```

## Files, backups, and restoration

- Program files are managed under `~/.local/lib/mpvpaper-engine/`.
- Commands and desktop entries are managed under `~/.local/bin/` and `~/.local/share/applications/`.
- User systemd units are managed under `${XDG_CONFIG_HOME:-~/.config}/systemd/user/`.
- User configuration and data stay outside program ownership: library, favorites, profiles, `~/.config/mpvpaper-engine/`, and user media.
- Run `./update.sh --dry-run` before updating. Unmanaged user changes are preserved or proposed as `.new` files.
- Update transactions are logged under `${XDG_DATA_HOME:-~/.local/share}/debian-hyprland-custom/backups/` and interrupted transactions are recovered automatically.
- `./install-mpvpaper-engine.sh restore` uses the central repository rollback. Without an ownership record, it refuses to remove files it cannot identify.
- Repeated updates preserve whether services and timers were active/enabled; they do not start units that were previously disabled.

## Features

- Local library with favorites, playlists, history, and filters for live videos, images, and scenes.
- Per-display image and video wallpapers with playback controls over MPV IPC and `systemd-run --user` units.
- Built-in WebKit browser and local recommendations (For you).
- Cancellable `yt-dlp` and direct HTTP downloads with progress, resolution checks, resume support, and cleanup of partial files after cancellation. `yt-dlp` uses at most four concurrent fragments to limit interference with video playback.
- YouTube metadata lookup through oEmbed, video opening, and import of a local file or authorized direct HTTPS file link. Direct YouTube downloading remains disabled.
- Asynchronous task manager with a persistent journal and clean child-process shutdown.
- MPVpaper and Linux Wallpaper Engine runtimes for scenes, when available locally.
- The built-in browser is optional. Without WebKitGTK 6.0, the library and playback remain available.
- Optional desktop HUD and theme integration.
- Local service protected by a Unix socket (`0700`/`0600`).

See [Performance and resource usage](./docs/performance.md) for hardware and media aware AUTO behavior, metadata caching, backend differences, original preserving optimization, and known limits.

## Tests and development

From the repository root:

```bash
python3 -m compileall -q apps/system-apps/mpvpaper-engine/mpvpaper_engine
python3 -m unittest discover -s apps/system-apps/mpvpaper-engine/tests
python3 -m unittest discover -s tests -p test_mpvpaper_lifecycle.py
python3 -m unittest discover -s tests -p test_update_system.py
```

The separate community web Hub is in [`mpvpaper-hub/`](../../../mpvpaper-hub/README.md). It is not bundled into Engine and is not required to use the desktop application.
