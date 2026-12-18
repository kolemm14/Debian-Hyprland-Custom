# MPVpaper Engine 1.3.0

Stable release with adaptive playback, safer media optimization, and GNOME Wayland renderer cleanup.

## Changes

- Added cached media analysis and a conservative adaptive playback assessment. AUTO can lower its profile for demanding or uncertain media; manual profiles remain in force.
- Expanded hardware-aware profiles using CPU quotas, memory/cgroup limits, battery state, graphics renderer, and connected display workload. Unknown capabilities remain unknown instead of being treated as proof of decode support.
- Moved video optimization requests through the background task manager, with bounded FFmpeg work, cancellation support through the task API, cache validation, output probing, and preservation of source files. Added support for the image formats declared by the optimizer, including lossless PNG.
- Reduced repeated library scanning and metadata work, bounded general GUI worker counts to available resources, and corrected AUTO download resolution handling.
- Updated GNOME Wayland playback to disable MPV's OSC. The Shell extension now places one MPV actor in the background group instead of cloning the same actor into the wallpaper while also reparenting it.
- Rounded the application icon with transparent outside corners and installed it under the desktop entry's expected icon name.
- Fixed the installer so a disabled user systemd unit no longer aborts installation before updating the version marker.

## Compatibility and limits

- MPV profiles apply on MPV-based backends. Plasma Qt Multimedia does not expose the same MPV controls; Engine refuses profile changes there instead of replacing playback with a different backend.
- The media assessment is conservative and does not guarantee that a particular driver can decode every codec/profile. Runtime software-decoder fallback and per-media decode verification are not provided.
- Video conversion is an explicit lossy operation; source files are kept, and HDR/alpha video is refused by the standard H.264 path. The current GTK interface does not expose a conversion policy selector or task-cancel control; cancellation remains available through the task service API.
- The GNOME extension uses internal Shell APIs. Automated checks do not replace visual validation across GNOME Shell versions, multiple monitors, GPUs, or HDR configurations.

## Validation

- Engine Python suite: `python3 -m unittest discover -s tests -v` — 609 tests passed on the final source tree.
- GNOME extension syntax: `node --input-type=module --check` — passed after the single-actor change.
- Targeted GNOME geometry regression: passed after the single-actor change.
- Python compilation, shell syntax, JavaScript syntax, and `git diff --check` passed. Visual checks across GNOME Shell versions and multi-monitor configurations remain outside this automated suite.

GitHub provides source ZIP and tar.gz archives; this release does not publish a standalone binary.
