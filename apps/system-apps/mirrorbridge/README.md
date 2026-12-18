# MirrorBridge

MirrorBridge is a small GTK4 desktop frontend for mirroring Android and iPhone
screens on Debian. It is an independent Rust application. Its current `0.1.0`
interface discovers Android devices with ADB, starts scrcpy for an authorized
device, and can start UxPlay to receive AirPlay.

## Current functionality and limits

| Function | Current behavior |
| --- | --- |
| Android discovery | Lists devices reported by `adb devices -l`, including unauthorized/offline state. |
| Android screen | Starts `scrcpy` for a ready device when scrcpy is installed. |
| iPhone screen | Starts `uxplay`; select MirrorBridge in iOS Screen Mirroring. |
| In-app video | Not implemented; the stream is shown in the external scrcpy/UxPlay window. |
| Device management | No pairing wizard, persistent device profiles, or custom driver installer. |

MirrorBridge launches the existing system backends; it does not implement the
Android or AirPlay streaming protocols itself. ADB and scrcpy are required for
the Android workflow; UxPlay is optional and enables the AirPlay button.
`avahi-daemon` may be needed by the local UxPlay installation for network
discovery. The app does not change device permissions automatically.

## Architecture

- Rust 2021 application with GTK4 UI (`src/main.rs`, `src/ui/`).
- Android device enumeration through the `adb` command (`src/devices/android.rs`).
- Backend process launch through `scrcpy` and `uxplay` (`src/backends/`).
- Application metadata and lifecycle requirements are in [manifest.yaml](manifest.yaml).

The UI refreshes the Android device list on launch and when **Actualiser Android**
is pressed. The Connect action is enabled only for a ready ADB device when
`scrcpy` is available. The AirPlay action is enabled only when `uxplay` is found.

## Compatibility and dependencies

The manifest targets Debian 13. Build requirements are Cargo, `pkg-config`, and
GTK4 development files (`libgtk-4-dev`); ADB is required at runtime. `scrcpy`,
`uxplay`, and `avahi-daemon` are optional backends. The project manifest notes
that Debian's packaged scrcpy may lag upstream; use the
[official scrcpy Linux instructions](https://github.com/Genymobile/scrcpy/blob/master/doc/linux.md)
when the packaged version is unsuitable. UxPlay is maintained at
[FDH2/UxPlay](https://github.com/FDH2/UxPlay).

On Debian, install the base build and Android packages with:

```bash
sudo apt update
sudo apt install cargo pkg-config libgtk-4-dev adb
```

Install `scrcpy` and/or `uxplay` separately for the workflows you need. Check
their project instructions for current installation methods.

## Build and install

Run commands from the repository root. The compatibility installer builds a
locked release binary and installs it for the current user under `~/.local/bin`.

```bash
./install-mirrorbridge.sh check
./install-mirrorbridge.sh build
./install-mirrorbridge.sh install
./install-mirrorbridge.sh launch
```

The installer accepts `check`, `build`, `install`, `launch`, and `restore`.
`check` reports missing required commands and GTK development files, and reports
scrcpy/UxPlay as optional. `launch` runs the installed binary when present;
otherwise it uses `cargo run`. `restore` removes the installed binary, desktop
entry, and version marker for this user. The install entry point is retained at
the repository root while the Rust source lives in
[`apps/system-apps/mirrorbridge/`](.).

To build directly from the application directory:

```bash
cargo build --release --locked
cargo test --locked
```

The installer records the installed component for the repository updater.
For updates, preview and apply through the root updater; the source checkout
must remain available. See the [updater guide](../../../docs/UPDATER.md).

## Use

1. Connect an Android device over USB, enable USB debugging, and accept the
   authorization prompt on the device.
2. Open MirrorBridge and click **Actualiser Android**. An unauthorized device
   must be authorized on the phone before its Connect button is enabled.
3. Click **Connecter** to open the scrcpy window.
4. For iPhone, click **Démarrer AirPlay**, then open Control Center → Screen
   Mirroring and select **MirrorBridge**.

ADB commands such as `adb devices -l` can help confirm that the operating system
sees the phone. MirrorBridge does not store credentials or configure a device.

## Troubleshooting

- **ADB unavailable:** install `adb`, reconnect the phone, and rerun `adb devices -l`.
- **Unauthorized device:** unlock the phone and accept the USB debugging prompt;
  refresh the list afterward.
- **Connect is disabled:** confirm the device state is `device` and that
  `scrcpy` is on `PATH`.
- **AirPlay is disabled:** install UxPlay and confirm `uxplay` is on `PATH`.
  Check local network discovery and Avahi if the iPhone cannot find the receiver.
- **Build fails:** run `./install-mirrorbridge.sh check`; verify Cargo,
  `pkg-config`, and GTK4 development files are installed.

For a build check, run `cargo test --locked`. The root project overview is in
[`README.md`](../../../README.md), and the application metadata is in
[`manifest.yaml`](manifest.yaml).
