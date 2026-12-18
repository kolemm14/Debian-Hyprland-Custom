# Custom Debian V2 Immersive

Custom Debian V2 Immersive is a Hyprland Desktop Shell profile built around
Caelestia Shell and Quickshell. It is a Desktop Shell integration, not a Waybar
profile. Waybar selection is managed separately and the shared UI manager stops
one layer before starting the other.

## Architecture and files

- `config/v2/components.tsv` lists the required runtime entries and optional
  MPVpaper Engine integration.
- `config/v2/themes.tsv` records upstream HyDE theme branches tracked by this
  profile. Listed themes must be adapted for the Debian profile before use; the
  upstream Arch installer is not used.
- `config/caelestia/shell.json` is the Caelestia shell definition; the Caelestia
  guide documents its user-facing controls.
- `config/hypr/` contains Hyprland integration and shared Desktop Shell
  selection scripts.
- `install-custom-debian-v2.sh` is the compatibility entry point for
  `install-v2.sh`.

The installer saves managed files, checks prerequisites, and records active
Desktop Shell state independently from active Waybar state. It does not make
every theme in the upstream catalog immediately installable.

## Compatibility and prerequisites

The maintained component manifest requires:

| Requirement | Purpose |
| --- | --- |
| Debian-compatible Hyprland / `hyprctl` | Compositor and integration |
| Quickshell git (`qs`) | Caelestia runtime |
| Caelestia CLI (`caelestia`) | Shell commands and panels |
| `~/Pictures/Wallpapers` | User wallpaper directory |
| MPVpaper Engine | Optional wallpaper integration |

Caelestia and Quickshell git are not installed by silently running an upstream
installer. Install them through their official project instructions, then use
the V2 check action. This repository targets Debian 13 with Hyprland; it makes
no compatibility claim for other compositors.

## Install, select, and restore

From the repository root:

```bash
./install-custom-debian-v2.sh check
./install-custom-debian-v2.sh --dry-run
./install-custom-debian-v2.sh install
```

The default action is `install`. Other supported actions are `status`,
`restore`, `pam-fix`, and `theme list|download ID|apply ID`. Backups are stored
under `~/.config/debian-immersive-v2-backups/`.

Select or stop the Desktop Shell with the shared selector:

```bash
~/.config/hypr/scripts/desktop-shell-mode.sh debian-v2
~/.config/hypr/scripts/desktop-shell-mode.sh none
```

The active Desktop Shell is recorded in
`~/.local/state/deblestia/active_desktop`. The active Waybar uses a separate
state file. Do not stop all Waybar processes as a method of changing shells.

Theme operations are driven by `themes.tsv`; the installer can list, download,
and apply supported manifest entries. A downloaded upstream theme still needs
profile-specific adaptation. Preserve local Hyprland and theme changes before
restore or update. General update and ownership rules are in
[`docs/UPDATER.md`](../../docs/UPDATER.md).

## Troubleshooting

- Run `check` and resolve missing Hyprland, `qs`, or `caelestia` before selecting
  the shell.
- If the shell is installed but absent, inspect `qs list --all`, `hyprctl`, the
  shell include in `hyprland.conf`, and `active_desktop`.
- For lock-screen authentication setup on Debian, inspect the `pam-fix` action
  before using it; it installs a tmpfiles rule for Caelestia's faillock path.
- For external display layout, use Hyprland's monitor configuration and verify
  the result with `hyprctl monitors all`.

Detailed shell controls and troubleshooting are in
[`config/caelestia/README.md`](../caelestia/README.md). Shared Hyprland
integration is documented in [`config/hypr/README.md`](../hypr/README.md).
