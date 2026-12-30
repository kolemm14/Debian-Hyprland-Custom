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
- `apps/workspaces/aurora/` is an imported native C++/Meson prototype retained
  for compatibility, not the intended Deblestia Aurora architecture; the
  intended product direction is a Nova-derived Quickshell/QML shell;
- PeriphX is in `config/periphx/`;
- MPVpaper Engine and MirrorBridge are in `apps/system-apps/`;
- Manager is at `manager/`;
- the updater manifest uses existing repository source paths;
- root individual installers are compatibility entry points;
- pre-existing local modifications and untracked directories remain untouched.

## Phase 1: documentation

Create four architecture documents (this file and the three sibling documents)
that distinguish observed code from intended architecture.

No implementation file is moved in this phase.

## Phase 2: central catalogue — implemented with remaining adapters

`manifests/components.json` and `manifests/profiles.json` provide the central
component/profile data. Shell profile resolution rejects invalid central JSON,
unknown profiles, and selected IDs without a central record or legacy installer
mapping; the TSV fallback remains only when central profile JSON is absent.
`components.tsv`, app manifests, update rules, Manager INI, and Rust TOMLs
remain distinct compatibility surfaces. The Rust executor still has an
explicit component-to-root-script mapping and does not execute directly from
catalog commands. Do not remove any legacy format until all readers and
installed-state migrations have dedicated compatibility tests.

## Phase 3: profile harmonization — component membership shared, visual adapters retained

Map Lite, Balanced, and Full into one internal profile model:

- default shell;
- installed/recommended/optional component lists;
- visual/performance settings;
- service selections;
- hardware requirements;
- shell/bar compatibility and conflicts.

`profiles/*.conf` remains the shell visual/performance surface and
`installer/data/profiles/*.toml` remains a compatibility fallback. The central
JSON is used for the current component membership plans. Lite selects Nova
Lite; Balanced selects Deblestia Bar plus MPVpaper Engine and PeriphX; Full
selects Nova plus Engine and PeriphX. MirrorBridge and Manager are not
preselected. Full's central RAM threshold and compatibility detector are both
12 GiB/8 threads; its description was aligned with that measured value.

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

Keep `install.sh` as the shell setup reference. The central profile registry is
shared for component selection, but profile visual settings, the Rust script
mapping, and lifecycle execution are not yet a unified runtime contract.
Manager remains an optional presentation/diagnostic client and must never be
an install/update dependency.

The Rust adapter now loads `manifests/profiles.json` for Lite, Balanced, and
Full. Repository discovery honors valid `DHC_REPO_ROOT`, current-directory
ancestry, and executable ancestry. Backup locations use XDG data/config
directories; tests pass explicit temporary roots. The UI remains incomplete
and is not the functional setup engine. Unknown components and missing scripts
now fail before any installer script is run; known scripts still delegate to
root shell entry points.

## Distribution preparation — Mission 4 snapshot

The historical Mission 4 snapshot did not clear a component for an independent
release:

- MirrorBridge is the narrowest conditional archive candidate: manifest/Cargo
  versions agree, three locked Rust tests pass, and its dependency check is
  non-mutating; however install/update/restore still depend on root scripts.
- MPVpaper Engine has the strongest component documentation and lifecycle
  entry points. Its complete 546-test Python suite now passes on the tracked
  tree after the environment-dependent runtime/systemd fixtures were isolated;
  it remains beta because the full lifecycle and VM evidence are not sufficient
  for independent release qualification.
- Aurora has a local manifest/build and dependency check passes on the current
  Debian 13 environment; an isolated out-of-tree build completed and all 11
  Meson tests passed after compiler temporary files were redirected away from
  the small `/tmp` filesystem. It remains `pre-alpha4` and is not release-cleared.
- PeriphX/Pericored, Deblestia Bar/Nova 2, Hub, and Manager remain tied to the
  main repository or lack an independent packaging/lifecycle contract. Hub is
  marked private in its npm package metadata and must not be published there.

GitHub Releases can later carry archives, checksums, and `.deb` files as assets.
That is not an APT repository; Debian package discovery requires separately
hosted, signed APT metadata. Use component-scoped tags and synchronize those
versions with the local manifest and central catalog in one reviewed change.

## Current follow-up — architecture consolidation and VM report

- The Mission 5 Engine suite result is now 546/546 passing. The user's latest
  message reports a successful Debian 13 VM smoke test: installation,
  MPVpaper backend, GUI, services, preloading, and commands worked. The exact
  VM/session, tested Engine version, dependency versions, update, uninstall,
  restore, and user-file preservation results were not provided; record this
  as user-reported manual evidence, not an independently reproduced
  qualification.
- The Engine remains `beta` and is not cleared for independent distribution:
  its updater/install/restore path still depends on repository scripts and
  the reported test does not cover the full lifecycle.
- Aurora's product direction is Quickshell/QML based on Nova. The existing
  native C++/Meson import and its installer remain preserved as an experimental
  compatibility prototype; no migration or rewrite was performed.
- The shell registry now fails rather than silently using stale TSV data when
  a present central catalog/profile file is invalid. The legacy fallback is
  still available when central JSON is absent. Lite, Balanced, and Full dry-run
  plans and targeted regression tests pass after this change.

## Phase 6: Mission 4 validation results

Passed: all three shell `plan --json` dry-runs; 40 targeted Python tests
(catalogue/setup/PeriphX/Aurora profile); all 19 Rust installer workspace
tests; all 3 MirrorBridge Rust tests; all 16 Pericored Rust tests; all 11
Aurora Meson tests; JSON syntax
validation for 59 tracked JSON files; `bash -n` for tracked shell scripts;
scoped rustfmt checks for changed Rust code and the two component crates;
PeriphX and MirrorBridge prerequisite checks; Aurora's non-mutating dependency
and Hyprland check; and the Desktop/Waybar exclusivity shell test. The Aurora
build used a temporary out-of-tree directory and separate temporary compiler
space; both were removed after the run.

Not clean or incomplete: the historical broad discovery snapshot encountered
untracked duplicate `test_audio_devices` modules and an Aurora
`storage_service` import-path error. Those findings remain separate from the
tracked suite rerun that now passes 546 Engine tests. ShellCheck
`-S error` reports a pre-existing SC1087 issue in
`apps/workspaces/aurora/scripts/webapp.sh`. Workspace-wide `cargo fmt --check`
reports pre-existing formatting differences in unrelated Rust files; the
Mission 4 changed Rust files pass scoped formatting. Initial Aurora attempts
filled the 968 MiB `/tmp` volume, but the isolated run passed after setting
`TMPDIR` to the larger home volume. The broad Python collection and Engine
failures remain as described above.

Rust backup tests exercise only explicit temporary roots, including missing
and invalid manifests and permission failures as an unprivileged user. No real
install, uninstall, update, user configuration restore, tag, or release was
performed.

## Phase 7: documentation and publication readiness

Update README and component guides only after migration behavior is verified.
No release, tag, push, or publication is permitted during this mission.
