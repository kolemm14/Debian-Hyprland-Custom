# Deblestia — Debian × Caelestia

[Français](README.md) · **English**

Deblestia provides a modular Debian and Hyprland desktop with Deblestia Bar,
Nova, Nova Lite, Nova Shell, MPVpaper Engine, PeriphX and MirrorBridge. Existing
component installers remain available. The repository is migrating applications
incrementally: MPVpaper Engine and MirrorBridge now live under `apps/`, while
other components remain at the paths listed in the [application catalog](docs/architecture/applications.md).

## Applications and architecture

The repository is moving toward a monorepo of independent applications.
**Waybars** (system bars) and **Workspaces** (complete desktop environments) are
distinct categories; a Workspace may select a compatible Waybar without
depending on one. System applications remain independent, and Custom Manager is
optional. [MirrorBridge](apps/system-apps/mirrorbridge/README.md) is the migrated
pilot. MPVpaper Engine is also migrated, with its root installer and updater
facades retained. Other applications remain at their legacy paths until their
installation and update flows are validated. See the [application catalog](docs/architecture/applications.md),
[monorepo architecture](docs/architecture/monorepo.md), [migration guide](docs/development/migration-guide.md),
and [contributor guide](CONTRIBUTING.md).

The Deblestia architecture documents distinguish observed code from the
progressive target: [architecture](docs/architecture/DEBLESTIA-ARCHITECTURE.md),
[component catalog](docs/architecture/COMPONENT-CATALOG.md),
[installation and profiles](docs/architecture/INSTALLATION-AND-PROFILES.md),
and [migration plan](docs/architecture/MIGRATION-PLAN.md).

The central metadata is in `manifests/components.json`; Lite, Balanced, and
Full profiles are in `manifests/profiles.json`. Legacy TSV, INI, and TOML
formats remain supported compatibility surfaces.

## Screenshots

### Deblestia Bar

| Desktop and HUD | Application launcher |
| --- | --- |
| ![Deblestia Bar desktop](docs/images/deblestia-bar-desktop.png) | ![Deblestia Bar launcher](docs/images/deblestia-bar-launcher.png) |

### Deblestia Nova 2

| Multi-monitor bar | Session menu |
| --- | --- |
| ![Deblestia Nova 2 desktop](docs/images/deblestia-nova2-desktop.png) | ![Deblestia Nova 2 session menu](docs/images/deblestia-nova2-session.png) |

### Deblestia Nova Lite

| Dashboard | Control center |
| --- | --- |
| ![Deblestia Nova Lite dashboard](docs/images/deblestia-nova-lite-dashboard.png) | ![Deblestia Nova Lite control center](docs/images/deblestia-nova-lite-control-center.png) |

## Quick installation

Deblestia Setup scans the computer, recommends a performance profile and keeps
GNOME and the existing display manager installed. It shows the complete plan
before asking for confirmation.

```bash
git clone --depth 1 https://github.com/kolemm14/Debian-Hyprland-Custom.git
cd Debian-Hyprland-Custom
./install.sh --lang en
```

The system locale is detected automatically. You can force either supported
language with `--lang en`, `--lang fr`, or the `DEBLESTIA_LANG` environment
variable:

```bash
DEBLESTIA_LANG=en ./install.sh
./install.sh --lang en diagnostic
./install.sh --lang en --dry-run
```

## Updating the checkout

The official repository is now `kolemm14/Debian-Hyprland-Custom`.
Run `./update.sh --check`, then `./update.sh --dry-run` to review the plan,
and `./update.sh` to apply it. The updater tracks installed files, updates only
selected components, preserves custom configurations using `.new` proposals,
and retains five transactional backups. Recognized legacy origins migrate while
preserving HTTPS/SSH; custom remotes stay unchanged.

The checkout must be clean. Diverged branches are never merged automatically.
Use `--force` to repair managed programs, `--rollback` to restore the last
transaction when its files have not been edited since, or `--migrate-only` to
change only the remote. See the [updater guide](docs/UPDATER.md).

If an older clone does not have this script yet, inspect
`git remote get-url origin`. Only for the former official HTTPS origin, run:

```bash
git remote set-url origin https://github.com/kolemm14/Debian-Hyprland-Custom.git
git pull --ff-only
```

For the former official SSH origin, use
`git@github.com:kolemm14/Debian-Hyprland-Custom.git` instead. Keep fork and custom
server URLs unchanged. Nova's separate `update` command still updates its
upstream project.

## Installation modes

- `./install.sh --lang en automatic` scans the system and installs the suggested profile.
- `./install.sh --lang en manual` lets you choose individual components.
- `./install.sh --lang en diagnostic` only prints the hardware and compatibility report.
- `./install.sh --lang en --dry-run` prints the installation plan without changing the system.
- `./install.sh --lang en uninstall` restores files recorded by the unified installer.

## Download and install individual components

The GitHub Release workflow publishes the Debian package for the central setup
installer and its checksum. It does not package each application separately.
Download application sources from this repository using the component guide or
a sparse checkout. Keep that checkout if you need update or restore commands.
The [MPVpaper Engine guide](apps/system-apps/mpvpaper-engine/README.md) includes
the exact source checkout command and optional Hub setup.

The legacy entry points remain available:

```text
install-deblestia-bar.sh
install-deblestia-nova.sh
install-deblestia-nova-lite.sh
install-deblestia-shell.sh
install-deblestia-nova2.sh
install-deblestia-nova-shell.sh
install-custom-debian-v2.sh
install-mpvpaper-engine.sh
install-periphx.sh
install-mirrorbridge.sh (sources: apps/system-apps/mirrorbridge/)
```

Run an installer with `check` before `install`, for example:

```bash
./install-mpvpaper-engine.sh check
./install-mpvpaper-engine.sh install
```

## Contributing

```bash
DEBLESTIA_LANG=en ./contribute.sh report
DEBLESTIA_LANG=en ./contribute.sh test
```

The hardware report is anonymized and displayed locally. Deblestia does not send
diagnostic data automatically.

## License

See [LICENSE.md](LICENSE.md).
