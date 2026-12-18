# MPVpaper Engine 1.3.1

Corrective release: GNOME Wayland framing now follows the detected geometry of each display.

## Changes

- MPV receives the target output width and height at startup. Wallpaper framing therefore adapts to displays with resolutions different from the media, including non-Full-HD displays.
- Added a targeted regression check for a 2560×1440 output positioned in a multi-display desktop.
- Reorganized the application documentation and clarified dependencies declared by the installer.

## Compatibility and limits

- The GNOME extension repositions and resizes the actor when monitor geometry changes. MPV receives the output geometry at startup; restart the output if the player does not immediately adopt a changed resolution.
- The GNOME extension uses internal Shell APIs. Automated checks do not replace visual validation across GNOME versions, multi-display configurations, and graphics drivers.

## Validation

- Targeted multi-desktop tests: 17 passed.
- Python compilation and `git diff --check`: passed.
- MPV's active geometry on eDP-1 was checked through IPC at 1920×1080. A GNOME screenshot was unavailable for visual validation.

GitHub provides source ZIP and tar.gz archives; this release does not publish a standalone binary.
