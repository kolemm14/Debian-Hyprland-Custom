"""Custom Cairo widgets reproducing the PeriphX official mockup visuals."""

from __future__ import annotations

import colorsys
import math
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


def status_badge(text: str, level: str = "muted") -> Gtk.Label:
    css = {
        "ok": "periphx-badge-ok",
        "warn": "periphx-badge-warn",
        "error": "periphx-badge-error",
    }.get(level, "periphx-badge-muted")
    badge = Gtk.Label(label=text, halign=Gtk.Align.START, valign=Gtk.Align.CENTER)
    badge.add_css_class(css)
    return badge


class SensitivityCurve(Gtk.DrawingArea):
    """Interactive neon-red sensitivity curve graph (mirrors Mouse Studio)."""

    def __init__(self, on_change=None):
        super().__init__()
        self.set_content_width(360)
        self.set_content_height(140)
        self.set_hexpand(True)
        self.exponent = 1.0
        self.on_change = on_change
        self.set_draw_func(self._draw)

    def set_exponent(self, value: float) -> None:
        self.exponent = max(0.4, min(2.5, float(value)))
        self.queue_draw()
        if self.on_change:
            self.on_change(self.exponent)

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        pad = 14
        w = max(1, width - pad * 2)
        h = max(1, height - pad * 2)

        ctx.set_source_rgb(0.06, 0.06, 0.08)
        ctx.rectangle(0, 0, width, height)
        ctx.fill()

        # Subtle grid
        ctx.set_source_rgba(1.0, 1.0, 1.0, 0.07)
        ctx.set_line_width(1.0)
        for i in range(5):
            x = pad + (w * i / 4.0)
            y = pad + (h * i / 4.0)
            ctx.move_to(x, pad)
            ctx.line_to(x, pad + h)
            ctx.move_to(pad, y)
            ctx.line_to(pad + w, y)
        ctx.stroke()

        # Linear reference
        ctx.set_source_rgba(1.0, 1.0, 1.0, 0.14)
        ctx.set_dash([4.0, 4.0])
        ctx.move_to(pad, pad + h)
        ctx.line_to(pad + w, pad)
        ctx.stroke()
        ctx.set_dash([])

        # Neon red curve
        steps = 40
        ctx.set_source_rgba(0.95, 0.16, 0.22, 0.20)
        ctx.move_to(pad, pad + h)
        for i in range(steps + 1):
            t = i / steps
            y = t ** self.exponent
            ctx.line_to(pad + t * w, pad + h - y * h)
        ctx.line_to(pad + w, pad + h)
        ctx.close_path()
        ctx.fill()

        ctx.set_source_rgb(1.0, 0.17, 0.22)
        ctx.set_line_width(2.4)
        for i in range(steps + 1):
            t = i / steps
            y = t ** self.exponent
            px = pad + t * w
            py = pad + h - y * h
            if i == 0:
                ctx.move_to(px, py)
            else:
                ctx.line_to(px, py)
        ctx.stroke()

        # Control dots
        ctx.set_source_rgb(1.0, 0.25, 0.30)
        for i in range(6):
            t = i / 5.0
            y = t ** self.exponent
            ctx.arc(pad + t * w, pad + h - y * h, 4.0, 0, math.tau)
            ctx.fill()


class ColorWheel(Gtk.DrawingArea):
    """Interactive HSV color wheel (mirrors RGB Studio)."""

    def __init__(self, on_color=None):
        super().__init__()
        self.set_content_width(176)
        self.set_content_height(176)
        self.hue = 0.99
        self.sat = 0.90
        self.on_color = on_color
        self.set_draw_func(self._draw)

        click = Gtk.GestureClick()
        click.connect("pressed", self._on_click)
        self.add_controller(click)

    def current_hex(self) -> str:
        r, g, b = colorsys.hsv_to_rgb(self.hue, self.sat, 1.0)
        return f"#{int(r * 255):02x}{int(g * 255):02x}{int(b * 255):02x}"

    def _on_click(self, _gesture, _n_press, x: float, y: float) -> None:
        cx = self.get_width() / 2.0
        cy = self.get_height() / 2.0
        radius = min(cx, cy) - 8.0
        dx = x - cx
        dy = y - cy
        dist = math.hypot(dx, dy)
        if dist <= radius + 4:
            self.hue = (math.atan2(dy, dx) / math.tau) % 1.0
            self.sat = min(1.0, dist / max(1.0, radius))
            self.queue_draw()
            if self.on_color:
                self.on_color(self.current_hex())

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        outer = min(cx, cy) - 8.0
        inner = outer * 0.62

        # Draw ring segments
        segs = 72
        for i in range(segs):
            a0 = (i / segs) * math.tau
            a1 = ((i + 1.15) / segs) * math.tau
            r, g, b = colorsys.hsv_to_rgb(i / segs, 0.95, 1.0)
            ctx.set_source_rgb(r, g, b)
            ctx.arc(cx, cy, outer, a0, a1)
            ctx.arc_negative(cx, cy, inner, a1, a0)
            ctx.close_path()
            ctx.fill()

        # Inner preview circle
        r, g, b = colorsys.hsv_to_rgb(self.hue, self.sat, 1.0)
        ctx.set_source_rgb(r, g, b)
        ctx.arc(cx, cy, inner * 0.72, 0, math.tau)
        ctx.fill()
        ctx.set_source_rgba(1, 1, 1, 0.25)
        ctx.set_line_width(1.5)
        ctx.arc(cx, cy, inner * 0.72, 0, math.tau)
        ctx.stroke()

        # Marker dot
        angle = self.hue * math.tau
        mr = inner + (outer - inner) * 0.5
        mx = cx + math.cos(angle) * mr
        my = cy + math.sin(angle) * mr
        ctx.set_source_rgb(1, 1, 1)
        ctx.arc(mx, my, 6.0, 0, math.tau)
        ctx.fill()
        ctx.set_source_rgb(0.08, 0.08, 0.10)
        ctx.set_line_width(2.0)
        ctx.arc(mx, my, 6.0, 0, math.tau)
        ctx.stroke()


