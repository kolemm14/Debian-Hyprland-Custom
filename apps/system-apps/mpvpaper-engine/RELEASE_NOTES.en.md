# MPVpaper Engine 1.3.4

This release delivers a targeted fix to media library management.

## Fixes

- **Optimized video deletion:** files in the `media-optimized` cache can now be moved to the trash from the application.
- **Custom library roots:** optimized media cache paths are included even when custom library roots are configured.
- **Media protection:** existing safeguards for active and configured wallpapers are preserved.
- **Regression tests:** added coverage for optimized media deletion and service-managed library paths.

---

# MPVpaper Engine 1.3.3

MPVpaper Engine is a Linux desktop application for managing and playing animated wallpapers and video backgrounds across supported desktop environments.

## Video Demonstration

See MPVpaper Engine in action across different Linux desktop environments, including GNOME, KDE Plasma, Hyprland, Fedora, and XFCE.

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

---

## What's New

### Linux Compatibility and Installation

- **Multi-distribution package manager detection:** supports APT / APT-GET on Debian- and Ubuntu-based systems, DNF / DNF5 on Fedora-based systems, and Pacman on Arch-based systems.
- **Improved distribution detection:** reads `/etc/os-release`, including `ID` and `ID_LIKE`, to identify supported distribution families.
- **Distribution-specific package mapping:** resolves package names per supported family instead of assuming that package names are identical across distributions.
- **Safer installation behavior:** avoids running an incompatible package manager on an unsupported distribution.
- **Centralized installer:** retains one main MPVpaper Engine installer rather than separate application installers for each distribution.

### Built-in Browser

- **WebKitGTK 6.0 integration:** provides the rendering engine for the embedded browser in the Discover section.
- **Normal installation profile:** includes the corresponding WebKitGTK package by default.
- **Runtime diagnostics:** checks availability through Python GI and reports missing or incompatible WebKit components.
- **Minimal installation:** supports `--minimal` to omit the built-in browser.

| Distribution family | WebKitGTK package |
|---|---|
| Debian / Ubuntu | `gir1.2-webkit-6.0` |
| Fedora | `webkitgtk6.0` |
| Arch Linux | `webkitgtk-6.0` |

### Themes and Interface

- **Automatic, light, and dark themes:** improved theme handling through `Adw.StyleManager`.
- **Improved contrast:** updated color palettes for better text and control readability.
- **Dynamic accents:** preserves wallpaper-based accent colors without compromising foreground/background readability.
- **Responsive layout:** adapts the interface and library grid to the available window size.
- **Native window controls:** adds minimize, maximize/restore, and close controls.
- **Library sorting:** sort media by Recent, A–Z, or Size, with the selected sorting mode preserved.

### Desktop Integration and HUD

- Improved HUD window configuration and behavior under X11 and supported Wayland environments.
- Improved Hyprland session detection.
- Improved XFCE desktop detection and integration handling.
- Fixed GNOME extension signal cleanup when monitor configurations change.
- Improved playback profile handling for GNOME Wayland and X11 MPV backends.

Desktop integration remains dependent on the capabilities of the selected compositor, display server, and available playback backend.

### Local Media and Project Importing

- Added a dedicated action for importing image and video files.
- Improved the local project import workflow.
- Supports importing compatible project folders that contain media without requiring a `project.json` manifest.
- Improved library synchronization after importing local content.
- Keeps importing, selecting, and applying a wallpaper as distinct operations.

### Downloads and Video Optimization

- Improved direct HTTPS downloads and URL-based downloads using Engine's private yt-dlp environment.
- Added detailed download progress information, including downloaded size, speed, and estimated time when available.
- Improved download phase reporting and cancellation handling.
- Added FFmpeg conversion progress reporting through `-progress pipe:1`.
- Improved monitoring of 1080p H.264 conversion.
- Improved output naming based on the original media filename.
- Preserves the original media when an optimization fails.
- Improved completion notifications and temporary-file cleanup.

### Reliability and Testing

- Improved error reporting for trash and restore operations, including scene projects.
- Improved dependency diagnostics and isolated installation simulations.
- Added automated tests for theme modes, download progress, FFmpeg progress parsing, library sorting, and optimized output naming.
- Expanded tests for HUD behavior, desktop integration, playback controls, and multi-distribution installation.

---

## Download and Installation

MPVpaper Engine 1.3.3 is distributed as source code through the GitHub repository. No standalone binary package is attached to this release.

### Option 1 — Clone the Release Tag

```bash
git clone --depth 1 --branch mpvpaper-engine-v1.3.3 \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git

cd Debian-Hyprland-Custom

./install-mpvpaper-engine.sh install
```

### Option 2 — Download the TAR.GZ Archive

```bash
curl -fL -O \
  https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.tar.gz

tar -xzf mpvpaper-engine-v1.3.3.tar.gz

cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3

./install-mpvpaper-engine.sh install
```

### Option 3 — Download the ZIP Archive

```bash
curl -fL -O \
  https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.zip

unzip mpvpaper-engine-v1.3.3.zip

cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3

./install-mpvpaper-engine.sh install
```

### Minimal Installation

To install without the built-in WebKitGTK browser:

```bash
./install-mpvpaper-engine.sh install --minimal
```

### Installation Diagnostics

Check the dependencies detected on your system:

```bash
./install-mpvpaper-engine.sh check
```

The installer uses the detected package manager on supported distributions. Some components that are not available in the official repositories of a distribution may require manual installation.

---

## Compatibility and Limitations

- Package-manager support does not imply identical desktop integration across every Linux distribution.
- Wallpaper playback depends on the available compositor, display server, and supported playback backend.
- GNOME, KDE Plasma, XFCE, and Hyprland may require different integration mechanisms.
- WebKitGTK 6.0 is included in the normal installation profile. The minimal profile omits it; without WebKitGTK, the library and playback remain available but the embedded browser is unavailable.
- Some optional components and third-party dependencies may require additional manual setup.
- yt-dlp does not bypass private, paid, DRM-protected, or authenticated content. Provider restrictions may also prevent access.
- Provider compatibility depends on yt-dlp and may change with upstream updates.
- This release provides source archives. It does not include standalone AppImage, DEB, or RPM binaries.

---

## Validation

This release includes expanded automated coverage for installation logic, dependency detection, downloads, FFmpeg progress, themes, HUD behavior, and desktop integration.

The recorded static and installation checks include:

- Bash syntax validation using `bash -n`.
- Python compilation using `compileall`.
- Git whitespace and patch validation using `git diff --check`.
- Isolated multi-distribution installation and restoration simulations.

These checks do not imply that every distribution and desktop environment has been tested on physical hardware. Consult the repository's CI results and the compatibility notes for the validation scope.

---

## Project Links

- **GitHub Repository:** https://github.com/kolemm14/Debian-Hyprland-Custom
- **Release 1.3.3:** https://github.com/kolemm14/Debian-Hyprland-Custom/releases/tag/mpvpaper-engine-v1.3.3
- **Video Demonstration:** https://youtu.be/eOYDskgvTQs

Thank you for using and supporting MPVpaper Engine!
