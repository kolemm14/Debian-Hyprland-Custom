# PeriphX and Debian Next V3 device tools

`config/v3/` contains the PeriphX device-center prototype, CLI, Rust `pericored` service, and tests. The V3 inventory is in `components.tsv`; the installer is `install-v3.sh` at the repository root. Status in the inventory is intentional: some interfaces remain prototypes or planned, so this document does not promise unfinished functions.

## Features and architecture

The active `pericored` exposes read-only device capabilities over its IPC interface; `periphx` provides CLI/device inspection entry points. The GTK center is marked prototype. The manifest labels Shell V3 and theme engine as planned. No verified PeriphX screenshot is checked in.

## Dependencies and compatibility

Hyprland/`hyprctl` is listed as the required runtime. `pericored` is Rust and is built through the declared Cargo project in `pericored/`; inspect `install-v3.sh check` for the actual machine requirements. `libinput`/`evtest` are recommended, not mandatory according to `components.tsv`. Debian 13 is the project target; hardware access, permissions, and installed drivers determine which devices can be inspected.

## Installation and use

From the repository root run `./install-periphx.sh check`, then `./install-periphx.sh install`; use `./install-periphx.sh launch` where supported by the installed version. The canonical implementation is `install-v3.sh`. Configuration is under the user's Debian Next V3 data/config directories created by that installer; do not assume prototype features are production-ready.

Update with the repository's `./update.sh` flow and remove with `./uninstall.sh`. General instructions: [`README.md`](../../README.md), [`docs/UPDATER.md`](../../docs/UPDATER.md).

## Troubleshooting

If `check` or build fails, retain the exact compiler/package diagnostic and verify Cargo and the development dependencies reported by the script. If the CLI cannot inspect a device, check whether `pericored` is running and whether the device's driver/API is present. The current driver API is read-only; do not expect proprietary driver installation from the inspector.
