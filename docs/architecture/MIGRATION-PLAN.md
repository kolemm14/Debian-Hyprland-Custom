# Deblestia Migration Plan

## Phase 0: audit status

The audit is complete for the repository paths inspected in this mission.
Observed facts:

- no `core/system/`, `core/registry/`, `core/updater/`, or
  `core/transactions/` directories exist;
- `core/update/` is the actual updater implementation;
- `install.sh` is the reference setup script;
- `installer/` is a separate incomplete Rust/GTK4 installer;
- `config/waybar/` is the actual Waybar and Nova 2 source;
- `apps/workspaces/aurora/` is the migrated Aurora source;
- PeriphX is in `config/v3/`;
- MPVpaper Engine and MirrorBridge are in `apps/system-apps/`;
- Manager is at `manager/`;
- the updater manifest uses existing repository source paths;
- root individual installers are compatibility entry points;
- pre-existing local modifications and untracked directories remain untouched.

## Phase 1: documentation

Create four architecture documents (this file and the three sibling documents)
that distinguish observed code from intended architecture.

No implementation file is moved in this phase.

## Phase 2: central catalogue

Keep existing sources as compatibility readers. Add a central JSON or TOML
catalogue only after:

- every field and updater ID is mapped;
- app manifests are extended or adapted;
- profile mappings are defined;
- a fallback reader exists for missing/invalid central data;
- tests prove old TSV/INI/TOML behavior still works.

Do not make the central catalogue mandatory for Manager or root installers.

## Phase 3: profile harmonization

Map Lite, Balanced, and Full into one internal profile model:

- default shell;
- installed/recommended/optional component lists;
- visual/performance settings;
- service selections;
- hardware requirements;
- shell/bar compatibility and conflicts.

Adapters should continue to generate `profiles/*.conf`,
`installer/data/profiles/*.toml`, and membership from
`manifests/components.tsv` until readers are migrated.

## Phase 4: physical organization

No immediate wholesale move is recommended.

Move only when a migration has verified:

- every source and destination path;
- every sparse-checkout command;
- every install/check/update/restore adapter;
- every executable mode;
- every symlink;
- every test fixture;
- every documentation link.

The likely low-risk future moves are domain grouping, not the first
implementation:

- setup infrastructure toward `setup/`;
- desktop shell/workspace grouping toward `desktop/`;
- priority components toward `components/`;
- Manager toward `tools/manager/`;
- ecosystem manifests toward `ecosystem/manifests/`.

Each move requires a separate atomic commit and compatibility evidence.
Do not move NabyScape, external Aurora reference material, generated build
trees, or untracked support directories.

## Phase 5: setup and Manager

Keep `install.sh` as the shell setup reference. Add shared planning structures
to it and the Rust installer only after validation. Manager must consume Core
interfaces or a read-only registry adapter and must never be an install/update
dependency.

The Rust adapter now loads `manifests/profiles.json` for Lite, Balanced, and
Full. It keeps TOML and `manifests/components.tsv` fallbacks for compatibility.
Hardcoded repository and backup paths were replaced with the repository
environment/current directory and XDG directories. The Rust UI remains
incomplete and is not the functional setup engine; shell/restore/update behavior
continues to be delegated to the existing scripts.

## Distribution preparation

Release candidates, from strongest to weakest evidence:

- MPVpaper Engine: app manifest, README, compatibility installer, updater and
  restore entry points.
- MirrorBridge: app manifest, README, Cargo build and compatibility lifecycle.
- Aurora: app manifest and native Meson build, but pre-alpha maturity and
  external desktop integration require a Debian-specific validation pass.
- Deblestia Manager: independent build/install/uninstall scripts and README,
  but no app-local manifest with complete lifecycle metadata.
- PeriphX/Pericored: partially independent CLI/service, but source and
  installation lifecycle remain in the main repository.
- Bars and Nova variants: shared configuration and compatibility wrappers,
  without a standalone app manifest or independent package lifecycle.
- MPVpaper Hub: optional experimental web integration, no npm publication and
  no autonomous packaging contract.

## Phase 6: validation

Minimum validations:

- `bash -n` for changed shell scripts;
- ShellCheck if available;
- Python compile/tests;
- JSON/TOML parsing;
- Rust format/clippy/tests for touched Rust projects;
- updater unit tests in isolated temporary homes;
- profile and manifest tests;
- historical path and executable/symlink checks;
- no real install, uninstall, or user configuration operation.

## Phase 7: documentation and publication readiness

Update README and component guides only after migration behavior is verified.
No release, tag, push, or publication is permitted during this mission.