class StickVisualizer(Gtk.DrawingArea):
    """Real-time analog stick radar with deadzone ring (mirrors Controller Studio)."""

    def __init__(self, label: str = "Stick"):
        super().__init__()
        self.label = label
        self.x = 0.0
        self.y = 0.0
        self.deadzone = 0.05
        self.set_content_width(150)
        self.set_content_height(150)
        self.set_draw_func(self._draw)

    def update(self, x: float | None = None, y: float | None = None, deadzone: float | None = None) -> None:
        if x is not None:
            self.x = max(-1.0, min(1.0, float(x)))
        if y is not None:
            self.y = max(-1.0, min(1.0, float(y)))
        if deadzone is not None:
            self.deadzone = max(0.0, min(0.45, float(deadzone)))
        self.queue_draw()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        radius = min(cx, cy) - 10.0

        # Outer ring
        ctx.set_source_rgb(0.07, 0.07, 0.09)
        ctx.arc(cx, cy, radius, 0, math.tau)
        ctx.fill()
        ctx.set_source_rgb(0.22, 0.22, 0.27)
        ctx.set_line_width(1.6)
        ctx.arc(cx, cy, radius, 0, math.tau)
        ctx.stroke()

        # Crosshair
        ctx.set_source_rgba(1, 1, 1, 0.12)
        ctx.set_line_width(1.0)
        ctx.move_to(cx - radius, cy)
        ctx.line_to(cx + radius, cy)
        ctx.move_to(cx, cy - radius)
        ctx.line_to(cx, cy + radius)
        ctx.stroke()

        # Deadzone ring
        if self.deadzone > 0:
            ctx.set_source_rgba(0.95, 0.16, 0.22, 0.22)
            ctx.arc(cx, cy, radius * self.deadzone, 0, math.tau)
            ctx.fill()
            ctx.set_source_rgba(0.95, 0.16, 0.22, 0.65)
            ctx.arc(cx, cy, radius * self.deadzone, 0, math.tau)
            ctx.stroke()

        # Stick dot
        px = cx + self.x * (radius - 6)
        py = cy + self.y * (radius - 6)
        ctx.set_source_rgb(1.0, 0.17, 0.22)
        ctx.arc(px, py, 7.0, 0, math.tau)
        ctx.fill()
        ctx.set_source_rgb(1, 1, 1)
        ctx.set_line_width(1.5)
        ctx.arc(px, py, 7.0, 0, math.tau)
        ctx.stroke()


class MouseActivityVisualizer(Gtk.DrawingArea):
    """Live pointer and button activity from the selected evdev mouse stream."""

    def __init__(self, on_update=None):
        super().__init__()
        self.set_content_width(420)
        self.set_content_height(230)
        self.set_hexpand(True)
        self.x = 0.5
        self.y = 0.5
        self.buttons: set[str] = set()
        self.trail: list[tuple[float, float]] = []
        self.movement_events = 0
        self.clicks = 0
        self.has_data = False
        self.on_update = on_update
        self.set_draw_func(self._draw)

    def update_event(
        self,
        control: str,
        raw_value: int = 0,
        state: str | None = None,
        normalized: float | None = None,
    ) -> None:
        self.has_data = True
        if control == "mouse.absolute.x" and normalized is not None:
            self.x = max(0.04, min(0.96, (normalized + 1.0) / 2.0))
            self.movement_events += 1
        elif control == "mouse.absolute.y" and normalized is not None:
            self.y = max(0.08, min(0.92, (normalized + 1.0) / 2.0))
            self.movement_events += 1
        elif control == "mouse.relative.x":
            self.x = max(0.04, min(0.96, self.x + raw_value * 0.003))
            self.movement_events += 1
        elif control == "mouse.relative.y":
            self.y = max(0.08, min(0.92, self.y + raw_value * 0.003))
            self.movement_events += 1
        elif control.startswith("mouse.button."):
            button = control.rsplit(".", 1)[-1]
            if state in ("pressed", "repeated"):
                if button not in self.buttons:
                    self.clicks += 1
                self.buttons.add(button)
            else:
                self.buttons.discard(button)
        self.trail.append((self.x, self.y))
        del self.trail[:-24]
        self.queue_draw()
        if self.on_update:
            self.on_update(self.movement_events, self.clicks)

    def reset(self) -> None:
        self.x = 0.5
        self.y = 0.5
        self.buttons.clear()
        self.trail.clear()
        self.movement_events = 0
        self.clicks = 0
        self.has_data = False
        self.queue_draw()
        if self.on_update:
            self.on_update(0, 0)

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        ctx.set_source_rgb(0.055, 0.055, 0.065)
        ctx.rectangle(0, 0, width, height)
        ctx.fill()
        pad = 18
        ctx.set_source_rgba(1, 1, 1, 0.055)
        ctx.set_line_width(1)
        for i in range(1, 8):
            x = pad + (width - pad * 2) * i / 8
            ctx.move_to(x, pad)
            ctx.line_to(x, height - pad)
        for i in range(1, 4):
            y = pad + (height - pad * 2) * i / 4
            ctx.move_to(pad, y)
            ctx.line_to(width - pad, y)
        ctx.stroke()

        ctx.set_source_rgb(0.25, 0.25, 0.30)
        ctx.rectangle(pad, pad, width - pad * 2, height - pad * 2)
        ctx.stroke()

        if self.has_data:
            for index, (tx, ty) in enumerate(self.trail[:-1]):
                alpha = 0.08 + 0.35 * index / max(1, len(self.trail) - 1)
                ctx.set_source_rgba(1.0, 0.12, 0.18, alpha)
                ctx.arc(pad + tx * (width - pad * 2), pad + ty * (height - pad * 2), 2.5, 0, math.tau)
                ctx.fill()
            px = pad + self.x * (width - pad * 2)
            py = pad + self.y * (height - pad * 2)
            ctx.set_source_rgba(1.0, 0.12, 0.18, 0.20)
            ctx.arc(px, py, 13, 0, math.tau)
            ctx.fill()
            ctx.set_source_rgb(1.0, 0.16, 0.22)
            ctx.arc(px, py, 5, 0, math.tau)
            ctx.fill()
        else:
            ctx.set_source_rgb(0.62, 0.62, 0.68)
            ctx.select_font_face("Sans", 0, 0)
            ctx.set_font_size(13)
            ctx.move_to(pad + 12, height / 2)
            ctx.show_text("Démarrez le suivi pour voir les mouvements réels")

        start_x = width - 126
        for index, (key, label) in enumerate((("left", "G"), ("middle", "M"), ("right", "D"))):
            cx = start_x + index * 38
            cy = height - 10
            if key in self.buttons:
                ctx.set_source_rgb(0.92, 0.13, 0.20)
            else:
                ctx.set_source_rgb(0.19, 0.19, 0.23)
            ctx.arc(cx, cy, 12, 0, math.tau)
            ctx.fill()
            ctx.set_source_rgb(1, 1, 1)
            ctx.set_font_size(10)
            ctx.move_to(cx - 3, cy + 4)
            ctx.show_text(label)


