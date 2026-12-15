[← end4pC docs](README.md)

# Fil3s: the file manager

The file manager, a program of its own (`end4pC-fil3s`, or `end4pC fil3s [folder]`), light on purpose: folders are read in a thread and thumbnails are decoded by workers, so a folder with thousands of files opens at once. Material 3 look, grid and list views, breadcrumbs, places you edit yourself (*Add to Places* in the menu of a folder to add, *Remove from Places* in the menu of a row, and a long press on a row to pick it up and move it), drives, instant search (just type), a Trash that follows the freedesktop spec, copy / cut / paste / rename, lasso, Shift and Ctrl selection, and the keys of any file manager. The right-click menu converts images (PNG, JPG, WebP, AVIF, GIF, BMP, TIFF, ICO, PDF), video (MP4, WebM, MKV, GIF, or just the audio) and audio (MP3, FLAC, Opus, OGG, M4A, WAV) with one click, and makes ZIP, 7z, TAR.GZ / XZ / ZST / BZ2 and RAR archives or extracts them; a bar shows the progress and the new file appears and is selected when it is done.

## Launching it

- **Application menu / launcher:** look for **Fil3s**; `end4pC update` and the installer add its entry (`scripts/install-desktop-entries.sh` does the same by hand, for Play3r too). It needs no new libraries: it is built with the ones the rest of the shell already uses.
- **Terminal or key bind:** `end4pC fil3s` (your home folder), `end4pC fil3s ~/Pictures`. Bind it from Tools > Keybinds (Shell action: Fil3s; Play3r is there too).
- **Make it your default file manager (optional, nothing changes unless you run it):** `xdg-mime default end4pC-fil3s.desktop inode/directory`.
- **Right-click conversions and archives** use programs you may already have: `magick` (ImageMagick) for images, `ffmpeg` and `ffprobe` for video and audio, `zip`, `7z` (7zip), `tar` with `xz` / `zstd` / `bzip2`, `bsdtar` (libarchive) to extract; RAR can only be *made* with the non-free `rar` program (its entry shows when it is installed) but is extracted with `bsdtar` or `unrar`. An entry whose program is missing is not shown, or says which program is missing.
- Safety: nothing runs through a shell with a file name in it; names that start with `-` are never options; ImageMagick gets the format fixed from the extension (SVG is not accepted) and limits; ffmpeg is limited to local files; moving never overwrites; a folder is only extracted into a new folder of its own or without replacing files; thumbnails are made only for plain files of the common formats with a bounded size. Opening a file hands it to `xdg-open`.
- **Preview:** the space bar on a picture, a video (a frame of it and its length), a text or code file, or a PDF (its first page) opens a preview card over the window, with the size, the dimensions or the number of lines. The arrows (left / right, or up / down for pictures and videos) go to the next and the previous file that can be previewed, Page Up / Page Down and the wheel scroll a text, Enter (or the *Open* button) opens the file in its program, Esc or the space bar close it. Files that cannot be shown without trouble (archives, programs, binary files, huge files) get no preview: the space bar does nothing for them. Everything is read with time and size limits, by programs that never run what they show.
- **Icon styles:** the palette button of the header chooses how folders and files are drawn: *Classic tiles* (an icon in a rounded square), *Manila folders*, *Flat and tonal*, *Paper stack*, *Squircle sheets* or *Expressive* (the default: a chunky folder, and sheets with a scooped corner and a cookie badge that tells the kind). They use the colours of the shell; pictures always keep their thumbnail. The choice, like the view, the order and the disk meter, is kept in `~/.local/share/end4pC/fil3s.txt`.
- **Drag and drop:** drag the selected items (a click on one of a selection of several keeps it) out of the window and drop them on a folder, on a place of the sidebar, on the folder a pane shows, in the other pane, in another Fil3s, or in any program that takes files; files dragged from other programs can be dropped in too. A drop moves the files (or copies them when the destination is another drive; hold Ctrl for a copy if your compositor supports it); a little pill follows the pointer and says what it carries and what the drop does, and the destination is outlined. A folder cannot be dropped into itself.
- **Favorites:** right-click a folder > *Add to favorites* (or *Remove from favorites*). A favorite shows a soft Material shape behind its folder and is listed first (the *Favorites First* switch of the sort menu turns that off). They are kept in `~/.local/share/end4pC/fil3s-favorites.txt`.
- **Git repositories:** a folder that is the root of a repository (it has a `.git`) opens a dashboard instead of the files: the name, branch, remote and whether you are ahead of it or behind, buttons for *Pull* (fast-forward only), *Push*, *Fetch*, *New branch*, *Open terminal* and *Open on the web*, four numbers (commits, branches, contributors, stashes and tags), the last commits (a click copies the hash), the contributors, a calendar of the last 20 weeks, the state of the working tree and the branches. The branch button of the header (it only appears in a repository) goes between the dashboard and the files; a search always shows the files. It needs `git` and reads the repository in the background without touching it (`GIT_OPTIONAL_LOCKS=0`); nothing runs through a shell.
- **Empty folders** show a Material shape with two buttons, *New file* and *New folder*.
- **Places:** they are yours: right-click a folder > *Add to Places* (or right-click an empty part of the folder you are in), right-click a place > *Remove from Places*, hold the left button on a place for half a second to pick it up and drag it to another position. The list is saved in `~/.local/share/end4pC/fil3s-places.txt` (one folder per line); *Reset Places* in the menu of the blank part of the sidebar brings the usual ones back.
- Keys: type to search, arrows move, Shift extends, Ctrl toggles (Ctrl+Space, Ctrl+arrows), Ctrl+A all, Enter opens, Backspace or Alt+Up goes up, Alt+Left / Right back and forward, F2 renames, Delete trashes (Shift+Delete deletes for good), Ctrl+C / X / V, Ctrl+H hidden files, Ctrl+1 / 2 grid and list, Ctrl+Shift+N new folder, F5 refresh, Ctrl+Q closes.

