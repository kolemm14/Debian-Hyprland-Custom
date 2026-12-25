#!/usr/bin/env python3
"""HyprScape: a native GTK/layer-shell adaptation of NabyScape's Daily Notch.

Uses the same compact visual language with native Linux controls:
1. Shape & Contour:
   - Flush-to-top screen notch geometry with smooth concave shoulders.
   - Minimal black surface, rounded notch shoulders and a restrained hairline.
2. 3 States:
   - Glance (327x36): 22x22 album art, 22-bar animated Cairo waveform and bold tabular clock.
   - Hover Peek (447x207): 56x56 cover, title, subtitle, 40px circular white play button, seekbar,
                          elapsed/duration timestamps, audio waveform, volume controls, carousel dots.
   - Expanded Panel (526px wide):
     - Top Navigation Bar: 10 minimal Lucide icons with rounded capsule active highlight.
     - Expanded views: media, focus timer, system, weather, tasks, notes and clipboard utilities.
"""
from __future__ import annotations

import collections
import html
import json
import math
import os
import re
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GLib, Gtk, GdkPixbuf, Pango, GtkLayerShell as LayerShell


CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "hyprscape"
CONFIG_FILE = CONFIG_DIR / "config.json"
TASKS_FILE = CONFIG_DIR / "tasks.json"

DEFAULT_CONFIG = {
    "monitor": None,
    "width": 327,
    "height": 36,
    "hover_width": 447,
    "hover_height": 207,
    "hover_delay_ms": 180,
    "hover_detail_delay_ms": 550,
    "hover_peek": True,
    "two_stage_hover": True,
    "auto_close_seconds": 4,
    "panel_width": 480,
    "panel_max_height": 420,
    "panel_padding": 22,
    "top_margin": 0,
    "shape": "notch",
    "weather": {
        "city": "Dakar",
        "latitude": 14.69,
        "longitude": -17.44,
        "refresh_minutes": 20
    }
}

# --- LUCIDE SVG PATHS (Exact NabyScape Icons.cs) ---
LUCIDE_PATHS = {
    "nav-media": ("M12 3a9 9 0 1 1-0.01 0 M10 8l6 4-6 4Z", True),
    "timer": ("M9 1h6v2H9z M12 5a8 8 0 1 1-0.01 0 M11 8v6h5v-2h-3v-4z", True),
    "nav-status": ("M5 4h14a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z M8 21h8 M12 17v4 M7 12l3-3 3 3 4-4", True),
    "weather": ("M12 3V1 M5 5L3 3 M19 5l2-2 M3 12H1 M5 17l-2 2 M7 12a5 5 0 1 1 10 0 M9 20h10a4 4 0 0 0 0-8 5 5 0 0 0-10 1 3.5 3.5 0 0 0 0 7z", True),
    "shortcuts": ("M4 4h4v4H4z M14 4h4v4h-4z M14 14h4v4h-4z M4 14h4v4H4z", True),
    "shelf": ("M3 7h7l2 2h9v11H3z M3 7V4h7l2 2h9v3", True),
    "notes": ("M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z M14 2v6h6 M8 13h8 M8 17h6", True),
    "tasks": ("M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z M14 2v6h6 M8 13l2 2 4-4", True),
    "clipboard": ("M9 5H5v16h14V5h-4 M9 3h6v4H9z", True),
    "settings": ("M14 17H5 M19 7h-9 M20 17a3 3 0 1 1-6 0 3 3 0 0 1 6 0 M10 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0", True),
    "play": ("M7 4l14 8-14 8Z", False),
    "pause": ("M6 4h4v16H6Z M14 4h4v16h-4Z", False),
    "previous": ("M19 20L9 12l10-8v16Z M5 19V5h2v14H5Z", False),
    "next": ("M5 4l10 8-10 8V4Z M19 5v14h-2V5h2Z", False),
    "volume": ("M11 5L6 9H2v6h4l5 4V5z M15.54 8.46a5 5 0 0 1 0 7.07", True),
    "muted": ("M11 5L6 9H2v6h4l5 4V5z M23 9l-6 6 M17 9l6 6", True),
    "reset": ("M4 10a8 8 0 1 1 1 8 M4 4v6h6", True),
    "plus": ("M5 12h14 M12 5v14", True),
    "minus": ("M5 12h14", True),
    "chevron-down": ("M6 9l6 6 6-6", True),
    "mixer": ("M10 5H3 M12 19H3 M14 3v4 M16 17v4 M21 12h-9 M21 19h-5 M21 5h-7 M8 10v4 M8 12H3", True),
    "check": ("M20 6L9 17l-5-5", True),
    "trash": ("M3 6h18 M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6 M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2", True),
    "clean": ("M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71 M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71", True),
}

_ICON_CACHE: dict[tuple[str, int, str], GdkPixbuf.Pixbuf] = {}


def render_svg_icon(name: str, size: int = 20, color: str = "#ffffff") -> GdkPixbuf.Pixbuf | None:
    key = (name, size, color)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    item = LUCIDE_PATHS.get(name)
    if not item:
        return None
    path_data, stroke = item
    if stroke:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
               f'viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" '
               f'stroke-linecap="round" stroke-linejoin="round"><path d="{path_data}" /></svg>')
    else:
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
               f'viewBox="0 0 24 24"><path d="{path_data}" fill="{color}" /></svg>')
    try:
        loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
        loader.write(svg.encode("utf-8"))
        loader.close()
        pb = loader.get_pixbuf()
        _ICON_CACHE[key] = pb
        return pb
    except Exception:
        return None


def icon_image(name: str, size: int = 20, color: str = "#ffffff") -> Gtk.Image:
    pb = render_svg_icon(name, size, color)
    if pb:
        return Gtk.Image.new_from_pixbuf(pb)
    return Gtk.Image()


def load_panel_theme() -> dict[str, tuple[float, float, float, float]]:
    """Read Deblestia Bar's dynamic palette so the island matches the pill."""
    defaults = {
        "glass": (0.08, 0.09, 0.11, 0.88),
        "accent": (0.61, 0.62, 0.66, 1.0),
        "text": (0.95, 0.95, 0.96, 1.0),
        "muted": (0.62, 0.62, 0.66, 1.0),
    }
    colors_file = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "waybar" / "panel-colors.css"
    if not colors_file.is_file():
        return defaults
    try:
        content = colors_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return defaults

    def parse_color(raw: str):
        raw = raw.strip()
        m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([0-9.]+))?\s*\)", raw)
        if m:
            r, g, b = int(m.group(1)) / 255.0, int(m.group(2)) / 255.0, int(m.group(3)) / 255.0
            a = float(m.group(4)) if m.group(4) is not None else 1.0
            return (r, g, b, max(0.0, min(1.0, a)))
        m = re.match(r"#([0-9a-fA-F]{6})", raw)
        if m:
            h = m.group(1)
            return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0, 1.0)
        return None

    for key in tuple(defaults):
        match = re.search(rf"@define-color\s+{key}\s+([^;]+);", content)
        if match:
            parsed = parse_color(match.group(1))
            if parsed is not None:
                defaults[key] = parsed
    return defaults


def draw_rounded_card(cr, w, h, radius=22, inset=1.0):
    x = inset
    y = inset
    cw = max(1.0, w - inset * 2)
    ch = max(1.0, h - inset * 2)
    r = min(radius, cw / 2, ch / 2)
    cr.new_sub_path()
    cr.arc(x + cw - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + cw - r, y + ch - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + ch - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def draw_notch_contour(cr, w, h, radius=22, shoulder=16):
    left = shoulder
    right = w - shoulder
    r = min(radius, h - shoulder, (right - left) / 2)
    cr.move_to(0, 0)
    cr.line_to(w, 0)
    # Right concave shoulder flowing smoothly into screen top
    cr.curve_to(right, 0, right, shoulder * 0.38, right, shoulder)
    cr.line_to(right, h - r)
    # Bottom right corner
    cr.curve_to(right, h - r * 0.448, right - r * 0.448, h, right - r, h)
    # Bottom edge
    cr.line_to(left + r, h)
    # Bottom left corner
    cr.curve_to(left + r * 0.448, h, left, h - r * 0.448, left, h - r)
    # Left vertical side
    cr.line_to(left, shoulder)
    # Left concave shoulder
    cr.curve_to(left, shoulder * 0.38, left, 0, 0, 0)
    cr.close_path()


CSS = b"""
* {
    color: #f2f3f5;
    font-family: 'Segoe UI Variable Text', 'Segoe UI', 'Inter', 'Noto Sans', sans-serif;
    outline: none;
}
window {
    background: transparent;
}
window.settings-window {
    background: #111317;
    color: #f2f3f5;
}
.settings-sidebar {
    background: #15171c;
    border-right: 1px solid #292c33;
}
.settings-header {
    background: #15171c;
    border-bottom: 1px solid #292c33;
    padding: 5px 12px;
}
.settings-nav {
    background: transparent;
    border-radius: 8px;
    padding: 8px 10px;
}
.settings-nav.active {
    background: #2b2e35;
}
.settings-card {
    background: #1b1e24;
    border-radius: 10px;
    padding: 12px;
}
.title {
    font-size: 15px;
    font-weight: 600;
    letter-spacing: -0.2px;
}
.title-big {
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.2px;
}
.headline {
    font-size: 13px;
    font-weight: 600;
}
.muted {
    color: #8a8e99;
    font-size: 12px;
}
.card-label {
    color: #8a8e99;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}
.tiny {
    font-size: 10.5px;
    color: #797d8c;
}
.tabular {
    font-feature-settings: 'tnum';
}
.nav-tab-btn {
    background: transparent;
    border: none;
    border-radius: 9px;
    padding: 5px 8px;
    min-height: 28px;
    min-width: 32px;
}
.nav-tab-btn:hover {
    background: alpha(#ffffff, 0.08);
}
.nav-tab-btn.active {
    background: alpha(#ffffff, 0.15);
}
button {
    background: transparent;
    border: none;
    box-shadow: none;
    border-radius: 10px;
    padding: 6px 10px;
    font-size: 12px;
    color: #f2f3f5;
}
button:hover {
    background: alpha(#ffffff, 0.10);
    box-shadow: none;
}
button:focus {
    box-shadow: none;
}
.btn-primary-circle {
    background: #ffffff;
    border: none;
    box-shadow: 0 4px 12px alpha(#000000, 0.4);
    border-radius: 50%;
    color: #000000;
    padding: 0;
}
.btn-primary-circle:hover {
    background: #e6e6e6;
    box-shadow: 0 6px 16px alpha(#000000, 0.5);
}
.btn-pill {
    background: #191c24;
    border: 1px solid alpha(#ffffff, 0.08);
    border-radius: 12px;
    padding: 4px 10px;
}
.icon-btn {
    border: none;
    background: transparent;
    box-shadow: none;
    border-radius: 8px;
    padding: 4px 6px;
}
.icon-btn:hover {
    background: alpha(#ffffff, 0.12);
    box-shadow: none;
}
button.peek-dot {
    color: alpha(#ffffff, 0.35);
    padding: 1px 2px;
}
button.peek-dot.active {
    color: #ffffff;
    background: alpha(#ffffff, 0.10);
}
scale trough {
    min-height: 3px;
    background: alpha(#ffffff, 0.22);
    border-radius: 1.5px;
}
scale highlight {
    background: #ffffff;
    border-radius: 1.5px;
}
scale slider {
    min-width: 10px;
    min-height: 10px;
    background: #ffffff;
    border-radius: 5px;
    margin: -3.5px 0;
}
progressbar trough {
    min-height: 4px;
    background: alpha(#ffffff, 0.16);
    border-radius: 2px;
}
progressbar progress {
    background: #ffffff;
    border-radius: 2px;
}
entry {
    background: alpha(#ffffff, 0.06);
    border: 1px solid alpha(#ffffff, 0.12);
    border-radius: 10px;
    padding: 6px 10px;
    color: #ffffff;
    font-size: 12px;
}
entry:focus {
    border-color: alpha(#ffffff, 0.35);
}
"""


def command(args, timeout=1.2):
    try:
        p = subprocess.run(args, text=True, errors="replace", stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, timeout=timeout, check=False)
        return p.stdout.strip() if p.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def read_clipboard_text(timeout=1.2):
    """Read a text MIME from Wayland without decoding image/binary clipboard data."""
    offered = command(["wl-paste", "--list-types"], timeout=timeout).splitlines()
    preferred = ("text/plain;charset=utf-8", "text/plain", "UTF8_STRING", "STRING")
    offered_by_lower = {item.lower(): item for item in offered}
    mime = next((offered_by_lower[item.lower()] for item in preferred
                 if item.lower() in offered_by_lower), None)
    if mime is None:
        return ""
    return command(["wl-paste", "--no-newline", "--type", mime], timeout=timeout)


def clean_url(text: str) -> str:
    match = re.search(r"https?://[^\s<>\"']+", text)
    if not match:
        return text
    raw_url = match.group(0)
    parsed = urllib.parse.urlparse(raw_url)
    qs = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    drop_keys = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
                 "fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "igshid"}
    filtered_qs = {k: v for k, v in qs.items() if k.lower() not in drop_keys}
    new_query = urllib.parse.urlencode(filtered_qs, doseq=True)
    cleaned = urllib.parse.urlunparse(parsed._replace(query=new_query))
    return text.replace(raw_url, cleaned)


# --- CAIRO WAVEFORM (Matching NabyScape ActivityVisual) ---
class ActivityWaveform(Gtk.DrawingArea):
    def __init__(self, bar_count=22, bar_width=2.5, bar_gap=2.0, max_height=18):
        super().__init__()
        self.bar_count = bar_count
        self.bar_width = bar_width
        self.bar_gap = bar_gap
        self.max_height = max_height
        total_w = bar_count * bar_width + (bar_count - 1) * bar_gap
        self.set_size_request(int(total_w), max_height)
        self.connect("draw", self.on_draw)
        self.levels = [0.2] * bar_count
        self.active = False
        self.phase = 0.0

    def step(self, is_playing: bool):
        self.phase += 0.28
        self.active = is_playing
        if is_playing:
            for i in range(self.bar_count):
                wave = 0.35 + 0.50 * math.sin(self.phase + i * 0.70)
                self.levels[i] = max(0.12, min(1.0, wave))
        else:
            for i in range(self.bar_count):
                self.levels[i] = 0.18
        self.queue_draw()

    def on_draw(self, widget, cr):
        height = widget.get_allocated_height()
        bar_w = self.bar_width
        spacing = self.bar_gap
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.95 if self.active else 0.35)

        for i, lvl in enumerate(self.levels):
            x = i * (bar_w + spacing)
            bar_h = max(3.0, (height - 2) * lvl)
            y = (height - bar_h) / 2.0
            r = bar_w / 2.0
            cr.new_sub_path()
            cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
            cr.arc(x + bar_w - r, y + r, r, 3 * math.pi / 2, 2 * math.pi)
            cr.arc(x + bar_w - r, y + bar_h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + bar_h - r, r, math.pi / 2, math.pi)
            cr.close_path()
            cr.fill()
        return False


