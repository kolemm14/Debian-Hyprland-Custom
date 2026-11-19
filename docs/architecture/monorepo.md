# Monorepo architecture

## Boundary and principles

This repository is one Git repository containing independently identifiable applications. Repository membership does not imply runtime dependency: each application owns its language/toolchain, entry points, configuration, tests, package/install lifecycle, and documentation. Cross-app imports and mandatory coupling are prohibited unless an explicit stable shared interface is introduced.

The `apps/` tree separates desktop presentation roles from system utilities:

- `apps/waybars/`: bars and bar-specific modules, animations, and indicators.
- `apps/workspaces/`: complete desktop experiences, including workspace-level panels, launchers, and Hyprland integration.
- `apps/system-apps/`: independent system applications, such as MirrorBridge.

A Workspace may optionally select a compatible Waybar. A Waybar may be used with multiple Workspaces. Neither relationship is mandatory, and a Workspace is not itself a bar.

`shared/` and root `core/` are reserved for genuinely reused, independently maintained APIs and repository/system infrastructure. Do not move app-specific code there merely to make the tree look uniform. The existing `installer/`, `manager/`, `manifests/`, `profiles/`, `tests/`, `scripts/`, and `docs/` remain repository-level infrastructure until a separately validated migration changes their contracts.

## Migration status

Migration is staged. MirrorBridge is the first pilot. Unmigrated applications remain at their existing paths and continue to use compatibility entry points. Do not infer completion from the presence of a target directory. See the [migration map](../development/migration-guide.md) and [application catalog](applications.md).

## Manifest registry

Each migrated app has an adjacent `manifest.yaml`. To make discovery independent of Python YAML packages, manifests currently use the JSON-compatible YAML subset and are parsed with the Python standard library. `python3 scripts/apps/registry.py` scans `apps/**/manifest.yaml` and emits JSON; this is the planned integration boundary for manager/installer discovery, but those consumers are not wired to it yet. A manifest is the single source for app identity and app-owned lifecycle metadata; repository-wide component/update manifests continue to describe their existing distinct concerns until migrated deliberately.

The registry derives Available, Installed, Disabled, Update available, Incompatible, and Missing dependencies states from manifest data, local installation markers/version records, profile compatibility, and required runtime commands. Optional dependencies do not block availability. It reports an update only when an installed version is supplied by the caller or read from the manifest's version file. The registry does not install or remove software and does not make the Custom Manager mandatory.

### Future Custom Manager integration

The Manager may later invoke `python3 scripts/apps/registry.py --format json` as an optional catalog provider and render the returned app records. This is discovery/status data only: it must not replace `manifests/components.tsv`, reinterpret existing component IDs, or trigger app lifecycle actions from registry output. Install, uninstall, update, and rollback remain delegated to each app's documented compatibility entry point until a separately reviewed lifecycle contract exists. If the registry is missing or invalid, existing Manager catalogs and app-independent commands must continue to work. No Manager consumer is wired to the registry in this pilot.

## History and compatibility

Use `git mv` for tracked source moves. Keep root entry points and updater paths as compatibility façades until sparse checkouts, install/update/uninstall flows, manifests, tests, and docs all target the new paths. Never move generated build/dependency trees, nested repositories, or untracked user/reference material as part of an app migration.
