# MPVpaper Engine 1.2.0

MPVpaper Engine 1.2.0 is the stable release with a French and English interface. The selected language is saved in the Engine configuration; restart the application after changing it. Untranslated or unknown strings safely fall back to their source text.

## Changes

- Added language selection in Settings, automatic system-language selection, and English translations for the main navigation, settings, and common actions.
- Added English and French language selection to MPVpaper Hub, with translated interface, connection messages, errors, and contributor-facing documentation. Phase 2 and 3 languages remain planned for later community-led releases.
- Added English installation scripts and bilingual Hub setup guides; untranslated Engine messages safely retain their source text.
- Fixed Plasma lock-screen wallpaper configuration: explicitly selects the image plugin and writes both the image and preview. The screensaver destination now applies the selected image and enables the configured idle lock timeout.
- Fixed the HUD window path for X11 sessions while preserving Wayland layer-shell behavior.
- The Engine service now shuts down its background task manager cleanly.
- Updated Engine's reported version to `1.2.0`.

## Validation

- Full Python suite: `python3 -m unittest discover -s tests -v` — 597 tests passed.
- Hub checks: `npm test`, TypeScript type check, and production build passed.
- Root component catalog: 12 tests passed; installer scripts passed `bash -n`.
- Targeted language, config, system-integration, and multi-desktop checks passed during development.
- The UI was not visually exercised in every supported desktop session, distribution, GPU, and display configuration. The automated suite does not prove that all hardware combinations are bug-free.

This release provides source archives through GitHub; it does not publish a standalone binary.
