# Nova Shell Custom Debian

Nova Shell is this repository's Debian-focused integration of the Quickshell
desktop shell. It is separate from Deblestia Nova and Nova 2, which are Waybar
profiles. Hyprland selection and shared lifecycle logic live in
[`config/hypr/`](../hypr/).

## Shell, upstream, and Debian adaptations

The installer downloads the upstream end4-pC / Illogical Impulse base and
applies repository-maintained Debian settings and compatibility patches. It
does not run the upstream Arch/Nix installer. The local preset is
[`debian-config.json`](debian-config.json); patches include Qt 6.8 and Hyprland
IPC compatibility, plus the MPVpaper integration.

The integrated shell provides upstream Quickshell panels, launcher/search,
desktop overview, notifications, settings, dock, widgets, OSD, wallpaper
selection, and session menu. Exact panel features depend on the upstream source
revision fetched by the installer and the optional tools present on the host.
This repository does not currently provide a verified Nova Shell screenshot.

## Dependencies and compatibility

The installer requires `git`, `qs`, Python 3, and `jq`. A working Hyprland
session and Quickshell git runtime are required to run the shell. Other commands
are checked or used by optional modules. Debian 13 with Hyprland is the project
target; this guide does not claim support for other compositors.

The shell can use tools such as Fish, Cava, brightnessctl, `ddcutil`, Network
Manager utilities, Blueman, clipboard tools, `playerctl`, `pavucontrol`, and
`btop` when installed. Availability varies by Debian configuration. Run the
installer's `check` action to see actual required commands on the current host.

## Install, launch, and select

From the repository root:

```bash
./install-deblestia-nova-shell.sh check
./install-deblestia-nova-shell.sh install
./install-deblestia-nova-shell.sh launch
```

The compatibility entry point delegates to `install-nova-shell.sh`. The
installer exposes `check`, `install`, `launch`, `status`, `update`, and `restore`.
Select or stop the shell through the shared mode manager:

```bash
~/.config/hypr/scripts/desktop-shell-mode.sh nova-shell
~/.config/hypr/scripts/desktop-shell-mode.sh none
```

Desktop Shell selection is stored in
`~/.local/state/deblestia/active_desktop`; Waybar state is independent. When a
Waybar is selected, the manager stops the Nova Shell group before launching the
bar. The installer disables the legacy Caelestia V2 include when enabling this
profile, and restore puts back the saved Hyprland configuration.

## Shortcuts and settings

| Shortcut | Action |
| --- | --- |
| `Super+Space` | Search / launcher |
| `Super+Escape` | Settings |
| `Super+N` | Right sidebar |
| `Super+Shift+N` | Left sidebar |
| `Super+L` | Debian-aware lock helper |
| `Super+Shift+W` | Wallpaper selector |
| `Super+Shift+B` | Toggle bar |
| `Ctrl+Alt+Delete` | Session menu |

The installer merges its preset into the existing Illogical Impulse settings
rather than replacing the whole settings file. Preserve local settings and
upstream modifications before update. Backups are kept under
`~/.config/deblestia-nova-backups/`; `status` and `restore` are provided by the
installer. Use the repository updater for tracked component updates; see
[`docs/UPDATER.md`](../../docs/UPDATER.md).

The Nova media bar can expose MPVpaper controls when Engine is installed. Its
availability depends on the installed Engine integration and active profile.
Waybar palette synchronization uses the shared Hyprland wallpaper helper.

## Troubleshooting

- If `check` fails, install the exact required command it reports and rerun it.
- If launch does not show the shell, confirm `qs` works in the Hyprland session
  and inspect `desktop-shell-mode.sh status` and `active_desktop`.
- If cloning fails, restore network access and rerun the installer; a partial
  upstream clone is not a completed installation.
- If settings differ from expectations, inspect the merged
  `~/.config/illogical-impulse/config.json` and compare it with the repository
  preset before restoring.

Shared startup and keybinding behavior is documented in
[`config/hypr/README.md`](../hypr/README.md). See the
[project overview](../../README.md) for other shell and Waybar profiles.
