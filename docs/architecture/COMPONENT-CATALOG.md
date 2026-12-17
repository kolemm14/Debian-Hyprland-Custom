# Deblestia Component Catalog

## Current sources of truth

The repository currently has multiple catalog formats:

| Source | Current reader | Purpose |
| --- | --- | --- |
| `manifests/components.json` | `core/registry/catalog.py`, shell setup validation, Rust planner | Central component identity, classification, dependency, and lifecycle metadata |
| `manifests/profiles.json` | `core/registry/profiles.py`, shell setup, Rust profile/planner adapters | Lite/Balanced/Full membership, compatible variants, visual settings, and resource recommendations |
| `manifests/components.tsv` | `core/setup.sh`, `install.sh`, setup tests | Legacy shell installer mapping and criticality; retained for compatibility |
| `manifests/update-files.json` | `core/update/` and updater tests | Component update, backup, restore, and file-destination rules |
| `installer/data/profiles/*.toml` | Rust installer | Compatibility fallback for profile display and component booleans |
| `profiles/*.conf` | `install.sh` | Stored setup visual/performance profile settings |
| `manager/data/components.ini` | C Manager | Optional presentation, detection, and lifecycle entry points |
| `apps/*/manifest.yaml` | `scripts/apps/registry.py` | Migrated app-local name, version, dependencies, and lifecycle metadata |
| `config/v2/components.tsv` | V2 installer | Caelestia/V2 runtime requirements |
| `config/v3/components.tsv` | V3/PeriphX installer and docs | PeriphX feature maturity and runtime inventory |

The JSON registries are the current central metadata/profile sources. The shell
TSV remains a separate installer-execution adapter, app manifests own
app-specific lifecycle/build metadata, and the updater manifest owns file
destinations. None should be deleted or conflated with another format until
each reader and installed-state compatibility path is migrated.

The shell registry path now fails explicitly if a present central catalog or
profile file is invalid, if a selected profile is unknown, or if an installed
or recommended profile component lacks both a central record and a legacy
installer mapping. Legacy TSV profile selection is retained only when the
central profile JSON is absent. The Rust installer remains experimental and
does not yet share the shell's complete execution contract.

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
| `core` | Shared setup, registry, hardware, state, and updater infrastructure | `core/`, `install.sh`, `update.sh` | beta; no independent release version/API contract is established | Required infrastructure |
| `deblestia-bar` | Deblestia Waybar configurations, styles, and shared modules | `config/waybar/` | beta | Required in Balanced; alternative panel in other profiles |
| `deblestia-nova-lite` | Lite Nova Waybar variant | `config/waybar/` | beta | Recommended and selected in Lite |
| `deblestia-nova-mini` | Compact Nova Mini controller and Waybar integration | `config/waybar/nova-mini/` | beta | Optional; not selected by profile plans |
| `deblestia-nova` | Quickshell/QML Nova shell | `config/nova-shell/`, `config/hypr/` | beta | Required shell in Full; not installed with competing panels |
| `nova2` | Horizontal, multi-monitor Nova 2 Waybar variant | `config/waybar/` | beta | Optional panel alternative; not selected by profile plans |
| `deblestia-shell` | Caelestia V2 compatibility shell integration | `config/caelestia/`, `config/v2/`, `config/hypr/` | beta | Optional alternative; not a Manager dependency |
| `caelestia-v2` | Caelestia V2/Quickshell integration entry | `config/caelestia/`, `config/v2/` | beta | Optional alternative; distinct registry ID, overlapping source/lifecycle |
| `aurora-core` | Imported native C++/Meson Aurora prototype (not the intended Quickshell/QML product direction) | `apps/workspaces/aurora/` | prototype (`pre-alpha4`) | Optional; never preselected; preserve its compatibility installer pending a separate migration decision |
| `mpvpaper-engine` | Image/video wallpaper playback, library, and automation | `apps/system-apps/mpvpaper-engine/` | beta (`1.0.0`) | Recommended and selected in Balanced and Full |
| `periphx` | GTK device center, CLI, and capability inspection | `config/v3/` | prototype; catalog version is `null` | Recommended and selected in Balanced and Full |
| `pericored` | Read-only Rust udev/IPC service used by PeriphX | `config/v3/pericored/` | prototype (`0.1.0`) | Supporting PeriphX service; not independently installable |
| `mirrorbridge` | GTK Android/iPhone mirroring frontend | `apps/system-apps/mirrorbridge/` | prototype (`0.1.0`) | Optional in Full; not selected automatically |
| `mpvpaper-hub` | Optional local/web discovery UI for Engine | `mpvpaper-hub/` | experimental; no verified release version | Not selected by profiles; package is private and not an npm release |
| `custom-manager` | Optional C/GTK management and diagnostics tool | `manager/` | beta (`0.1.0`) | Never required or selected by profiles |
| `deblestia-installer` | Experimental Rust/GTK installer UI | `installer/` | experimental (`0.1.0`) | Optional; not the functional setup engine |
| `hyprscape` | Aurora nested notch/workspace component | `apps/workspaces/aurora/hyprscape/` | prototype; no verified version | Optional |

