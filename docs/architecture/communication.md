# Application communication contracts

The monorepo does not define one universal runtime protocol. An application is independent unless it deliberately depends on a versioned contract. Prefer, in order: in-process interface for a single binary; existing command-line interface for process integration; D-Bus or a permission-restricted Unix socket for persistent/independent services. Avoid synchronous shelling out for high-frequency UI updates.

Every cross-process contract must document its owner, operations/messages, data schema, error behavior, compatibility/versioning policy, process activation, and security assumptions. Validate inputs and never treat a peer's identity or a filesystem path as trusted without checking it.

## Existing boundaries

- MirrorBridge is currently one Rust GTK process. Device/backend modules serve its UI directly; no daemon is added by the pilot.
- The registry command `python3 scripts/apps/registry.py --format json` is the planned discovery interface for Custom Manager and the installer; those consumers are not wired yet. This is repository-time discovery, not a runtime dependency of applications.
- Existing MPVpaper Engine IPC and Waybar/Hyprland scripts remain governed by their own existing contracts. They are not replaced by a new central bus in this migration.

New integrations should be optional when possible. A missing Manager, registry checkout, or compatible Waybar must not prevent an independent application from running.
