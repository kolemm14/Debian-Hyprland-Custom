# Caelestia — Custom Debian V2 Shell

This directory contains the Caelestia Shell definition used by Custom Debian V2
Immersive. Caelestia is the V2 **Desktop Shell**, not a Waybar profile. Shared
Hyprland lifecycle scripts and keybindings are under [`config/hypr/`](../hypr/);
the maintained runtime inventory is [`config/v2/components.tsv`](../v2/components.tsv).

## Shell configuration and panels

`shell.json` is the repository's Caelestia shell definition. The profile uses
Caelestia's launcher, dashboard, sidebar, utilities, lock, and session controls
through Quickshell global shortcuts. It also applies Hyprland layer rules,
blur, rounding, and transitions from `config/hypr/caelestia-v2.conf`.

| Shortcut | Action |
| --- | --- |
| `Super+Space` | Launcher |
| `Super+D` | Dashboard |
| `Super+N` | Sidebar |
| `Super+M` | Utilities |
| `Super+L` | Lock through the Debian-aware helper |
| `Ctrl+Alt+Delete` | Session menu |
| `Super+Shift+O` | Toggle the display profile |
| `Super+Shift+Space` | Launcher drawer IPC fallback |

The shell preset enables a persistent hover-revealed bar, seven workspaces per
monitor, a dashboard with media/performance/weather sections, a visualizer, a
bottom-right desktop clock, and a launcher with Debian application choices.
These values are in `shell.json`; the dashboard, launcher, and sidebar layouts
are provided by upstream Caelestia rather than separate panel implementations
maintained here.

## Requirements and installation

Required runtimes are Hyprland/`hyprctl`, Quickshell git (`qs`), and the
Caelestia CLI (`caelestia`). MPVpaper Engine is optional. The profile targets
Debian 13 with Hyprland. A `nixGLIntel` launcher path is only relevant to a Nix
Caelestia setup on supported Intel systems.

From the repository root:

```bash
./install-custom-debian-v2.sh check
./install-custom-debian-v2.sh install
```

Then select the Desktop Shell with:

```bash
~/.config/hypr/scripts/desktop-shell-mode.sh debian-v2
```

The selector records Desktop Shell state separately from Waybar. To stop the
shell, select `none`. See [Custom Debian V2](../v2/README.md) for backup,
restore, update, and theme actions.

## Displays, wallpaper, and display profile

Hyprland detects connected displays, but their layout should be configured in
the user's Hyprland monitor settings. Verify names and modes with
`hyprctl monitors all`. If installed, `nwg-displays` provides a graphical way to
arrange outputs and save a monitor configuration. The lock helper can use the
configured random lock-screen wallpaper selector, while Caelestia reads
wallpapers from the user wallpaper directory listed in the V2 component manifest.

The profile starts `hyprsunset` with a default gamma of 70 and temperature of
6500 K. `Super+Shift+O` toggles between this profile and neutral color output.
The defaults can be overridden with `CAELESTIA_DISPLAY_GAMMA` and
`CAELESTIA_DISPLAY_TEMPERATURE` before the helper runs. This filter is a display
rendering choice, not a panel brightness control.

## Locking and PAM on Debian

`Super+L` prefers Caelestia's native lock only when its CLI, PAM configuration,
and faillock permissions are available. Otherwise it falls back to Debian's
`/usr/bin/hyprlock`, then other configured lock paths. If Caelestia's lock
reports authentication failures because its runtime faillock file is missing,
the V2 installer provides `./install-custom-debian-v2.sh pam-fix`. That action
installs a system tmpfiles rule and requires administrator authorization.

## Troubleshooting

- If global shortcuts do not respond, confirm the V2 include is present in the
  Hyprland configuration and that `qs`, `caelestia`, and Hyprland IPC work.
- If the shell is not selected, check
  `~/.local/state/deblestia/active_desktop` and run
  `desktop-shell-mode.sh status`.
- If the lock does not accept the password, inspect the faillock path and
  `/etc/pam.d/caelestia`; use `pam-fix` only for the described Debian setup.
- If the display profile does not toggle, verify that `hyprsunset` is installed
  and inspect the user's `caelestia-v2-display-profile.service`.

See the [V2 roadmap](../../docs/V2-ROADMAP.md), shared
[Hyprland guide](../hypr/README.md), and
[project overview](../../README.md).