`deblestia-bar`, `deblestia-nova-lite`, `deblestia-nova-mini`, and `nova2`
are separate component IDs but share Waybar files and compatibility scripts;
their `version: null` values are intentional because no independent component
version is verifiable. Nova and Caelestia remain distinct interface options;
the imported native Aurora prototype is preserved separately, while the
intended Aurora direction derives from Nova. Do not enable competing shells or
panel alternatives together without an explicit compatibility plan.

## Distribution autonomy

| Project | Local manifest | Autonomous lifecycle | Distribution status |
| --- | --- | --- | --- |
| MPVpaper Engine | `apps/system-apps/mpvpaper-engine/manifest.yaml` | README, tests, root check/install/restore, repository updater and user services | 546 automated tests passed; the user reports a Debian 13 VM smoke test of install, MPVpaper backend, GUI, services, preloading, and commands. Not independently release-qualified: exact tested version/environment and update/restore evidence are unprovided, and lifecycle still uses repository scripts |
| MirrorBridge | `apps/system-apps/mirrorbridge/manifest.yaml` | README, locked Cargo build/tests, root check/build/install/restore, repository updater | Best conditional archive candidate, but not yet a self-contained release artifact or Debian package |
| Aurora | `apps/workspaces/aurora/manifest.yaml` | README, Meson project/tests, root check/build/install/restore | Out-of-tree build and all 11 Meson tests pass; still `pre-alpha4` and lifecycle is rooted in the monorepo, so not cleared as an independent release |
| PeriphX | `config/v3/components.tsv` and root installer | check/install wrappers, CLI tests, Pericored Rust service, repository update/restore | Dependent on main repository; no app-local manifest or separately versioned release |
| Pericored | `config/v3/pericored/Cargo.toml` and service unit | Cargo project and service definition; installed through V3 lifecycle | Dependent on PeriphX and root installer; no independent install/update/uninstall contract |
| Deblestia Bars/Nova variants | no app-local manifest | shared Waybar files, README and root compatibility installers | Main-repository distribution only; no independently versioned package |
| MPVpaper Hub | `mpvpaper-hub/package.json` (`private: true`) | Node project tests/build scripts; Engine integration is separate | No npm publication or autonomous install lifecycle |
| Deblestia Manager | `manager/VERSION` only | README and manager build/install/uninstall scripts | Optional tool; separate distribution requires a verified manifest and lifecycle contract |

The central JSON is discovery metadata, not a substitute for app-local
manifests or lifecycle scripts. Components lacking a local manifest remain
dependent on the main repository and must not receive an artificial standalone
release.

### Debian 13 VM smoke test — user-reported

