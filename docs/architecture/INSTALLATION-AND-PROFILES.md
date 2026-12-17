# Deblestia Installation and Profiles

## Functional setup entry point

`./install.sh` is the reference setup implementation. It supports:

- `./install.sh`
- `./install.sh check`
- `./install.sh diagnostic`
- `./install.sh plan`
- `./install.sh verify`
- `./install.sh --component ID`
- root compatibility and individual component installers.

The setup shell sources `core/setup.sh`, detects hardware through
`core/hardware.py`, evaluates compatibility through `core/compatibility.py`,
reads profile membership and component compatibility from
`manifests/profiles.json` and `manifests/components.json`, and resolves
install/criticality mappings through `manifests/components.tsv` before
delegating check/install/restore to the component's compatibility installer.

`./install.sh` must remain independent of Deblestia Manager. The Rust installer
under `installer/` is experimental and must not become the mandatory UI.

## Existing profile sources

There are two profile formats:

| Format | Location | Current use |
| --- | --- | --- |
| Setup shell/visual | `profiles/LITE.conf`, `profiles/BALANCED.conf`, `profiles/FULL.conf`, `profiles/LEGACY.conf` | copied to setup state and selected visual settings |
| Rust installer | `installer/data/profiles/lite.toml`, `balanced.toml`, `full.toml` | installer display text and component booleans |

The profile TOMLs and setup TSV are compatibility surfaces. Shell profile
selection uses `manifests/profiles.json`; Rust profile/planner adapters also
read it when available. `manifests/components.tsv` remains the shell
installer-ID/criticality adapter and a fallback only when central profile JSON
is absent.
The Rust UI is still experimental and does not replace `install.sh`.

The central JSON is the shared source for component metadata, profile
membership, and profile compatibility. If a central registry exists but is
invalid, shell planning fails instead of silently falling back to stale TSV
data. Selected installed/recommended IDs must have both central metadata and
an installer mapping. The shell's `plan --json` is a dry-run view of what it
would select; it does not report every catalog-compatible optional component
as selected.

## Mission 4 observed plans

Observed with `./install.sh plan --json` and each `DEBLESTIA_PROFILE` value:

| Profile | Required | Recommended | Optional candidates | Selected by dry-run | Not selected |
| --- | --- | --- | --- | --- | --- |
| Lite | Hyprland | `deblestia-nova-lite` | `deblestia-bar`, `nova2`, `mpvpaper-engine`, `periphx`, `mirrorbridge`, `aurora-core`, `deblestia-nova`, `deblestia-shell` | `deblestia-nova-lite` | all listed optional candidates, `mpvpaper-hub`, `custom-manager` |
| Balanced | Hyprland, `deblestia-bar` | `mpvpaper-engine`, `periphx` | `nova2`, `mirrorbridge`, `aurora-core`, `deblestia-nova`, `deblestia-shell` | `deblestia-bar`, `mpvpaper-engine`, `periphx` | all listed optional candidates, `mpvpaper-hub`, `custom-manager` |
| Full | Hyprland, `deblestia-nova` | `mpvpaper-engine`, `periphx` | `deblestia-bar`, `deblestia-nova-lite`, `nova2`, `mirrorbridge`, `aurora-core`, `deblestia-shell` | `deblestia-nova`, `mpvpaper-engine`, `periphx` | all listed optional candidates, `mpvpaper-hub`, `custom-manager` |

The actual JSON `components` arrays are respectively
`["deblestia-nova-lite"]`,
`["deblestia-bar","mpvpaper-engine","periphx"]`, and
`["deblestia-nova","mpvpaper-engine","periphx"]`. Each plan reported
`packages_needed: ["rofi"]`, `gnome_preserved: true`, and `dry_run: true`.
Hyprland is a required profile prerequisite, but is not included in those
component arrays. None of these commands installed packages or changed files.

The selections do not start competing desktop shells or multiple panel
variants. Lite selects Nova Lite; Balanced selects Deblestia Bar; Full selects
the Nova shell. MPVpaper Engine and PeriphX are recommended and selected in
Balanced/Full. MirrorBridge remains optional and unselected. The Hub is not a
profile candidate. Manager is not required, recommended, optional, or selected
in any of the three plans.

