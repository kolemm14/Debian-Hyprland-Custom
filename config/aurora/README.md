# Aurora workspace and configuration

The maintained Aurora workspace shell lives in [`apps/workspaces/aurora/`](../../apps/workspaces/aurora/). It contains the imported native Wayland shell, the crimson visual theme, and HyprScape as a workspace component. This directory keeps the profile manager configuration and generated Hyprland/Waybar integration assets.

## Install and compatibility

From the repository root, `./install-aurora.sh build` builds the shell without changing system packages. `./install-aurora.sh check` verifies the native build dependencies and the required Hyprland version. `./install-aurora.sh install` builds and installs the profile and shell integration only when Hyprland 0.55 or newer is available. HyprScape remains optional and has its own compatibility entry point, `./install-hyprscape.sh check|install`.

The profile manager writes its state under `~/.config/aurora`. Keep edits there; installer restore removes only generated Aurora launcher/config lines and leaves the profile files in place. See the [Aurora integration guide](../../apps/workspaces/aurora/AURORA.md) for build and visual details.
