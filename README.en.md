# Deblestia — Debian × Caelestia

[Français](README.md) · **English**

Deblestia is a modular collection of desktop configurations and applications
for Debian, centered primarily on Hyprland. The repository brings together
Waybar profiles, Desktop Shells, independent applications, and management tools.
It is for people who want to compose their desktop, review proposed changes,
and stay in control of their installation.

The monorepo is evolving incrementally. The paths and statuses below describe
the current checkout; a planned migration does not mean a component has moved.

## Demonstration

[![Watch the Deblestia demonstration on YouTube](https://img.youtube.com/vi/tgntfMrhgew/maxresdefault.jpg)](https://youtu.be/tgntfMrhgew)

## Screenshots

| Deblestia Bar | Deblestia Nova 2 |
| --- | --- |
| ![Deblestia Bar desktop](docs/images/deblestia-bar-desktop.png) | ![Nova 2 multi-monitor desktop](docs/images/deblestia-nova2-desktop.png) |
| ![Deblestia Bar launcher](docs/images/deblestia-bar-launcher.png) | ![Nova 2 session menu](docs/images/deblestia-nova2-session.png) |

| Deblestia Nova Lite dashboard | Deblestia Nova Lite control center |
| --- | --- |
| ![Nova Lite dashboard](docs/images/deblestia-nova-lite-dashboard.png) | ![Nova Lite control center](docs/images/deblestia-nova-lite-control-center.png) |

The MPVpaper Engine demonstration is in its
[dedicated guide](apps/system-apps/mpvpaper-engine/README.en.md#demonstration).

## Features

- **Waybars:** vertical, compact, and multi-monitor profiles for Hyprland.
- **Desktop Shells and Workspaces:** Caelestia and Nova Shell integrations, plus
  an imported Aurora prototype kept distinct from the intended architecture.
- **System applications:** animated wallpapers with MPVpaper Engine and Android
  or iOS screen mirroring with MirrorBridge.
- **Tools and managers:** optional Custom Manager, PeriphX prototype, and desktop
  selection tools.
- **Infrastructure:** profile-based setup, manifests, transactional updates, and
  migration documentation.

## Component catalog

| Component | Category | Current directory | Documentation |
| --- | --- | --- | --- |
| Deblestia Bar, Nova, Nova Lite, Nova 2 / Nova Mini | Waybar | [`config/waybar/`](config/waybar/) | [Waybar guide](config/waybar/README.md) |
| Custom Debian V2 Immersive | Desktop Shell | [`config/v2/`](config/v2/) | [V2 guide](config/v2/README.md) |
| Caelestia | V2 profile shell | [`config/caelestia/`](config/caelestia/) | [Caelestia guide](config/caelestia/README.md) |
| Nova Shell Custom Debian | Desktop Shell | [`config/nova-shell/`](config/nova-shell/) | [Nova Shell guide](config/nova-shell/README.md) |
| Aurora / HyprScape | Imported workspace prototype | [`apps/workspaces/aurora/`](apps/workspaces/aurora/) | [Integration guide](apps/workspaces/aurora/AURORA.md) |
| MPVpaper Engine | System application | [`apps/system-apps/mpvpaper-engine/`](apps/system-apps/mpvpaper-engine/) | [Engine guide](apps/system-apps/mpvpaper-engine/README.md) |
| MirrorBridge | System application | [`apps/system-apps/mirrorbridge/`](apps/system-apps/mirrorbridge/) | [MirrorBridge guide](apps/system-apps/mirrorbridge/README.md) |
| MPVpaper Hub | Web application | [`mpvpaper-hub/`](mpvpaper-hub/) | [Hub guide](mpvpaper-hub/README.md) |
| PeriphX | Hardware tool, prototype | [`config/v3/`](config/v3/) | [PeriphX guide](config/v3/README.md) |
| Custom Manager | Optional manager | [`manager/`](manager/) | [Manager guide](manager/README.md) |
| Legacy Aurora configuration | Configuration | [`config/aurora/`](config/aurora/) | [Configuration guide](config/aurora/README.md) |

Migration into `apps/` is ongoing. MPVpaper Engine and MirrorBridge are there;
PeriphX, Hub, and Manager remain at their current paths. `apps/workspaces/aurora/`
contains an imported native prototype and is not the intended Aurora architecture,
which is primarily based on Quickshell/QML. See the [application overview](apps/README.md)
and the [central component status catalog](docs/architecture/COMPONENT-CATALOG.md).

## Repository architecture

**Waybars** provide panels; **Workspaces / Desktop Shells** provide complete
desktop experiences. They have separate selectors and state, while the manager
prevents them from running at the same time. System applications keep independent
lifecycles. Shared manifests and tools support installation without requiring
Custom Manager.

- [Application architecture](docs/architecture/applications.md)
- [Monorepo structure](docs/architecture/monorepo.md)
- [Migration guide](docs/development/migration-guide.md)
- [Deblestia architecture](docs/architecture/DEBLESTIA-ARCHITECTURE.md) ·
  [Migration plan](docs/architecture/MIGRATION-PLAN.md)
- [Contributing](CONTRIBUTING.md)

Central component metadata is in `manifests/components.json`; setup profiles are
in `manifests/profiles.json`. Legacy manifest formats remain supported during
the transition.

## Quick installation

The installer checks hardware and compatibility, recommends a profile, and shows
the proposed plan before asking for confirmation. It does not replace GNOME or
the existing display manager.

```bash
git clone --depth 1 https://github.com/kolemm14/Debian-Hyprland-Custom.git
cd Debian-Hyprland-Custom
./install.sh
```

Run `./install.sh diagnostic` to inspect the system without installing. The
installer follows the system locale, or you can choose with `./install.sh --lang en`
or `./install.sh --lang fr`. Read the [quickstart](docs/installation/QUICKSTART.md)
and [VirtualBox guide](docs/installation/VIRTUALBOX.md).

## Updating

```bash
./update.sh --check
./update.sh --dry-run
./update.sh
```

The first command checks the checkout, the dry run previews planned operations,
and the last applies the update. The updater manages customized configuration
and backups; see the [update guide](docs/UPDATER.md) for details, requirements,
and restore options.

## Contributing, credits, and license

Contribution steps and repository checks are in [CONTRIBUTING.md](CONTRIBUTING.md).
Upstream projects include [JaKooLit](https://github.com/JaKooLit) for the
original dotfiles, [Caelestia](https://github.com/caelestia-dots/shell),
[Quickshell / end4-pC](https://github.com/pctrade/end4-pC),
[Waybar](https://github.com/Alexays/Waybar), and [ydots](https://github.com/hugthebox/ydots)
as a gallery reference. Debian customization is maintained by
[@kolemm14](https://github.com/kolemm14); other inspirations and contributors
are credited in component guides. Modular theme design references include
[Lyne Dots](https://github.com/caioax/lyne-dots) and
[Minflair](https://github.com/t4lentles5/minflair). Redistribution terms are in [LICENSE.md](LICENSE.md)
and component `THIRD_PARTY.md` files where present.
