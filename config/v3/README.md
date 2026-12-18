# PeriphX — Debian Next V3 device tools

`config/v3/` contains the PeriphX device-center prototype, its CLI, the Rust
`pericored` service, and the V3 component inventory. The project targets Debian
13 with Hyprland. The installer entry point is `install-periphx.sh` at the
repository root; its implementation is `install-v3.sh`.

## Status and architecture

The component status in [`components.tsv`](components.tsv) is part of the
contract. PeriphX is not yet a complete hardware-control suite.

| Capability | Status in manifest | Scope |
| --- | --- | --- |
| `pericored` | Active | Rust user service exposing a read-only Unix IPC API. |
| `periphx-cli`, device inspector | Active | List and inspect device metadata/capabilities; no hardware writes. |
| Generic HID driver API | Active | Read-only descriptors/capabilities; no arbitrary device control. |
| GTK device center | Prototype | UI availability and completeness are not guaranteed. |
| Bluetooth integration | Prototype | Uses `bluetoothctl`; not a full device-management workflow. |
| Shell V3, theme engine, device profiles | Planned | Not implemented features. |
| `libinput`, `evtest` | Recommended | Optional input-device inspection tools. |

The inventory includes USB/HID devices and available system metadata for
keyboards, mice, displays, controllers, and Bluetooth devices. Discovery depends
on Linux drivers, permissions, and the tools available on the host. DDC/CI,
OpenRGB, evdev/uinput, and hardware-specific controls must not be inferred from
device detection alone.

The service aggregates physical device nodes (including `event`, `mouse`, and
`hidraw`) and exposes capabilities over local IPC. Generic HID inspection reads
descriptors and computes device identity information; it does not write reports
to a device. Custom driver manifests are validated under the read-only rules
documented in [PERIPHX-CUSTOM-DRIVERS.md](../../docs/PERIPHX-CUSTOM-DRIVERS.md).
Review the [V3 roadmap](../../docs/V3-ROADMAP.md) for planned work.

## Dependencies and permissions

Hyprland or `hyprctl` is a required runtime entry in the component inventory.
`pericored` is built from the Rust project in this directory. `libinput` and
`evtest` are recommended, not mandatory. The installer `check` action is the
source of truth for machine-specific build requirements:

```bash
./install-periphx.sh check
```

Device nodes may be unreadable to the current user. PeriphX reports permission
errors; it does not automatically change ownership, group membership, udev
rules, or device permissions. Grant access only through an administrator
reviewing the relevant device and policy.

## Install and operate

From the repository root:

```bash
./install-periphx.sh check
./install-periphx.sh install
./install-periphx.sh launch
```

The compatibility installer also supports `dev`, `status`, and `restore`. The
canonical implementation is `install-v3.sh`. The current CLI entry points include:

```bash
periphx-cli list
periphx-cli inspect DEVICE_ID
periphx-cli interfaces DEVICE_ID
periphx-cli capture DEVICE_ID --duration-ms 1000
```

The `capture` command is a bounded, read-only HID capture. The documented limits
are 30 seconds and 1,000 reports, and the selected device's `hidraw` nodes are
opened read-only. It may fail when the account lacks permission. Do not treat
this command as a general input recorder or hardware test tool.

Update using the repository updater after keeping the source checkout:

```bash
./update.sh --dry-run
./update.sh
```

Use `./install-periphx.sh restore` to remove PeriphX's installed files without
changing the separate Waybar or Desktop Shell selections. General update and
ownership details are in [`docs/UPDATER.md`](../../docs/UPDATER.md).

## Troubleshooting

- Run `check` and install only the required build/runtime items it reports.
- If the CLI cannot connect, inspect `systemctl --user status pericored.service`
  and the installer `status` output.
- If a device is absent, confirm Linux detects it and that the relevant driver
  and optional inspection tools are installed.
- If inspection returns a permission error, use an explicit system policy
  reviewed for that device; PeriphX does not elevate itself or change permissions.
- Treat unavailable GTK screens and planned components as incomplete prototype
  scope, not as a configuration error.

See also the [V3 roadmap](../../docs/V3-ROADMAP.md),
[custom driver policy](../../docs/PERIPHX-CUSTOM-DRIVERS.md), and the
[repository overview](../../README.md).
