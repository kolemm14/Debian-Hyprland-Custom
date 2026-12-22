# MPVpaper Engine 1.3.3

### Video Demonstration

Watch MPVpaper Engine in action across different Linux desktop environments, including GNOME, KDE Plasma, Hyprland, Fedora and XFCE.

[![Watch the video](https://img.youtube.com/vi/eOYDskgvTQs/hqdefault.jpg)](https://youtu.be/eOYDskgvTQs)

▶ Watch the video: https://youtu.be/eOYDskgvTQs

## Changes

- **Linux multi-distribution support**: `apt` / `apt-get` (Debian/Ubuntu and derivatives), `dnf` / `dnf5` (Fedora and derivatives), and `pacman` (Arch Linux and derivatives) in both the installer and dependency advisor.
- **Built-in browser powered by WebKitGTK 6.0**: installed by default in the normal profile (`gir1.2-webkit-6.0`, `webkitgtk6.0`, `webkitgtk-6.0`), real Python GI availability diagnostics in `dependency_advisor.py`, and `--minimal` install option preserved.
- **Light, dark, and automatic themes**: unified palette via `Adw.StyleManager` with WCAG AA contrast and dynamic wallpaper accent compatibility.
- **Improved HUD compatibility**: refined behavior across X11, Wayland, and Hyprland.
- **Improved local media and project importing**: dedicated media file picker (images, videos, `project.json`) and support for media folders without a manifest.
- **Download progress and FFmpeg conversion monitoring**: real-time `yt-dlp` and FFmpeg `-progress pipe:1` tracking for 1080p H.264, explicit phase separation, original-derived output filenames, and deduplicated completion notifications.
- **Responsive interface and library sorting**: native window controls, adaptive layout, and sorting by **Recent**, **A–Z**, and **Size**.
- **URL downloads**: metadata inspection, private `yt-dlp` environment, and quality selection.
- **Bug fixes and additional tests**: reliable trash/restore feedback (including scene projects), GNOME extension signal-leak fix, and expanded automated test coverage.

## Download & Installation

### Clone from GitHub

```bash
git clone --branch mpvpaper-engine-v1.3.3 --depth 1 https://github.com/kolemm14/Debian-Hyprland-Custom.git
cd Debian-Hyprland-Custom
./install-mpvpaper-engine.sh install
```

### Download Release Archives

```bash
# TAR.GZ archive
curl -LO https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.tar.gz
tar -xzf mpvpaper-engine-v1.3.3.tar.gz
cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3
./install-mpvpaper-engine.sh install
```

```bash
# ZIP archive
curl -LO https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.zip
unzip mpvpaper-engine-v1.3.3.zip
cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3
./install-mpvpaper-engine.sh install
```

*(Use `./install-mpvpaper-engine.sh install --minimal` for a minimal install without WebKitGTK 6.0.)*

## Compatibility and limits

- `yt-dlp` does not bypass private, paid, DRM-protected, or authenticated content. Provider restrictions may also prevent normal access to a video.
- Provider compatibility depends on `yt-dlp` and may change upstream.
- GitHub provides source archives; this release does not publish a standalone binary.

## Validation

- MPVpaper Engine automated test suite (660 tests) and syntax checks (`bash -n`, `compileall`, `git diff --check`) passed.
- Multi-distribution install and restore behavior verified in isolated simulations.