## Fil3s as the Open and Save dialog of other programs

When you press Ctrl+O in Geany, save a download in Firefox or attach a file in a chat, the program does not draw that dialog itself: it asks `xdg-desktop-portal`, which opens whatever file chooser is set up. end4pC ships one that opens Fil3s, so every program that uses the portal (GTK, Qt and Electron programs, Firefox, Flatpak apps) gets your file manager instead of the system's dialog.

**It is on when Fil3s is your default file manager.** Choose it in *Settings > System > Default Apps > File manager* (or run `xdg-mime default end4pC-fil3s.desktop inode/directory`, then open that page once). Choosing another file manager there turns it off again.

**By hand, with a script:** `scripts/fil3s-chooser.sh on`, `off` or `status`. It needs the shell built (`ninja -C build`), no root, and touches only your home folder:

| What | Where |
|---|---|
| The chooser service | `build/end4pC-portal-filechooser` (it quits by itself after a minute without requests; the bus starts it again when needed) |
| Its D-Bus service file | `~/.local/share/dbus-1/services/org.freedesktop.impl.portal.desktop.end4pc.service` |
| Its portal definition | `~/.local/share/xdg-desktop-portal/portals/end4pc.portal` |
| The portal preference | the `org.freedesktop.impl.portal.FileChooser` line of `~/.config/xdg-desktop-portal/<desktop>-portals.conf` (or `portals.conf`): `end4pc` goes first and what was there stays after it, so `off` puts the file back as it was |

**Firefox** draws its own dialog unless told otherwise, so turning this on also adds `user_pref("widget.use-xdg-desktop-portal.file-picker", 1);` to the `user.js` of each Firefox profile (turning it off removes the line); restart Firefox once for it to take effect.

**"Show in folder"** (the button of a Firefox download, and the same in other programs) asks the session bus for `org.freedesktop.FileManager1`; the same service answers it by opening Fil3s on that folder with the file selected. Without this, the bus starts Nautilus or Dolphin, whichever is installed, whatever your default is. `off` gives that name back to the file manager you chose.

While the script runs it restarts `xdg-desktop-portal` once; programs that are already open pick the new dialog the next time they ask. Programs that bypass the portal (some Wine and old GTK 2 programs) keep their own dialog.

**What the dialog does:** the same window as Fil3s, without the file operations, with a button at the bottom (*Open*, *Select* for folders or *Save*). It shows only the files the program asked for (its filter), lets you choose several files when the program allows it, and when saving asks for the name, with the one the program suggested already typed in; if the file exists you are asked to press *Save* again to replace it. Esc, or closing the window, cancels. The window is a floating one: the size is a window rule (`end4pC-fil3s-picker` in `hyprland/end4pC.lua`, 60 % of the screen wide and 70 % tall, centred).

**Using it yourself:** `end4pC-fil3s --pick [--dir] [--save NAME] [--multiple] [--title TEXT] [--filter "*.png;*.jpg"] [folder]` prints the chosen paths, one per line, and exits with 1 when nothing was chosen, so a script can use it like `zenity --file-selection`:

```sh
file=$(end4pC-fil3s --pick --filter "*.md" ~/Documents) && echo "chose $file"
```
