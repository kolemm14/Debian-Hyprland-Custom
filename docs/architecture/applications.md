# Application catalog and boundaries

| Application | Class | Current repository location | Migration state |
| --- | --- | --- | --- |
| Custom Manager | System application | `manager/` | Legacy location |
| MPVpaper Engine | System application | `apps/system-apps/mpvpaper-engine/` | Migrated; root install/update/restore facades retained |
| MPVpaper Hub | System application/web app | `mpvpaper-hub/` | Legacy location; distinct from Engine |
| MirrorBridge | System application | `apps/system-apps/mirrorbridge/` | Pilot migrated |
| PeriphX | System application | `config/periphx/` | Legacy location |
| Nova 2 Waybar | Waybar | `config/waybar/` | Legacy location; Nova Mini remains part of it |
| Aurora | Desktop shell direction | `config/nova-shell/` and Quickshell/QML integrations | Intended as an evolution of Nova, primarily Quickshell/QML; implementation is not yet a separate, independently versioned app |
| Imported Aurora prototype | Workspace | `apps/workspaces/aurora/` | Native C++/Meson import with compatibility installer; experimental prototype, not the canonical Deblestia Aurora architecture; HyprScape is nested under this prototype |
| Deblestia Bar | Waybar | `config/waybar/` | Legacy location |
| Custom Debian V2 Immersive | Workspace | `config/v2/`, `config/caelestia/`, shared `config/hypr/` | Legacy location |
| Caelestia | Workspace integration | `config/caelestia/`, shared `config/hypr/` | Legacy location |
| Nova Shell | Workspace | `config/nova-shell/`, shared `config/hypr/` | Legacy location |

These are product boundaries, not promises that every application already has a standalone App/Core and UI package. Preserve each current implementation and identify its real interfaces before restructuring internals. Shared Hyprland configuration/scripts remain at repository level until ownership and duplication are audited.

The [Custom Manager](../../manager/README.md) remains optional: apps must still run/install through their own supported lifecycle. MPVpaper Engine and MPVpaper Hub, and MirrorBridge and PeriphX, must not be merged because they share a broad system category. The root `install-mpvpaper-engine.sh` and `install-mirrorbridge.sh` scripts remain the supported install entry points while their sources live under `apps/system-apps/`.

NabyScape and `support-desck-aurora/` are external reference material, not applications in this monorepo. Their nested Git checkouts and the retained `hyprscape/import/nabyscape` reference are external material; do not edit or convert them to submodules as part of Aurora migration.