## Deblestia Lite

- lightweight profile;
- target low-RAM, limited-resource, or virtual environments;
- static wallpaper, low animations, and disabled heavy effects;
- Waybar shell bars are profile-relevant and may be recommended only where the
  selected shell does not already own panels;
- MPVpaper Engine, PeriphX, and MirrorBridge are not required;
- Manager is never required.
- Lite selects Nova Lite as its single Waybar variant. Deblestia Bar and Nova 2
  remain alternatives and are not selected automatically.
- The central minimum requirements are 2,048 MiB RAM, 5,000 MiB storage, and
  2 threads.

## Deblestia Balanced

- balanced profile for normal modern hardware;
- MPVpaper Engine and PeriphX are strongly recommended because they are
  explicitly selected in the TOML and listed in the component TSV;
- video wallpaper and optional services remain subject to hardware checks;
- MirrorBridge remains optional;
- Waybar remains profile-relevant but conflicts with shells that already
  provide panels must be handled through the shell/component conflict model.
- Balanced selects Deblestia Bar as its Waybar variant. Nova Lite and Nova 2
  remain alternatives and are not added as simultaneous active selections.
- The central minimum requirements are 6,144 MiB RAM, 10,000 MiB storage, and
  4 threads.

## Deblestia Full

- complete visual/configuration experience;
- MPVpaper Engine, PeriphX, and Nova are visible selections;
- MirrorBridge remains optional and must not be selected automatically;
- Nova owns the desktop panels, so Lite/Nova 2 Waybar variants are not selected;
- the profile is only recommended when the hardware score, RAM, and
  virtualization state satisfy it;
- Manager remains outside the required set.
- The central profile requires at least 12,288 MiB RAM, 20,000 MiB storage,
  and 8 threads. The shell compatibility detector recommends Full starting at
  12 GiB and 8 threads; no evidence here supports a 16 GiB minimum.

## Hardware behavior

The profile JSON is the sole source for RAM, thread, and free-storage thresholds.
Its `requirements.levels` classifies RAM and threads as **recommended** and
free storage as **informational**. None of these resource thresholds blocks
compatibility or installation. Debian, supported architecture, and graphics
compatibility retain their existing separate compatibility classifications.

The Python evaluator used by `install.sh` recommends the highest profile whose
RAM and available-thread recommendations are both met. Below Lite's
recommendations it still selects Lite and reports an advisory. Virtualization
or software rendering can also prefer Lite. Free space is compared with the
selected profile's informational reference, but it does not change the
recommended profile or compatibility result. Unknown measurements are
reported as unavailable rather than treated as a successful threshold check.

The Rust compatibility helper reads the same central profile requirements and
uses the same RAM/thread selection and non-blocking storage advice. Its
threshold boundary behavior is unit-tested; however, the current Rust GTK
application does not call this helper, so this is not evidence that the Rust
installer presents or applies those recommendations at runtime.

`install.sh plan --json` uses the shell recommendation when no profile is
explicitly selected. It remains a component-selection dry run, not a resource
gate, and explicit `DEBLESTIA_PROFILE` selection is not rejected for low
resources.

## Rust installer and backup verification

`installer/src/main.rs` launches a small GTK4/Libadwaita shell. It does not yet
wire the complete diagnostic → profile → confirmation → backup → install →
verification flow, so it remains experimental and must not replace `install.sh`.
The state code resolves the repository using a valid `DHC_REPO_ROOT`, then
working-directory or executable ancestry; the focused tests cover valid and
invalid overrides and nested/unrelated directories.

The Rust planner reads `manifests/profiles.json` and the central component
catalog when both exist. The executor now rejects unknown component IDs and
missing installer scripts before running any script. Its profile-to-script
mapping is still a separate hardcoded table; registry-driven execution and
end-to-end parity are not established.

Backup/restore tests use explicit temporary config/data roots. They cover
manifest creation, file copying, restore into existing config directories,
unique sequential IDs, listing, absent config directories, missing/incomplete
snapshots, invalid paths, pre-validation before writes, and backup/restore
permission errors as an unprivileged user. They do not prove crash-atomic
restore or run against a real home directory. No real install, uninstall,
update, or restore was performed.
