# Incremental migration guide

## Safety gates

Before a migration, record `git status --short --branch`; inventory tracked and untracked files, tests, symlinks, nested Git metadata, build/dependency caches, and all path references. Do not stage, overwrite, remove, or relocate user-untracked work or nested repositories. Build outputs and dependency trees are excluded.

For each app, establish its standalone build/test/install/update/uninstall behavior before moving it. Use `git mv` for tracked source files. Update compatibility scripts, sparse-checkout recipes, updater rules, manager metadata, and tests in the same migration slice. Preserve user-facing commands until new paths have passed all lifecycle checks. Document every intentionally stale path and a removal gate.

After each slice, run the app tests/build, relevant shell/Python/Rust checks, registry validation, `git diff --check`, and inspect `git status --short`. Do not claim a lifecycle test if it requires a real desktop, device, or privileged system operation that was not available; state that limitation explicitly.

## Current map and risk register

| Existing paths | Intended destination | Risk / treatment |
| --- | --- | --- |
| `config/mirrorbridge/{Cargo.toml,Cargo.lock,src/,*.desktop}` | `apps/system-apps/mirrorbridge/` | Pilot; preserve Rust crate root; retain root installer and updater component ID. Exclude ignored `target/`. |
| `config/mpvpaper-engine/` | `apps/system-apps/mpvpaper-engine/` | Migrated as a dedicated slice; root installers, updater mapping, Manager details, sparse-checkout recipes, and test discovery now target the new source path. Installed user paths remain unchanged. |
| `mpvpaper-hub/` | `apps/system-apps/mpvpaper-hub/` | 133 tracked files, web build tooling; distinct application and lockfile. Exclude ignored dependencies/build output. |
| `config/periphx/pericored/`, `config/periphx/periphx.py` and adjacent PeriphX resources | `apps/system-apps/periphx/` | Rust/Python split, shared v3 resources, manager/updater/profile contracts. Audit before moving. |
| `manager/` | `apps/system-apps/custom-manager/` (candidate) | C/GTK app plus Makefile/data/tests and installer links; preserve CLI/manager paths and optionality. |
| `config/v2/`, `config/caelestia/`, selected `config/hypr/` | `apps/workspaces/custom-debian-v2-immersive/` and `apps/workspaces/caelestia/` | Shared Hyprland scripts/assets and installer overlaps; ownership must be split explicitly, not copied. |
| `config/nova-shell/`, selected `config/hypr/` | `apps/workspaces/nova-shell/` | Shared session mode and Hyprland integrations; maintain distinct install/updater contracts. |
| Intended Deblestia Aurora | Nova-derived Quickshell/QML workspace (not yet a separate app tree) | Product direction; keep distinct from the imported native C++/Meson compatibility prototype. |
| `config/waybar/nova-mini/`, Nova 2 config/styles, selected `config/hypr/` | `apps/waybars/nova-2-waybar/` | Modified and untracked Nova Mini work; preserve Liquid Flow and symlinks to shared Waybar assets. Nova Mini stays in Nova 2. |
| Deblestia Bar paths under `config/waybar/` | `apps/waybars/deblestia-bar/` | Overlapping Waybar tree and shared themes/config; updater installs by broad globs. |
| `hyprscape/` application source | `apps/workspaces/aurora/hyprscape/` | HyprScape is an Aurora workspace component. Its source and installer now point to the migrated path; the nested NabyScape reference remains outside the migrated source. |
| `core/`, `installer/`, `profiles/`, `manifests/`, root scripts | Retain at repo root initially | Cross-cutting compatibility surface. Migrate only once app paths and APIs stabilize. |

## Pilot result

MirrorBridge is path-autonomous in its Rust crate, but not reference-autonomous: the root installer, component table, update manifest, updater sentinel, manager data, and README sparse-checkout instructions refer to its old source path. The path migration must update those source references while preserving installed destination paths and component ID `mirrorbridge`. Its currently ignored Cargo target directory is generated output and must remain behind.

The repository remains deliberately dirty with separate MPVpaper Engine, manager, and installer work. The native Aurora import and HyprScape relocation are retained as a compatibility prototype, not as the canonical Quickshell/QML product direction; both NabyScape reference checkouts remain untouched. No commit or push is part of this guide.
