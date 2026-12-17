# Aurora workspace and configuration

This directory contains the existing profile-manager configuration and generated Hyprland/Waybar integration for the imported native C++/Meson prototype in [`apps/workspaces/aurora/`](../../apps/workspaces/aurora/). Keep its compatibility installer and user-facing paths intact. This prototype is not the intended Deblestia Aurora architecture: Deblestia Aurora is to evolve from Nova primarily with Quickshell/QML. Do not extend the C++ import as a replacement for that direction without an explicit architecture decision.

## Install and compatibility

For the existing prototype only, `./install-aurora.sh build` builds the shell without changing system packages. `./install-aurora.sh check` verifies the native build dependencies and the required Hyprland version. `./install-aurora.sh install` builds and installs the profile and shell integration only when Hyprland 0.55 or newer is available. HyprScape remains optional and has its own compatibility entry point, `./install-hyprscape.sh check|install`.

The profile manager writes its state under `~/.config/aurora`. Keep edits there; installer restore removes only generated Aurora launcher/config lines and leaves the profile files in place. See the [Aurora integration guide](../../apps/workspaces/aurora/AURORA.md) for build and visual details.
