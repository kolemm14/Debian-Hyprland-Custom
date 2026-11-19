# Aurora desktop profile

`config/aurora/` contains the Aurora-specific Hyprland, Rofi, and Waybar configuration assets. The launcher and installer entry point are `bin/aurora` and `install-aurora.sh` at the repository root. Aurora is a profile/configuration set, not a separately compiled shell binary.

## Features and architecture

The profile composes existing Hyprland and Waybar configuration with Aurora assets. File locations are `hypr/`, `rofi/`, and `waybar/` under this folder. No verified Aurora screenshot is currently linked from this directory.

## Requirements and compatibility

The installer check in `install-aurora.sh check` is authoritative for required tools. Runtime use depends on the configured Hyprland and Waybar environment; Debian 13 with Hyprland is the project target. Optional tools are not required merely to copy the profile.

## Install, configure, update, and remove

From the repository root run `./install-aurora.sh check` followed by `./install-aurora.sh install`. Use `aurora` to access the installed profile command when it is on `PATH`; inspect `install-aurora.sh` for the supported action list. Keep local configuration changes under the user config directory backed up before updating. Use the root `./update.sh` and `./uninstall.sh` flows for repository-managed installation state.

## Troubleshooting

If `aurora` is not found, verify `~/.local/bin` is on `PATH` and rerun the installer check. If the visual profile is incomplete, check that Hyprland/Waybar configuration was loaded and that optional commands reported by `check` are installed only when their features are needed.

General guide: [`README.md`](../../README.md).