# --- CAIRO CPU SPARKLINE GRAPH ---
class CpuSparkline(Gtk.DrawingArea):
    def __init__(self, history_len=32, height=38):
        super().__init__()
        self.history = collections.deque([0.0] * history_len, maxlen=history_len)
        self.set_size_request(-1, height)
        self.connect("draw", self.on_draw)

    def add_sample(self, val: float):
        self.history.append(max(0.0, min(100.0, val)))
        self.queue_draw()

    def on_draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        n = len(self.history)
        if n < 2 or w <= 0 or h <= 0:
            return False

        step_x = w / (n - 1)
        points = []
        for i, val in enumerate(self.history):
            x = i * step_x
            y = h - (val / 100.0) * (h - 4) - 2
            points.append((x, y))

        pat = cairo.LinearGradient(0, 0, 0, h)
        pat.add_color_stop_rgba(0, 1.0, 1.0, 1.0, 0.28)
        pat.add_color_stop_rgba(1, 1.0, 1.0, 1.0, 0.02)

        cr.move_to(0, h)
        for x, y in points:
            cr.line_to(x, y)
        cr.line_to(w, h)
        cr.close_path()
        cr.set_source(pat)
        cr.fill()

        cr.set_line_width(1.5)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.85)
        cr.move_to(points[0][0], points[0][1])
        for x, y in points[1:]:
            cr.line_to(x, y)
        cr.stroke()
        return False


# --- CAIRO CIRCULAR PROGRESS DIAL (Matching NabyScape CountdownView) ---
class CircularDial(Gtk.DrawingArea):
    def __init__(self, size=150):
        super().__init__()
        self.size = size
        self.set_size_request(size, size)
        self.fraction = 1.0
        self.connect("draw", self.on_draw)

    def set_fraction(self, frac: float):
        self.fraction = max(0.0, min(1.0, frac))
        self.queue_draw()

    def on_draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        cx, cy = w / 2.0, h / 2.0
        r = min(cx, cy) - 6

        # Outer track
        cr.set_line_width(2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.12)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()

        # Active progress arc
        if self.fraction > 0:
            cr.set_line_width(2.5)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.90)
            start_angle = -math.pi / 2
            end_angle = start_angle + (2 * math.pi * self.fraction)
            cr.arc(cx, cy, r, start_angle, end_angle)
            cr.stroke()
        return False


# --- NABY AVATAR BADGE (Matching closed-raw.png right avatar icon) ---
class NabyAvatarBadge(Gtk.DrawingArea):
    def __init__(self, size=22):
        super().__init__()
        self.size = size
        self.set_size_request(size, size)
        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        # Dark circular background
        cr.arc(w / 2, h / 2, w / 2 - 1, 0, 2 * math.pi)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.14)
        cr.fill()

        # Two slanted white eye capsules
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
        for ox in [-3.5, 3.5]:
            cx = w / 2 + ox
            cy = h / 2
            cr.save()
            cr.translate(cx, cy)
            cr.rotate(math.radians(-10 if ox < 0 else 10))
            cr.new_sub_path()
            cr.arc(-1.2, -2.5, 1.2, math.pi, 0)
            cr.arc(-1.2, 2.5, 1.2, 0, math.pi)
            cr.close_path()
            cr.fill()
            cr.restore()
        return False


def load_config():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text(json.dumps(DEFAULT_CONFIG, indent=2) + "\n")
    try:
        data = json.loads(CONFIG_FILE.read_text())
        if not isinstance(data, dict):
            raise ValueError("HyprScape config must be an object")
        return normalize_config(data)
    except Exception:
        return normalize_config({})


def normalize_config(config):
    normalized = {**DEFAULT_CONFIG, **config,
                  "weather": {**DEFAULT_CONFIG["weather"], **config.get("weather", {})}}
    ranges = {
        "width": (180, 400), "height": (28, 72), "hover_width": (300, 760),
        "hover_height": (184, 440), "hover_delay_ms": (80, 900),
        "hover_detail_delay_ms": (200, 1200), "auto_close_seconds": (0, 120),
        "panel_width": (300, 960), "panel_max_height": (240, 1100), "panel_padding": (16, 40),
        "top_margin": (0, 300),
    }
    for key, (minimum, maximum) in ranges.items():
        try:
            value = float(normalized[key])
            if not math.isfinite(value):
                raise ValueError("non-finite config value")
            normalized[key] = int(min(maximum, max(minimum, value)))
        except (TypeError, ValueError):
            normalized[key] = DEFAULT_CONFIG[key]
    if normalized.get("shape") not in {"notch", "pill"}:
        normalized["shape"] = DEFAULT_CONFIG["shape"]
    for key in ("hover_peek", "two_stage_hover"):
        normalized[key] = bool(normalized.get(key, DEFAULT_CONFIG[key]))
    weather = normalized["weather"]
    try:
        latitude = float(weather.get("latitude"))
        longitude = float(weather.get("longitude"))
        if not math.isfinite(latitude) or not -90 <= latitude <= 90:
            raise ValueError("invalid latitude")
        if not math.isfinite(longitude) or not -180 <= longitude <= 180:
            raise ValueError("invalid longitude")
        weather["latitude"], weather["longitude"] = latitude, longitude
    except (TypeError, ValueError):
        weather["latitude"] = DEFAULT_CONFIG["weather"]["latitude"]
        weather["longitude"] = DEFAULT_CONFIG["weather"]["longitude"]
    weather["city"] = str(weather.get("city") or DEFAULT_CONFIG["weather"]["city"]).strip()[:120] or "Dakar"
    return normalized


def save_config(config):
    """Persist local preferences while retaining defaults for newer options."""
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    normalized = normalize_config(config)
    CONFIG_FILE.write_text(json.dumps(normalized, indent=2, ensure_ascii=False) + "\n")
    return normalized


