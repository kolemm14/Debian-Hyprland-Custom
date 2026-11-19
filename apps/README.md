# Applications

The project tracks independently installable products by role. Migration into the `apps/` tree is incremental: **do not infer a directory or installation path from a planned category**. Current real paths are listed in the [application catalog](../docs/architecture/applications.md).

## Product categories

### Waybars

Waybar profiles are currently in [`config/waybar/`](../config/waybar/), with profile-specific documentation in [config/waybar/README.md](../config/waybar/README.md). No `apps/waybars/` directory exists yet.

### Desktop Shells / Workspaces

Shared Hyprland integration is currently in [`config/hypr/`](../config/hypr/), with Caelestia V2 in [`config/caelestia/`](../config/caelestia/), Custom Debian V2 metadata in [`config/v2/`](../config/v2/), and Nova Shell assets in [`config/nova-shell/`](../config/nova-shell/). Their component guides are linked from those directories. HyprScape remains in [`hyprscape/`](../hyprscape/). No `apps/workspaces/` directory exists yet.

### System applications

See the [system application catalog](system-apps/README.md). MPVpaper Engine and MirrorBridge are migrated under `apps/system-apps/`; MPVpaper Hub, PeriphX, and Custom Manager retain their separate paths pending migration validation.

## Download and installation

The `apps/` tree is source code, not a collection of ready-to-run binaries.
The GitHub Release workflow publishes the Debian package for the central setup
installer; it does not bundle each app separately. Download app sources from
this repository, then use each application's README and root installer. Keep
the source checkout for updates and restoration.

## Installation and ownership

Use the root project installer [`install.sh`](../install.sh) or the individual component entrypoints listed in the [root README](../README.md). Shared scripts and state do not make the Custom Manager mandatory. Desktop Shell and Waybar lifecycle/state remain separate.
