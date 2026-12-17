# Deblestia Desktop Shell integrations for Hyprland

This directory contains shared Hyprland integration and launch configuration for the project's desktop shells. Desktop Shell and Waybar have separate saved selections but are mutually exclusive while active. A shared selection lock serializes menu changes and the session-start coordinator restores exactly one interface.

## Shells and architecture

- **Custom Debian V2 / Caelestia**: `caelestia-v2.conf`, with the shell definition in [`config/caelestia/shell.json`](../caelestia/shell.json) and a component inventory in [`config/v2/components.tsv`](../v2/components.tsv).
- **Nova Shell**: `deblestia-nova-shell.conf`; shell settings and compatibility patches live in [`config/nova-shell/`](../nova-shell/).
- **Aurora**: workspace shell in [`apps/workspaces/aurora/`](../../apps/workspaces/aurora/); HyprScape is an optional Aurora component in [`apps/workspaces/aurora/hyprscape/`](../../apps/workspaces/aurora/hyprscape/), not a Waybar profile.
- Common lifecycle/keybind include: `deblestia-ui.conf`; other shared includes: `deblestia-input.conf` and `deblestia-workspaces.conf`; scripts: `scripts/`; user actions: `UserScripts/`.
- Idle configuration: `hypridle.conf`; it warns after 9 minutes, locks after 10 minutes, and turns off the display 30 seconds after the lock screen starts.

The manager stores Desktop state in `$XDG_STATE_HOME/deblestia/active_desktop`; the Waybar manager stores its own choice in `active_waybar`. Selecting `none` for the Desktop Shell remains in effect until another Desktop Shell is explicitly chosen. At session start, a selected Desktop Shell takes priority; if it is `none` or unset, only the saved Waybar profile can start. Legacy `ui-mode` is recognized for migration, not as the continuing shared state.

## Compatibility and dependencies

Hyprland and `hyprctl` are required for these integrations. Custom Debian V2 additionally requires `qs` (Quickshell git) and `caelestia`; its current component requirements are recorded in [`config/v2/components.tsv`](../v2/components.tsv). Nova Shell requires `qs`, Python 3, and its upstream Quickshell configuration; its installer checks mandatory commands and reports additional module commands as optional. HyprScape requirements and installation are documented in [`apps/workspaces/aurora/hyprscape/README.md`](../../apps/workspaces/aurora/hyprscape/README.md).

The supported target is Debian 13 with Hyprland. Individual optional modules may require more packages; the check commands are authoritative and no unsupported desktop/compositor combination is implied.

## Installation and controls

Use `./install-custom-debian-v2.sh check|install` or `./install-deblestia-nova-shell.sh check|install|launch` from the repository root. HyprScape uses `./install-hyprscape.sh check|install|launch`. The selected Desktop Shell is available through the Desktop menu (`Super+Alt+S` in the shared include); Waybar has its own menu (`Super+Alt+W`). `Super+Alt+B` selects Custom Debian V2.

To stop the selected Desktop Shell, select “Aucun Desktop Shell” in the Desktop menu or invoke `~/.config/hypr/scripts/desktop-shell-mode.sh none`. This saved `none` choice is not replaced by a shell on the next login. A Waybar profile may run when no Desktop Shell is selected. Selecting a Desktop Shell stops managed Waybar first; selecting Waybar stops the Desktop Shell first. An unmanaged Waybar is left untouched and blocks a Desktop Shell launch to prevent overlap.

## Raccourcis de sélection

`Ctrl+Shift+D` (ou `Super+Alt+D`) ouvre le menu Desktop Shell. `Ctrl+Shift+B` (ou `Super+Alt+W`) ouvre le menu Waybar. Les menus arrêtent l’autre interface avant le lancement du choix, afin qu’un Desktop Shell et Waybar ne fonctionnent pas simultanément. `Super+Alt+B` conserve son action directe vers Custom Debian V2.

## Configuration, update, and troubleshooting

Keep personal Hyprland settings and shell configuration intact when updating shared scripts. Installers back up their managed files, but do not assume all files under `~/.config/hypr` are project-owned. Check their `status`/`check` actions before reinstalling. The repository updater is documented in [`docs/UPDATER.md`](../../docs/UPDATER.md); project removal is through `./uninstall.sh`.

If a shell does not appear, verify `qs`, `hyprctl`, and the selected shell's own binary; inspect `active_desktop`, and check that the corresponding `source = .../deblestia-ui.conf` line exists in `hyprland.conf`. Do not use global `pkill waybar` as a Desktop Shell operation.

General guide: [`README.md`](../../README.md).
