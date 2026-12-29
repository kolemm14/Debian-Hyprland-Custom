# PeriphX — Hardware Control Center

`config/periphx/` contains the PeriphX hardware control center (GTK4 / Libadwaita
+ Rust `pericored` daemon), styled with the Obsidian & Neon Red theme
(`assets/periphx-mockup.png`).

## Highlights

- **Battery Manager** — strictly separates system (`BAT0`) and peripheral
  batteries (`power_supply`, BlueZ `Battery1`, read-only HID descriptor scanner
  for Usage Pages `0x85` / `0x84` / `0x06:0x20`). Includes a throttled cache
  (`15 s`), bounded history (`32` points), explicit `measured` vs `estimated` vs
  `unknown` labeling, and an automatic usage-based estimator
  (`~/.config/periphx/battery_estimates.json`, mode `0600`) rendered with the
  circular `BatteryRing` on dashboard cards when a device exposes no native
  battery telemetry.
- **Controller Studio** — unified **Mapping & Remappage** card with
  click-to-assign capture, neutral-calibrated drift rejection (threshold
  `0.55`), Xbox / PlayStation label conventions, presets (`Default`,
  `Xbox Layout`, `PlayStation Layout`, `Custom`), atomic `0600` profile storage,
  `FF_RUMBLE` haptic test, and real `Interne` / `Système (uinput)` + `EVIOCGRAB`
  execution.
- **Mouse Studio** — unified **Sensibilité & DPI équivalent (Hyprland)** card
  mapping `400`–`2000` software DPI equivalent (baseline `1000 DPI = 0.00`) to
  `hyprctl keyword input:sensitivity` and `input:accel_profile` (`adaptive` /
  `flat`), paired with a live `SensitivityCurve`. Does not fake hardware DPI on
  mice without a documented vendor protocol.
- **Macro Studio** — declarative JSON macro library
  (`~/.config/periphx/macros`, mode `0700`/`0600`), visual sequence builder,
  validation and execution strictly inside the Rust `pericored` daemon over
  IPC API `0.3` with owner-bound `SO_PEERCRED` leases.
- **Hardware Validation** — see
  [`docs/HARDWARE-VALIDATION.md`](docs/HARDWARE-VALIDATION.md) for real
  read-only captures (`EAGEAT` USB `367b:1919`, `BT5.4 Mouse`
  `E8:B5:27:DC:D4:E9`, `ShanWan ZD-V+` `2563:0575`).

## Architecture

| Path | Role |
| --- | --- |
| `pericored/` | Rust udev daemon (event-driven `poll`, `battery_engine.rs` with throttled `BatteryManager` + read-only HID descriptor scanner, bounded event ring buffer, private `0600` Unix IPC socket, read-only custom drivers, explicit evdev-to-uinput remapping and macros). |
| `backends/` | Modular Python backends: `ipc.py`, `battery.py` (cache + HID scanner + `BatteryEstimator`), `controller_mapping.py` (logical IDs, presets, capture state machine, atomic profiles), `macros.py`, `sysinfo.py`, `displays.py` (Hyprland + optional `ddcutil`), `bluetooth.py` (BlueZ D-Bus + `bluetoothctl` fallback), `rgb.py` (OpenRGB SDK TCP client), `profiles.py`, `diagnostics.py`. |
| `periphx/` | GTK4/Libadwaita UI package: `app.py` (13 views, non-blocking refresh, Mouse/Keyboard/Controller/Macro studios), `widgets.py` (Cairo sensitivity curve, HSV color wheel, analog stick visualizer, `BatteryRing`), `theme.css`. |
| `assets/` | Official PeriphX logo, banner, mockup, and adaptive controller icons (`assets/controllers/`). |
| `device-center.py` | GUI launcher entry point (`periphx`). |
| `periphx.py` | CLI client (`periphx-cli`). |
| `tests/` | Python unit suites (`test_battery.py`, `test_controller_mapping.py`, `test_macro_storage.py`, `test_periphx_v3.py`). |

## Install & Operate

```bash
./install-periphx.sh check
./install-periphx.sh install --dry-run
./install-periphx.sh install   # or ./install-periphx.sh dev
./install-periphx.sh launch
```

CLI examples:

```bash
periphx-cli list
periphx-cli info DEVICE_ID
periphx-cli diagnostics
periphx-cli displays list
periphx-cli bluetooth status
periphx-cli rgb list
periphx-cli profiles list
periphx-cli macros status
periphx-cli macros validate ./macro.json
periphx-cli macros run ./manual-macro.json
periphx-cli macros start DEVICE_ID ./macro.json
```

`macros run` executes a manual macro once. `macros start` arms a supported
hardware trigger in the foreground; press Ctrl+C in that terminal to stop it.
GTK Macro Studio provides owner-bound start and stop controls.

Input session behavior, the owner lease, composite evdev handling, and the
declarative macro format are documented in
[`docs/INPUT-SESSIONS-AND-MACROS.md`](docs/INPUT-SESSIONS-AND-MACROS.md).

## Verification

```bash
cd config/periphx/pericored && cargo fmt --check && cargo test && cargo build --release
cd ../../.. && python3 -m unittest discover -s config/periphx/tests -v
```

## Security Policy

- Strict read-only inspection by default. Remapping and macro output create a
  virtual `/dev/uinput` device only after an explicit user action and never
  send blind proprietary HID reports.
- No permanent root execution.
- Bounded IPC request/response sizes and `0600` socket permissions.
- Symlink guards (`O_NOFOLLOW` in Rust, `is_symlink()` in Python) for driver
  manifests, profiles, macros, battery estimates, and JSON exports.
