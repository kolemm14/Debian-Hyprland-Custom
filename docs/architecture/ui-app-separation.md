# UI and App/Core separation

A directory split alone does not establish a UI/App boundary. Each migration must first identify the runtime entry point, state owner, system-facing services, configuration contract, and UI-to-core calls. Keep the existing technology and architecture when they are already appropriate.

## Ownership guidance

- **App/Core** owns domain decisions, lifecycle, configuration parsing, system integrations, events, and stable operations exposed to presentation code.
- **UI** owns rendering, interaction, visual assets, and presentation state. It should request operations through the app's documented interface rather than reimplementing domain decisions.
- Avoid circular imports and hidden writes to shared global state. Keep user configuration separate from package-owned defaults.

## Match the transport to the process boundary

For one process, use a small internal interface or module boundary. For independently supervised processes, choose a documented IPC mechanism (for example D-Bus or a Unix socket) only when lifecycle/security needs justify it. Do not introduce IPC solely for folder symmetry. Validate ownership, permissions, input validation, and failure/restart behavior when adding a process boundary.

## Current pilot

MirrorBridge is a single Rust/GTK4 process. Its `src/ui/` and `src/backends/` plus `src/devices/` modules are existing internal boundaries; no new daemon or IPC protocol is justified by this path-only pilot. A later functional refactor should formalize backend operations and test them without a display where feasible.

Nova 2's Liquid Flow and Nova Mini remain inside the existing Waybar implementation until their actual coupling to Waybar modules, Hyprland scripts, and shared assets is mapped. Do not split UI assets or session scripts speculatively.
