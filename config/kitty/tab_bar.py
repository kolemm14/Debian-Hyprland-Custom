"""Small audio meter fed by Waybar: no audio process and no terminal output."""
import os
from pathlib import Path
import time

from kitty.fast_data_types import add_timer, get_boss
from kitty.tab_bar import draw_tab_with_powerline

ROOT = Path(os.environ.get('XDG_RUNTIME_DIR', '/tmp')) / 'deblestia/waybar-cava'
_bars = ''
_started = False


def read_bars():
    try:
        newest = max(ROOT.glob('*.bars'), key=lambda p: p.stat().st_mtime, default=None)
        if newest is None or time.time() - newest.stat().st_mtime > 2:
            return ''
        value = newest.read_text(encoding='utf-8').strip()
        if len(value) == 8 and all(c in '▁▂▃▄▅▆▇█' for c in value) and any(c != '▁' for c in value):
            return value
    except (OSError, ValueError, UnicodeError):
        pass
    return ''


def refresh(timer_id):
    global _bars
    value = read_bars()
    if value != _bars:
        _bars = value
        boss = get_boss()
        if boss:
            for manager in boss.os_window_map.values():
                manager.mark_tab_bar_dirty()
    add_timer(refresh, 0.125 if value else 1.0, False)


def draw_tab(draw_data, screen, tab, before, max_tab_length, index, is_last, extra_data):
    global _started
    if not _started:
        _started = True
        add_timer(refresh, 1.0, False)
    if tab.is_active and _bars and max_tab_length >= 24:
        tab = tab._replace(title=f'{_bars}  {tab.title}')
    return draw_tab_with_powerline(draw_data, screen, tab, before, max_tab_length, index, is_last, extra_data)
