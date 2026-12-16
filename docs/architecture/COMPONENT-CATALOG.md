# Deblestia Component Catalog

## Current sources of truth

The repository currently has multiple catalog formats:

| Source | Current reader | Purpose |
| --- | --- | --- |
| `manifests/components.tsv` | `core/setup.sh`, `install.sh`, setup tests | Shell/profile component selection and installer delegation |
| `manifests/update-files.json` | `core/update/` and updater tests | Component update, backup, restore, and file-destination rules |
| `installer/data/profiles/*.toml` | Rust installer | Rust installer profile display and component booleans |
| `profiles/*.conf` | `install.sh` | Stored setup visual/performance profile settings |
| `manager/data/components.ini` | C Manager | Optional presentation, detection, and lifecycle entry points |
| `apps/*/manifest.yaml` | `scripts/apps/registry.py` | Migrated app-local name, version, dependencies, and lifecycle metadata |
| `config/v2/components.tsv` | V2 installer | Caelestia/V2 runtime requirements |
| `config/v3/components.tsv` | V3/PeriphX installer and docs | PeriphX feature maturity and runtime inventory |

No catalog format should be replaced until every reader is migrated or adapted.
The repository-wide component TSV, app manifests, and updater manifest describe
different concerns and must not be conflated.

## Central metadata recommendation

A future central record should remain compatible with existing readers and
contain:

- stable ID and display name;
- description and category/type;
- canonical repository location;
- component version;
- maturity: stable, beta, experimental, prototype, planned, or deprecated;
- functional importance: required, recommended, or optional;
- dependencies and conflicts;
- compatible profiles;
- check, install, update, and restore/rollback commands;
- installation state and installed marker;
- independent-installation capability;
- whether Manager is required (normally false);
- project/documentation URLs.

Importance is profile-dependent and must not be encoded as maturity. A
recommended experimental bar remains experimental even if it is selected in
the Balanced profile.

## Observed components

| ID | Function | Current location | Maturity observed | Importance observed |
| --- | --- | --- | --- | --- |
| `deblestia-bar` | Deblestia Waybar variants and shared modules | `config/waybar/` | stable/variant-dependent | Legacy critical entry; profile-dependent in target |
| `deblestia-nova-lite` | Lite Nova Waybar | `config/waybar/` | variant-specific; inspect before declaring stable | recommended in Lite/Balanced/Full currently |
| `deblestia-nova` | Nova shell/workspace | `config/nova-shell/`, `config/hypr/` | existing implementation | optional in profiles; visible alternative |
| `deblestia-nova2` | Nova 2 horizontal multi-monitor Waybar | compatibility installer and `config/waybar/` | compatibility implementation | optional |
| `deblestia-shell` | Caelestia V2 shell integration | `config/caelestia/`, `config/v2/`, `config/hypr/` | existing integration; upstream capabilities determine maturity | optional |
| `aurora-core` | Aurora native workspace | `apps/workspaces/aurora/` | manifest says `pre-alpha4` | not established as required desktop shell |
| `mpvpaper-engine` | image/video wallpaper playback and automation | `apps/system-apps/mpvpaper-engine/` | app manifest beta state is not separately declared; validate feature claims | recommended in Balanced/Full |
| `periphx` | GTK device center and CLI | `config/v3/` | prototype/active interfaces intentionally mixed | recommended in Balanced/Full |
| `pericored` | PeriphX Rust IPC/udev service | `config/v3/pericored/` | implemented service; not the whole PeriphX surface | supporting PeriphX component |
| `mirrorbridge` | Android/iPhone mirroring GTK application | `apps/system-apps/mirrorbridge/` | manifest `0.1.0` and runtime is not promoted to stable | optional; Full may presselect |
| `core` | Setup, hardware, state, updater, and transactions | `core/`, `install.sh`, `update.sh` | required infrastructure | required |
| `custom-manager` | optional management UI/CLI | `manager/` | optional tool | never required |
| `deblestia-nova-mini` | compact native Nova Mini Waybar controller | `config/waybar/nova-mini/` | beta | optional |
| `nova2` | multi-output Nova 2 Waybar variant | `config/waybar/` | beta/compatibility implementation | optional |
| `caelestia-v2` | alternative Caelestia V2/Quickshell shell | `config/caelestia/`, `config/v2/` | beta in repository integration | optional |
| `pericored` | read-only PeriphX Rust/udev IPC service | `config/v3/pericored/` | prototype/active service | recommended when PeriphX is selected |
| `mpvpaper-hub` | optional Engine discovery/integration web UI | `mpvpaper-hub/` | experimental | optional |
| `hyprscape` | nested Aurora Hyprland notch/component | `apps/workspaces/aurora/hyprscape/` | prototype | optional |
| `deblestia-installer` | experimental Rust/GTK installer | `installer/` | experimental | optional |

## Distribution autonomy

| Project | Local manifest | Autonomous lifecycle | Distribution status |
| --- | --- | --- | --- |
| MPVpaper Engine | `apps/system-apps/mpvpaper-engine/manifest.yaml` | README, root check/install/restore, updater, state and desktop entries | strongest standalone release candidate |
| MirrorBridge | `apps/system-apps/mirrorbridge/manifest.yaml` | README, Rust build, root check/build/install/restore | standalone archive or Debian package candidate |
| Aurora | `apps/workspaces/aurora/manifest.yaml` | README, Meson build, root compatibility installer | native package/archive candidate; remains pre-alpha |
| PeriphX | `config/v3/components.tsv` only | root wrapper, Rust/GTK build, status and restore | dependent on main repository for now |
| Pericored | `config/v3/pericored/Cargo.toml` | builds with PeriphX, user service | not a separate release until standalone lifecycle exists |
| Deblestia Bars/Nova variants | none | shared Waybar files and compatibility root installers | archive/config release possible; not independent packages yet |
| MPVpaper Hub | none | experimental web sources and Engine-owned integration | no autonomous release; never published as npm |
| Deblestia Manager | `manager/VERSION` only | README, build/install/uninstall scripts | optional standalone tool candidate |

The central JSON is discovery metadata, not a substitute for app-local
manifests or lifecycle scripts. Components lacking a local manifest remain
dependent on the main repository and must not receive an artificial standalone
release.

The app registry currently discovers only MirrorBridge and MPVpaper Engine in
`apps/**/manifest.yaml`. Aurora also has a manifest, but registry validation
tests currently exclude it because manifest category and schema are not yet
aligned. This is a known migration gap.

## Retrocompatibility

Retain:

- all existing root installer names;
- `components.tsv` column semantics and component IDs;
- Manager `components.ini` sections and detection fields;
- updater component IDs;
- `~/.local/bin`, `~/.local/lib`, XDG state, and systemd unit names;
- the Rust TOML profile IDs and legacy `profiles/*.conf` names.

Adapters may translate between formats, but must not reinterpret existing
component IDs or discard Manager-only and updater-only fields.
