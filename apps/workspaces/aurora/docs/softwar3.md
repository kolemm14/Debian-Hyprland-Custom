[← end4pC docs](README.md)

# Softwar3: the software store

A software store for Arch, a program of its own (`end4pC-softwar3`, or `end4pC softwar3`). It finds apps and packages in one place, installs, removes and updates them, and shows what has a new version. The sources are **Flatpak** (Flathub), **pacman** (the Arch repositories) and, if you switch it on, the **AUR**. It looks like the rest of the shell and uses no toolkit.

## Launching it

- **Application menu / launcher:** look for **Softwar3**; `end4pC update` and the installer add its entry. From a terminal or a key bind: `end4pC softwar3`; in Tools > Keybinds it is a Shell action.
- It opens floating and centred (there is a Hyprland rule for it, like Discover's).
- It needs `flatpak` and/or `pacman`; for the AUR, `yay` or `paru`. A source that is not on your system is shown as off in its Settings. Softwar3 can use icons from `archlinux-appstream-data` for packages you have yet to install. Reading its JPEG XL icons requires an optional `libjxl` build dependency.

## The window

- **Header:** the mark and the name at the left, the **search** in the middle (type anywhere), help (`?`) and close at the right.
- **Discover:** a featured app every day (a big card at the top) and groups of curated apps from enabled sources (including Audio, Browsers, Development, Hardware Tools, Mail, Office, and Video). Typing in the search finds apps and packages in every source that is on, best matches first; the chips at the right filter by source.
- **Installed:** what you have, with its source. Pacman shows explicitly installed packages from the configured repositories. Foreign packages are listed separately under AUR.
- **Updates:** what has a new version, with the number on the tab. **Update system** upgrades Pacman and Flatpak in Softwar3, with progress, details, and confirmation prompts. **Update with AUR** shows the helper’s output and prompts in the same dialog. **Check again** refreshes the list.
- **Settings:** the sources. Flatpak, Pacman and AUR switches (the choice is remembered in `~/.local/share/end4pC/softwar3.txt`; the AUR is off until you switch it on). Pick `yay`, `paru`, or **Automatic** under **AUR helper**. Automatic uses yay when both are installed.
- A card shows the package name, source, and a checked **Installed** badge when applicable. Click the card for package actions. Click an AUR card to open its package page and read the PKGBUILD. Installed AUR packages show **Update** or **Rebuild and reinstall**, plus **Remove**. Pacman and AUR share a package page with versions, repository, license, dependencies, and sizes where available.

## How things are installed

- **Flatpak:** with `flatpak` itself, in the installation of its remote (system or user). The bar at the bottom shows what is running.
- **Pacman:** `pkexec pacman -S` (it asks for your password with the shell's own dialog); removing uses `pacman -Rs`. Softwar3 shows Pacman output and confirmation prompts in the transaction dialog. The session’s Polkit agent handles authentication.
- **AUR:** anyone can publish a package there, so **you review the PKGBUILD first**. Confirm that you have read the script on the package page before handing an install, update, or rebuild to `yay` (or `paru`) in the progress dialog. The helper’s package confirmations appear there, and Polkit handles authentication. Orphaned or out-of-date packages are marked.
- Arch does not support partial upgrades: use **Update system** for a full repository upgrade.

## Keys

Type to search; Esc clears the search or closes a dialog; Up / Down / Page Up / Page Down scroll; Ctrl+R or F5 read the lists again (they also refresh after transactions and when you return to the window); Ctrl+Q closes.
