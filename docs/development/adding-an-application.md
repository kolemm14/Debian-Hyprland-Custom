# Adding an application

1. Choose one product boundary and category: `waybars`, `workspaces`, or `system-apps`. Do not merge apps because they share a language, theme, or broad function.
2. Inventory existing code, installer/updater/manager references, tests, user destinations, symlinks, ignored build output, and untracked work. Establish a baseline for independent build and lifecycle behavior.
3. Keep the existing toolchain. Define the actual app entry point and UI entry point; document their internal API or IPC only if one exists or is justified. Never create empty `app/` or `ui/` directories as decoration.
4. Add `manifest.yaml` in the JSON-compatible YAML subset. Include ID, name, version, category, description, entries, required/optional dependencies, Debian/profile support, install/uninstall/test commands, and packaging. Include install marker/version ledger only when the lifecycle actually maintains them.
5. Run `python3 scripts/apps/registry.py --validate` and inspect JSON discovery output. IDs must be unique and repository-relative paths must resolve.
6. Migrate tracked files with `git mv` in a bounded change. Update compatibility façades, sparse-checkout recipes, updater rules, manager integration, tests, and docs together. Keep user-owned configuration protected.
7. Validate build/tests, installer/update/uninstall behavior, shell syntax and language-specific checks, then `git diff --check` and `git status --short`. Record any privileged, hardware, device, or desktop tests that could not be run.
8. Remove an old path only after all supported callers point to the new location and compatibility is no longer required. Never create a submodule or separate repository for an app.
