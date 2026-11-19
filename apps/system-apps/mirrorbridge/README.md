# MirrorBridge

MirrorBridge is an independent GTK4 desktop frontend for Android ADB/scrcpy and iPhone AirPlay/UxPlay screen mirroring. Its GTK UI and device/backend code remain in the existing Rust crate; this migration changes its repository location, not its runtime architecture.

## Build and run

From the repository root:

```sh
./install-mirrorbridge.sh check
./install-mirrorbridge.sh build
./install-mirrorbridge.sh launch
```

The compatibility installer also supports `install` and `restore`. Debian build dependencies include Cargo, pkg-config, GTK4 development files, and ADB; scrcpy and UxPlay provide optional device backends. Run `cargo test --manifest-path apps/system-apps/mirrorbridge/Cargo.toml` to validate the crate.

Application metadata is in [manifest.yaml](manifest.yaml). The root installer remains the supported user-facing lifecycle entry point while repository paths and updater records transition.