CONTROLLER_MODEL_LABELS: dict[str, dict[str, str]] = {
    "playstation": {
        "badge": "PLAYSTATION",
        "south": "×", "east": "○", "west": "□", "north": "△",
        "lb": "L1", "rb": "R1", "lt": "L2", "rt": "R2",
        "ls": "L3", "rs": "R3", "select": "Share", "start": "Opt", "mode": "PS",
    },
    "xbox": {
        "badge": "XBOX",
        "south": "A", "east": "B", "west": "X", "north": "Y",
        "lb": "LB", "rb": "RB", "lt": "LT", "rt": "RT",
        "ls": "LS", "rs": "RS", "select": "View", "start": "Menu", "mode": "X",
    },
    "nintendo": {
        "badge": "NINTENDO",
        "south": "B", "east": "A", "west": "Y", "north": "X",
        "lb": "L", "rb": "R", "lt": "ZL", "rt": "ZR",
        "ls": "LS", "rs": "RS", "select": "−", "start": "+", "mode": "⌂",
    },
    "generic": {
        "badge": "MANETTE",
        "south": "A", "east": "B", "west": "X", "north": "Y",
        "lb": "LB", "rb": "RB", "lt": "LT", "rt": "RT",
        "ls": "LS", "rs": "RS", "select": "Sel", "start": "Start", "mode": "Mode",
    },
}


def detect_controller_model(device: dict | None) -> str:
    """Detect controller visual family from VID/PID and kernel device name."""
    if not device:
        return "generic"
    vid = str(device.get("vendor_id") or "").lower().removeprefix("0x")
    pid = str(device.get("product_id") or "").lower().removeprefix("0x")
    name = str(device.get("name") or "").lower()
    if vid == "054c" or (vid == "2563" and pid == "0575"):
        return "playstation"
    if any(k in name for k in ("playstation", "dualshock", "dualsense", "ps3", "ps4", "ps5", "shanwan", "zd-v")):
        return "playstation"
    if vid == "045e" or any(k in name for k in ("xbox", "xinput", "x-box")):
        return "xbox"
    if vid == "057e" or any(k in name for k in ("nintendo", "switch", "pro controller", "joy-con")):
        return "nintendo"
    return "generic"


def detect_controller_icon_name(device: dict | None) -> str | None:
    """Return the exact Haptika SVG icon stem for a detected controller model."""
    if not device:
        return None
    vid = str(device.get("vendor_id") or "").lower().removeprefix("0x")
    pid = str(device.get("product_id") or "").lower().removeprefix("0x")
    name = str(device.get("name") or "").lower()
    if vid == "054c":
        if pid in ("0ce6", "0df2"):
            return "ps5"
        if pid in ("05c4", "09cc", "0ba0"):
            return "ps4"
        if pid == "0268":
            return "ps3"
        return "ps4"
    if (vid == "2563" and pid == "0575") or vid == "1949":
        return "ps3"
    if vid == "045e":
        if pid in ("028e", "028f", "0291", "0719"):
            return "xbox-360"
        if pid in ("0b12", "0b13", "0b20"):
            return "xbox-series-x"
        if pid in ("02d1", "02dd", "02e3", "02ea", "02fd", "02ff"):
            return "xbox-one"
        return "xbox"
    if vid == "057e":
        if pid == "2009" or "pro controller" in name:
            return "switch-pro"
        if "joy-con" in name:
            return "joy-cons"
        return "switch-pro"
    if "dualsense" in name or "ps5" in name:
        return "ps5"
    if "dualshock 4" in name or "ps4" in name:
        return "ps4"
    if "playstation" in name or "ps3" in name or "shanwan" in name or "zd-v" in name:
        return "ps3"
    if "xbox 360" in name:
        return "xbox-360"
    if "xbox series" in name:
        return "xbox-series-x"
    if "xbox one" in name:
        return "xbox-one"
    if "xbox" in name:
        return "xbox"
    if "stadia" in name:
        return "stadia"
    if "gamecube" in name:
        return "gamecube"
    if "switch" in name or "nintendo" in name:
        return "switch-pro"
    return None


class TriggerBar(Gtk.DrawingArea):
    """Haptika-inspired live analog/digital trigger pressure bar."""

    def __init__(self, label: str = "LT"):
        super().__init__()
        self.label = label
        self.value = 0.0
        self.set_content_width(170)
        self.set_content_height(32)
        self.set_hexpand(True)
        self.set_draw_func(self._draw)

    def update(self, value: float, label: str | None = None) -> None:
        self.value = max(0.0, min(1.0, float(value)))
        if label is not None:
            self.label = label
        self.queue_draw()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        pad = 2.0
        bar_x = 34.0
        bar_w = max(20.0, width - bar_x - 42.0)
        bar_h = height - pad * 2 - 8.0
        bar_y = (height - bar_h) / 2.0

        # Left label
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(11.0)
        ctx.set_source_rgb(0.90, 0.90, 0.94)
        ctx.move_to(2.0, height / 2.0 + 4.0)
        ctx.show_text(self.label)

        # Track
        r = 6.0
        ctx.new_sub_path()
        ctx.arc(bar_x + bar_w - r, bar_y + r, r, -math.pi / 2, 0)
        ctx.arc(bar_x + bar_w - r, bar_y + bar_h - r, r, 0, math.pi / 2)
        ctx.arc(bar_x + r, bar_y + bar_h - r, r, math.pi / 2, math.pi)
        ctx.arc(bar_x + r, bar_y + r, r, math.pi, 3 * math.pi / 2)
        ctx.close_path()
        ctx.set_source_rgb(0.08, 0.08, 0.11)
        ctx.fill_preserve()
        ctx.set_source_rgb(0.24, 0.24, 0.30)
        ctx.set_line_width(1.2)
        ctx.stroke()

        # Fill
        if self.value > 0.01:
            fw = max(6.0, bar_w * self.value)
            ctx.new_sub_path()
            ctx.arc(bar_x + fw - r, bar_y + r, min(r, fw / 2), -math.pi / 2, 0)
            ctx.arc(bar_x + fw - r, bar_y + bar_h - r, min(r, fw / 2), 0, math.pi / 2)
            ctx.arc(bar_x + r, bar_y + bar_h - r, min(r, fw / 2), math.pi / 2, math.pi)
            ctx.arc(bar_x + r, bar_y + r, min(r, fw / 2), math.pi, 3 * math.pi / 2)
            ctx.close_path()
            grad = cairo.LinearGradient(bar_x, 0, bar_x + fw, 0)
            grad.add_color_stop_rgb(0, 0.72, 0.08, 0.14)
            grad.add_color_stop_rgb(1, 1.0, 0.22, 0.28)
            ctx.set_source(grad)
            ctx.fill()

        # Percentage readout
        ctx.set_font_size(10.5)
        ctx.set_source_rgb(0.82, 0.82, 0.88)
        ctx.move_to(bar_x + bar_w + 8.0, height / 2.0 + 4.0)
        ctx.show_text(f"{round(self.value * 100)}%")


