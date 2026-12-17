#!/usr/bin/env python3
"""Render shared CAVA data; never open an audio device or launch an analyser."""
import curses
import os
from pathlib import Path
import time
import subprocess
import sys

GLYPHS = '▁▂▃▄▅▆▇█'
ROOT = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'deblestia/waybar-cava'


def read_spectrum():
    try:
        path = max(ROOT.glob('*.spectrum'), key=lambda p: p.stat().st_mtime, default=None)
        if path is not None and time.time() - path.stat().st_mtime <= 2:
            text = path.read_text().strip()
            if len(text) in (8, 40) and all(c in GLYPHS for c in text):
                return [GLYPHS.index(c) for c in text]
    except (OSError, ValueError, UnicodeError):
        pass
    return []


def add_pane(kind):
    folder = Path(__file__).resolve().parent
    command = ['kitty', '@', 'launch', '--self', '--no-response',
               '--next-to', 'var:window=work', '--location=vsplit', '--bias=40',
               '--cwd=current', '--title', kind]
    if kind != 'Shell':
        command += [str(folder / 'dashboard-pane.sh'),
                    {'Code': 'editor', 'Manuel': 'manual', 'HyprDebian CLI': 'cli'}[kind]]
        if kind == 'Code':
            command += [sys.argv[1] if len(sys.argv) > 1 else 'README.md']
    # Kitty supplies a private socket descriptor only to this audio pane.
    address = os.environ.get('KITTY_LISTEN_ON', '')
    descriptors = (int(address.split(':', 1)[1]),) if address.startswith('fd:') else ()
    try:
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                pass_fds=descriptors, timeout=5)
        return '' if result.returncode == 0 else 'Ajout impossible'
    except (OSError, subprocess.TimeoutExpired):
        return 'Ajout impossible'


def remove_pane():
    """Let Kitty select a pane, then use its normal close action."""
    address = os.environ.get('KITTY_LISTEN_ON', '')
    descriptors = (int(address.split(':', 1)[1]),) if address.startswith('fd:') else ()
    try:
        selected = subprocess.run(
            ['kitty', '@', 'select-window', '--self', '--response-timeout=45',
             '--title', 'Retirer un panneau : choisir sa lettre (Echap pour annuler)'],
            capture_output=True, text=True, pass_fds=descriptors, timeout=50)
        window_id = selected.stdout.strip()
        if selected.returncode != 0:
            return 'Selection annulee'
        if not window_id.isdecimal() or int(window_id) <= 0:
            return ''
        result = subprocess.run(
            ['kitty', '@', 'action', '--match', f'id:{window_id}', 'close_window'],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            pass_fds=descriptors, timeout=5)
        return '' if result.returncode == 0 else 'Fermeture impossible'
    except (OSError, subprocess.TimeoutExpired):
        return 'Selection annulee'


def run(screen):
    curses.curs_set(0)
    curses.start_color()
    curses.use_default_colors()
    curses.mousemask(curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED)
    curses.mouseinterval(0)
    for i, color in enumerate((4, 12, 5, 13, 6), 1):
        curses.init_pair(i, color if curses.COLORS >= 256 else curses.COLOR_MAGENTA, -1)
    previous = None
    menu = False
    message = ""
    while True:
        values = read_spectrum()
        height, width = screen.getmaxyx()
        state = (values, height, width, menu, message)
        if state != previous:
            screen.erase()
            label = '[c] Code  [m] Manuel  [s] Shell  [h] HyprDebian CLI  [Esc] Annuler' if menu else '[+] Ajouter  [-] Retirer'
            try:
                screen.addnstr(0, max(0, width - len(label) - 1), label, max(0, width - 1), curses.color_pair(3))
            except curses.error:
                pass
            if values:
                count = min(len(values), max(1, width // 2))
                for i in range(count):
                    value = max(values[i * len(values) // count:(i + 1) * len(values) // count])
                    left, right = i * width // count, (i + 1) * width // count
                    rows = round(value * max(0, height - 1) / 7)
                    for row in range(height - rows, height):
                        try:
                            screen.addstr(row, left, '█' * max(1, right - left - 1), curses.color_pair(1 + i * 5 // count))
                        except curses.error:
                            pass
            screen.refresh()
            previous = state
        screen.timeout(125 if values else 1000)
        key = screen.getch()
        if key == curses.KEY_MOUSE:
            try:
                _, x, y, _, button = curses.getmouse()
                if y == 0 and button & (curses.BUTTON1_CLICKED | curses.BUTTON1_RELEASED):
                    label_start = max(0, width - len(label) - 1)
                    if menu:
                        relative = x - label_start
                        kind = next((name for token, name in (('[c] Code', 'Code'), ('[m] Manuel', 'Manuel'), ('[s] Shell', 'Shell'), ('[h] HyprDebian CLI', 'HyprDebian CLI')) if label.index(token) <= relative < label.index(token) + len(token)), None)
                        if kind:
                            message = add_pane(kind)
                        menu = False
                    elif label_start <= x < label_start + 11:
                        menu = True
                    elif label_start + 13 <= x < label_start + len(label):
                        message = remove_pane()
                        previous = None
            except curses.error:
                pass
        elif key == ord('-'):
            message = remove_pane()
            menu = False
            previous = None
        elif key == ord('+'):
            menu = not menu
        elif menu and key in (ord('c'), ord('m'), ord('s'), ord('h')):
            message = add_pane({ord('c'): 'Code', ord('m'): 'Manuel', ord('s'): 'Shell', ord('h'): 'HyprDebian CLI'}[key])
            menu = False
        elif key == 27:
            menu = False
        elif key == ord('q') and not menu:
            break


if __name__ == '__main__':
    try:
        curses.wrapper(run)
    except KeyboardInterrupt:
        pass