class HyprScape:
    def __init__(self, monitor=None, *, dock_host: bool = False):
        self.config = load_config()
        self.monitor = monitor
        self._dock_host_mode = dock_host
        self.state = "glance"  # "glance", "peek", "expanded"
        self.current_tab = "media"
        self.pointer_inside = False
        self.last_interaction = time.monotonic()
        self.peek_detailed = False
        self.peek_detail_source = None
        self.peek_detail_widgets = []
        self.ambient_color = (0.83, 0.64, 0.45)  # Warm gold/amber default
        
        # MPRIS & Media State
        self.is_playing = False
        self.track_title = ""
        self.track_artist = ""
        self.art_url = ""
        self.track_length = 0.0
        self.track_position = 0.0
        self.art_pixbuf = None
        self.volume_level = 77
        self.is_muted = False
        
        # Focus & Timer State
        self.timer_duration = 5 * 60
        self.timer_deadline = None
        self.timer_running = False
        
        self.focus_duration = 25 * 60
        self.break_duration = 5 * 60
        self.focus_deadline = None
        self.focus_running = False
        
        # System & Weather
        self._cpu_prev = self._cpu_sample()
        self.cpu_pct = 0.0
        self.ram_used = "18.5"
        self.ram_total = "31.9"
        self.ram_pct = 58
        self.gpu_pct = 6.9
        self.weather_temp = "26°"
        self.weather_city = "Dakar"
        self.weather_desc = "Ciel dégagé ☀️"
        self.weather_details = "Vent : 14 km/h · Humidité : 62%"
        self.weather_last = 0.0
        self._weather_refresh_source = None
        
        # Tasks & Clipboard
        self.tasks = self.load_tasks()
        
        # Timers
        self.hover_timer = None
        self.leave_timer = None
        self._fade_source = None

        # Window Setup
        self.panel_theme = load_panel_theme()
        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_title("Deblestia Island")
        self.window.set_name("hyprscape")
        self.window.set_app_paintable(True)
        self.window.set_visual(self.window.get_screen().get_rgba_visual())
        
        LayerShell.init_for_window(self.window)
        LayerShell.set_namespace(self.window, "deblestia-island" if self._dock_host_mode else "hyprscape")
        LayerShell.set_layer(self.window, LayerShell.Layer.OVERLAY if self._dock_host_mode else LayerShell.Layer.TOP)
        LayerShell.set_anchor(self.window, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(self.window, LayerShell.Edge.LEFT, False)
        LayerShell.set_anchor(self.window, LayerShell.Edge.RIGHT, bool(self._dock_host_mode))
        if self._dock_host_mode:
            LayerShell.set_margin(self.window, LayerShell.Edge.RIGHT, 16)
        # In dock-host mode sit directly below the Deblestia Bar pill as one unified glass extension.
        top_margin = 46 if self._dock_host_mode else int(self.config.get("top_margin", 0))
        LayerShell.set_margin(self.window, LayerShell.Edge.TOP, top_margin)
        LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.NONE)
        LayerShell.set_exclusive_zone(self.window, -1)
        if monitor is not None:
            LayerShell.set_monitor(self.window, monitor)
            
        self.provider = Gtk.CssProvider()
        self.provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        
        # Notch Root Canvas
        self.window.connect("draw", self.on_window_draw)
        
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.window.add(self.root)
        
        # Waveforms
        self.glance_wave = ActivityWaveform(bar_count=22, bar_width=2.5, bar_gap=2.0, max_height=16)
        self.peek_wave = ActivityWaveform(bar_count=20, bar_width=2.5, bar_gap=2.0, max_height=16)
        self.expanded_wave = ActivityWaveform(bar_count=24, bar_width=2.5, bar_gap=2.0, max_height=18)
        self.cpu_sparkline = CpuSparkline(history_len=32, height=36)
        
        # Countdown Dials
        self.timer_dial = CircularDial(size=140)
        self.focus_dial = CircularDial(size=140)

        # Initial Render
        self.render_glance()
        
        self.window.connect("key-press-event", self.on_key)
        self.window.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.SCROLL_MASK)
        self.window.connect("motion-notify-event", self.on_interaction)
        self.window.connect("button-press-event", self.on_interaction)
        self.window.connect("scroll-event", self.on_scroll)
        self.window.connect("enter-notify-event", self.on_enter)
        self.window.connect("leave-notify-event", self.on_leave)
        if self._dock_host_mode:
            self.window.hide()
        else:
            self.window.show_all()
        
        # Timers
        GLib.timeout_add(100, self.fast_tick)
        GLib.timeout_add_seconds(1, self.tick)
        
        self.refresh_volume()
        self.fetch_weather()
        self._init_control_socket()

    def _control_socket_path(self) -> Path:
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "deblestia"
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        return runtime / "island.sock"

    def _init_control_socket(self) -> None:
        sock_path = self._control_socket_path()
        try:
            sock_path.unlink(missing_ok=True)
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(sock_path))
            srv.listen(8)
            srv.setblocking(False)
            self._control_socket = srv
            GLib.io_add_watch(srv.fileno(), GLib.IO_IN, self._on_control_socket)
        except OSError:
            self._control_socket = None

    def _on_control_socket(self, _fd, _condition):
        srv = getattr(self, "_control_socket", None)
        if srv is None:
            return False
        try:
            conn, _ = srv.accept()
            with conn:
                cmd = conn.recv(128).decode(errors="ignore").strip().lower()
        except OSError:
            return True
        if cmd == "toggle":
            self.transition_to("glance" if self.state == "expanded" else "expanded")
        elif cmd in {"expand", "expanded"}:
            self.transition_to("expanded")
        elif cmd == "peek":
            self.transition_to("peek")
        elif cmd == "glance":
            self.transition_to("glance")
        elif cmd == "quit":
            try:
                self._control_socket_path().unlink(missing_ok=True)
            except OSError:
                pass
            Gtk.main_quit()
            return False
        return True

    def open_settings(self, *_):
        existing = getattr(self, "settings_window", None)
        if existing and existing.get_visible():
            existing.present()
            return

        # Layer-shell windows stay above regular windows. Open Settings as a
        # centered overlay surface and tuck away the notch behind it.
        self.transition_to("glance")
        win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.settings_window = win
        win.set_title("HyprScape — Réglages")
        win.set_name("settings-window")
        win.get_style_context().add_class("settings-window")
        win.set_decorated(False)
        LayerShell.init_for_window(win)
        LayerShell.set_namespace(win, "hyprscape-settings")
        LayerShell.set_layer(win, LayerShell.Layer.OVERLAY)
        LayerShell.set_anchor(win, LayerShell.Edge.TOP, True)
        LayerShell.set_anchor(win, LayerShell.Edge.LEFT, False)
        LayerShell.set_anchor(win, LayerShell.Edge.RIGHT, False)
        LayerShell.set_anchor(win, LayerShell.Edge.BOTTOM, False)
        LayerShell.set_keyboard_mode(win, LayerShell.KeyboardMode.ON_DEMAND)
        LayerShell.set_exclusive_zone(win, -1)
        target_monitor = self.monitor
        if target_monitor is None:
            display = Gdk.Display.get_default()
            target_monitor = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() else None)
        if target_monitor is not None:
            LayerShell.set_monitor(win, target_monitor)
        win.set_default_size(820, 520)
        win.set_size_request(820, 520)
        if target_monitor is not None:
            monitor_geometry = target_monitor.get_geometry()
            LayerShell.set_margin(win, LayerShell.Edge.TOP, max(0, (monitor_geometry.height - 520) // 2))
        win.connect("destroy", lambda *_: setattr(self, "settings_window", None))

        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        header.set_size_request(-1, 40)
        header.get_style_context().add_class("settings-header")
        header_title = Gtk.Label(label="HyprScape · Réglages")
        header_title.set_halign(Gtk.Align.START)
        header_title.set_hexpand(True)
        header_title.get_style_context().add_class("headline")
        header.pack_start(header_title, True, True, 6)
        close_button = Gtk.Button(label="×")
        close_button.get_style_context().add_class("icon-btn")
        close_button.set_tooltip_text("Fermer les réglages")
        close_button.connect("clicked", lambda *_: win.destroy())
        header.pack_end(close_button, False, False, 0)
        shell.pack_start(header, False, False, 0)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        shell.pack_start(body, True, True, 0)

        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        sidebar.set_size_request(160, -1)
        sidebar.set_margin_top(22)
        sidebar.set_margin_start(14)
        sidebar.set_margin_end(12)
        sidebar.get_style_context().add_class("settings-sidebar")
        brand = Gtk.Label(label="HyprScape")
        brand.set_halign(Gtk.Align.START)
        brand.get_style_context().add_class("title-big")
        brand.set_margin_bottom(12)
        sidebar.pack_start(brand, False, False, 4)
        body.pack_start(sidebar, False, False, 0)

        stack = Gtk.Stack()
        stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        stack.set_transition_duration(120)
        stack.set_hexpand(True)
        stack.set_margin_start(22)
        stack.set_margin_end(18)
        stack.set_margin_top(22)
        body.pack_start(stack, True, True, 0)

        preview_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        preview_col.set_size_request(210, -1)
        preview_col.set_margin_top(22)
        preview_col.set_margin_start(14)
        preview_col.set_margin_end(18)
        preview_col.get_style_context().add_class("settings-sidebar")
        preview_title = Gtk.Label(label="Aperçu en direct")
        preview_title.set_halign(Gtk.Align.START)
        preview_title.get_style_context().add_class("headline")
        preview_col.pack_start(preview_title, False, False, 0)
        preview_state = Gtk.Label(label=f"Fermé · {self.config['width']} × {self.config['height']} px")
        preview_state.get_style_context().add_class("muted")
        preview_state.set_halign(Gtk.Align.START)
        preview_col.pack_start(preview_state, False, False, 0)
        preview = Gtk.DrawingArea()
        preview.set_size_request(180, 130)
        preview.preview_state = "Fermé"
        preview.preview_shape = self.config.get("shape", "notch")
        preview.connect("draw", self._draw_settings_preview)
        preview_col.pack_start(preview, False, False, 2)
        state_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        preview_col.pack_start(state_row, False, False, 0)
        preview_sizes = (
            ("Fermé", f"{self.config['width']} × {self.config['height']} px"),
            ("Survol", f"{self.config['hover_width']} × {self.config['hover_height']} px"),
            ("Panneau", f"{self.config['panel_width']} px"),
        )
        for name, desc in preview_sizes:
            button = Gtk.Button(label=name)
            button.get_style_context().add_class("btn-pill")
            button.connect("clicked", lambda _b, title=name, size=desc: self._select_preview_state(
                preview, preview_state, title, size))
            state_row.pack_start(button, True, True, 0)
        preview_col.pack_start(Gtk.Label(label="Les changements sont enregistrés sur cet appareil."), False, False, 0)
        body.pack_end(preview_col, False, False, 0)

        fields = {}
        settings_navs = {}

        def activate_settings_page(key):
            stack.set_visible_child_name(key)
            for nav_button in settings_navs.values():
                nav_button.get_style_context().remove_class("active")
            settings_navs[key].get_style_context().add_class("active")

        def setting_page(title, subtitle):
            page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
            heading = Gtk.Label(label=title)
            heading.set_halign(Gtk.Align.START)
            heading.get_style_context().add_class("title-big")
            description = Gtk.Label(label=subtitle)
            description.set_halign(Gtk.Align.START)
            description.get_style_context().add_class("muted")
            page.pack_start(heading, False, False, 0)
            page.pack_start(description, False, False, 0)
            stack.add_named(page, title)
            nav = Gtk.Button(label=title)
            nav.set_halign(Gtk.Align.FILL)
            nav.get_style_context().add_class("settings-nav")
            if not settings_navs:
                nav.get_style_context().add_class("active")
            nav.connect("clicked", lambda _b, key=title: activate_settings_page(key))
            settings_navs[title] = nav
            sidebar.pack_start(nav, False, False, 0)
            return page

        appearance = setting_page("Apparence", "Le style Daily Notch : noir, compact et discret.")
        info = Gtk.Label(label="Capsule noire\nAngles doux · contour fin\nAperçu des états fermé, survolé et ouvert")
        info.set_halign(Gtk.Align.START)
        info.set_justify(Gtk.Justification.LEFT)
        info.get_style_context().add_class("settings-card")
        appearance.pack_start(info, False, False, 6)

        shape_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        shape_row.get_style_context().add_class("settings-card")
        shape_label = Gtk.Label(label="Forme")
        shape_label.set_halign(Gtk.Align.START)
        shape_label.set_hexpand(True)
        shape_row.pack_start(shape_label, True, True, 0)
        shape = Gtk.ComboBoxText()
        shape.append("notch", "Notch · attachée")
        shape.append("pill", "Capsule · flottante")
        shape.set_active_id(self.config.get("shape", "notch"))
        fields["shape"] = shape
        shape_row.pack_end(shape, False, False, 0)
        appearance.pack_start(shape_row, False, False, 4)

        layout = setting_page("Disposition", "Position de l’île sur l’écran.")
        margin_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        margin_row.get_style_context().add_class("settings-card")
        margin_label = Gtk.Label(label="Marge supérieure")
        margin_label.set_halign(Gtk.Align.START)
        margin_label.set_hexpand(True)
        margin_row.pack_start(margin_label, True, True, 0)
        margin = Gtk.SpinButton.new_with_range(0, 80, 1)
        margin.set_value(max(0, min(80, int(self.config.get("top_margin", 0)))))
        fields["top_margin"] = margin
        margin_row.pack_end(margin, False, False, 0)
        margin_row.pack_end(Gtk.Label(label="px"), False, False, 0)
        layout.pack_start(margin_row, False, False, 4)

        def add_dimension(label_text, key, minimum, maximum):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("settings-card")
            label = Gtk.Label(label=label_text)
            label.set_halign(Gtk.Align.START)
            label.set_hexpand(True)
            row.pack_start(label, True, True, 0)
            value = Gtk.SpinButton.new_with_range(minimum, maximum, 1)
            value.set_value(int(self.config[key]))
            fields[key] = value
            row.pack_end(value, False, False, 0)
            row.pack_end(Gtk.Label(label="px"), False, False, 0)
            layout.pack_start(row, False, False, 0)

        add_dimension("Largeur de la capsule", "width", 180, 400)
        add_dimension("Hauteur de la capsule", "height", 28, 72)
        add_dimension("Largeur de l’aperçu", "hover_width", 300, 760)
        add_dimension("Hauteur de l’aperçu", "hover_height", 184, 440)
        add_dimension("Largeur du panneau", "panel_width", 300, 960)
        add_dimension("Hauteur maximale", "panel_max_height", 240, 1100)
        monitor_text = Gtk.Label(label=f"Écran actuel : {self.config.get('monitor') or 'écran principal'}")
        monitor_text.set_halign(Gtk.Align.START)
        monitor_text.get_style_context().add_class("muted")
        layout.pack_start(monitor_text, False, False, 0)

        content = setting_page("Contenu", "Choisissez ce qui apparaît au survol.")
        hover_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hover_row.get_style_context().add_class("settings-card")
        hover_label = Gtk.Label(label="Afficher l’aperçu média au survol")
        hover_label.set_halign(Gtk.Align.START)
        hover_label.set_hexpand(True)
        hover_row.pack_start(hover_label, True, True, 0)
        hover = Gtk.Switch()
        hover.set_active(bool(self.config.get("hover_peek", True)))
        fields["hover_peek"] = hover
        hover_row.pack_end(hover, False, False, 0)
        content.pack_start(hover_row, False, False, 4)
        content.pack_start(Gtk.Label(label="Les commandes média restent accessibles dans le panneau étendu."), False, False, 0)

        controls = setting_page("Contrôles", "Comportement du survol et du panneau ouvert.")
        stage_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        stage_row.get_style_context().add_class("settings-card")
        stage_label = Gtk.Label(label="Aperçu en deux temps")
        stage_label.set_halign(Gtk.Align.START)
        stage_label.set_hexpand(True)
        stage_row.pack_start(stage_label, True, True, 0)
        two_stage = Gtk.Switch()
        two_stage.set_active(bool(self.config.get("two_stage_hover", True)))
        fields["two_stage_hover"] = two_stage
        stage_row.pack_end(two_stage, False, False, 0)
        controls.pack_start(stage_row, False, False, 0)
        for label_text, key, minimum, maximum in (
            ("Délai avant aperçu", "hover_delay_ms", 80, 900),
            ("Délai avant détails", "hover_detail_delay_ms", 200, 1200),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("settings-card")
            label = Gtk.Label(label=label_text)
            label.set_halign(Gtk.Align.START)
            label.set_hexpand(True)
            row.pack_start(label, True, True, 0)
            delay = Gtk.SpinButton.new_with_range(minimum, maximum, 10)
            delay.set_value(int(self.config[key]))
            fields[key] = delay
            row.pack_end(delay, False, False, 0)
            row.pack_end(Gtk.Label(label="ms"), False, False, 0)
            controls.pack_start(row, False, False, 0)

        close_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        close_row.get_style_context().add_class("settings-card")
        close_label = Gtk.Label(label="Refermer après inactivité")
        close_label.set_halign(Gtk.Align.START)
        close_label.set_hexpand(True)
        close_row.pack_start(close_label, True, True, 0)
        auto_close = Gtk.ComboBoxText()
        for seconds, label in ((0, "Désactivé"), (10, "10 secondes"), (15, "15 secondes"),
                               (20, "20 secondes"), (30, "30 secondes"), (60, "1 minute"), (120, "2 minutes")):
            auto_close.append(str(seconds), label)
        auto_close.set_active_id(str(int(self.config.get("auto_close_seconds", 0))))
        fields["auto_close_seconds"] = auto_close
        close_row.pack_end(auto_close, False, False, 0)
        controls.pack_start(close_row, False, False, 0)

        weather = setting_page("Météo", "La ville et les coordonnées restent stockées localement.")
        for key, title, default in (("city", "Ville", "Dakar"), ("latitude", "Latitude", "14.69"), ("longitude", "Longitude", "-17.44")):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.get_style_context().add_class("settings-card")
            label = Gtk.Label(label=title)
            label.set_halign(Gtk.Align.START)
            label.set_hexpand(True)
            row.pack_start(label, True, True, 0)
            entry = Gtk.Entry()
            entry.set_width_chars(16)
            val = self.config.get("weather", {}).get(key)
            entry.set_text(str(val if val is not None else default))
            fields[f"weather_{key}"] = entry
            row.pack_end(entry, False, False, 0)
            weather.pack_start(row, False, False, 0)

        def on_setting_changed(widget, *_args):
            if widget is shape:
                preview.preview_shape = shape.get_active_id() or "notch"
                preview.queue_draw()
            self._save_settings_fields(fields)

        for key, widget in fields.items():
            signal = "notify::active" if isinstance(widget, Gtk.Switch) else "value-changed" if isinstance(widget, Gtk.SpinButton) else "changed"
            widget.connect(signal, on_setting_changed)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.set_margin_start(174)
        footer.set_margin_end(18)
        footer.set_margin_top(10)
        footer.set_margin_bottom(10)
        footer.pack_start(Gtk.Label(label="Les modifications s’appliquent immédiatement."), True, True, 0)
        done = Gtk.Button(label="Terminé")
        done.get_style_context().add_class("btn-pill")
        done.connect("clicked", lambda *_: win.destroy())
        footer.pack_end(done, False, False, 0)
        shell.pack_end(footer, False, False, 0)
        win.add(shell)
        win.show_all()

    @staticmethod
    def _select_preview_state(preview, label, title, size):
        preview.preview_state = title
        label.set_text(f"{title} · {size}")
        preview.queue_draw()

    @staticmethod
    def _draw_settings_preview(widget, cr):
        cr.set_source_rgb(0.12, 0.13, 0.15)
        cr.rectangle(0, 0, 210, 140)
        cr.fill()
        cr.set_source_rgba(1, 1, 1, 0.08)
        cr.rectangle(0, 0, 210, 1)
        cr.fill()
        cr.set_source_rgb(0, 0, 0)
        mode = getattr(widget, "preview_state", "Fermé")
        shape = getattr(widget, "preview_shape", "notch")
        if mode == "Fermé":
            x, y, width, height = (47, 1, 116, 25) if shape == "pill" else (47, 0, 116, 27)
        elif mode == "Survol":
            x, y, width, height = 13, 0, 154, 110
        else:
            x, y, width, height = 10, 0, 160, 130
        radius = 14 if mode != "Fermé" else 12
        cr.new_sub_path()
        cr.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
        cr.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
        cr.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
        cr.arc(x + radius, y + radius, radius, math.pi, 1.5 * math.pi)
        cr.close_path()
        cr.fill()
        cr.set_source_rgb(0.82, 0.82, 0.85)
        cr.set_line_width(1.5)
        if mode == "Fermé":
            for index in range(16):
                px = x + 29 + index * 3.1
                height = 3 + (index * 7 % 10)
                cr.move_to(px, 13 - height / 2)
                cr.line_to(px, 13 + height / 2)
            cr.stroke()
            cr.set_source_rgb(1, 1, 1)
            cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(9)
            cr.move_to(x + 83, 17)
            cr.show_text(time.strftime("%H:%M"))
        elif mode == "Survol":
            cr.set_source_rgb(0.19, 0.23, 0.30)
            cr.rectangle(x + 12, 14, 46, 46)
            cr.fill()
            cr.set_source_rgb(0.93, 0.94, 0.96)
            cr.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(11)
            cr.move_to(x + 66, 34)
            cr.show_text("Aucune lecture")
            cr.set_source_rgb(0.55, 0.57, 0.62)
            cr.set_font_size(9)
            cr.move_to(x + 66, 49)
            cr.show_text("HyprScape · Média")
            cr.set_source_rgba(1, 1, 1, 0.22)
            cr.rectangle(x + 12, 76, width - 24, 2)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.85)
            cr.rectangle(x + 12, 76, (width - 24) * 0.58, 2)
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.arc(x + width - 25, 36, 12, 0, math.tau)
            cr.fill()
        else:
            cr.set_source_rgba(1, 1, 1, 0.45)
            for index in range(5):
                cr.arc(x + 23 + index * 25, 13, 3, 0, math.tau)
            cr.fill()
            cr.set_source_rgb(0.12, 0.13, 0.16)
            cr.rectangle(x + 10, 27, width - 20, 1)
            cr.fill()
            cr.set_source_rgb(0.20, 0.23, 0.28)
            cr.rectangle(x + 15, 42, 42, 42)
            cr.fill()
            cr.set_source_rgb(0.87, 0.88, 0.90)
            cr.rectangle(x + 68, 46, 60, 4)
            cr.rectangle(x + 68, 55, 43, 3)
            cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.55)
            cr.rectangle(x + 15, 99, width - 30, 2)
            cr.fill()
        return False

    def _save_settings_fields(self, fields):
        config = dict(self.config)
        for key in ("top_margin", "width", "height", "hover_width", "hover_height",
                    "panel_width", "panel_max_height", "hover_delay_ms", "hover_detail_delay_ms"):
            config[key] = int(fields[key].get_value())
        config["hover_peek"] = fields["hover_peek"].get_active()
        config["two_stage_hover"] = fields["two_stage_hover"].get_active()
        config["auto_close_seconds"] = int(fields["auto_close_seconds"].get_active_id() or 0)
        config["shape"] = fields["shape"].get_active_id() or "notch"
        weather = dict(config.get("weather", {}))
        weather["city"] = fields["weather_city"].get_text().strip() or "Dakar"
        try:
            latitude = float(fields["weather_latitude"].get_text())
            longitude = float(fields["weather_longitude"].get_text())
            if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
                raise ValueError("coordonnées hors limites")
            weather["latitude"], weather["longitude"] = latitude, longitude
        except ValueError:
            return
        weather_changed = weather != self.config.get("weather", {})
        config["weather"] = weather
        try:
            old_shape = self.config.get("shape", "notch")
            self.config = save_config(config)
            LayerShell.set_margin(self.window, LayerShell.Edge.TOP, self.config["top_margin"])
            if old_shape != self.config["shape"]:
                self.window.queue_draw()
            if self.state == "glance":
                self.window.set_size_request(self.config["width"], self.config["height"])
            elif self.state == "peek":
                self.window.set_size_request(
                    self.config["hover_width"], self.config["hover_height"] if self.peek_detailed else 100)
            elif self.state == "expanded":
                self.render_expanded()
            if weather_changed and self._weather_refresh_source:
                GLib.source_remove(self._weather_refresh_source)
            if weather_changed:
                self._weather_refresh_source = GLib.timeout_add(700, self._refresh_weather_after_settings)
        except (OSError, TypeError, ValueError) as error:
            print(f"HyprScape: impossible d’enregistrer les réglages : {error}")

    def _refresh_weather_after_settings(self):
        self._weather_refresh_source = None
        self.fetch_weather()
        return GLib.SOURCE_REMOVE

    # --- NOTCH DRAWING ON TRANSPARENT WINDOW ---
    def on_window_draw(self, widget, cr):
        w = widget.get_allocated_width()
        h = widget.get_allocated_height()
        
        cr.set_operator(cairo.OPERATOR_CLEAR)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        theme = getattr(self, "panel_theme", None) or load_panel_theme()
        gr, gg, gb, ga = theme["glass"]
        ar, ag, ab, _aa = theme["accent"]

        if self._dock_host_mode:
            draw_rounded_card(cr, w, h, radius=24, inset=1.0)
            # Match Deblestia Bar glass pill gradient seamlessly
            grad = cairo.LinearGradient(0, 0, w * 0.4, h)
            mix_r = gr * 0.80 + ar * 0.20
            mix_g = gg * 0.80 + ag * 0.20
            mix_b = gb * 0.80 + ab * 0.20
            alpha_top = max(0.84, min(0.95, ga + 0.08))
            alpha_bot = max(0.80, min(0.93, ga + 0.04))
            grad.add_color_stop_rgba(0.0, mix_r, mix_g, mix_b, alpha_top)
            grad.add_color_stop_rgba(1.0, gr * 0.85, gg * 0.85, gb * 0.85, alpha_bot)
            cr.set_source(grad)
            cr.fill_preserve()

            cr.set_source_rgba(ar, ag, ab, 0.58)
            cr.set_line_width(1.2)
            cr.stroke()
            return False

        # Contour (standalone notch mode)
        if self.config.get("shape", "notch") == "pill":
            radius = h / 2
            cr.new_sub_path()
            cr.arc(w - radius, radius, radius, -math.pi / 2, math.pi / 2)
            cr.arc(radius, radius, radius, math.pi / 2, 3 * math.pi / 2)
            cr.close_path()
        else:
            draw_notch_contour(cr, w, h, radius=22, shoulder=16)

        # Base glass gradient
        grad = cairo.LinearGradient(0, 0, 0, h)
        grad.add_color_stop_rgba(0.0, gr, gg, gb, max(0.90, ga))
        grad.add_color_stop_rgba(1.0, gr * 0.5, gg * 0.5, gb * 0.5, 0.96)
        cr.set_source(grad)
        cr.fill_preserve()

        cr.set_source_rgba(ar, ag, ab, 0.35)
        cr.set_line_width(1.0)
        cr.stroke()
        return False

    # --- TASKS STORAGE ---
    def load_tasks(self) -> list[dict]:
        if not TASKS_FILE.exists():
            default_tasks = [
                {"id": 1, "text": "Bienvenue sur HyprScape", "done": True},
                {"id": 2, "text": "Tester le lecteur audio", "done": False},
                {"id": 3, "text": "Lancer une session Focus", "done": False}
            ]
            self.save_tasks(default_tasks)
            return default_tasks
        try:
            return json.loads(TASKS_FILE.read_text())
        except Exception:
            return []

    def save_tasks(self, tasks=None):
        if tasks is not None:
            self.tasks = tasks
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try:
            TASKS_FILE.write_text(json.dumps(self.tasks, indent=2, ensure_ascii=False) + "\n")
        except Exception:
            pass

    # --- INTERACTION & EVENTS ---
    def on_interaction(self, _widget, _event):
        self.last_interaction = time.monotonic()
        if self.leave_timer:
            GLib.source_remove(self.leave_timer)
            self.leave_timer = None
        return False

    def on_scroll(self, _widget, event):
        if self.state != "peek":
            return False
        direction = event.direction
        if direction in (Gdk.ScrollDirection.LEFT, Gdk.ScrollDirection.UP):
            self.navigate_peek(-1)
        elif direction in (Gdk.ScrollDirection.RIGHT, Gdk.ScrollDirection.DOWN):
            self.navigate_peek(1)
        else:
            return False
        return True

    def on_enter(self, _widget, _event):
        # GTK may report child/window crossing events while moving between
        # controls. Only treat a real pointer entry into the layer surface as
        # entering the island.
        if _event.mode != Gdk.CrossingMode.NORMAL or _event.detail == Gdk.NotifyType.INFERIOR:
            return False
        self.pointer_inside = True
        self.last_interaction = time.monotonic()
        if self.leave_timer:
            GLib.source_remove(self.leave_timer)
            self.leave_timer = None
        if self.state == "glance" and self.config.get("hover_peek", True):
            if not self.hover_timer:
                self.hover_timer = GLib.timeout_add(int(self.config["hover_delay_ms"]), self._on_hover_timeout)
        return False

    def on_leave(self, _widget, _event):
        if _event.mode != Gdk.CrossingMode.NORMAL or _event.detail == Gdk.NotifyType.INFERIOR:
            return False
        if self._dock_host_mode:
            # On Wayland layer-shell, pointer.get_position() can return stale coords.
            # Trust the crossing event and reset/cancel on any re-entry or interaction.
            self.pointer_inside = False
            if self.hover_timer:
                GLib.source_remove(self.hover_timer)
                self.hover_timer = None
            if self.state in ("peek", "expanded") and not self.leave_timer:
                delay_ms = 320 if self.state == "peek" else 1800
                self.leave_timer = GLib.timeout_add(delay_ms, self._on_leave_timeout)
            return False
        # Resizing/re-rendering a layer-shell surface can produce a leave
        # notification even when the pointer is still over its new bounds.
        self.pointer_inside = self._pointer_over_window()
        if self.pointer_inside:
            return False
        if self.hover_timer:
            GLib.source_remove(self.hover_timer)
            self.hover_timer = None
        if self.state == "peek":
            self._cancel_peek_detail()
            if not self.leave_timer:
                self.leave_timer = GLib.timeout_add(320, self._on_leave_timeout)
        return False

    def _on_hover_timeout(self):
        self.hover_timer = None
        if self.pointer_inside and self.state == "glance":
            self.transition_to("peek")
        return GLib.SOURCE_REMOVE

    def _on_leave_timeout(self):
        self.leave_timer = None
        if not self._dock_host_mode:
            self.pointer_inside = self._pointer_over_window()
        settings_open = getattr(self, "settings_window", None) is not None and self.settings_window.get_visible()
        if not self.pointer_inside and not settings_open and self.state in ("peek", "expanded"):
            self.transition_to("glance")
        return GLib.SOURCE_REMOVE

    def _pointer_over_window(self):
        try:
            gdk_window = self.window.get_window()
            if gdk_window is None:
                return False
            pointer = Gdk.Display.get_default().get_default_seat().get_pointer()
            _screen, pointer_x, pointer_y = pointer.get_position()
            _success, origin_x, origin_y = gdk_window.get_origin()
            return (origin_x <= pointer_x < origin_x + self.window.get_allocated_width()
                    and origin_y <= pointer_y < origin_y + self.window.get_allocated_height())
        except (AttributeError, TypeError, RuntimeError):
            return self.pointer_inside

    def on_key(self, _widget, event):
        self.last_interaction = time.monotonic()
        if self.state == "peek" and event.keyval in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.navigate_peek(-1 if event.keyval == Gdk.KEY_Left else 1)
            return True
        if event.keyval == Gdk.KEY_Escape:
            if self.state != "glance":
                self.transition_to("glance")
                return True
        return False

    def _cancel_peek_detail(self):
        if self.peek_detail_source:
            GLib.source_remove(self.peek_detail_source)
            self.peek_detail_source = None

    def promote_peek(self):
        if self.state != "peek" or self.peek_detailed:
            return
        self._cancel_peek_detail()
        self.peek_detailed = True
        LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.ON_DEMAND)
        details = self.peek_page_detail_widgets.get(self.peek_page_id, self.peek_detail_widgets)
        for widget in details:
            widget.show_all()
        self.window.set_size_request(int(self.config["hover_width"]), int(self.config["hover_height"]))
        self.window.queue_draw()

    @staticmethod
    def _peek_page_title(page_id):
        return {"media": "Media", "timer": "Minuteur", "focus": "Focus",
                "system": "Système", "weather": "Météo", "tasks": "Tâches"}.get(page_id, page_id.title())

    def _build_peek_summary_page(self, page_id):
        """Build compact, live-backed previews for NabyScape's non-media pages."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.set_halign(Gtk.Align.FILL)
        title = Gtk.Label(label=self._peek_page_title(page_id))
        title.set_halign(Gtk.Align.START)
        title.get_style_context().add_class("headline")
        value = Gtk.Label(label="Chargement…")
        value.set_halign(Gtk.Align.START)
        value.set_ellipsize(Pango.EllipsizeMode.END)
        value.get_style_context().add_class("title")
        detail = Gtk.Label(label="")
        detail.set_halign(Gtk.Align.START)
        detail.set_ellipsize(Pango.EllipsizeMode.END)
        detail.get_style_context().add_class("muted")
        box.pack_start(title, False, False, 0)
        box.pack_start(value, False, False, 0)
        box.pack_start(detail, False, False, 0)
        progress = Gtk.ProgressBar()
        box.pack_start(progress, False, False, 0)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        if page_id in ("timer", "focus"):
            action = Gtk.Button(label="Démarrer")
            action.get_style_context().add_class("icon-btn")
            action.connect("clicked", lambda _btn, kind=page_id: self._toggle_peek_clock(kind))
            actions.pack_start(action, False, False, 0)
        if page_id == "tasks":
            action = Gtk.Button(label="Ouvrir les tâches")
            action.get_style_context().add_class("icon-btn")
            action.connect("clicked", lambda *_: self.transition_to("expanded"))
            actions.pack_start(action, False, False, 0)
        if actions.get_children():
            box.pack_start(actions, False, False, 0)
        self.peek_summary_values[page_id] = value
        self.peek_summary_details[page_id] = detail
        self.peek_summary_progress[page_id] = progress
        self.peek_summary_actions[page_id] = actions
        self.peek_page_detail_widgets[page_id] = [detail, progress, actions]
        self.peek_stack.add_named(box, page_id)

    def _toggle_peek_clock(self, page_id):
        if page_id == "timer":
            self.toggle_timer()
        elif page_id == "focus":
            self.toggle_focus()
        self._update_peek_summaries()

    def select_peek_page(self, page_id):
        if self.state != "peek" or page_id not in self.peek_pages:
            return
        self.promote_peek()
        self.window.grab_focus()
        self.peek_page_id = page_id
        self.peek_stack.set_visible_child_name(page_id)
        self.peek_page_name.set_text(self._peek_page_title(page_id))
        for key, button in self.peek_dots.items():
            context = button.get_style_context()
            if key == page_id:
                context.add_class("active")
            else:
                context.remove_class("active")
        self._update_peek_summaries()

    def navigate_peek(self, direction):
        if self.state != "peek":
            return
        index = self.peek_pages.index(self.peek_page_id)
        target = max(0, min(len(self.peek_pages) - 1, index + direction))
        if target != index:
            self.select_peek_page(self.peek_pages[target])

    def _update_peek_summaries(self):
        if not hasattr(self, "peek_summary_values"):
            return
        now = time.monotonic()
        for page_id in ("timer", "focus"):
            running = self.timer_running if page_id == "timer" else self.focus_running
            deadline = self.timer_deadline if page_id == "timer" else self.focus_deadline
            duration = self.timer_duration if page_id == "timer" else self.focus_duration
            remaining = max(0, int(deadline - now)) if running and deadline else duration
            value = self.peek_summary_values[page_id]
            value.set_text(f"{remaining // 60:02d}:{remaining % 60:02d}")
            self.peek_summary_details[page_id].set_text("En cours" if running else "En pause")
            bar = self.peek_summary_progress[page_id]
            bar.set_fraction(max(0.0, min(1.0, remaining / max(1, duration))))
            action = self.peek_summary_actions[page_id].get_children()[0]
            action.set_label("Pause" if running else "Démarrer")
        if "system" in self.peek_summary_values:
            self.peek_summary_values["system"].set_text(f"CPU {self.cpu_pct:.0f}% · RAM {self.ram_pct:.0f}%")
            self.peek_summary_details["system"].set_text(self.sys_mem_val.get_text() if hasattr(self, "sys_mem_val") else "Ressources système")
            self.peek_summary_progress["system"].set_fraction(max(0.0, min(1.0, self.ram_pct / 100)))
        if "weather" in self.peek_summary_values:
            self.peek_summary_values["weather"].set_text(self.weather_temp or "Météo indisponible")
            self.peek_summary_details["weather"].set_text(self.weather_city)
        if "tasks" in self.peek_summary_values:
            pending = [task for task in self.tasks if not task.get("done", False)]
            self.peek_summary_values["tasks"].set_text(f"{len(pending)} tâche(s) en attente")
            self.peek_summary_details["tasks"].set_text(pending[0].get("text", "Aucune tâche en attente") if pending else "Aucune tâche en attente")
            self.peek_summary_progress["tasks"].hide()

    def _on_peek_detail_timeout(self):
        self.peek_detail_source = None
        if self.state == "peek" and self.pointer_inside:
            self.promote_peek()
        return GLib.SOURCE_REMOVE

    def _animate_visibility(self, show: bool) -> None:
        if self._fade_source:
            GLib.source_remove(self._fade_source)
            self._fade_source = None
        steps = 8
        step = {"i": 0}
        if show:
            self.window.set_opacity(0.0)
            self.window.show_all()
            self.window.present()
        start = self.window.get_opacity()
        target = 1.0 if show else 0.0

        def frame():
            step["i"] += 1
            t = step["i"] / steps
            eased = t * t * (3.0 - 2.0 * t)
            self.window.set_opacity(start + (target - start) * eased)
            if step["i"] >= steps:
                self._fade_source = None
                if not show:
                    self.window.hide()
                    self.window.set_opacity(1.0)
                return False
            return True

        self._fade_source = GLib.timeout_add(16, frame)

    def transition_to(self, new_state: str):
        if self.state == new_state:
            return
        self.state = new_state
        self.last_interaction = time.monotonic()
        if self.leave_timer:
            GLib.source_remove(self.leave_timer)
            self.leave_timer = None
        if new_state == "glance":
            self._cancel_peek_detail()
            self.peek_detailed = False
            self.pointer_inside = False
            LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.NONE)
            if self._dock_host_mode:
                self._animate_visibility(False)
            else:
                self.render_glance()
        elif new_state == "peek":
            LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.NONE)
            self.render_peek()
            if self._dock_host_mode:
                self._animate_visibility(True)
        elif new_state == "expanded":
            self.panel_theme = load_panel_theme()
            LayerShell.set_keyboard_mode(self.window, LayerShell.KeyboardMode.ON_DEMAND)
            self.render_expanded()
            if self._dock_host_mode:
                self._animate_visibility(True)
        self.window.queue_draw()

    def wipe_root(self):
        for child in self.root.get_children():
            self.root.remove(child)

    # =========================================================================
    # STATE 1: GLANCE (NabyScape Daily Notch default: 327 x 36)
    # =========================================================================
    def render_glance(self):
        self.wipe_root()
        
        # Horizontal box inside notch (left shoulder = 16, right shoulder = 16)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.set_margin_start(16)
        row.set_margin_end(16)
        row.set_size_request(-1, 36)
        
        # Daily Notch compact layout: artwork, activity waveform, then clock.
        self.glance_cover = Gtk.Image()
        self.glance_cover.set_size_request(22, 22)
        row.pack_start(self.glance_cover, False, False, 0)
        
        # Center: Waveform (22 bars)
        row.pack_start(self.glance_wave, True, True, 4)
        
        # Clock: Tabular bold HH:MM
        self.glance_clock = Gtk.Label(label=time.strftime("%H:%M"))
        self.glance_clock.get_style_context().add_class("headline")
        self.glance_clock.get_style_context().add_class("tabular")
        row.pack_start(self.glance_clock, False, False, 4)
        
        hit = Gtk.EventBox()
        hit.set_visible_window(False)
        hit.add(row)
        hit.connect("button-press-event", lambda *_: self.transition_to("expanded"))
        self.root.pack_start(hit, True, True, 0)
        
        self.window.set_size_request(int(self.config["width"]), int(self.config["height"]))
        self.window.show_all()
        self.update_glance_media()

    def update_glance_media(self):
        if self.state != "glance":
            return
        if self.art_pixbuf:
            sub = self.art_pixbuf.scale_simple(22, 22, GdkPixbuf.InterpType.BILINEAR)
            self.glance_cover.set_from_pixbuf(sub)
        else:
            self.glance_cover.set_from_pixbuf(render_svg_icon("nav-media", 20, "#8a8e99"))

    # =========================================================================
    # STATE 2: HOVER PEEK (NabyScape Daily Notch default: 447 x 207)
    # =========================================================================
    def render_peek(self):
        self.wipe_root()
        
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_margin_start(22)
        box.set_margin_end(22)
        box.set_margin_top(12)
        box.set_margin_bottom(10)
        
        # Row 1: Artwork + Title/Subtitle + 40px White Circle Play Accent Button
        r1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        
        self.peek_art_img = Gtk.Image()
        self.peek_art_img.set_size_request(56, 56)
        if self.art_pixbuf:
            pb = self.art_pixbuf.scale_simple(56, 56, GdkPixbuf.InterpType.BILINEAR)
            self.peek_art_img.set_from_pixbuf(pb)
        else:
            self.peek_art_img.set_from_pixbuf(render_svg_icon("nav-media", 40, "#8a8e99"))
        r1.pack_start(self.peek_art_img, False, False, 0)
        
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        info.set_valign(Gtk.Align.CENTER)
        self.peek_title_lbl = Gtk.Label(label=self.track_title or "Aucune lecture")
        self.peek_title_lbl.set_halign(Gtk.Align.START)
        self.peek_title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.peek_title_lbl.get_style_context().add_class("title")
        
        self.peek_artist_lbl = Gtk.Label(label=self.track_artist or "Lecteur média prêt")
        self.peek_artist_lbl.set_halign(Gtk.Align.START)
        self.peek_artist_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.peek_artist_lbl.get_style_context().add_class("muted")
        info.pack_start(self.peek_title_lbl, False, False, 0)
        info.pack_start(self.peek_artist_lbl, False, False, 0)
        r1.pack_start(info, True, True, 0)
        
        # 40px Circular Play Button
        play_btn = Gtk.Button()
        play_btn.set_size_request(40, 40)
        play_btn.get_style_context().add_class("btn-primary-circle")
        play_icon = "pause" if self.is_playing else "play"
        play_btn.set_image(icon_image(play_icon, 18, "#000000"))
        play_btn.connect("clicked", lambda *_: self.media_cmd("play-pause"))
        r1.pack_start(play_btn, False, False, 0)
        box.pack_start(r1, False, False, 0)
        
        # Row 2: Seekbar Progress
        self.peek_progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.peek_progress.set_draw_value(False)
        self.peek_progress.connect("change-value", self.on_seek_change)
        box.pack_start(self.peek_progress, False, False, 0)
        self.peek_detail_widgets = [self.peek_progress]
        
        # Row 3: Elapsed, 20-bar Waveform, Total Duration
        r3 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.peek_elapsed_lbl = Gtk.Label(label="1:54")
        self.peek_elapsed_lbl.get_style_context().add_class("tiny")
        self.peek_elapsed_lbl.get_style_context().add_class("tabular")
        
        self.peek_duration_lbl = Gtk.Label(label="4:00")
        self.peek_duration_lbl.get_style_context().add_class("tiny")
        self.peek_duration_lbl.get_style_context().add_class("tabular")
        
        r3.pack_start(self.peek_elapsed_lbl, False, False, 0)
        r3.pack_start(self.peek_wave, True, False, 0)
        r3.pack_end(self.peek_duration_lbl, False, False, 0)
        box.pack_start(r3, False, False, 0)
        self.peek_detail_widgets.append(r3)
        
        # Row 4: Previous/Next, Volume Slider, Dropdown
        r4 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        prev_btn = Gtk.Button()
        prev_btn.get_style_context().add_class("icon-btn")
        prev_btn.set_image(icon_image("previous", 14, "#ffffff"))
        prev_btn.connect("clicked", lambda *_: self.media_cmd("previous"))
        
        next_btn = Gtk.Button()
        next_btn.get_style_context().add_class("icon-btn")
        next_btn.set_image(icon_image("next", 14, "#ffffff"))
        next_btn.connect("clicked", lambda *_: self.media_cmd("next"))
        
        vol_ico = Gtk.Button()
        vol_ico.get_style_context().add_class("icon-btn")
        vol_ico.set_image(icon_image("volume", 14, "#ffffff"))
        vol_ico.connect("clicked", self.toggle_mute)
        
        vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        vol_scale.set_size_request(150, -1)
        vol_scale.set_draw_value(False)
        vol_scale.set_value(self.volume_level)
        vol_scale.connect("value-changed", self.on_volume_change)
        
        chevron_btn = Gtk.Button()
        chevron_btn.get_style_context().add_class("icon-btn")
        chevron_btn.set_image(icon_image("chevron-down", 14, "#8a8e99"))
        chevron_btn.connect("clicked", lambda *_: self.transition_to("expanded"))
        
        mixer_btn = Gtk.Button()
        mixer_btn.get_style_context().add_class("icon-btn")
        mixer_btn.set_image(icon_image("mixer", 14, "#8a8e99"))
        
        r4.pack_start(prev_btn, False, False, 0)
        r4.pack_start(next_btn, False, False, 0)
        r4.pack_start(vol_ico, False, False, 4)
        r4.pack_start(vol_scale, True, True, 0)
        r4.pack_end(mixer_btn, False, False, 0)
        r4.pack_end(chevron_btn, False, False, 0)
        box.pack_start(r4, False, False, 2)
        self.peek_detail_widgets.append(r4)

        self.peek_pages = ("media", "timer", "focus", "system", "weather", "tasks")
        self.peek_page_id = "media"
        self.peek_page_detail_widgets = {"media": list(self.peek_detail_widgets)}
        self.peek_summary_values = {}
        self.peek_summary_details = {}
        self.peek_summary_progress = {}
        self.peek_summary_actions = {}
        media_page = box
        self.peek_stack = Gtk.Stack()
        self.peek_stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.peek_stack.set_transition_duration(160)
        self.peek_stack.add_named(media_page, "media")
        for page_id in self.peek_pages[1:]:
            self._build_peek_summary_page(page_id)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        box.set_margin_start(22)
        box.set_margin_end(22)
        box.set_margin_top(8)
        box.set_margin_bottom(6)
        box.pack_start(self.peek_stack, True, True, 0)
        
        # NabyScape's hover deck uses real page selection, dots and arrows.
        r5 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.peek_page_name = Gtk.Label(label="Media")
        self.peek_page_name.get_style_context().add_class("tiny")
        self.peek_page_name.set_halign(Gtk.Align.START)
        dots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.peek_dots = {}
        for page_id in self.peek_pages:
            dot = Gtk.Button(label="•")
            dot.get_style_context().add_class("icon-btn")
            dot.get_style_context().add_class("peek-dot")
            if page_id == self.peek_page_id:
                dot.get_style_context().add_class("active")
            dot.set_size_request(14, 20)
            dot.set_tooltip_text(f"Aperçu : {self._peek_page_title(page_id)}")
            dot.connect("clicked", lambda _button, selected=page_id: self.select_peek_page(selected))
            self.peek_dots[page_id] = dot
            dots_box.pack_start(dot, False, False, 0)

        prev_page = Gtk.Button(label="‹")
        prev_page.get_style_context().add_class("icon-btn")
        prev_page.set_tooltip_text("Aperçu précédent")
        prev_page.connect("clicked", lambda *_: self.navigate_peek(-1))
        next_page = Gtk.Button(label="›")
        next_page.get_style_context().add_class("icon-btn")
        next_page.set_tooltip_text("Aperçu suivant")
        next_page.connect("clicked", lambda *_: self.navigate_peek(1))

        r5.pack_start(self.peek_page_name, False, False, 0)
        r5.pack_start(dots_box, True, False, 0)
        r5.pack_end(prev_page, False, False, 4)
        r5.pack_end(next_page, False, False, 0)
        box.pack_start(r5, False, False, 0)
        self.peek_detail_widgets.append(r5)
        
        hit = Gtk.EventBox()
        hit.set_visible_window(False)
        hit.add(box)
        hit.connect("button-press-event", self._on_peek_click)
        self.root.pack_start(hit, True, True, 0)
        
        hover_width = int(self.config["hover_width"])
        hover_height = int(self.config["hover_height"])
        self.window.set_size_request(hover_width, hover_height)
        self.window.show_all()
        self.peek_detailed = not self.config.get("two_stage_hover", True)
        if not self.peek_detailed:
            for widget in self.peek_page_detail_widgets[self.peek_page_id]:
                widget.hide()
            self.window.set_size_request(hover_width, 100)
            self.peek_detail_source = GLib.timeout_add(
                int(self.config["hover_detail_delay_ms"]), self._on_peek_detail_timeout)
        self.refresh_media()

    def _on_peek_click(self, _widget, event):
        target = Gtk.get_event_widget(event)
        if self._event_targets_control(target):
            return True
        if not self.peek_detailed:
            self.promote_peek()
        else:
            self.transition_to("expanded")
        return True

    @staticmethod
    def _event_targets_control(target):
        while target is not None:
            if isinstance(target, (Gtk.Button, Gtk.Range, Gtk.Entry, Gtk.ComboBox)):
                return True
            target = target.get_parent()
        return False

    # =========================================================================
    # STATE 3: EXPANDED PANEL (NabyScape Daily Notch default)
    # =========================================================================
    def render_expanded(self):
        self.wipe_root()
        
        container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        panel_padding = int(self.config["panel_padding"])
        container.set_margin_start(panel_padding)
        container.set_margin_end(panel_padding)
        container.set_margin_top(10)
        container.set_margin_bottom(12)
        
        # --- TOP NAVIGATION ROW (10 Lucide Outline Icons) ---
        nav_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        nav_items = [
            ("media", "nav-media", "Media"),
            ("timer", "timer", "Timer / Focus"),
            ("system", "nav-status", "System"),
            ("tools", "shortcuts", "Outils"),
        ]
        active_tab = self.current_tab if self.current_tab in {"media", "timer", "system"} else "tools"
        
        for key, icon_name, tooltip in nav_items:
            btn = Gtk.Button()
            btn.get_style_context().add_class("nav-tab-btn")
            if active_tab == key:
                btn.get_style_context().add_class("active")
            
            icon_c = "#ffffff" if active_tab == key else "#8a8e99"
            btn.set_image(icon_image(icon_name, 17, icon_c))
            btn.set_tooltip_text(tooltip)
            btn.connect("clicked", lambda _, k=key: self.select_tab(k))
            nav_row.pack_start(btn, False, False, 0)
            
        # Far right: Close + Settings icons
        close_btn = Gtk.Button(label="×")
        close_btn.get_style_context().add_class("nav-tab-btn")
        close_btn.set_tooltip_text("Replier (Esc)")
        close_btn.connect("clicked", lambda *_: self.transition_to("glance"))
        nav_row.pack_end(close_btn, False, False, 0)

        settings_btn = Gtk.Button()
        settings_btn.get_style_context().add_class("nav-tab-btn")
        settings_btn.set_image(icon_image("settings", 17, "#8a8e99"))
        settings_btn.set_tooltip_text("Réglages")
        settings_btn.connect("clicked", self.open_settings)
        nav_row.pack_end(settings_btn, False, False, 0)
        
        container.pack_start(nav_row, False, False, 0)
        
        # --- TAB CONTENT VIEW ---
        view_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        target_height = 334
        
        if self.current_tab == "media":
            target_height = 334
            self.build_media_view(view_box)
        elif self.current_tab == "timer":
            target_height = 417
            self.build_focus_view(view_box)
        elif self.current_tab == "system":
            target_height = 379
            self.build_system_view(view_box)
        elif self.current_tab == "weather":
            target_height = 214
            self.build_weather_view(view_box)
        elif self.current_tab in ("tasks", "notes"):
            target_height = 350
            self.build_tasks_view(view_box)
        elif self.current_tab == "clipboard":
            target_height = 320
            self.build_clipboard_view(view_box)
        elif self.current_tab == "tools":
            target_height = 350
            self.build_tools_view(view_box)
        else:
            target_height = 334
            self.build_media_view(view_box)

        container.pack_start(view_box, True, True, 8)
        self.root.pack_start(container, True, True, 0)
        
        panel_width = int(self.config["panel_width"])
        panel_height = min(target_height, int(self.config["panel_max_height"]))
        self.window.set_size_request(panel_width, panel_height)
        self.window.show_all()
        
        if self.current_tab == "media":
            self.refresh_media()

    def select_tab(self, key: str):
        if self.current_tab != key:
            self.current_tab = key
            self.last_interaction = time.monotonic()
            self.render_expanded()

    def build_tools_view(self, parent):
        title = Gtk.Label(label="Accès rapide")
        title.set_halign(Gtk.Align.START)
        title.get_style_context().add_class("title-big")
        parent.pack_start(title, False, False, 8)
        subtitle = Gtk.Label(label="Vos outils, à portée de main.")
        subtitle.set_halign(Gtk.Align.START)
        subtitle.get_style_context().add_class("muted")
        parent.pack_start(subtitle, False, False, 0)

        grid = Gtk.Grid()
        grid.set_column_spacing(10)
        grid.set_row_spacing(10)
        grid.set_margin_top(12)
        options = [
            ("weather", "weather", "Météo", "Conditions actuelles"),
            ("tasks", "tasks", "Tâches", "Liste à faire"),
            ("notes", "notes", "Notes", "Bloc-notes local"),
            ("clipboard", "clipboard", "Presse-papiers", "Nettoyage de liens"),
        ]
        for index, (key, icon, label, detail) in enumerate(options):
            button = Gtk.Button()
            button.get_style_context().add_class("btn-pill")
            button.set_size_request(220, 68)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.pack_start(icon_image(icon, 20, "#f2f3f5"), False, False, 0)
            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            name = Gtk.Label(label=label)
            name.set_halign(Gtk.Align.START)
            name.get_style_context().add_class("headline")
            description = Gtk.Label(label=detail)
            description.set_halign(Gtk.Align.START)
            description.get_style_context().add_class("muted")
            text_box.pack_start(name, False, False, 0)
            text_box.pack_start(description, False, False, 0)
            row.pack_start(text_box, True, True, 0)
            button.add(row)
            button.connect("clicked", lambda _b, tab=key: self.select_tab(tab))
            grid.attach(button, index % 2, index // 2, 1, 1)
        parent.pack_start(grid, False, False, 0)

    # --- VIEW 1: MEDIA VIEW ---
    def build_media_view(self, parent):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        
        # Center Row: 88x88 Album Art on Left, Details & Centered Transport on Right
        mid_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=20)
        mid_row.set_margin_top(8)
        
        self.exp_art_img = Gtk.Image()
        self.exp_art_img.set_size_request(88, 88)
        if self.art_pixbuf:
            pb = self.art_pixbuf.scale_simple(88, 88, GdkPixbuf.InterpType.BILINEAR)
            self.exp_art_img.set_from_pixbuf(pb)
        else:
            self.exp_art_img.set_from_pixbuf(render_svg_icon("nav-media", 64, "#8a8e99"))
        mid_row.pack_start(self.exp_art_img, False, False, 0)
        
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.exp_title_lbl = Gtk.Label(label=self.track_title or "Aucune lecture")
        self.exp_title_lbl.set_halign(Gtk.Align.START)
        self.exp_title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.exp_title_lbl.get_style_context().add_class("title-big")
        
        self.exp_artist_lbl = Gtk.Label(label=self.track_artist or "Lecteur média prêt")
        self.exp_artist_lbl.set_halign(Gtk.Align.START)
        self.exp_artist_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        self.exp_artist_lbl.get_style_context().add_class("muted")
        right_col.pack_start(self.exp_title_lbl, False, False, 0)
        right_col.pack_start(self.exp_artist_lbl, False, False, 0)
        
        # Centered Transport: Previous, 48px White Circular Play, Next
        trans_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        trans_box.set_halign(Gtk.Align.CENTER)
        trans_box.set_margin_top(6)
        
        prev_btn = Gtk.Button()
        prev_btn.get_style_context().add_class("icon-btn")
        prev_btn.set_image(icon_image("previous", 18, "#ffffff"))
        prev_btn.connect("clicked", lambda *_: self.media_cmd("previous"))
        
        self.exp_play_btn = Gtk.Button()
        self.exp_play_btn.set_size_request(48, 48)
        self.exp_play_btn.get_style_context().add_class("btn-primary-circle")
        play_icon = "pause" if self.is_playing else "play"
        self.exp_play_btn.set_image(icon_image(play_icon, 22, "#000000"))
        self.exp_play_btn.connect("clicked", lambda *_: self.media_cmd("play-pause"))
        
        next_btn = Gtk.Button()
        next_btn.get_style_context().add_class("icon-btn")
        next_btn.set_image(icon_image("next", 18, "#ffffff"))
        next_btn.connect("clicked", lambda *_: self.media_cmd("next"))
        
        trans_box.pack_start(prev_btn, False, False, 0)
        trans_box.pack_start(self.exp_play_btn, False, False, 0)
        trans_box.pack_start(next_btn, False, False, 0)
        right_col.pack_start(trans_box, False, False, 0)
        
        # Centered 24-bar Cairo Waveform directly below transport
        wave_host = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        wave_host.set_halign(Gtk.Align.CENTER)
        wave_host.set_margin_top(4)
        wave_host.pack_start(self.expanded_wave, False, False, 0)
        right_col.pack_start(wave_host, False, False, 0)
        
        mid_row.pack_start(right_col, True, True, 0)
        box.pack_start(mid_row, False, False, 0)
        
        # Seekbar with Timestamps
        time_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        time_row.set_margin_top(8)
        self.exp_elapsed_lbl = Gtk.Label(label="1:57")
        self.exp_elapsed_lbl.get_style_context().add_class("tiny")
        self.exp_elapsed_lbl.get_style_context().add_class("tabular")
        
        self.exp_duration_lbl = Gtk.Label(label="4:00")
        self.exp_duration_lbl.get_style_context().add_class("tiny")
        self.exp_duration_lbl.get_style_context().add_class("tabular")
        time_row.pack_start(self.exp_elapsed_lbl, False, False, 0)
        time_row.pack_end(self.exp_duration_lbl, False, False, 0)
        box.pack_start(time_row, False, False, 0)
        
        self.exp_progress = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.exp_progress.set_draw_value(False)
        self.exp_progress.connect("change-value", self.on_seek_change)
        box.pack_start(self.exp_progress, False, False, 0)
        
        # Footer Row: "🎵 Media ⌄" on left, "🔊 77%" on right
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        footer.set_margin_top(6)
        
        media_btn = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        media_btn.pack_start(icon_image("nav-media", 14, "#8a8e99"), False, False, 0)
        media_lbl = Gtk.Label(label="Media ⌄")
        media_lbl.get_style_context().add_class("muted")
        media_btn.pack_start(media_lbl, False, False, 0)
        footer.pack_start(media_btn, False, False, 0)
        
        vol_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        mute_ico = Gtk.Button()
        mute_ico.get_style_context().add_class("icon-btn")
        mute_ico.set_image(icon_image("volume" if not self.is_muted else "muted", 15, "#ffffff"))
        mute_ico.connect("clicked", self.toggle_mute)
        vol_box.pack_start(mute_ico, False, False, 0)
        
        self.vol_lbl = Gtk.Label(label=f"{self.volume_level}%")
        self.vol_lbl.get_style_context().add_class("muted")
        self.vol_lbl.get_style_context().add_class("tabular")
        vol_box.pack_start(self.vol_lbl, False, False, 0)
        footer.pack_end(vol_box, False, False, 0)
        
        box.pack_start(footer, False, False, 0)
        parent.pack_start(box, True, True, 0)

    # --- VIEW 2: FOCUS / TIMER VIEW ---
    def build_focus_view(self, parent):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        row.set_margin_top(6)
        
        # Left Module: Timer
        t_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        t_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        t_title = Gtk.Label(label="Timer")
        t_title.get_style_context().add_class("headline")
        t_status = Gtk.Label(label="Ready")
        t_status.get_style_context().add_class("muted")
        t_head.pack_start(t_title, False, False, 0)
        t_head.pack_end(t_status, False, False, 0)
        t_col.pack_start(t_head, False, False, 0)
        
        # Circular Ring with digits inside
        t_overlay = Gtk.Overlay()
        t_overlay.add(self.timer_dial)
        
        t_center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_center.set_valign(Gtk.Align.CENTER)
        t_center.set_halign(Gtk.Align.CENTER)
        self.t_digits = Gtk.Label(label="05:00")
        self.t_digits.override_font(Pango.FontDescription("26"))
        self.t_digits.get_style_context().add_class("tabular")
        t_sub = Gtk.Label(label="of 5 min")
        t_sub.get_style_context().add_class("tiny")
        t_center.pack_start(self.t_digits, False, False, 0)
        t_center.pack_start(t_sub, False, False, 0)
        t_overlay.add_overlay(t_center)
        t_col.pack_start(t_overlay, False, False, 4)
        
        # Action Buttons (White Play + Reset)
        t_acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        t_acts.set_halign(Gtk.Align.CENTER)
        t_play = Gtk.Button()
        t_play.set_size_request(38, 38)
        t_play.get_style_context().add_class("btn-primary-circle")
        t_play.set_image(icon_image("play", 16, "#000000"))
        t_play.connect("clicked", self.toggle_timer)
        
        t_reset = Gtk.Button()
        t_reset.get_style_context().add_class("icon-btn")
        t_reset.set_image(icon_image("reset", 16, "#8a8e99"))
        t_reset.connect("clicked", self.reset_timer)
        t_acts.pack_start(t_play, False, False, 0)
        t_acts.pack_start(t_reset, False, False, 0)
        t_col.pack_start(t_acts, False, False, 4)
        
        # Pill Adjustment: Duration · min
        dur_lbl = Gtk.Label(label="Duration · min")
        dur_lbl.set_halign(Gtk.Align.START)
        dur_lbl.get_style_context().add_class("tiny")
        t_col.pack_start(dur_lbl, False, False, 0)
        
        t_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        t_pill.get_style_context().add_class("btn-pill")
        t_minus = Gtk.Button(label="—")
        t_minus.connect("clicked", lambda *_: self.adjust_timer(-1))
        t_val = Gtk.Label(label="5")
        t_val.get_style_context().add_class("headline")
        t_plus = Gtk.Button(label="+")
        t_plus.connect("clicked", lambda *_: self.adjust_timer(1))
        t_pill.pack_start(t_minus, False, False, 6)
        t_pill.pack_start(t_val, True, True, 0)
        t_pill.pack_end(t_plus, False, False, 6)
        t_col.pack_start(t_pill, False, False, 0)
        
        row.pack_start(t_col, True, True, 0)
        
        # Right Module: Focus
        f_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        f_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        f_title = Gtk.Label(label="Focus")
        f_title.get_style_context().add_class("headline")
        f_status = Gtk.Label(label="Ready")
        f_status.get_style_context().add_class("muted")
        f_head.pack_start(f_title, False, False, 0)
        f_head.pack_end(f_status, False, False, 0)
        f_col.pack_start(f_head, False, False, 0)
        
        # Circular Ring with digits inside
        f_overlay = Gtk.Overlay()
        f_overlay.add(self.focus_dial)
        
        f_center = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        f_center.set_valign(Gtk.Align.CENTER)
        f_center.set_halign(Gtk.Align.CENTER)
        self.f_digits = Gtk.Label(label="25:00")
        self.f_digits.override_font(Pango.FontDescription("26"))
        self.f_digits.get_style_context().add_class("tabular")
        f_sub = Gtk.Label(label="Focus · 25 min")
        f_sub.get_style_context().add_class("tiny")
        f_center.pack_start(self.f_digits, False, False, 0)
        f_center.pack_start(f_sub, False, False, 0)
        f_overlay.add_overlay(f_center)
        f_col.pack_start(f_overlay, False, False, 4)
        
        # Action Buttons
        f_acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        f_acts.set_halign(Gtk.Align.CENTER)
        f_play = Gtk.Button()
        f_play.set_size_request(38, 38)
        f_play.get_style_context().add_class("btn-primary-circle")
        f_play.set_image(icon_image("play", 16, "#000000"))
        f_play.connect("clicked", self.toggle_focus)
        
        f_reset = Gtk.Button()
        f_reset.get_style_context().add_class("icon-btn")
        f_reset.set_image(icon_image("reset", 16, "#8a8e99"))
        f_reset.connect("clicked", self.reset_focus)
        f_acts.pack_start(f_play, False, False, 0)
        f_acts.pack_start(f_reset, False, False, 0)
        f_col.pack_start(f_acts, False, False, 4)
        
        # Dual Pills: Focus · min & Break · min
        pills_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        f_pill_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        f_dur_lbl = Gtk.Label(label="Focus · min")
        f_dur_lbl.set_halign(Gtk.Align.START)
        f_dur_lbl.get_style_context().add_class("tiny")
        f_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        f_pill.get_style_context().add_class("btn-pill")
        f_minus = Gtk.Button(label="—")
        f_minus.connect("clicked", lambda *_: self.adjust_focus(-5))
        f_val = Gtk.Label(label="25")
        f_val.get_style_context().add_class("headline")
        f_plus = Gtk.Button(label="+")
        f_plus.connect("clicked", lambda *_: self.adjust_focus(5))
        f_pill.pack_start(f_minus, False, False, 4)
        f_pill.pack_start(f_val, True, True, 0)
        f_pill.pack_end(f_plus, False, False, 4)
        f_pill_box.pack_start(f_dur_lbl, False, False, 0)
        f_pill_box.pack_start(f_pill, False, False, 0)
        
        b_pill_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        b_dur_lbl = Gtk.Label(label="Break · min")
        b_dur_lbl.set_halign(Gtk.Align.START)
        b_dur_lbl.get_style_context().add_class("tiny")
        b_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        b_pill.get_style_context().add_class("btn-pill")
        b_minus = Gtk.Button(label="—")
        b_val = Gtk.Label(label="5")
        b_val.get_style_context().add_class("headline")
        b_plus = Gtk.Button(label="+")
        b_pill.pack_start(b_minus, False, False, 4)
        b_pill.pack_start(b_val, True, True, 0)
        b_pill.pack_end(b_plus, False, False, 4)
        b_pill_box.pack_start(b_dur_lbl, False, False, 0)
        b_pill_box.pack_start(b_pill, False, False, 0)
        
        pills_row.pack_start(f_pill_box, True, True, 0)
        pills_row.pack_start(b_pill_box, True, True, 0)
        f_col.pack_start(pills_row, False, False, 0)
        
        f_hint = Gtk.Label(label="5 min break after focus.")
        f_hint.set_halign(Gtk.Align.START)
        f_hint.get_style_context().add_class("tiny")
        f_col.pack_start(f_hint, False, False, 2)
        
        row.pack_start(f_col, True, True, 0)
        parent.pack_start(row, True, True, 0)

    # --- VIEW 3: SYSTEM VIEW ---
    def build_system_view(self, parent):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(4)
        
        # Clock Header: "18:10", "Wed, 21 Oct"
        clk = Gtk.Label(label=time.strftime("%H:%M"))
        clk.set_halign(Gtk.Align.START)
        clk.override_font(Pango.FontDescription("30"))
        clk.get_style_context().add_class("tabular")
        
        d_lbl = Gtk.Label(label=time.strftime("%a, %d %b"))
        d_lbl.set_halign(Gtk.Align.START)
        d_lbl.get_style_context().add_class("muted")
        box.pack_start(clk, False, False, 0)
        box.pack_start(d_lbl, False, False, 0)
        
        # Subtabs: Overview, Hardware, Network, Storage, Processes
        subtabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        subtabs.set_margin_top(4)
        ov_btn = Gtk.Button(label="Overview")
        ov_btn.get_style_context().add_class("btn-pill")
        subtabs.pack_start(ov_btn, False, False, 0)
        for t in ["Hardware", "Network", "Storage", "Processes"]:
            btn = Gtk.Button(label=t)
            btn.get_style_context().add_class("icon-btn")
            subtabs.pack_start(btn, False, False, 0)
        box.pack_start(subtabs, False, False, 0)
        
        # CPU Row + Percentage
        cpu_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        cpu_row.set_margin_top(6)
        c_lbl = Gtk.Label(label="CPU")
        c_lbl.get_style_context().add_class("muted")
        self.sys_cpu_val = Gtk.Label(label=f"{self.cpu_pct:.1f}%")
        self.sys_cpu_val.get_style_context().add_class("headline")
        self.sys_cpu_val.get_style_context().add_class("tabular")
        cpu_row.pack_start(c_lbl, False, False, 0)
        cpu_row.pack_end(self.sys_cpu_val, False, False, 0)
        box.pack_start(cpu_row, False, False, 0)
        
        # Cairo Sparkline
        box.pack_start(self.cpu_sparkline, False, False, 0)
        
        sample_lbl = Gtk.Label(label="CPU · 60 second window · 2 second samples")
        sample_lbl.set_halign(Gtk.Align.START)
        sample_lbl.get_style_context().add_class("tiny")
        box.pack_start(sample_lbl, False, False, 0)
        
        # Memory Row: "Memory", "18.5 GiB / 31.9 GiB"
        mem_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        mem_row.set_margin_top(4)
        m_lbl = Gtk.Label(label="Memory")
        m_lbl.get_style_context().add_class("muted")
        self.sys_mem_val = Gtk.Label(label=f"{self.ram_used} GiB / {self.ram_total} GiB")
        self.sys_mem_val.get_style_context().add_class("headline")
        self.sys_mem_val.get_style_context().add_class("tabular")
        mem_row.pack_start(m_lbl, False, False, 0)
        mem_row.pack_end(self.sys_mem_val, False, False, 0)
        box.pack_start(mem_row, False, False, 0)
        
        # Memory thin white progress bar
        self.mem_bar = Gtk.ProgressBar()
        self.mem_bar.set_fraction(self.ram_pct / 100.0)
        box.pack_start(self.mem_bar, False, False, 0)
        
        # GPU Row
        gpu_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        gpu_row.set_margin_top(4)
        g_lbl = Gtk.Label(label="GPU")
        g_lbl.get_style_context().add_class("muted")
        g_val = Gtk.Label(label=f"{self.gpu_pct:.1f}%")
        g_val.get_style_context().add_class("headline")
        gpu_row.pack_start(g_lbl, False, False, 0)
        gpu_row.pack_end(g_val, False, False, 0)
        box.pack_start(gpu_row, False, False, 0)
        
        parent.pack_start(box, True, True, 0)

    # --- VIEW 4: WEATHER VIEW ---
    def build_weather_view(self, parent):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        
        # Header: Weather + City + Settings icon
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        h_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        w_title = Gtk.Label(label="Weather")
        w_title.set_halign(Gtk.Align.START)
        w_title.get_style_context().add_class("headline")
        self.w_city_lbl = Gtk.Label(label=self.weather_city)
        self.w_city_lbl.set_halign(Gtk.Align.START)
        self.w_city_lbl.get_style_context().add_class("muted")
        h_left.pack_start(w_title, False, False, 0)
        h_left.pack_start(self.w_city_lbl, False, False, 0)
        head.pack_start(h_left, False, False, 0)
        
        w_set = Gtk.Button()
        w_set.get_style_context().add_class("icon-btn")
        w_set.set_image(icon_image("settings", 15, "#8a8e99"))
        head.pack_end(w_set, False, False, 0)
        box.pack_start(head, False, False, 0)
        
        # Twilight Sky Card
        card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        card.get_style_context().add_class("btn-pill")
        card.set_size_request(-1, 100)
        
        c_left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c_left.set_valign(Gtk.Align.CENTER)
        c_tag = Gtk.Label(label="TODAY · DAYLIGHT")
        c_tag.set_halign(Gtk.Align.START)
        c_tag.get_style_context().add_class("tiny")
        
        self.w_temp_lbl = Gtk.Label(label=self.weather_temp)
        self.w_temp_lbl.set_halign(Gtk.Align.START)
        self.w_temp_lbl.override_font(Pango.FontDescription("32"))
        self.w_temp_lbl.get_style_context().add_class("tabular")
        c_left.pack_start(c_tag, False, False, 0)
        c_left.pack_start(self.w_temp_lbl, False, False, 0)
        card.pack_start(c_left, True, True, 10)
        
        # Illustrated Sun Art
        sun_lbl = Gtk.Label(label="☀️")
        sun_lbl.override_font(Pango.FontDescription("42"))
        card.pack_end(sun_lbl, False, False, 16)
        box.pack_start(card, False, False, 0)
        
        parent.pack_start(box, True, True, 0)

    # --- VIEW 5: TASKS VIEW ---
    def build_tasks_view(self, parent):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        t_lbl = Gtk.Label(label="Tasks")
        t_lbl.get_style_context().add_class("headline")
        head.pack_start(t_lbl, False, False, 0)
        box.pack_start(head, False, False, 0)
        
        # Add Input
        in_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.task_entry = Gtk.Entry()
        self.task_entry.set_placeholder_text("Add a task…")
        self.task_entry.connect("activate", self.add_task)
        add_b = Gtk.Button()
        add_b.get_style_context().add_class("icon-btn")
        add_b.set_image(icon_image("plus", 14, "#ffffff"))
        add_b.connect("clicked", self.add_task)
        in_row.pack_start(self.task_entry, True, True, 0)
        in_row.pack_start(add_b, False, False, 0)
        box.pack_start(in_row, False, False, 0)
        
        # Scroller
        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_size_request(-1, 180)
        
        self.tasks_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.render_task_items()
        scroller.add(self.tasks_list_box)
        box.pack_start(scroller, True, True, 0)
        
        parent.pack_start(box, True, True, 0)

    def render_task_items(self):
        for child in self.tasks_list_box.get_children():
            self.tasks_list_box.remove(child)
        for task in self.tasks:
            t_id = task.get("id")
            text = task.get("text", "")
            done = task.get("done", False)
            
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            chk = Gtk.Button()
            chk.get_style_context().add_class("icon-btn")
            chk.set_image(icon_image("check", 13, "#34c759" if done else "#797d8c"))
            chk.connect("clicked", lambda _, tid=t_id: self.toggle_task(tid))
            
            lbl = Gtk.Label(label=text)
            lbl.set_halign(Gtk.Align.START)
            lbl.set_ellipsize(Pango.EllipsizeMode.END)
            lbl.get_style_context().add_class("tiny" if done else "muted")
            
            del_b = Gtk.Button()
            del_b.get_style_context().add_class("icon-btn")
            del_b.set_image(icon_image("trash", 12, "#797d8c"))
            del_b.connect("clicked", lambda _, tid=t_id: self.delete_task(tid))
            
            row.pack_start(chk, False, False, 0)
            row.pack_start(lbl, True, True, 0)
            row.pack_end(del_b, False, False, 0)
            self.tasks_list_box.pack_start(row, False, False, 0)
        self.tasks_list_box.show_all()

    def add_task(self, *_):
        txt = self.task_entry.get_text().strip()
        if txt:
            new_id = int(time.time() * 1000)
            self.tasks.append({"id": new_id, "text": txt, "done": False})
            self.save_tasks()
            self.task_entry.set_text("")
            self.render_task_items()

    def toggle_task(self, tid):
        for t in self.tasks:
            if t.get("id") == tid:
                t["done"] = not t.get("done", False)
                break
        self.save_tasks()
        self.render_task_items()

    def delete_task(self, tid):
        self.tasks = [t for t in self.tasks if t.get("id") != tid]
        self.save_tasks()
        self.render_task_items()

    # --- VIEW 6: CLIPBOARD VIEW ---
    def build_clipboard_view(self, parent):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        head = Gtk.Label(label="Smart Clipboard")
        head.set_halign(Gtk.Align.START)
        head.get_style_context().add_class("headline")
        box.pack_start(head, False, False, 0)
        
        raw = read_clipboard_text()
        disp = (raw[:120] + "…") if len(raw) > 120 else (raw or "Clipboard vide ou non textuel")
        
        lbl = Gtk.Label(label=disp)
        lbl.set_line_wrap(True)
        lbl.set_halign(Gtk.Align.START)
        lbl.get_style_context().add_class("muted")
        box.pack_start(lbl, False, False, 6)
        
        clean_b = Gtk.Button(label="Clean URL (remove trackers)")
        clean_b.get_style_context().add_class("btn-pill")
        clean_b.set_image(icon_image("clean", 14, "#ffffff"))
        clean_b.connect("clicked", self.clean_clipboard)
        box.pack_start(clean_b, False, False, 0)
        
        parent.pack_start(box, True, True, 0)

    def clean_clipboard(self, *_):
        raw = read_clipboard_text()
        if not raw:
            command(["notify-send", "HyprScape", "Le presse-papiers ne contient pas de texte."])
            return
        cleaned = clean_url(raw)
        command(["wl-copy", cleaned])
        command(["notify-send", "HyprScape", "Pisteurs retirés de l’URL"])
        self.render_expanded()

    # --- MEDIA & MPRIS HELPERS ---
    def media_cmd(self, action: str):
        self.last_interaction = time.monotonic()
        command(["playerctl", action])
        self.refresh_media()

    def on_seek_change(self, scale, _scroll, value):
        self.last_interaction = time.monotonic()
        if self.track_length > 0:
            target = max(0.0, min(self.track_length, value * self.track_length))
            command(["playerctl", "position", f"{target:.1f}"])
        return False

    def refresh_media(self):
        status = command(["playerctl", "status"])
        self.is_playing = (status == "Playing")
        
        raw_meta = command(["playerctl", "metadata", "--format",
                            "{{title}}|{{artist}}|{{mpris:artUrl}}|{{position}}|{{mpris:length}}"])
        if raw_meta:
            parts = raw_meta.split("|")
            self.track_title = parts[0] if len(parts) > 0 else ""
            self.track_artist = parts[1] if len(parts) > 1 else ""
            art_url = parts[2] if len(parts) > 2 else ""
            pos_micro = float(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0.0
            len_micro = float(parts[4]) if len(parts) > 4 and parts[4].isdigit() else 0.0
            
            self.track_position = pos_micro / 1_000_000.0
            self.track_length = len_micro / 1_000_000.0
            
            if art_url != self.art_url:
                self.art_url = art_url
                self._load_art_pixbuf(art_url)
        else:
            self.track_title = ""
            self.track_artist = ""
            self.track_position = 0.0
            self.track_length = 0.0

        frac = 0.0
        if self.track_length > 0:
            frac = max(0.0, min(1.0, self.track_position / self.track_length))
            
        pos_str = f"{int(self.track_position // 60)}:{int(self.track_position % 60):02d}"
        len_str = f"{int(self.track_length // 60)}:{int(self.track_length % 60):02d}"
        
        if self.state == "peek":
            if hasattr(self, "peek_progress"):
                self.peek_progress.set_value(frac)
                self.peek_elapsed_lbl.set_text(pos_str)
                self.peek_duration_lbl.set_text(len_str)
                self.peek_title_lbl.set_text(self.track_title or "Aucune lecture")
                self.peek_artist_lbl.set_text(self.track_artist or "Lecteur média prêt")
        elif self.state == "expanded" and self.current_tab == "media":
            if hasattr(self, "exp_progress"):
                self.exp_progress.set_value(frac)
                self.exp_elapsed_lbl.set_text(pos_str)
                self.exp_duration_lbl.set_text(len_str)
                self.exp_title_lbl.set_text(self.track_title or "Aucune lecture")
                self.exp_artist_lbl.set_text(self.track_artist or "Lecteur média prêt")
                play_icon = "pause" if self.is_playing else "play"
                self.exp_play_btn.set_image(icon_image(play_icon, 22, "#000000"))

    def _load_art_pixbuf(self, url: str):
        if not url:
            self.art_pixbuf = None
            return
        def worker():
            try:
                local_path = ""
                if url.startswith("file://"):
                    local_path = urllib.parse.unquote(urllib.parse.urlparse(url).path)
                elif url.startswith("http://") or url.startswith("https://"):
                    tmp_art = "/tmp/hyprscape_art.jpg"
                    urllib.request.urlretrieve(url, tmp_art)
                    local_path = tmp_art
                if local_path and os.path.exists(local_path):
                    pb = GdkPixbuf.Pixbuf.new_from_file(local_path)
                    GLib.idle_add(self._set_art_pixbuf, pb)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def _set_art_pixbuf(self, pb):
        self.art_pixbuf = pb
        # Extract dominant color from artwork for ambient glow!
        try:
            small = pb.scale_simple(16, 16, GdkPixbuf.InterpType.BILINEAR)
            px = small.get_pixels()
            r_sum, g_sum, b_sum = 0, 0, 0
            n = len(px) // small.get_n_channels()
            ch = small.get_n_channels()
            for i in range(n):
                r_sum += px[i * ch]
                g_sum += px[i * ch + 1]
                b_sum += px[i * ch + 2]
            self.ambient_color = (r_sum / (n * 255.0), g_sum / (n * 255.0), b_sum / (n * 255.0))
        except Exception:
            pass

        if self.state == "glance":
            self.update_glance_media()
        elif self.state == "peek" and hasattr(self, "peek_art_img"):
            sub = pb.scale_simple(56, 56, GdkPixbuf.InterpType.BILINEAR)
            self.peek_art_img.set_from_pixbuf(sub)
        elif self.state == "expanded" and self.current_tab == "media" and hasattr(self, "exp_art_img"):
            sub = pb.scale_simple(88, 88, GdkPixbuf.InterpType.BILINEAR)
            self.exp_art_img.set_from_pixbuf(sub)
        self.window.queue_draw()
        return GLib.SOURCE_REMOVE

    def refresh_volume(self):
        vol_text = command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        if vol_text:
            parts = vol_text.split()
            if len(parts) >= 2:
                try:
                    vol = float(parts[1]) * 100
                    self.volume_level = int(vol)
                    self.is_muted = "MUTED" in vol_text
                    if hasattr(self, "vol_lbl"):
                        self.vol_lbl.set_text(f"{self.volume_level}%")
                except ValueError:
                    pass

    def on_volume_change(self, scale):
        self.last_interaction = time.monotonic()
        val = scale.get_value()
        self.volume_level = int(val)
        if hasattr(self, "vol_lbl"):
            self.vol_lbl.set_text(f"{self.volume_level}%")
        command(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{val / 100:.2f}"])

    def toggle_mute(self, *_):
        self.last_interaction = time.monotonic()
        command(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"])
        self.refresh_volume()

    # --- FOCUS & TIMER CONTROLS ---
    def toggle_timer(self, *_):
        self.last_interaction = time.monotonic()
        if self.timer_running:
            self.timer_running = False
            if self.timer_deadline:
                self.timer_duration = max(0, int(self.timer_deadline - time.monotonic()))
            self.timer_deadline = None
        else:
            self.timer_running = True
            self.timer_deadline = time.monotonic() + self.timer_duration

    def reset_timer(self, *_):
        self.last_interaction = time.monotonic()
        self.timer_running = False
        self.timer_duration = 5 * 60
        self.timer_deadline = None
        self.timer_dial.set_fraction(1.0)
        if hasattr(self, "t_digits"):
            self.t_digits.set_text("05:00")

    def adjust_timer(self, delta_m: int):
        self.last_interaction = time.monotonic()
        self.timer_duration = max(60, self.timer_duration + delta_m * 60)
        if hasattr(self, "t_digits"):
            self.t_digits.set_text(f"{self.timer_duration // 60:02d}:00")

    def toggle_focus(self, *_):
        self.last_interaction = time.monotonic()
        if self.focus_running:
            self.focus_running = False
            if self.focus_deadline:
                self.focus_duration = max(0, int(self.focus_deadline - time.monotonic()))
            self.focus_deadline = None
        else:
            self.focus_running = True
            self.focus_deadline = time.monotonic() + self.focus_duration

    def reset_focus(self, *_):
        self.last_interaction = time.monotonic()
        self.focus_running = False
        self.focus_duration = 25 * 60
        self.focus_deadline = None
        self.focus_dial.set_fraction(1.0)
        if hasattr(self, "f_digits"):
            self.f_digits.set_text("25:00")

    def adjust_focus(self, delta_m: int):
        self.last_interaction = time.monotonic()
        self.focus_duration = max(60, self.focus_duration + delta_m * 60)
        if hasattr(self, "f_digits"):
            self.f_digits.set_text(f"{self.focus_duration // 60:02d}:00")

    # --- SYSTEM & WEATHER HELPERS ---
    @staticmethod
    def _cpu_sample():
        try:
            values = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
            return sum(values), sum(values[:4])
        except Exception:
            return (0, 0)

    def sample_system(self):
        now = self._cpu_sample()
        total, idle = now[0] - self._cpu_prev[0], now[1] - self._cpu_prev[1]
        self._cpu_prev = now
        self.cpu_pct = round(100.0 * (1.0 - idle / total), 1) if total > 0 else 0.0
        self.cpu_sparkline.add_sample(self.cpu_pct)
        
        try:
            mem = {}
            for line in Path("/proc/meminfo").read_text().splitlines():
                k, v = line.split(":", 1)
                mem[k.strip()] = int(v.strip().split()[0])
            total_kb = mem.get("MemTotal", 1)
            avail_kb = mem.get("MemAvailable", 1)
            used_kb = total_kb - avail_kb
            self.ram_used = f"{used_kb / 1048576:.1f}"
            self.ram_total = f"{total_kb / 1048576:.1f}"
            self.ram_pct = round(100.0 * (used_kb / total_kb))
        except Exception:
            pass

        if self.state == "expanded" and self.current_tab == "system":
            if hasattr(self, "sys_cpu_val"):
                self.sys_cpu_val.set_text(f"{self.cpu_pct:.1f}%")
                self.sys_mem_val.set_text(f"{self.ram_used} GiB / {self.ram_total} GiB")
                self.mem_bar.set_fraction(self.ram_pct / 100.0)

    def fetch_weather(self):
        def worker():
            try:
                weather_cfg = self.config.get("weather", {})
                raw_latitude = weather_cfg.get("latitude")
                raw_longitude = weather_cfg.get("longitude")
                latitude = float(raw_latitude if raw_latitude is not None else 14.69)
                longitude = float(raw_longitude if raw_longitude is not None else -17.44)
                url = (f"https://api.open-meteo.com/v1/forecast?latitude={latitude}&longitude={longitude}"
                       "&current=temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m&timezone=auto")
                with urllib.request.urlopen(url, timeout=5) as response:
                    current = json.loads(response.read().decode())["current"]
                temp = f"{round(float(current.get('temperature_2m', 26)))}°"
                self.weather_temp = temp
                self.weather_city = str(weather_cfg.get("city") or "Dakar")
                GLib.idle_add(self._update_weather_ui)
            except Exception:
                pass
        threading.Thread(target=worker, daemon=True).start()

    def _update_weather_ui(self):
        if hasattr(self, "w_temp_lbl"):
            self.w_temp_lbl.set_text(self.weather_temp)
            self.w_city_lbl.set_text(self.weather_city)
        return GLib.SOURCE_REMOVE

    # --- FAST AND SLOW TIMERS ---
    def fast_tick(self):
        self.glance_wave.step(self.is_playing)
        if self.state == "peek":
            self.peek_wave.step(self.is_playing)
        elif self.state == "expanded" and self.current_tab == "media":
            self.expanded_wave.step(self.is_playing)
            
        if self.state == "expanded" and self.current_tab == "timer":
            if self.timer_running and self.timer_deadline:
                rem = max(0, int(self.timer_deadline - time.monotonic()))
                frac = rem / max(1, self.timer_duration)
                self.timer_dial.set_fraction(frac)
                if hasattr(self, "t_digits"):
                    self.t_digits.set_text(f"{rem // 60:02d}:{rem % 60:02d}")
                    
            if self.focus_running and self.focus_deadline:
                rem = max(0, int(self.focus_deadline - time.monotonic()))
                frac = rem / max(1, self.focus_duration)
                self.focus_dial.set_fraction(frac)
                if hasattr(self, "f_digits"):
                    self.f_digits.set_text(f"{rem // 60:02d}:{rem % 60:02d}")
        return GLib.SOURCE_CONTINUE

    def tick(self):
        if self.state == "glance":
            self.glance_clock.set_text(time.strftime("%H:%M"))
            self.update_glance_media()
        elif self.state == "peek":
            self.refresh_media()
            if self.peek_page_id == "system":
                self.sample_system()
            self._update_peek_summaries()
        elif self.state == "expanded":
            if self.current_tab == "media":
                self.refresh_media()
            elif self.current_tab == "system":
                self.sample_system()
            configured = int(self.config.get("auto_close_seconds", 4) or 0)
            timeout = max(2, configured) if self._dock_host_mode else configured
            settings_open = getattr(self, "settings_window", None) is not None and self.settings_window.get_visible()
            if timeout > 0 and not settings_open and time.monotonic() - self.last_interaction >= timeout:
                self.transition_to("glance")
        return GLib.SOURCE_CONTINUE


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Deblestia Bar Dynamic Island (HyprScape)")
    parser.add_argument("--monitor", help="Hyprland output name")
    parser.add_argument("--state", choices=("glance", "peek", "expanded"), default="glance")
    parser.add_argument("--dock-host", action="store_true", help="Hide collapsed glance behind Deblestia Bar pill")
    args = parser.parse_args()
    
    cfg = load_config()
    monitor = None
    monitor_name = args.monitor or cfg.get("monitor")
    if monitor_name:
        display = Gdk.Display.get_default()
        for i in range(display.get_n_monitors()):
            candidate = display.get_monitor(i)
            if candidate.get_connector() == monitor_name:
                monitor = candidate
                break
    app = HyprScape(monitor, dock_host=args.dock_host)
    if args.state != "glance":
        GLib.idle_add(lambda: (app.transition_to(args.state), False)[1])
    Gtk.main()


if __name__ == "__main__":
    main()
