[← end4pC docs](README.md)

# Play3r: the music player

The music player, a program of its own (`end4pC-play3r`, or `end4pC play3r [song or folder]`). ffmpeg decodes, PipeWire plays, TagLib reads the tags and the cover; no toolkit. A folder with thousands of songs is in the queue at once (the tags are read in the background, from the rows on screen onwards). Cover on a Material shape, a wavy progress bar, synced lyrics (the same sources as the player of the bar), search, saved playlists, the queue of the last time, and MPRIS, so the bar, the media keys and `playerctl` see and control it.

## Launching it

- **Application menu / launcher:** look for **Play3r**. A fresh install, and `end4pC update`, add its entry (`~/.local/share/applications/end4pC-play3r.desktop`) by themselves when the player was built.
- **Terminal or key bind:** `end4pC play3r` (toggle), `end4pC play3r ~/Music/album` (play a song or folder).
- **Already had the dots before Play3r?** Install the three libraries once (`sudo pacman -S ffmpeg taglib pipewire`), then `end4pC update`. To only add the menu entry, or if you build by hand: `ninja -C build && scripts/install-desktop-entries.sh`.
- Play3r opens as a normal window (tiled, or floating if you float it); it has no window rule of its own.
- The bar shows the song and controls it through MPRIS; if the bar is set to follow another player (the `preferredPlayer` setting), change it to `play3r` to see Play3r there.
- **The queue is editable:** point at a song to get a heart, a remove button and a grip; drag the grip to move it (the list scrolls by itself at its edges; with a search the grip is hidden, because the rows are not in queue order). Removing the song that plays starts the next one in its place.
- **Favorites:** the heart marks a song; the **Favorites** tab lists them and plays them (Next and Previous stay in that list). They are kept in `~/.local/share/end4pC/play3r/favorites.m3u`. Ctrl+D hearts the song that plays.
- **Downloader tab:** paste a link (Ctrl+V, or just start typing in the tab) and press Enter or Add. Only audio is saved: MP3 (default), M4A or Opus, at 128, 192 or 320 kbps. Files go to `~/Music` unless you press **Change** (the folder is remembered). Each finished song is added to the end of the queue by itself, and the round play button of its row plays it. It needs `yt-dlp` (and ffmpeg): the installer adds it, otherwise `sudo pacman -S yt-dlp`; when it is missing the tab shows the command with a Copy button. Only download what you have the right to.
- **The mouse wheel changes the volume only over the volume bar** (and scrolls the lists over them), so brushing the card never changes it.
- Keys: type to search the queue, Up/Down/Enter to pick, Esc to clear the search, Ctrl+Q or Ctrl+W to close.

## Disclaimer

The **Downloader** tab is only a front end for [yt-dlp](https://github.com/yt-dlp/yt-dlp), a separate program that is not part of end4pC++ and is not made by this project. It is meant for music you have the right to save: your own recordings, works under a free licence (Creative Commons, public domain) or anything the copyright holder allows you to download.

- Downloading or keeping copyrighted material without permission may be against the law where you live, and against the terms of the site you take it from. **What you download, and what you do with it, is your own responsibility.**
- end4pC++ does not host, index, recommend or provide any content, does not bypass any protection (DRM) and keeps no list of sites. It only runs `yt-dlp` with the link you give it.
- The project and its authors give no warranty and are not responsible for how this tab is used. If you do not want the tab, do not install `yt-dlp`: Play3r then shows how to install it and nothing is downloaded.
