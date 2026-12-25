# Deblestia Waybar profiles

This directory contains Deblestia's Waybar configurations, styles, modules,
switcher, and Nova Mini controller. A Waybar is a panel layer; it is managed
separately from a complete Desktop Shell. The UI selector stops the active shell
before starting a Waybar and stores the selections in separate state files.

## Profiles

| Profile | Layout and purpose | Config/style |
| --- | --- | --- |
| **Deblestia Bar** | Bottom macOS-inspired dock with a persistent compact Dynamic Island that expands on interaction; the exclusive dock zone keeps windows clear. | `[Deblestia] Bar` / `[Deblestia] Bar.css` |
| **Deblestia Nova 2** | Horizontal multi-output profile with Nova Mini controller/module. | `[Deblestia] Nova 2` / `[Deblestia] Nova 2.css` |

The profile files are under `configs/` and `styles/`. Nova Mini's controller,
native GTK module, launcher, and user settings are under `nova-mini/`; its
settings file is `nova-mini/settings.json`. Screenshots:

- [Deblestia Bar desktop](../../docs/images/deblestia-bar-desktop.png) and
  [launcher](../../docs/images/deblestia-bar-launcher.png).
- [Nova 2 multi-monitor desktop](../../docs/images/deblestia-nova2-desktop.png).


## Install and dependencies

Run from the repository root. The wrappers select their matching profile:

```bash
./install-deblestia-bar.sh check
./install-deblestia-bar.sh install
./install-deblestia-nova2.sh check
./install-deblestia-nova2.sh install
```

The installer checks for Waybar, `playerctl`, Cava, `jq`, Python 3, GTK 3
bindings, Cairo, and GTK Layer Shell. Deblestia Bar and Nova 2 require a C compiler,
`pkg-config`, and the development files checked by its installer. Hyprland and
the commands used by enabled modules must also be available in the session.
Optional modules may use `brightnessctl`, `cliphist`, `grim`, `hyprpicker`,
`powerprofilesctl`, `slurp`, `swaync-client`, or `wl-copy`. `check` reports
missing build/runtime tools; it does not install them. The target environment is
Debian 13 with Hyprland; other compositors are not claimed.

## Select, stop, and session startup

The manager installed at `~/.config/waybar/deblestia-waybar-switch.sh` supports
profile names `bar`, `nova2`, and `none`, as well as `--menu`, `--start`,
`--session-start`, `--stop`, `--reload`, and `--status`. Examples:

```bash
~/.config/waybar/deblestia-waybar-switch.sh --menu
~/.config/waybar/deblestia-waybar-switch.sh nova2
~/.config/waybar/deblestia-waybar-switch.sh --status
```

Waybar selection is recorded in
`${XDG_STATE_HOME:-~/.local/state}/deblestia/active_waybar`; Desktop Shell state
uses `active_desktop`. At session start, the manager restores a selected Desktop
Shell first; otherwise it starts the selected Waybar. A Waybar not owned by this
manager is intentionally left running rather than killed.

Shared menu shortcuts are defined by the Hyprland include: `Super+Alt+W` opens
the Waybar selector, while `Ctrl+Shift+B` is an additional selector binding in
the current shared config. `Super+Alt+B` directly selects Custom Debian V2;
it is not the Waybar menu.

## Configuration and modules

Use the profile JSON/config and CSS files as the source for module layout and
style. Shared custom modules live in `Modules`, `ModulesCustom`, and
`ModulesWorkspaces`; helper scripts and styles are in this directory. Back up
local edits before reinstalling or updating. Customize Nova Mini through
`nova-mini/settings.json` and its controller settings rather than replacing it
with a generated default.

Each Waybar profile includes a window move button alongside its workspace
controls. It opens a destination menu for the focused Hyprland window and moves
that window without switching away from the current workspace.

Both profiles use the shared SwayNC module for notification count/status,
opening the notification center, and toggling Do Not Disturb. The matching
SwayNC theme and layout are in [`config/swaync`](../swaync/README.md); the
Dynamic Island stays clear because notification banners appear at the top right.

Deblestia Bar keeps a permanent centered bottom dock (`deblestia-dock`) and a single floating Nova Mini pill at the top. Clicking the top pill toggles the unified Dynamic Island (`config/waybar/deblestia-island/island.py`), migrated from the former standalone HyprScape desktop shell. The island opens right-aligned beneath the top edge with dynamic glass colors synced from `panel-colors.css` and automatically collapses after inactivity (iOS-style fade out). Nova 2 keeps its own top panel and floating Nova Mini overlay. Both reserve their panel space so windows stay clear of the bars.

Profile commands can depend on optional system tools. If a module is blank,
check the executable named in its profile and inspect the Waybar log before
changing the profile config. `deblestia-waybar-switch.sh --reload` reloads the
managed panel.

## Update, restore, and troubleshooting

Use the repository updater to update files recorded as installed, and the
project uninstall flow to remove managed components:

```bash
./update.sh --dry-run
./update.sh
./uninstall.sh
```

If a profile fails to start, run the matching installer `check`, validate the
selected JSON with `jq`, confirm its CSS and module commands exist, and inspect
`active_waybar` plus `--status`. Desktop Shell controls and ownership are covered
in the [Hyprland guide](../hypr/README.md); shared update behavior is in
[`docs/UPDATER.md`](../../docs/UPDATER.md).