class TiltIndicator(Gtk.DrawingArea):
    """Haptika-inspired motion/gyro tilt indicator (shows neutral when no sensor reports)."""

    def __init__(self):
        super().__init__()
        self.pitch = 0.0
        self.roll = 0.0
        self.has_sensor = False
        self.set_content_width(140)
        self.set_content_height(100)
        self.set_draw_func(self._draw)

    def update(self, pitch: float | None = None, roll: float | None = None, has_sensor: bool = True) -> None:
        self.has_sensor = has_sensor
        if pitch is not None:
            self.pitch = max(-1.0, min(1.0, float(pitch)))
        if roll is not None:
            self.roll = max(-1.0, min(1.0, float(roll)))
        self.queue_draw()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0 - 6.0
        r = min(cx, cy) - 8.0
        ctx.set_source_rgb(0.07, 0.07, 0.09)
        ctx.arc(cx, cy, r, 0, math.tau)
        ctx.fill_preserve()
        ctx.set_source_rgb(0.24, 0.24, 0.30)
        ctx.set_line_width(1.4)
        ctx.stroke()

        ctx.save()
        ctx.translate(cx, cy + self.pitch * (r * 0.45))
        ctx.rotate(self.roll * 0.7)
        ctx.set_source_rgba(0.95, 0.16, 0.22, 0.85 if self.has_sensor else 0.30)
        ctx.set_line_width(2.2)
        ctx.move_to(-r * 0.72, 0)
        ctx.line_to(r * 0.72, 0)
        ctx.stroke()
        ctx.restore()

        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        ctx.set_font_size(9.5)
        ctx.set_source_rgba(0.75, 0.75, 0.82, 0.85)
        txt = "Capteur actif" if self.has_sensor else "Gyro non détecté"
        ext = ctx.text_extents(txt)
        ctx.move_to(cx - ext.width / 2.0, height - 4.0)
        ctx.show_text(txt)


