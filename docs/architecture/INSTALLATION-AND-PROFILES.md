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
reads profile membership from `manifests/components.tsv`, and delegates
component checks/install/restore to the component's compatibility installer.

`./install.sh` must remain independent of Deblestia Manager. The Rust installer
under `installer/` is experimental and must not become the mandatory UI.

## Existing profile sources

There are two profile formats:

| Format | Location | Current use |
| --- | --- | --- |
| Setup shell/visual | `profiles/LITE.conf`, `profiles/BALANCED.conf`, `profiles/FULL.conf`, `profiles/LEGACY.conf` | copied to setup state and selected visual settings |
| Rust installer | `installer/data/profiles/lite.toml`, `balanced.toml`, `full.toml` | installer display text and component booleans |

The profile TOMLs and setup TSV are now compatibility surfaces. Both shell and
Rust loaders use `manifests/profiles.json` for Lite, Balanced, and Full.
`manifests/components.tsv` remains a legacy fallback for installer IDs.
The Rust UI is still experimental and does not replace `install.sh`.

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

## Deblestia Full

- complete visual/configuration experience;
- MPVpaper Engine, PeriphX, and Nova are visible selections;
- MirrorBridge remains optional and must not be selected automatically;
- Nova owns the desktop panels, so Lite/Nova 2 Waybar variants are not selected;
- the profile is only recommended when the hardware score, RAM, and
  virtualization state satisfy it;
- Manager remains outside the required set.

## Hardware behavior

`core/compatibility.py` already recommends:

- `LEGACY` for unsupported systems;
- `LITE` for virtual machines, software rendering, low RAM, or few threads;
- `BALANCED` for mid-range hardware;
- `FULL` for at least 12 GiB RAM and 8 threads.

The setup plan must present the recommendation but keep component selections
editable. Hardware incompatibility must not silently transform optional
components into required components.
