# Deblestia Architecture

## Document status

This document describes the code that exists in this checkout. It does not infer
that an architectural target is already implemented.

## Six operational domains

### Deblestia Core

The repository has a cross-cutting Core root at `core/`:

- `core/setup.sh` owns the shell-facing component catalogue and installation
  helpers.
- `core/hardware.py` and `core/compatibility.py` detect hardware and select a
  recommended profile.
- `core/update/` implements installation-state, update, restore, transaction,
  patch, and update-file handling.
- `core/aurora/` contains Aurora profile behavior.
- `manifests/components.json` is the central descriptive component registry;
  `manifests/profiles.json` is the shared Lite/Balanced/Full profile source.
  `components.tsv` remains the shell installer-ID/criticality adapter, while
  `update-files.json` describes updater file ownership. These formats serve
  distinct contracts and are not interchangeable.

The existing names do not match the conceptual target subdirectories
`core/system/`, `core/registry/`, `core/updater/`, and `core/transactions/`.
Do not rename or split these modules without an adapter and migration proof.
The Core is independent of GTK, the Rust installer, and Manager at its public
entry points.

### Deblestia Setup

`install.sh` is the functional setup reference. `core/setup.sh` reads profile
membership from `manifests/profiles.json`, validates referenced component IDs
against the central catalog and the shell installer mappings, and delegates
lifecycle operations to compatibility installers. It falls back to the TSV
profile lists only when the central profile file is absent; a present but
invalid central registry now returns an error instead of silently selecting
stale data. `core/hardware.py` and `core/compatibility.py` drive hardware
compatibility and profile recommendation.

`installer/` is a separate Rust/GTK4 installer. It is not the functional
replacement for `install.sh`: its UI is incomplete and it contains
installer-specific execution mappings. Its planner reads the central profile
and component JSON when both are present; its executor validates every selected
ID and installer path before starting any scripts. This reduces false-success
behavior but does not make the GTK UI an end-to-end installer. It must converge
on shared planning/execution interfaces only after compatibility is proved.
When central JSON is present, the Rust profile and planner loaders reject
invalid JSON, unsupported schemas, unknown profiles, and selected IDs absent
from the central component catalog. They do not silently use TOML or TSV as a
fallback for a present but inconsistent central registry.

The profile surfaces are split between `profiles/*.conf`, used by `install.sh`
for visual settings, and `installer/data/profiles/*.toml`, used by the Rust
installer as a compatibility fallback. The central JSON is read by both
profile planners for component membership; keep the TOML and legacy profile
files until all callers and migrations are verified.

### Deblestia Desktop

Desktop experiences and integrations live in several historical locations:

- `apps/workspaces/aurora/` is the imported Aurora native C++/Meson workspace.
  HyprScape is nested under it and has its own code and documentation.
- `config/nova-shell/`, `config/caelestia/`, and `config/v2/` contain Nova and
  Caelestia compatibility integrations.
- `config/hypr/` contains shared Hyprland configuration and lifecycle scripts.
- `config/waybar/` contains Waybar alternatives, Nova Mini, styles, modules,
  and shared helper scripts.

The intended Deblestia Aurora direction is an evolution of Nova built
primarily with Quickshell/QML. The checked-in `apps/workspaces/aurora/` tree is
an imported native C++/Meson prototype with a compatibility installer; preserve
it, but do not treat it as the canonical Aurora architecture or use it to
replace Nova's Quickshell/QML implementation. Any decision to retire or
reclassify that imported prototype requires a separate compatibility review.
Both Aurora and Nova remain distinct from the Caelestia alternative.

### Deblestia Components

Independent application sources exist at:

- `apps/system-apps/mpvpaper-engine/` for MPVpaper Engine.
- `apps/system-apps/mirrorbridge/` for MirrorBridge.
- `config/periphx/` for PeriphX and Pericored. PeriphX includes prototype and
  planned interfaces; only implemented interfaces may be called stable.
- `config/waybar/` for the Deblestia Bar dock and Nova 2 variants.
- `mpvpaper-hub/` is a separate web integration and must not become a mandatory
  dependency of MPVpaper Engine.

