# MPVpaper Engine

[Français](README.md) · [English](README.en.md)

MPVpaper Engine is a GTK4 and Libadwaita Linux desktop application for managing a local library of video and image wallpapers, assigning playback per display, and controlling playback.

## Version and compatibility

Version **1.3.4** retains the latest improvements to installation, desktop integration, the built-in browser, themes, local media importing, downloads, and video optimization. The installer detects supported APT, DNF/DNF5, and Pacman systems and resolves distribution-specific package names. WebKitGTK 6.0 powers the embedded browser and is installed by the normal profile; the `--minimal` option omits it. The application also adds improved download and FFmpeg conversion progress, a more responsive interface, and persistent library sorting. This release also fixes trashing optimized video files.

Compatibility remains backend- and desktop-dependent. GNOME, Plasma, Hyprland, and XFCE do not share identical wallpaper integration mechanisms; see the integration notes and limitations below.

**GNOME Wayland uses Engine's native MPV player and dedicated Shell extension.** A single MPV actor is placed in GNOME's background group, without a competing clone; MPV's OSC is disabled to keep playback controls off the wallpaper. Install and enable the extension from Settings → Engine GNOME Wayland integration. Engine asks before installing, writes only to the user extension directory, preserves existing extensions, then asks `gnome-extensions` to enable it. It uses internal GNOME Shell APIs and may require signing in again after a major GNOME update. GNOME X11 also uses the dedicated MPV player. Plasma uses the Engine plugin when installed, otherwise WalPE when available, and MPV as the Plasma X11 fallback. WalPE cannot stop one output through its CLI, so Engine refuses to stop only one display when that runtime is active. Sway, Niri, and other Wayland compositors are not claimed as supported unless WalPE and compatible outputs are detected.

Hyprland playback requires `mpvpaper`, `hyprctl`, `systemd --user`/`systemd-run`, and `ffmpeg`. `ffmpegthumbnailer` improves thumbnails; the installer currently checks it as a required dependency. `./install-mpvpaper-engine.sh check` checks common dependencies and checks for `mpvpaper`/`hyprctl` when it detects a Hyprland session. GTK4 and Libadwaita are required for the GUI; **WebKitGTK 6.0** powers the built-in browser (“Discover”) and is installed by default in the normal profile (`gir1.2-webkit-6.0` on Debian/Ubuntu, `webkitgtk6.0` on Fedora, `webkitgtk-6.0` on Arch Linux). Use `./install-mpvpaper-engine.sh install --minimal` for a minimal install without the built-in browser. The HUD remains optional.

At startup, Engine also checks for missing runtime dependencies and lets you choose whether to install required packages or all detected options. On supported APT, DNF, and Pacman systems, graphical installation uses Polkit (`pkexec`); nothing is installed without your choice and system authorization. If Polkit is unavailable, Engine shows a command to run yourself. Repeat the check from **Settings → System dependencies**.

## Demonstration

<p align="center">
  <a href="https://youtu.be/eOYDskgvTQs">
    <img
      src="https://img.youtube.com/vi/eOYDskgvTQs/hqdefault.jpg"
      alt="MPVpaper Engine — Video Demonstration"
      width="720"
    />
  </a>
  <br />
  <strong><a href="https://youtu.be/eOYDskgvTQs">▶ Watch MPVpaper Engine on YouTube</a></strong>
</p>

## Download and install

The standalone Engine release is triggered by a `mpvpaper-engine-v*` tag, independently of the Debian installer `v*` release. GitHub provides source ZIP and tar.gz archives. To get the source with a sparse checkout:

```bash
git clone --depth 1 --filter=blob:none --sparse \
  --branch mpvpaper-engine-v1.3.4 \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git \
  mpvpaper-engine-test
cd mpvpaper-engine-test
git sparse-checkout set \
  core/update \
  manifests \
  apps/system-apps/mpvpaper-engine
test -f install-mpvpaper-engine.sh
test -f installation-guidee.sh
test -f update.sh
test -f core/update/record.sh
test -f core/update/main.py
test -f manifests/update-files.json
test -f apps/system-apps/mpvpaper-engine/install-hud-fonts.sh
./installation-guidee.sh
# Choose “4) MPVpaper Engine” and confirm the installation.
```

The guided setup checks system dependencies before installation. It creates a
private Python environment with stable `yt-dlp[default,curl-cffi]` and
`yt-dlp-ejs`, then detects Deno 2.3+ or Node.js 22+ for JavaScript challenges.
Without a compatible runtime, diagnostics report that yt-dlp downloads are not
operational. Launch Engine with:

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
- **Download by URL** page: metadata lookup with yt-dlp (oEmbed fallback for YouTube), single-video downloads, direct HTTPS video file links, quality and destination selection, progress, and cancellation. Available metadata (original URL, provider, title, and creator) is saved in the library. Respect applicable rights and terms.
- Local media and project importing, including direct image/video selection and supported project folders.
- Responsive GTK4/Libadwaita interface with native window controls and library sorting by Recent, A–Z, and Size.
- Asynchronous task manager with a persistent journal and clean child-process shutdown.
- MPVpaper and Linux Wallpaper Engine runtimes for scenes, when available locally.
- The built-in browser is included in the normal installation profile. It is omitted by the `--minimal` profile; without WebKitGTK 6.0, the library and playback remain available.
- Optional desktop HUD and theme integration.
- Local service protected by a Unix socket (`0700`/`0600`).

The page uses Engine's private yt-dlp environment, yt-dlp-ejs, and Deno 2.3+ or Node.js 22+. It does not bypass DRM, private access, paid content, or authentication.

