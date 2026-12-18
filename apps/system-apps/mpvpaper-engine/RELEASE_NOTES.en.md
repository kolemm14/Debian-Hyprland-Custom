# MPVpaper Engine 1.2.0

MPVpaper Engine 1.2.0 is the stable release with French and English support. The selected language is saved in Engine settings; restart the application after changing it. Unknown or untranslated strings remain readable in their source language.

## Changes

- Added language selection in Settings, automatic system-language selection, and English translations for the interface, common error messages, and actions.
- Fixed Plasma lock screen wallpaper configuration: selects the image plugin and writes both the image and preview. The screensaver destination applies the selected image and enables the configured idle lock timeout.
- Fixed the desktop HUD path for X11 while preserving Wayland layer-shell behavior.
- The Engine service now shuts down its background task manager cleanly.
- Added French/English support to the MPVpaper Hub interface, common errors, installation output, and user documentation.
- Updated Engine's reported version to `1.2.0`.

## Validation

- Full Engine Python suite: `python3 -m unittest discover -s tests -v` — 595 tests passed.
- Hub: `npm test`, `tsc --noEmit`, and production build passed.
- Root component catalog: 12 tests passed. `compileall` and `git diff --check` passed.
- The UI was not visually exercised in every supported desktop session, distribution, GPU, and display configuration. Automated tests cannot guarantee the absence of all bugs.

GitHub provides source ZIP and tar.gz archives; this release does not publish a standalone binary.