class GyroPreview3D(Gtk.DrawingArea):
    """Real CC0 GLB 3D controller viewer driven by quaternion rotation + Cairo/NumPy."""

    def __init__(self, lod: str = "lod2"):
        super().__init__()
        self.quat = (1.0, 0.0, 0.0, 0.0)
        self.pitch_deg = 0.0
        self.roll_deg = 0.0
        self.yaw_deg = 0.0
        self.active = False
        self.show_grid = True
        self.show_axes = True
        self.cam_yaw = 0.0
        self.cam_pitch = 22.0
        self.lod = lod
        self._mesh = None
        self._np = None
        self._gs = None
        self._tri_sharp_edges = None
        self._cached_surface = None
        self._cached_key = None
        self.set_content_width(360)
        self.set_content_height(240)
        self.set_hexpand(True)
        self.set_draw_func(self._draw)
        self._load_lod(lod)

    def _build_crease_cache(self) -> None:
        """Precompute per-triangle sharp crease edge flags for occlusion-correct contours."""
        if self._mesh is None or self._np is None:
            self._tri_sharp_edges = None
            return
        np = self._np
        verts = self._mesh.vertices
        tris = self._mesh.triangles
        normals = self._mesh.face_normals
        rounded = np.round(verts * 2000.0).astype(np.int64)
        _, inv = np.unique(rounded, axis=0, return_inverse=True)
        inv_list = inv.tolist()
        tris_list = tris.tolist()

        # Map canonical edge -> list of (face_idx, local_edge_idx)
        edge_map: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for fi, t in enumerate(tris_list):
            c0, c1, c2 = inv_list[t[0]], inv_list[t[1]], inv_list[t[2]]
            for le, (ca, cb) in enumerate(((c0, c1), (c1, c2), (c2, c0))):
                if ca == cb:
                    continue
                key = (ca, cb) if ca < cb else (cb, ca)
                lst = edge_map.get(key)
                if lst is None:
                    edge_map[key] = [(fi, le)]
                elif len(lst) < 2:
                    lst.append((fi, le))

        flags = np.zeros((len(tris_list), 3), dtype=np.bool_)
        cos_thresh = math.cos(math.radians(28.0))
        for lst in edge_map.values():
            if len(lst) == 1:
                f0, le0 = lst[0]
                flags[f0, le0] = True
            else:
                (f0, le0), (f1, le1) = lst[0], lst[1]
                n0, n1 = normals[f0], normals[f1]
                if float(n0[0] * n1[0] + n0[1] * n1[1] + n0[2] * n1[2]) < cos_thresh:
                    flags[f0, le0] = True
                    flags[f1, le1] = True
        self._tri_sharp_edges = flags

    def _load_lod(self, lod: str) -> None:
        try:
            import numpy as np
            from backends import gyro_studio as gs
            self._np = np
            self._gs = gs
            path = gs.lod_path(lod)
            if path.is_file():
                self._mesh = gs.load_glb_mesh(path)
                self.lod = lod
                self._build_crease_cache()
        except Exception:
            self._mesh = None
            self._tri_sharp_edges = None

    def set_lod(self, lod: str) -> None:
        self._load_lod(lod)
        self._model_tag = "CC0"
        self.queue_draw()

    def set_model_path(self, path: str | Path, label: str | None = None, *, origin: str = "cc0_library") -> bool:
        try:
            if self._gs is None:
                import numpy as np
                from backends import gyro_studio as gs
                self._np = np
                self._gs = gs
            p = Path(path)
            if p.is_file():
                self._mesh = self._gs.load_glb_mesh(p)
                self._build_crease_cache()
                if label:
                    self.lod = label
                self._model_tag = "CC0" if origin == "cc0_library" else "COMMUNAUTAIRE"
                self.queue_draw()
                return True
        except Exception:
            return False
        return False

    def set_camera(self, pitch_deg: float, yaw_deg: float) -> None:
        self.cam_pitch = float(pitch_deg)
        self.cam_yaw = float(yaw_deg)
        self.queue_draw()

    def set_overlays(self, *, show_grid: bool | None = None, show_axes: bool | None = None) -> None:
        if show_grid is not None:
            self.show_grid = bool(show_grid)
        if show_axes is not None:
            self.show_axes = bool(show_axes)
        self.queue_draw()

    def update_quaternion(self, quat: tuple[float, float, float, float], *, active: bool = True) -> None:
        self.quat = quat
        if self._gs is not None:
            self.pitch_deg, self.roll_deg, self.yaw_deg = self._gs.quat_to_euler_deg(quat)
        self.active = active
        self.queue_draw()

    def update(self, pitch_deg: float = 0.0, roll_deg: float = 0.0, yaw_deg: float = 0.0, active: bool = True) -> None:
        self.pitch_deg = max(-85.0, min(85.0, float(pitch_deg)))
        self.roll_deg = max(-85.0, min(85.0, float(roll_deg)))
        self.yaw_deg = float(yaw_deg) % 360.0
        if self._gs is not None:
            self.quat = self._gs.quat_from_euler_deg(self.pitch_deg, self.roll_deg, self.yaw_deg)
        self.active = active
        self.queue_draw()

    def _project_pts(self, pts, cx: float, cy: float, scale: float):
        np = self._np
        dist = 3.8
        z = pts[:, 2]
        p = dist / np.maximum(0.8, dist - z)
        sx = cx + pts[:, 0] * scale * p
        sy = cy - pts[:, 1] * scale * p
        return sx, sy, z

    def _draw_grid_and_axes(self, ctx, width: int, height: int, cx: float, cy: float, scale: float, cam_r) -> None:
        np = self._np
        if self.show_grid:
            ctx.set_source_rgba(0.24, 0.26, 0.34, 0.42)
            ctx.set_line_width(1.0)
            y_floor = -0.78
            for g in np.linspace(-1.5, 1.5, 7):
                p1 = np.array([[g, y_floor, -1.5], [g, y_floor, 1.5]], dtype=np.float32) @ cam_r.T
                p2 = np.array([[-1.5, y_floor, g], [1.5, y_floor, g]], dtype=np.float32) @ cam_r.T
                for seg in (p1, p2):
                    sx, sy, _ = self._project_pts(seg, cx, cy, scale)
                    ctx.move_to(float(sx[0]), float(sy[0]))
                    ctx.line_to(float(sx[1]), float(sy[1]))
            ctx.stroke()

        if self.show_axes:
            axes = [
                (np.array([[0.0, 0.0, 0.0], [1.25, 0.0, 0.0]], dtype=np.float32), (0.95, 0.28, 0.32), "X"),
                (np.array([[0.0, 0.0, 0.0], [0.0, 1.15, 0.0]], dtype=np.float32), (0.28, 0.88, 0.46), "Y"),
                (np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 1.25]], dtype=np.float32), (0.30, 0.62, 0.98), "Z"),
            ]
            ctx.set_line_width(1.6)
            ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            ctx.set_font_size(10.0)
            for seg, color, label in axes:
                rot = seg @ cam_r.T
                sx, sy, _ = self._project_pts(rot, cx, cy, scale)
                ctx.set_source_rgba(color[0], color[1], color[2], 0.85)
                ctx.move_to(float(sx[0]), float(sy[0]))
                ctx.line_to(float(sx[1]), float(sy[1]))
                ctx.stroke()
                ctx.move_to(float(sx[1]) + 3.0, float(sy[1]) + 3.0)
                ctx.show_text(label)

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        if width <= 0 or height <= 0:
            return
        render_key = (
            int(width),
            int(height),
            self.lod,
            getattr(self, "_model_tag", "CC0"),
            id(self._mesh),
            self.active,
            self.show_grid,
            self.show_axes,
            round(self.cam_pitch, 1),
            round(self.cam_yaw, 1),
            tuple(round(float(v), 3) for v in self.quat),
        )
        if self._cached_surface is not None and self._cached_key == render_key:
            ctx.set_source_surface(self._cached_surface, 0, 0)
            ctx.paint()
            return

        target_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(width), int(height))
        tctx = cairo.Context(target_surf)
        self._draw_scene(tctx, width, height)
        self._cached_surface = target_surf
        self._cached_key = render_key
        ctx.set_source_surface(target_surf, 0, 0)
        ctx.paint()

    def _draw_scene(self, ctx, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0 + 4.0
        scale = min(width * 0.30, height * 0.44)

        ctx.set_source_rgb(0.055, 0.058, 0.075)
        ctx.rectangle(0, 0, width, height)
        ctx.fill()

        if self._mesh is None or self._np is None or self._gs is None:
            ctx.set_source_rgba(0.85, 0.85, 0.90, 0.85)
            ctx.move_to(16, cy)
            ctx.show_text("Modèle 3D GLB introuvable (assets/3d/controllers/low-poly/).")
            return

        np = self._np
        gs = self._gs
        cam_q = gs.quat_from_euler_deg(self.cam_pitch, 0.0, self.cam_yaw)
        cam_r = gs.quat_to_rotation_matrix(cam_q)
        obj_r = gs.quat_to_rotation_matrix(self.quat)
        total_r = cam_r @ obj_r

        self._draw_grid_and_axes(ctx, width, height, cx, cy, scale, cam_r)

        # Subtle ground shadow ellipse
        ctx.save()
        ctx.translate(cx, cy + scale * 0.78)
        ctx.scale(scale * 0.95, scale * 0.22)
        ctx.set_source_rgba(0.0, 0.0, 0.0, 0.42)
        ctx.arc(0, 0, 1.0, 0, math.tau)
        ctx.fill()
        ctx.restore()

        # Vectorized GLB mesh transform, backface culling & painter's sort
        verts = self._mesh.vertices @ total_r.T
        normals = self._mesh.face_normals @ total_r.T
        tris = self._mesh.triangles

        # Cull backfaces (camera looks down -Z so visible faces have normal.z > -0.05)
        visible_mask = normals[:, 2] > -0.05
        vis_tris = tris[visible_mask]
        vis_normals = normals[visible_mask]
        if vis_tris.shape[0] == 0:
            return

        sx, sy, vz = self._project_pts(verts, cx, cy, scale)
        depths = (vz[vis_tris[:, 0]] + vz[vis_tris[:, 1]] + vz[vis_tris[:, 2]]) * (1.0 / 3.0)
        order = np.argsort(depths)  # back-to-front

        # Two-point neutral studio lighting (key + soft fill) for crisp geometric relief
        light_dir = np.array([0.42, 0.72, 0.55], dtype=np.float32)
        light_dir /= np.linalg.norm(light_dir)
        fill_dir = np.array([-0.60, -0.25, 0.65], dtype=np.float32)
        fill_dir /= np.linalg.norm(fill_dir)
        ndotl = np.clip(vis_normals @ light_dir, 0.0, 1.0)
        nfill = np.clip(vis_normals @ fill_dir, 0.0, 1.0)
        rim = np.clip(1.0 - np.abs(vis_normals[:, 2]), 0.0, 1.0) * 0.22

        base_r, base_g, base_b = (0.31, 0.33, 0.39) if not self.active else (0.32, 0.34, 0.42)
        accent_r, accent_g, accent_b = (0.98, 0.20, 0.28)

        # Subtle depth lift so foreground sticks/buttons separate from grips
        z_min = float(depths[order[0]])
        z_span = max(1e-4, float(depths[order[-1]]) - z_min)
        vis_flags = self._tri_sharp_edges[visible_mask] if self._tri_sharp_edges is not None else None

        for idx in order:
            t = vis_tris[idx]
            d_lift = 0.88 + 0.16 * ((float(depths[idx]) - z_min) / z_span)
            lit = float((0.20 + 0.78 * ndotl[idx] + 0.26 * nfill[idx]) * d_lift)
            rm = float(rim[idx]) if self.active else float(rim[idx] * 0.16)
            r = min(1.0, base_r * lit + accent_r * rm * 0.60)
            g = min(1.0, base_g * lit + accent_g * rm * 0.20)
            b = min(1.0, base_b * lit + accent_b * rm * 0.24)
            x0, y0 = float(sx[t[0]]), float(sy[t[0]])
            x1, y1 = float(sx[t[1]]), float(sy[t[1]])
            x2, y2 = float(sx[t[2]]), float(sy[t[2]])
            ctx.set_line_width(0.45)
            ctx.set_source_rgb(r, g, b)
            ctx.move_to(x0, y0)
            ctx.line_to(x1, y1)
            ctx.line_to(x2, y2)
            ctx.close_path()
            ctx.fill_preserve()
            ctx.stroke()

            # Draw sharp crease edges immediately per triangle for exact occlusion
            if vis_flags is not None:
                e0, e1, e2 = vis_flags[idx]
                if e0 or e1 or e2:
                    ctx.set_line_width(0.75)
                    ctx.set_source_rgba(0.03, 0.035, 0.055, 0.62)
                    if e0:
                        ctx.move_to(x0, y0)
                        ctx.line_to(x1, y1)
                    if e1:
                        ctx.move_to(x1, y1)
                        ctx.line_to(x2, y2)
                    if e2:
                        ctx.move_to(x2, y2)
                        ctx.line_to(x0, y0)
                    ctx.stroke()

        # Compact HUD overlay
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        ctx.set_font_size(10.0)
        ctx.set_source_rgba(0.95, 0.22, 0.28, 0.95) if self.active else ctx.set_source_rgba(0.75, 0.78, 0.86, 0.85)
        tag = getattr(self, "_model_tag", "CC0")
        status_txt = f"GYRO 3D EN DIRECT · {self.lod.upper()} ({self._mesh.triangle_count} tris)" if self.active else f"MANETTE 3D {tag} · {self.lod.upper()} ({self._mesh.triangle_count} tris)"
        ctx.move_to(12, 18)
        ctx.show_text(status_txt)


class BatteryRing(Gtk.DrawingArea):
    """Circular battery gauge (green/amber/red arc, muted ring when unknown)."""

    def __init__(self, percent: int | None = None, charging: bool = False, size: int = 58):
        super().__init__()
        self.percent = percent if (isinstance(percent, int) and 0 <= percent <= 100) else None
        self.charging = bool(charging)
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        cx = width / 2.0
        cy = height / 2.0
        line_w = max(4.0, width * 0.085)
        radius = min(cx, cy) - line_w / 2.0 - 2.0

        # Background track
        ctx.new_path()
        ctx.set_source_rgba(0.45, 0.45, 0.52, 0.30)
        ctx.set_line_width(line_w)
        ctx.arc(cx, cy, radius, 0, math.tau)
        ctx.stroke()

        # Active percentage arc
        if self.percent is not None:
            if self.charging or self.percent >= 40:
                color = (0.19, 0.82, 0.35)
            elif self.percent >= 20:
                color = (1.0, 0.62, 0.04)
            else:
                color = (1.0, 0.23, 0.19)
            if self.percent > 0:
                start = -math.pi / 2.0
                end = start + (self.percent / 100.0) * math.tau
                ctx.new_path()
                ctx.set_source_rgb(*color)
                ctx.set_line_width(line_w)
                ctx.set_line_cap(cairo.LINE_CAP_ROUND)
                ctx.arc(cx, cy, radius, start, end)
                ctx.stroke()


class ControllerVisualizer(Gtk.DrawingArea):
    """Adaptive 3D-shaded gamepad preview inspired by DS4Windows."""

    def __init__(self):
        super().__init__()
        self.model = "generic"
        self.left_x = 0.0
        self.left_y = 0.0
        self.right_x = 0.0
        self.right_y = 0.0
        self.lt = 0.0
        self.rt = 0.0
        self.dpad_x = 0.0
        self.dpad_y = 0.0
        self.deadzone = 0.05
        self.pressed: set[str] = set()
        self.set_content_width(520)
        self.set_content_height(275)
        self.set_hexpand(True)
        self.set_draw_func(self._draw)

    def set_model(self, model: str) -> None:
        self.model = model if model in CONTROLLER_MODEL_LABELS else "generic"
        self.queue_draw()

    def set_deadzone(self, deadzone: float) -> None:
        self.deadzone = max(0.0, min(0.45, float(deadzone)))
        self.queue_draw()

    def set_button(self, token: str, is_pressed: bool) -> None:
        if is_pressed:
            self.pressed.add(token)
        else:
            self.pressed.discard(token)
        self.queue_draw()

    def set_trigger(self, side: str, value: float) -> None:
        clamped = max(0.0, min(1.0, float(value)))
        if side == "left":
            self.lt = clamped
        else:
            self.rt = clamped
        self.queue_draw()

    def set_stick(self, side: str, x: float | None = None, y: float | None = None) -> None:
        if side == "left":
            if x is not None:
                self.left_x = max(-1.0, min(1.0, float(x)))
            if y is not None:
                self.left_y = max(-1.0, min(1.0, float(y)))
        else:
            if x is not None:
                self.right_x = max(-1.0, min(1.0, float(x)))
            if y is not None:
                self.right_y = max(-1.0, min(1.0, float(y)))
        self.queue_draw()

    def set_dpad(self, x: float, y: float) -> None:
        self.dpad_x = float(x)
        self.dpad_y = float(y)
        self.queue_draw()

    def reset(self) -> None:
        self.left_x = self.left_y = self.right_x = self.right_y = 0.0
        self.lt = self.rt = 0.0
        self.dpad_x = self.dpad_y = 0.0
        self.pressed.clear()
        self.queue_draw()

    def _rounded_rect(self, ctx, x: float, y: float, w: float, h: float, r: float) -> None:
        r = min(r, w / 2.0, h / 2.0)
        ctx.new_sub_path()
        ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
        ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
        ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
        ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
        ctx.close_path()

    def _body_path(self, ctx) -> None:
        # Clean Haptika-inspired wireframe controller silhouette (460 x 260)
        ctx.new_path()
        ctx.move_to(138, 74)
        ctx.curve_to(176, 68, 284, 68, 322, 74)
        ctx.curve_to(362, 80, 386, 128, 402, 192)
        ctx.curve_to(410, 224, 392, 246, 368, 244)
        ctx.curve_to(344, 242, 326, 212, 300, 196)
        ctx.curve_to(268, 194, 192, 194, 160, 196)
        ctx.curve_to(134, 212, 116, 242, 92, 244)
        ctx.curve_to(68, 246, 50, 224, 58, 192)
        ctx.curve_to(74, 128, 98, 80, 138, 74)
        ctx.close_path()

    def _draw_centered_text(self, ctx, x: float, y: float, text: str, size: float = 11.0, bold: bool = True) -> None:
        ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        ctx.set_font_size(size)
        ext = ctx.text_extents(text)
        ctx.move_to(x - ext.width / 2.0 - ext.x_bearing, y - ext.height / 2.0 - ext.y_bearing)
        ctx.show_text(text)

    def _draw_stick(self, ctx, cx: float, cy: float, sx: float, sy: float, clicked: bool) -> None:
        outer_r = 30.0
        well_r = 23.0
        # Subtle Haptika outer contour ring
        ctx.new_path()
        ctx.set_source_rgba(0.68, 0.72, 0.78, 0.22)
        ctx.set_line_width(1.2)
        ctx.arc(cx, cy, outer_r, 0, math.tau)
        ctx.stroke()

        # Deadzone indicator
        if self.deadzone > 0:
            ctx.new_path()
            ctx.set_source_rgba(0.95, 0.16, 0.22, 0.18)
            ctx.arc(cx, cy, (well_r - 3) * self.deadzone, 0, math.tau)
            ctx.fill()

        # Crisp movable thumbstick ring (Haptika wireframe style)
        tx = cx + sx * 12.0
        ty = cy + sy * 12.0
        ctx.new_path()
        if clicked:
            ctx.set_source_rgba(0.95, 0.16, 0.22, 0.28)
            ctx.arc(tx, ty, 16.5, 0, math.tau)
            ctx.fill()
            ctx.set_source_rgba(1.0, 0.25, 0.30, 0.95)
        else:
            ctx.set_source_rgba(0.08, 0.08, 0.11, 0.85)
            ctx.arc(tx, ty, 16.5, 0, math.tau)
            ctx.fill()
            ctx.set_source_rgba(0.92, 0.94, 0.97, 0.85)
        ctx.set_line_width(1.8)
        ctx.arc(tx, ty, 16.5, 0, math.tau)
        ctx.stroke()

    def _draw_face_button(self, ctx, cx: float, cy: float, label: str, active: bool, accent: tuple[float, float, float]) -> None:
        r = 12.0
        ctx.new_path()
        if active:
            ctx.set_source_rgba(0.95, 0.16, 0.22, 0.35)
            ctx.arc(cx, cy, r + 4, 0, math.tau)
            ctx.fill()
        ctx.new_path()
        if active:
            ctx.set_source_rgb(0.92, 0.14, 0.20)
        else:
            ctx.set_source_rgba(0.10, 0.10, 0.13, 0.75)
        ctx.arc(cx, cy, r, 0, math.tau)
        ctx.fill_preserve()
        ctx.set_source_rgba(accent[0], accent[1], accent[2], 0.95 if active else 0.72)
        ctx.set_line_width(1.6)
        ctx.stroke()
        ctx.set_source_rgb(1, 1, 1)
        if self.model == "playstation" and label in ("×", "○", "□", "△"):
            self._draw_ps_symbol(ctx, cx, cy, label, 4.8)
        else:
            self._draw_centered_text(ctx, cx, cy, label, size=10.5)

    def _draw_ps_symbol(self, ctx, cx: float, cy: float, sym: str, s: float) -> None:
        ctx.new_path()
        ctx.set_line_width(1.9)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        if sym == "×":
            ctx.move_to(cx - s, cy - s)
            ctx.line_to(cx + s, cy + s)
            ctx.move_to(cx + s, cy - s)
            ctx.line_to(cx - s, cy + s)
        elif sym == "○":
            ctx.arc(cx, cy, s, 0, math.tau)
        elif sym == "□":
            ctx.rectangle(cx - s * 0.9, cy - s * 0.9, s * 1.8, s * 1.8)
        elif sym == "△":
            ctx.move_to(cx, cy - s * 1.05)
            ctx.line_to(cx + s * 1.05, cy + s * 0.85)
            ctx.line_to(cx - s * 1.05, cy + s * 0.85)
            ctx.close_path()
        ctx.stroke()

    def _draw_dpad(self, ctx, cx: float, cy: float) -> None:
        # Subtle Haptika outer contour ring
        ctx.new_path()
        ctx.set_source_rgba(0.68, 0.72, 0.78, 0.22)
        ctx.set_line_width(1.2)
        ctx.arc(cx, cy, 30, 0, math.tau)
        ctx.stroke()

        dirs = (
            ("up", cx, cy - 15, -math.pi / 2, self.dpad_y < -0.1),
            ("down", cx, cy + 15, math.pi / 2, self.dpad_y > 0.1),
            ("left", cx - 15, cy, math.pi, self.dpad_x < -0.1),
            ("right", cx + 15, cy, 0.0, self.dpad_x > 0.1),
        )
        for _name, dx, dy, angle, active in dirs:
            ctx.save()
            ctx.translate(cx, cy)
            ctx.rotate(angle)
            ctx.new_path()
            ctx.move_to(6, 0)
            ctx.line_to(22, -9)
            ctx.curve_to(25, -3, 25, 3, 22, 9)
            ctx.close_path()
            if active:
                ctx.set_source_rgb(0.95, 0.16, 0.22)
                ctx.fill_preserve()
                ctx.set_source_rgb(1.0, 0.35, 0.40)
            else:
                ctx.set_source_rgba(0.10, 0.10, 0.13, 0.65)
                ctx.fill_preserve()
                ctx.set_source_rgba(0.88, 0.90, 0.94, 0.78)
            ctx.set_line_width(1.5)
            ctx.stroke()
            ctx.restore()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        labels = CONTROLLER_MODEL_LABELS.get(self.model, CONTROLLER_MODEL_LABELS["generic"])
        scale = min(width / 460.0, height / 260.0)
        ox = (width - 460.0 * scale) / 2.0
        oy = (height - 260.0 * scale) / 2.0
        ctx.save()
        ctx.translate(ox, oy)
        ctx.scale(scale, scale)

        # Vertical pill triggers (Haptika style) at top shoulders
        for x, val, lbl, digital_tok in (
            (132, self.lt, labels["lt"], "left_trigger"),
            (296, self.rt, labels["rt"], "right_trigger"),
        ):
            eff = 1.0 if digital_tok in self.pressed else val
            self._rounded_rect(ctx, x, 6, 32, 34, 12)
            ctx.set_source_rgba(0.08, 0.08, 0.11, 0.85)
            ctx.fill_preserve()
            ctx.set_source_rgba(0.88, 0.90, 0.94, 0.75)
            ctx.set_line_width(1.6)
            ctx.stroke()
            if eff > 0.01:
                fh = max(6.0, 30.0 * eff)
                self._rounded_rect(ctx, x + 2, 38 - fh, 28, fh, 10)
                ctx.set_source_rgb(0.95, 0.16, 0.22)
                ctx.fill()
            ctx.set_source_rgb(0.92, 0.94, 0.97)
            self._draw_centered_text(ctx, x + 16, 23, lbl, size=9.0)

        # Thin horizontal bumpers (Haptika style)
        for x, lbl, tok in (
            (126, labels["lb"], "left_shoulder"),
            (290, labels["rb"], "right_shoulder"),
        ):
            active = tok in self.pressed
            self._rounded_rect(ctx, x, 48, 44, 13, 6)
            if active:
                ctx.set_source_rgb(0.95, 0.16, 0.22)
                ctx.fill_preserve()
                ctx.set_source_rgb(1.0, 0.35, 0.40)
            else:
                ctx.set_source_rgba(0.08, 0.08, 0.11, 0.80)
                ctx.fill_preserve()
                ctx.set_source_rgba(0.88, 0.90, 0.94, 0.75)
            ctx.set_line_width(1.6)
            ctx.stroke()
            ctx.set_source_rgba(0.90, 0.92, 0.96, 0.9)
            self._draw_centered_text(ctx, x + 22, 54.5, lbl, size=7.5)

        # Clean Haptika wireframe body
        self._body_path(ctx)
        ctx.set_source_rgba(0.11, 0.11, 0.14, 0.55)
        ctx.fill_preserve()
        ctx.set_source_rgba(0.70, 0.75, 0.82, 0.42)
        ctx.set_line_width(1.8)
        ctx.stroke()

        # Subtle grip seam lines (matching Haptika wireframe)
        ctx.new_path()
        ctx.set_source_rgba(0.68, 0.72, 0.78, 0.18)
        ctx.set_line_width(1.2)
        ctx.move_to(68, 152)
        ctx.line_to(118, 198)
        ctx.move_to(392, 152)
        ctx.line_to(342, 198)
        ctx.stroke()

        # Subtle face-button outer ring
        ctx.new_path()
        ctx.set_source_rgba(0.68, 0.72, 0.78, 0.22)
        ctx.set_line_width(1.2)
        ctx.arc(320, 118, 30, 0, math.tau)
        ctx.stroke()

        # Model-adaptive layout: PlayStation has symmetrical sticks; Xbox/Nintendo asymmetrical.
        if self.model == "playstation":
            dpad_pos = (140, 118)
            lstick_pos = (182, 158)
            rstick_pos = (278, 158)
            accents = {
                "south": (0.35, 0.62, 1.0),
                "east": (1.0, 0.34, 0.38),
                "west": (0.95, 0.45, 0.85),
                "north": (0.28, 0.90, 0.62),
            }
        else:
            lstick_pos = (140, 118)
            dpad_pos = (182, 158)
            rstick_pos = (278, 158)
            accents = {
                "south": (0.28, 0.88, 0.45),
                "east": (1.0, 0.30, 0.35),
                "west": (0.30, 0.62, 1.0),
                "north": (0.98, 0.82, 0.25),
            }

        self._draw_dpad(ctx, *dpad_pos)
        self._draw_stick(ctx, lstick_pos[0], lstick_pos[1], self.left_x, self.left_y, "left_stick" in self.pressed)
        self._draw_stick(ctx, rstick_pos[0], rstick_pos[1], self.right_x, self.right_y, "right_stick" in self.pressed)

        # Face buttons diamond
        fx, fy = 320, 118
        self._draw_face_button(ctx, fx, fy - 18, labels["north"], "north" in self.pressed, accents["north"])
        self._draw_face_button(ctx, fx, fy + 18, labels["south"], "south" in self.pressed, accents["south"])
        self._draw_face_button(ctx, fx - 18, fy, labels["west"], "west" in self.pressed, accents["west"])
        self._draw_face_button(ctx, fx + 18, fy, labels["east"], "east" in self.pressed, accents["east"])

        # Center small circular buttons (View/Select & Menu/Start)
        for bx, by, tok, lbl in (
            (204, 112, "select", labels["select"]),
            (256, 112, "start", labels["start"]),
        ):
            active = tok in self.pressed
            ctx.new_path()
            ctx.set_source_rgb(0.95, 0.16, 0.22) if active else ctx.set_source_rgba(0.10, 0.10, 0.13, 0.75)
            ctx.arc(bx, by, 7.5, 0, math.tau)
            ctx.fill_preserve()
            ctx.set_source_rgba(0.90, 0.92, 0.96, 0.80)
            ctx.set_line_width(1.5)
            ctx.stroke()
            ctx.set_source_rgba(0.80, 0.82, 0.88, 0.85)
            self._draw_centered_text(ctx, bx, by - 14, lbl, size=7.5, bold=False)

        # Mode / PS / Xbox center button
        mode_active = "mode" in self.pressed
        ctx.new_path()
        ctx.set_source_rgb(0.95, 0.16, 0.22) if mode_active else ctx.set_source_rgba(0.10, 0.10, 0.13, 0.75)
        ctx.arc(230, 128, 10.5, 0, math.tau)
        ctx.fill_preserve()
        ctx.set_source_rgba(1.0, 0.28, 0.34, 0.90 if mode_active else 0.55)
        ctx.set_line_width(1.5)
        ctx.stroke()
        ctx.set_source_rgb(1, 1, 1)
        self._draw_centered_text(ctx, 230, 128, labels["mode"], size=8.0)

        # Subtle model badge at bottom center
        ctx.set_source_rgba(0.75, 0.78, 0.84, 0.65)
        self._draw_centered_text(ctx, 230, 178, labels["badge"], size=8.0, bold=True)
        ctx.restore()
