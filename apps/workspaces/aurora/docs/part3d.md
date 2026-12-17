[← end4pC docs](README.md)

# Disk Manag3r: the disk manager

A disk manager that is a program of its own (`end4pC-part3d`, or `end4pC part3d`), always floating in the middle of the screen. It shows the disks of the machine, their partitions and how full each one is, and it makes **bootable USB drives** from the ISO of a distribution. It uses no library for partitions: it reads what `lsblk` prints, in a thread of its own, and refreshes every two seconds, so a drive you plug in shows up by itself.

## Launching it

**Application menu / launcher:** look for **Disk Manag3r**. From a terminal or a key bind: `end4pC part3d`.

## Reading the disks

- **Left:** one card per disk, with an icon for its kind (USB, SSD, hard disk, SD card, optical drive). A shield marks the disks that hold the running system. `↑` / `↓` change the disk.
- **Right:** the model, size, path, partition table and serial of the disk; a banner that says what may be done with it; a bar with its partitions (free space is hatched), a legend by file system, and a list with the file system, label, size, use and where each partition is mounted. **Copy path** puts `/dev/sdX` on the clipboard.
- `F5` or `Ctrl+R` read the disks again; `Esc` or `Ctrl+Q` close the window.

## Making a bootable USB drive

Select a USB or removable drive and press **Bootable USB**.

1. **Choose ISO** opens the file chooser on your Downloads folder. The window shows the name of the volume, the size, and whether the image is *hybrid* (it carries a partition table, so it boots when copied byte for byte to a drive). Most Linux distributions publish hybrid images; Windows images are not supported yet.
2. Type the name of the drive (`sdb`, for example) to confirm. **Write** stays off until the image is valid, the drive is big enough and the name matches.
3. The system asks for your password (polkit). The progress bar covers two halves: writing the image, then reading the drive back and comparing it with the image, byte by byte. **Stop** cancels (the drive is left half written).

**Writing erases everything on the drive.**

### What protects your disks

The program that writes (`end4pC-part3d-write`) runs as root and does not trust the window: it looks at the drive again by itself and refuses unless it is a whole USB or removable drive that is not read-only, is not optical, and holds nothing of the running system (nothing mounted on `/`, `/boot`, `/boot/efi`, `/efi`, `/home`, `/usr`, `/var`, `/etc`, `/opt`, `/nix` and no swap). It also refuses a drive whose size is not the one the window showed (another drive took the name), opens the device exclusively (it fails when something still uses it), unmounts its partitions first, and reads the image with your permissions, not root's. Internal disks are never offered. These rules are in `src/disks/diskmodel.h` and `src/disks/bootimage.h` and are tested (`meson test -C build disks`).
