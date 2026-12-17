# Waybar Deblestia

Waybar provides an alternative panel layer for Deblestia. Desktop Shell and Waybar keep separate saved selections, but only one may run at a time: choosing Waybar stops the Desktop Shell before startup.

## Profiles and preview

- **Deblestia Bar**: vertical profile; screenshots: [`docs/images/deblestia-bar-desktop.png`](../../docs/images/deblestia-bar-desktop.png) and [`docs/images/deblestia-bar-launcher.png`](../../docs/images/deblestia-bar-launcher.png).
- **Deblestia Nova / Nova Lite**: profile files are `configs/[Deblestia] Nova` and `styles/[Deblestia] Nova.css`.
- **Nova 2 / Nova Mini**: multi-output profile in `configs/[Deblestia] Nova 2`, style in `styles/[Deblestia] Nova 2.css`, controller and native module in `nova-mini/`; preview: [`docs/images/deblestia-nova2-desktop.png`](../../docs/images/deblestia-nova2-desktop.png).

Profile JSON/configuration files and CSS themes are under `configs/` and `styles/`. User edits to these files are not disposable defaults; back them up before replacing them.

The legacy `configs/[Deblestia] Nova` profile contains a Caelestia dashboard button. That action is guarded by `active_desktop`: it only dispatches the dashboard while Custom Debian V2 is selected. Switching to Waybar records `active_desktop=none`; it does not start Caelestia.

## Runtime and dependencies

Required for the standard profiles: Hyprland, Waybar, `jq`, `rofi` (for the menu), and the commands referenced by the chosen profile. Nova 2 additionally uses Python 3, GTK 3, GTK Layer Shell, Cairo, a C compiler, `pkg-config`, Cava, and the development packages checked by `install-nova2.sh`. Some modules (clipboard, brightness, power profile, media controls) need their respective optional system commands. See `install-nova2.sh check` for the current executable/build checks; this check does not install missing packages.

The repository targets Debian 13 and Hyprland. The profile uses Hyprland-specific layer-shell and IPC behavior; other compositors are not claimed as supported.

## Install, switch, and stop

From the repository root, run `./install-deblestia-bar.sh check` then `./install-deblestia-bar.sh install`, or use the corresponding Nova 2 wrapper `./install-deblestia-nova2.sh check` and `install`. The root `./install.sh` also offers its manifest-listed components through `./install.sh component deblestia-bar` and related IDs. Nova 2 has a dedicated compatibility installer because it is not a separate ID in `manifests/components.tsv`.

The manager is `deblestia-waybar-switch.sh`: `bar`, `nova`, `nova2`, `none`, `--start`, `--session-start`, `--stop`, `--reload`, and `--status` are supported. Waybar selection is stored in `$XDG_STATE_HOME/deblestia/active_waybar` (default `~/.local/state/deblestia/active_waybar`). Desktop state is stored separately in `active_desktop`; the old `ui-mode` is read only for migration. Session startup restores a selected Desktop Shell first, or Waybar when the Desktop Shell is `none`/unset.

Nova Mini settings are in `nova-mini/settings.json`; customize that file rather than replacing it with a default. Profile-specific module and style customization should remain local and be backed up before updates.

## Update, remove, troubleshoot

Use `./update.sh --check`, `./update.sh --dry-run`, then `./update.sh` to update installed components. Use `./uninstall.sh` for the project-level removal flow; do not remove shared Hyprland or user Waybar configuration manually unless you have checked its ownership.

If a profile does not start, run `./install-deblestia-nova2.sh check`, validate the selected JSON with `jq`, confirm the profile CSS and referenced module commands exist, then inspect `~/.local/state/deblestia/active_waybar` and the manager's `--status`. A non-managed Waybar is intentionally left running rather than killed by the manager.

General guides: [`README.md`](../../README.md), [`docs/UPDATER.md`](../../docs/UPDATER.md), and [`docs/installation/QUICKSTART.md`](../../docs/installation/QUICKSTART.md).