The repository also contains `apps/system-apps/`, but it is not yet a universal
component tree. No app should be moved solely to match a target folder diagram.

### Deblestia Manager

`manager/` contains a separate C/GTK CLI/UI manager. It reads
`manager/data/components.ini`, with the source path in the checkout and an
installed copy in the user data directory. The Core and component installers
remain usable without it.

Manager is an optional presentation/diagnostic client. It must not replace
component installer scripts or updater and rollback mechanisms.

### Deblestia Ecosystem

Repository-wide distribution surfaces are:

- `manifests/components.json` and `manifests/profiles.json` for central
  component metadata and profile membership.
- `manifests/components.tsv` for the legacy shell installer-ID mapping.
- `manifests/update-files.json` for updater source/destination rules.
- `scripts/apps/registry.py` for validated application manifests.
- `apps/*/manifest.yaml` for migrated app-local metadata.
- `.github/workflows/` for installer and MPVpaper Engine releases.
- `docs/`, `tests/`, and root compatibility scripts.

Application manifests and Deblestia Manager are presentation/adaptation
surfaces. They must map to central component IDs and agree on version,
canonical location, independence, and Manager requirements. `Aurora` retains
its local manifest ID for compatibility while `lifecycle.updater_component_id`
maps it to central `aurora-core`; Manager likewise uses `ownership_id` for
central ownership while preserving historical display/registry IDs.

Manager's `manager/data/components.ini` is its local runtime registry and does
not load `manifests/components.json`. An entry may keep a historical
`[component:...]` ID, but `ownership_id` is the canonical Deblestia component
reference used for updater ownership reports. The C parser stores
`ownership_id` in `DcmComponent` and `dcm_component_inspect()` uses it to query
the `component:<ownership_id>` report section.

Python tests verify that every current historical Manager ID maps to exactly
the canonical central component ID, ownership IDs are unique, and every
ownership ID exists in `manifests/components.json`. The C parser rejects
malformed and duplicate ownership IDs. Manager intentionally does not depend
on the central JSON at runtime; metadata, versions, and catalogue identity
remain an automated build/test-time consistency boundary.

## Canonical paths and compatibility paths

Canonical paths should describe ownership, not merely move files:

- `core/setup.sh`, `core/hardware.py`, `core/compatibility.py`, and
  `core/update/` remain canonical until a separate migration is proved.
- `install.sh` and `update.sh` remain public compatibility entry points.
- Root `install-*.sh` and `uninstall*.sh` scripts remain compatibility façades
  while component sources are under application directories.
- `manager/` remains canonical until an independent tools location is introduced.
- `config/waybar/`, `config/hypr/`, `config/nova-shell/`,
  `config/caelestia/`, `config/v2/`, and `config/periphx/` remain canonical for
  historical implementations until their complete consumers are migrated.

## Migration constraints

1. Preserve root commands and historical IDs.
2. Preserve updater destinations and installed state names.
3. Preserve XDG paths and systemd unit names.
4. Use compatibility scripts/adapters instead of deleting old paths.
5. Move a source group atomically only after installer, updater, sparse
   checkout, tests, and documentation consumers are known.
6. Never change a prototype or planned status solely to improve the catalogue.

## Distribution readiness

MPVpaper Engine's 546-test suite has passed, and the user reports a successful
manual Debian 13 VM smoke test covering installation, its MPVpaper backend,
GUI, services, preloading, and commands. The exact VM image/session, installed
Engine version, update/restore behavior, and dependency inventory were not
provided, so this is reported evidence rather than an independently reproduced
release qualification. Engine still depends on repository lifecycle scripts.
MirrorBridge's lifecycle also consumes the repository updater; Aurora remains
an imported pre-alpha prototype despite its build and unit-test results.
PeriphX and Pericored remain tied to the V3 source and installer. Deblestia
Deblestia Bar and Nova 2 share repository configuration; MPVpaper Hub is private
and experimental; Manager is optional and lacks a complete app-local manifest.
No component is cleared for an independent release by this audit. Keep GitHub
Releases as the future archive/package asset surface; a Debian APT repository
requires separately published and signed repository metadata.
