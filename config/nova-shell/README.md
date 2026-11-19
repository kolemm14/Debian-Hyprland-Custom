# Nova Shell Custom Debian

Nova Shell is the Quickshell-based Desktop Shell integration maintained by this repository. It is separate from Deblestia Nova/Nova 2 Waybar. The shell settings and compatibility patches live in this directory; Hyprland launch and selection logic is in [`config/hypr/`](../hypr/).

## Features and preview

The installer applies Debian-focused Quickshell compatibility patches and merges the repository preset into the existing Illogical Impulse settings rather than replacing that settings file. There is no verified Nova Shell screenshot in this repository yet; see the project-wide captures in [`docs/images/`](../../docs/images/).

## Dependencies and compatibility

Mandatory installer commands are `git`, `qs`, Python 3, and `jq`; `hyprctl` and application-specific commands are reported as optional by the current installer. The actual shell requires a working Quickshell git runtime and Hyprland. Debian 13 with Hyprland is the project target; hardware-specific optional modules can require additional commands.

## Installation and lifecycle

From the repository root run `./install-deblestia-nova-shell.sh check`, then `install`, then `launch`. The script downloads the upstream base repository and applies the local patches; see the installer source for the upstream URL and override variable. Launch/stop selection is delegated to `~/.config/hypr/scripts/desktop-shell-mode.sh nova-shell` and `none`. State belongs in `~/.local/state/deblestia/active_desktop`; changing Waybar is independent.

Settings are merged with the repository preset at `config/nova-shell/debian-config.json` when present. Preserve local settings and upstream shell edits before update. `update`, `status`, and `restore` actions are exposed by the installer. General project update and removal guidance: [`docs/UPDATER.md`](../../docs/UPDATER.md) and [`README.md`](../../README.md).

## Troubleshooting

If `check` fails, resolve the named required command and rerun it. If launch does not show the shell, check `qs`, Hyprland IPC (`hyprctl`), and the active Desktop state. Network failures while cloning upstream prevent installation; rerun after network recovery rather than applying a partial clone. Existing settings are merged, so inspect the generated diff if an upstream setting takes precedence unexpectedly.
