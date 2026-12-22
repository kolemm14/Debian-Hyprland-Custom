"""GTK3 layer-shell HUD worker. GTK4 remains isolated in the editor process."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

from .hud import preview_settings, _palette, settings_from_config
from .hud_scene import adaptive_palette, draw, geometry, logical_screen
from .hud_positioning import Rect
from .hud_layers import detect_layers, panel_rects, HudLayerError
from .monitors import detect_monitors, MonitorError, MonitorInfo


def is_hyprland_session(environ=None) -> bool:
    env = os.environ if environ is None else environ
    desktop = env.get("XDG_CURRENT_DESKTOP", "").casefold()
    return bool(env.get("HYPRLAND_INSTANCE_SIGNATURE")) or "hyprland" in desktop


def configure_x11_hud_window(window, monitor) -> None:
    """Configure an X11 HUD window as click-through, below apps, on all desktops."""
    from gi.repository import Gdk
    window.set_type_hint(Gdk.WindowTypeHint.NORMAL)
    window.set_keep_below(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.set_accept_focus(False)
    window.set_focus_on_map(False)
    window.stick()
    width = max(1, int(monitor.width))
    height = max(1, int(monitor.height))
    window.set_default_size(width, height)
    window.resize(width, height)
    window.move(int(monitor.x or 0), int(monitor.y or 0))


def missing_hud_dependency_hint(os_release: Path = Path("/etc/os-release")) -> str:
    """Return a distro-accurate installation hint for GTK3 layer-shell/cairo."""
    from .dependency_advisor import read_os_release
    info = read_os_release(os_release)
    family = info.get("family", "")
    if family == "fedora":
        return "Installer gtk-layer-shell, python3-gobject et python3-cairo."
    if family == "arch":
        return "Installer gtk-layer-shell, python-gobject et python-cairo."
    if family == "debian":
        return "Installer gir1.2-gtklayershell-0.1 et python3-gi-cairo."
    return ("Installer les liaisons GTK3 layer-shell et Cairo pour votre distribution "
            "(Debian/Ubuntu: gir1.2-gtklayershell-0.1 python3-gi-cairo ; "
            "Fedora: gtk-layer-shell python3-gobject python3-cairo ; "
            "Arch: gtk-layer-shell python-gobject python-cairo).")


def gdk_monitors(display, settings):
    """Build logical monitor data without hyprctl during early session startup."""
    configured = [
        name for name in (settings.get("outputs", {}) if isinstance(settings, dict) else {})
        if name != "*"
    ]
    result = []
    for index in range(display.get_n_monitors()):
        monitor = display.get_monitor(index)
        rect = monitor.get_geometry()
        model = monitor.get_model()
        name = configured[index] if index < len(configured) else (
            model.strip() if isinstance(model, str) and model.strip() else f"display-{index + 1}"
        )
        result.append(MonitorInfo(
            name=name, width=rect.width, height=rect.height,
            x=rect.x, y=rect.y, scale=1.0,
        ))
    return result


_LUMINANCE_CACHE: dict[tuple[str, int], float | None] = {}


def _wallpaper_luminance(path: Path | None) -> float | None:
    if path is None or not path.is_file():
        return None
    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None
    key = (str(path), mtime_ns)
    if key in _LUMINANCE_CACHE:
        return _LUMINANCE_CACHE[key]
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error",
                "-i", str(path), "-frames:v", "1",
                "-vf", "scale=16:16", "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
            ],
            capture_output=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        _LUMINANCE_CACHE[key] = None
        return None
    raw = res.stdout
    if res.returncode != 0 or len(raw) < 3:
        _LUMINANCE_CACHE[key] = None
        return None
    pixels = len(raw) // 3
    total = sum(
        0.2126 * raw[i] + 0.7152 * raw[i + 1] + 0.0722 * raw[i + 2]
        for i in range(0, pixels * 3, 3)
    )
    lum = total / pixels
    if len(_LUMINANCE_CACHE) >= 64:
        _LUMINANCE_CACHE.clear()
    _LUMINANCE_CACHE[key] = lum
    return lum


def _active_wallpaper_for_output(config_home: Path, output: str) -> Path | None:
    config_file = config_home / "config.json"
    try:
        data = json.loads(config_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    outputs = data.get("outputs") if isinstance(data.get("outputs"), dict) else {}
    entry = outputs.get(output) or outputs.get("*") or {}
    raw = entry.get("wallpaper") if isinstance(entry, dict) else None
    if not isinstance(raw, str) or not raw:
        selected = data.get("selected_profile") if isinstance(data.get("selected_profile"), dict) else {}
        raw = selected.get("wallpaper")
    if isinstance(raw, str) and raw:
        return Path(raw)
    return None


def main():
    backend = os.environ.get("GDK_BACKEND", "").casefold()
    if backend not in {"wayland", "x11"}:
        session = os.environ.get("XDG_SESSION_TYPE", "").casefold()
        backend = "wayland" if session == "wayland" or (
            os.environ.get("WAYLAND_DISPLAY") and not os.environ.get("DISPLAY")
        ) else "x11"

    import gi
    gi.require_version("Gtk", "3.0")
    if backend == "wayland":
        gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import Gtk, Gdk, GLib
    import cairo

    if backend == "wayland":
        from gi.repository import GtkLayerShell
    else:
        GtkLayerShell = None

    if not Gtk.init_check()[0]:
        print("Desktop HUD: impossible d'initialiser GTK.", file=sys.stderr)
        return 1
    if backend == "wayland" and not GtkLayerShell.is_supported():
        print("Desktop HUD: Wayland layer-shell indisponible.", file=sys.stderr)
        return 1
    state_file, config_home = Path(sys.argv[1]), Path(sys.argv[2])
    parent_pid = int(sys.argv[3])
    display = Gdk.Display.get_default()
    windows = {}
    payload = {}
    stamp = None
    last_discovery = 0
    monitors, layers = [], []
    last_frame = None

    def create_window(monitor, gdk_monitor):
        window = Gtk.Window()
        window.set_title("MPVpaper Desktop HUD")
        window.set_decorated(False)
        window.set_resizable(False)
        window.set_app_paintable(True)
        rgba_visual = window.get_screen().get_rgba_visual()
        if rgba_visual is None:
            print("Desktop HUD: le serveur graphique ne fournit pas de visuel transparent.",
                  file=sys.stderr)
            return None
        window.set_visual(rgba_visual)
        if backend == "wayland":
            GtkLayerShell.init_for_window(window)
            GtkLayerShell.set_namespace(window, "mpvpaper-desktop-hud")
            GtkLayerShell.set_layer(window, GtkLayerShell.Layer.BOTTOM)
            GtkLayerShell.set_monitor(window, gdk_monitor)
            GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
            GtkLayerShell.set_exclusive_zone(window, -1)
            for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM,
                         GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
                GtkLayerShell.set_anchor(window, edge, True)
        else:
            # KWin, Xfwm4, and Mutter stack a below-normal window above the
            # desktop wallpaper and below application windows and panels.
            # Calling stick() requests _NET_WM_DESKTOP=0xFFFFFFFF and
            # _NET_WM_STATE_STICKY so the HUD remains visible on every desktop.
            configure_x11_hud_window(window, monitor)

        def on_realize(widget):
            gdk_window = widget.get_window()
            if gdk_window is None:
                return
            gdk_window.input_shape_combine_region(cairo.Region(), 0, 0)
            if backend != "wayland":
                widget.stick()

        window.connect("realize", on_realize)

        def paint(widget, context):
            context.set_operator(cairo.OPERATOR_SOURCE)
            context.set_source_rgba(0, 0, 0, 0)
            context.paint()
            context.set_operator(cairo.OPERATOR_OVER)
            data, screen, panels, palette = widget.hud_frame
            layout = geometry(data, screen, panels)
            rect = layout["rect"]
            draw(context, data, Rect(rect.x - screen.x, rect.y - screen.y,
                                     rect.width, rect.height), palette)
            return True

        window.connect("draw", paint)
        return window

    def tick():
        nonlocal payload, stamp, monitors, layers, last_discovery, last_frame
        if os.getppid() != parent_pid:
            Gtk.main_quit()
            return False
        try:
            current_stamp = state_file.stat().st_mtime_ns
            if current_stamp != stamp:
                payload = json.loads(state_file.read_text(encoding="utf-8"))
                stamp = current_stamp
        except (OSError, ValueError):
            return True
        if time.monotonic() - last_discovery >= 2:
            if is_hyprland_session():
                try:
                    monitors = detect_monitors()
                except MonitorError:
                    monitors = []
                try:
                    layers = detect_layers()
                except HudLayerError:
                    layers = []
            else:
                monitors = []
                layers = []
            if not monitors:
                monitors = gdk_monitors(display, payload.get("settings", {}))
            last_discovery = time.monotonic()
        palette = _palette(config_home.parent / "waybar" / "panel-colors.css")
        try:
            config_stamp = (config_home / "config.json").stat().st_mtime_ns
        except OSError:
            config_stamp = 0
        frame = (stamp, config_stamp, int(time.time() // 60), repr(monitors), repr(layers), repr(palette))
        if frame == last_frame:
            return True
        last_frame = frame
        active = set()
        for monitor in monitors:
            if not monitor.width or not monitor.height:
                continue
            previews = payload.get("previews", {})
            data = preview_settings(payload.get("settings", {}), monitor.name, previews)
            parsed = settings_from_config(data)
            if not parsed.enabled:
                continue
            monitor_palette = (
                adaptive_palette(palette, _wallpaper_luminance(_active_wallpaper_for_output(config_home, monitor.name)))
                if parsed.color_mode != "custom"
                else palette
            )
            screen = logical_screen(monitor)
            gdk_monitor = next((display.get_monitor(index) for index in range(display.get_n_monitors())
                                if display.get_monitor(index).get_geometry().x == screen.x
                                and display.get_monitor(index).get_geometry().y == screen.y), None)
            if gdk_monitor is None:
                continue
            active.add(monitor.name)
            window = windows.get(monitor.name)
            if window is None:
                window = create_window(monitor, gdk_monitor)
                if window is None:
                    continue
                windows[monitor.name] = window
            elif backend == "wayland":
                GtkLayerShell.set_monitor(window, gdk_monitor)
            window.hud_frame = (data, screen, panel_rects(layers, monitor.name), monitor_palette)
            window.show_all()
            window.queue_draw()
        for name in set(windows) - active:
            windows.pop(name).destroy()
        return True

    tick()
    GLib.timeout_add(250, tick)
    Gtk.main()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ImportError, ValueError) as error:
        print(f"Desktop HUD: {error}. {missing_hud_dependency_hint()}",
              file=sys.stderr)
        raise SystemExit(1)