The user reports that MPVpaper Engine was installed and exercised in a Debian
13 virtual machine: the MPVpaper backend, GUI, services, preloading, and
commands worked. The report does not specify the VM image/session, exact
installed Engine version, dependency versions, snapshot state, or whether
update, uninstall, restore, and preservation of pre-existing user files were
tested. Treat this as a manual smoke-test report, not a complete or
independently reproduced release qualification. It does not change Engine's
`beta` maturity.

The app registry discovers and validates MirrorBridge, MPVpaper Engine, and
Aurora. Their local manifests use JSON-compatible YAML. That registry is not
the same interface as the central component catalogue.

## Mission 4 release gate

The failures and release findings below are the historical Mission 4 snapshot.
They were superseded in part by the later Mission 5 test fixes and Mission 6
user-reported VM smoke test; they are retained as a record, not as the current
Engine test result.

The observed profile plans select Nova Lite in Lite; Deblestia Bar, MPVpaper
Engine, and PeriphX in Balanced; and Nova, MPVpaper Engine, and PeriphX in
Full. MirrorBridge, MPVpaper Hub, and Manager are not selected automatically.
All three profile plans are dry runs; no installation or restoration was run.

No component is cleared for an independent first release by this audit.
MirrorBridge is the narrowest candidate to package next: its local manifest
matches Cargo `0.1.0`, its locked tests pass, and the prerequisite check passes
with scrcpy/UxPlay correctly reported as optional. Before release, give it an
artifact/build contract that does not depend on root `update.sh` and prove
install/restore from a clean extracted archive. Engine must first resolve its
test failures and error; Aurora's out-of-tree build and 11 tests pass, but it
remains pre-alpha and its release lifecycle still depends on monorepo scripts.
The other components still depend on the monorepo's scripts, shared configs,
service, or updater.

Use component-scoped tags (for example `mirrorbridge-v0.1.0` and
`mpvpaper-engine-v1.0.0`) only after the release gate passes. Attach source
archives and built artifacts/checksums to GitHub Releases. Candidate artifact
names are `mpvpaper-engine-1.0.0-debian13-amd64.tar.gz`,
`mirrorbridge-0.1.0-debian13-amd64.tar.gz`, and, only after it leaves
pre-alpha, `aurora-pre-alpha4-debian13-amd64.tar.gz`. Use a matching
`<component>_<version>_amd64.deb` if a Debian package is built and reviewed.
Each archive should contain only the component sources/assets, manifest,
README/license notices, dependency/check instructions, lifecycle scripts, and
SHA-256 checksums; do not make a whole-monorepo source archive look
component-independent.

The Debian dependency list must be generated from and checked against the
component manifest and its non-mutating check:

- Engine: its manifest lists Python 3, `mpvpaper`, and FFmpeg; the installer
  check additionally requires GTK4/Libadwaita introspection,
  `ffmpegthumbnailer`, `ffprobe`, and systemd user tools. The check only warns
  if no `mpvpaper`/MPV/QtDBus video backend exists. WebKitGTK, the optional
  wallpaper runtime, Steam tooling, and HUD integrations remain optional.
- MirrorBridge: GTK4 runtime; build requires Cargo, pkg-config, and GTK4
  development files; ADB is required at runtime, while scrcpy/UxPlay and
  Avahi are optional backends.
- Aurora: Wayland/Pango/font/image/systemd/xkbcommon/GIO development libraries
  and Meson/Ninja/C++/pkg-config/wayland-scanner for builds; runtime requires
  Hyprland 0.55 or newer. Keep the optional media/capture libraries optional.

Release notes should name the tested Debian release and architecture, exact
required/optional dependencies, install/check/update/restore commands, data
and configuration paths preserved on removal, compatibility limitations, and
known test/build results. Component tags should be
`<component>-v<manifest-version>`; the artifact, release notes, local manifest,
and central catalog version must agree in the same reviewed change. Do not
assign a component version where none is verified.

A Debian `.deb` may be attached to a GitHub Release, but GitHub Packages is not
an APT repository; signed APT installation would need separately hosted
`Packages` metadata and repository signing. No package, release, or tag was
created during this audit.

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
