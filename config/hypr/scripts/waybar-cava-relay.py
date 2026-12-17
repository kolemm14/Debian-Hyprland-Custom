#!/usr/bin/env python3
"""Forward Waybar bars and share at most eight frames/second with Kitty."""
import os
from pathlib import Path
import sys
import time


def relay(lines, output, target):
    glyphs = "▁▂▃▄▅▆▇█"
    last_write = 0.0
    previous = None
    temporary = target.with_suffix(f'.{os.getpid()}.tmp')
    try:
        for line in lines:
            raw = line.strip()
            valid = len(raw) in (8, 40) and all(c in glyphs for c in raw)
            spectrum = raw if valid and any(c != "▁" for c in raw) else ""
            step = max(1, len(raw) // 8)
            compact = "".join(max(raw[i:i + step], key=glyphs.index) for i in range(0, len(raw), step)) if valid else "▁" * 8
            output.write(compact + "\n")
            output.flush()
            now = time.monotonic()
            if now - last_write < 0.125:
                continue
            bars = compact
            bars = bars if len(bars) == 8 and all(c in '▁▂▃▄▅▆▇█' for c in bars) and any(c != '▁' for c in bars) else ''
            if spectrum != previous or (spectrum and now - last_write >= 1):
                temporary.write_text(bars, encoding='utf-8')
                temporary.replace(target)
                temporary.write_text(spectrum, encoding="utf-8")
                temporary.replace(target.with_suffix(".spectrum"))
                previous = spectrum
                last_write = now
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        relay(sys.stdin, sys.stdout, Path(sys.argv[1]))
    except BrokenPipeError:
        pass