See [Performance and resource usage](./docs/performance.md) for hardware and media aware AUTO behavior, metadata caching, backend differences, original preserving optimization, and known limits.

### Playback and library

The local library separates videos, images, scenes, and Web projects. Assignments
and playback controls are per display; **All displays** is an explicit action on
every detected output. Controls include pause/resume, volume, mute, speed, loop,
fit, saturation, and playback profile where the selected backend supports them.
Favorites, history, and playlists are stored in the local database.

MPVpaper plays image and video media. Local Scene projects can run through the
optional `linux-wallpaperengine` runtime; MPV controls do not apply to scenes.
Web projects can be listed and inspected, but execution is blocked. Steam
Workshop support is not a claim of universal rendering: video/image imports,
scenes, and Web projects have different paths and compatibility.

### Profiles, media analysis, and conversion

Playback profiles are `AUTO`, `ECO`, `BALANCED`, `PERFORMANCE`, `ULTRA`, and
`QUALITY`. `AUTO` uses available CPU, memory, power, display, and media
information to choose rendering limits; this does not prove that a codec will
use hardware decoding on a particular GPU. Backend-specific limits are in
[Performance and resource usage](./docs/performance.md).

FFprobe enriches media analysis when available. Results are cached, and unknown
fields remain unknown if probing fails. Video optimization is an explicit
background task, limited to one conversion at a time. It creates an optimized
copy and preserves the original. Standard MP4/H.264 conversion is lossy; sources
with HDR or transparency are refused by this path rather than converted with a
false promise of preserving those properties. A profile's height limit affects
rendering and does not necessarily reduce the cost of decoding the source.

### Discover, downloads, and Steam

**Discover** uses an optional embedded WebKit browser and local recommendations.
Recommendations use local library signals; they are not an integrated Hub
catalog or universal search. The community web application is a separate project
under [`mpvpaper-hub/`](../../../mpvpaper-hub/README.md). Without WebKitGTK, the
embedded browser may be unavailable.

Direct HTTP downloads can be cancelled and resumed when the server supports
Range requests. **Download by URL** uses Engine's private yt-dlp environment,
yt-dlp-ejs, and Deno 2.3+ or Node.js 22+. It does not bypass DRM, private access,
paid content, or authentication. Resolution choices cannot create quality that
the source does not provide.

For Steam Workshop, Engine checks local content and Steam download state before
importing. See [Import from the Steam client](./docs/steam_local.md) for the
client workflow and [Steam Workshop](./docs/steam_workshop.md) for resolver
behavior, Video/Image/Scene/Web types, and preview limits. `steamcmd` is optional;
some items require an authenticated Steam account and valid subscription.
Preview thumbnails are not treated as full wallpapers.

### Themes, HUD, and commands

Theme synchronization can be disabled, applied when a wallpaper is set, or kept
active according to the selected configuration. It depends on desktop theme
tools and does not stop playback when a theme action fails. The optional HUD is
a separate Wayland surface, independent from the animated wallpaper. It requires
GTK3 and GTK Layer Shell in addition to the GTK4 GUI; see the
[HUD guide](../../../docs/MPVPAPER-HUD.md).

Useful client commands:

```bash
mpvpaper-engine
mpvpaper-enginectl status --json
mpvpaper-enginectl current --output eDP-1 --json
mpvpaper-enginectl outputs --json
mpvpaper-enginectl list --json
mpvpaper-enginectl pause --output eDP-1
mpvpaper-enginectl resume --output eDP-1
mpvpaper-enginectl profile --output eDP-1 --profile eco
MPVPAPER_ENGINE_DEBUG=1 mpvpaper-engine
```

Workshop commands and external profile contracts are documented in
[Steam Workshop](./docs/steam_workshop.md) and
[Hub preferences](./docs/hub-preferences.md).

### Troubleshooting and known limits

- Run `./install-mpvpaper-engine.sh check` from the repository root to check the
  declared prerequisites.
- For playback failures, compare the backend, output, codec, and FFprobe report.
  A hardware decoding option does not guarantee support from the active driver.
- Inspect service errors with
  `journalctl --user -u mpvpaper-engine.service` and rotating logs under
  `~/.cache/mpvpaper-engine/logs/`.
- If an output is not detected, check the session environment and compositor
  tools such as `hyprctl` on Hyprland. Compatibility depends on desktop and
  backend; other Wayland compositors are not supported by default.
- Without WebKitGTK, the library and playback remain available but embedded
  Discover is unavailable. Without GTK Layer Shell, the optional HUD cannot show.

Scene projects need their own runtime; Web projects cannot be launched. Detailed
analysis, fullscreen-pause, rendering, and conversion limits are documented in
[Performance](./docs/performance.md) and [local runtimes](./docs/local_runtimes.md).
For library, import, and playback controls, see
[Controls and library](./docs/controls-and-library.md). User preferences and
media data are not removed by an update; backup and restore are described above.

## Tests and development

From the repository root:

```bash
python3 -m compileall -q apps/system-apps/mpvpaper-engine/mpvpaper_engine
python3 -m unittest discover -s apps/system-apps/mpvpaper-engine/tests
python3 -m unittest discover -s tests -p test_mpvpaper_lifecycle.py
python3 -m unittest discover -s tests -p test_update_system.py
```

The separate community web Hub is in [`mpvpaper-hub/`](../../../mpvpaper-hub/README.md). It is not bundled into Engine and is not required to use the desktop application.
