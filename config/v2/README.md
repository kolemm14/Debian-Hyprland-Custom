# Custom Debian V2 Immersive

This component supplies the Custom Debian V2 Immersive setup and its component/theme manifests. Its Caelestia shell definition is in [`config/caelestia/`](../caelestia/); shared launchers and Hyprland configuration are in [`config/hypr/`](../hypr/). It is a Desktop Shell, not a Waybar profile.

## Features and architecture

The installer backs up its managed paths, checks runtime prerequisites, installs the shell and Hyprland integration, and records the active Desktop Shell separately from Waybar. `components.tsv` lists required runtime entries and the optional MPVpaper integration; `themes.tsv` lists themes supported by the installer. No V2-specific screenshot is currently verified in the repository.

## Dependencies and compatibility

The maintained manifest requires Hyprland/`hyprctl`, Quickshell git (`qs`), Caelestia CLI, and a user wallpaper directory; MPVpaper Engine is optional. Debian 13 with Hyprland is the project target. Installing Quickshell git and Caelestia follows their upstream project procedures; this component installer checks them rather than silently fetching arbitrary scripts.

## Install, run, update, and restore

From the repository root use `./install-custom-debian-v2.sh check` and `./install-custom-debian-v2.sh install`. Select/stop the shell with `~/.config/hypr/scripts/desktop-shell-mode.sh debian-v2` / `none`. The Desktop state is `~/.local/state/deblestia/active_desktop`; Waybar has its own manager and state.

The installer supports `status`, `restore`, `pam-fix`, and `theme` actions; consult its `--help` output for exact subcommands. The repository updater and uninstall flow are documented in [`docs/UPDATER.md`](../../docs/UPDATER.md) and [`README.md`](../../README.md). Back up local themes and Hyprland settings before restoring.

## Troubleshooting

Run `check` and resolve each required runtime before selecting the shell. If it is installed but absent, inspect `qs list --all`, `hyprctl`, the `source` entry in `hyprland.conf`, and `active_desktop`. Do not stop or restart all Waybar processes to change the Desktop Shell.
