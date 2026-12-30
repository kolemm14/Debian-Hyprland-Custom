#!/usr/bin/env python3
"""Entry point for the PeriphX GTK4/Libadwaita desktop application."""

import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from periphx.app import main

if __name__ == "__main__":
    raise SystemExit(main())
