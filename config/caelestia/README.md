# Custom Debian V2 — Caelestia Desktop Shell

This folder contains the Caelestia shell definition used by Custom Debian V2 Immersive. It is a Desktop Shell integration, not a Waybar profile. Shared Hyprland lifecycle and keybindings are in [`config/hypr/`](../hypr/); the current V2 component list is [`config/v2/components.tsv`](../v2/components.tsv).

## Features and visual preview

The shell definition is `shell.json`; the Hyprland integration applies the V2 window layout and launches Caelestia. The repository has general Deblestia screenshots in [`docs/images/`](../../docs/images/), but no verified V2-specific screenshot is currently checked in.

## Requirements and compatibility

Required runtime: Debian-compatible Hyprland (`Hyprland`/`hyprctl`), Quickshell git (`qs`), and `caelestia`/`caelestia-cli`. `nixGLIntel` is an optional launcher path for Nix Caelestia on Intel systems. MPVpaper Engine integration is optional. See `components.tsv` for the maintained requirement inventory. Debian 13 with Hyprland is the project target; no other compositor is claimed.

## Install, configure, run

From the repository root, use `./install-custom-debian-v2.sh check` and then `./install-custom-debian-v2.sh install`. Select it with `~/.config/hypr/scripts/desktop-shell-mode.sh debian-v2`; select “Aucun Desktop Shell” to stop this shell. Its lifecycle is recorded in `~/.local/state/deblestia/active_desktop`; the Waybar choice is separate.

Customize the source shell definition and V2 theme/config files deliberately, and preserve local changes when updating. The installer's `status` and `restore` actions are available; the general updater and removal instructions are in [`docs/UPDATER.md`](../../docs/UPDATER.md) and [`README.md`](../../README.md).

## Troubleshooting

If `check` reports missing items, install the exact required Quickshell/Caelestia versions using their official project instructions, then rerun the check. If the launcher reports an OpenGL issue, the launcher tries `nixGLIntel` when installed; do not install it on unrelated GPU/runtime setups. Confirm `qs` and `hyprctl` resolve in the Hyprland session and inspect `active_desktop` before switching again.
