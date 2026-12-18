# Contributing

## Repository structure

This is one Git repository for independently maintainable applications. Read the [monorepo architecture](docs/architecture/monorepo.md), [application catalog](docs/architecture/applications.md), [UI/App boundaries](docs/architecture/ui-app-separation.md), and [incremental migration guide](docs/development/migration-guide.md) before restructuring app paths. Use the [new application guide](docs/development/adding-an-application.md) when adding a product.

## Protect local work

Check `git status --short --branch` before starting. Do not overwrite or move untracked/user changes, generated dependency/build trees, or nested external repositories. Avoid staging unrelated changes. Do not create commits, push, or add submodules without explicit authorization.

## Validation

From the repository root, `./contribute.sh test` validates app manifests and runs the root and MPVpaper Engine Python suites. For the MirrorBridge pilot, also run `cargo test --locked --manifest-path apps/system-apps/mirrorbridge/Cargo.toml` and `./install-mirrorbridge.sh check`. Hardware/device/desktop-dependent flows must be reported as not run when their actual environment is unavailable.

To inspect the local hardware report without running the test suite, use
`./contribute.sh report`. It prints the report on this machine; the script does
not upload it. The contribution entry point is also available as
`./contribute.sh menu`.

Run `git diff --check` and inspect `git status --short` before handing off changes. Keep each app’s installer and tests independently usable; the Custom Manager is optional.
