[← end4pC docs](README.md)

# View3r: the PDF viewer

A PDF viewer that is a program of its own (`end4pC-view3r`, or `end4pC view3r [file.pdf]`). It shows the document as one long column of pages, in the look of the shell. [poppler](https://poppler.freedesktop.org/) (`poppler-glib`) reads and draws the pages in a thread of its own, so the window never waits for one. It is only built when `poppler-glib` is installed.

## Launching it

- **Application menu / launcher:** look for **View3r**. From a terminal or a key bind: `end4pC view3r`, `end4pC view3r ~/Documents/book.pdf`. Without a file it asks for one. To open PDFs with it by default: `xdg-mime default end4pC-view3r.desktop application/pdf` (optional).
- An encrypted PDF asks for its password. The page, zoom and turn where you left a document are remembered.

## Reading

- **Scroll:** wheel, `j` / `k`, Page Up / Page Down, Space, Home / End. Middle or right button drag moves the page.
- **Zoom:** Ctrl + wheel, Ctrl + `+` / `-`, Ctrl+0 fits the width, Ctrl+9 fits the page, Ctrl+1 is 100%.
- **Turn:** `r` / `Shift+R`. **Dark pages:** Ctrl+I inverts the colours. **Full screen:** F11 or `f`.
- **Side panel (Ctrl+B):** thumbnails (it follows the page you are on) and the outline when the document has one.
- **Go to page:** Ctrl+G.
- **Links:** a click on a link jumps to its page, or opens web and mail links with `xdg-open`.

## Searching and copying

- **Find (Ctrl+F or `/`):** every match is highlighted, with the count; Enter and Shift+Enter go to the next and previous.
- **Select text:** drag; double click a word, triple click a line. Ctrl+C copies it (needs `wl-clipboard`).
