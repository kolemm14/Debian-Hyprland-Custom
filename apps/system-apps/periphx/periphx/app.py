"""PeriphX GTK4/Libadwaita desktop application built from the official mockup."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, GLib, Gtk

from . import APP_ID, APP_VERSION
from .widgets import (
    BatteryRing,
    ColorWheel,
    ControllerVisualizer,
    GyroPreview3D,
    MouseActivityVisualizer,
    SensitivityCurve,
    StickVisualizer,
    TiltIndicator,
    TriggerBar,
    detect_controller_icon_name,
    detect_controller_model,
    status_badge,
)

_V3_ROOT = Path(__file__).resolve().parents[1]
if str(_V3_ROOT) not in sys.path:
    sys.path.insert(0, str(_V3_ROOT))

from backends import (
    battery as battery_backend,
    bluetooth,
    controller_mapping,
    diagnostics,
    displays,
    gameperf,
    gyro_studio,
    ipc,
    macros,
    profiles,
    rgb,
    sysinfo,
)

ASSETS_DIR = _V3_ROOT / "assets"
LOGO_PATH = ASSETS_DIR / "periphx-logo.png"
HERO_ART_PATH = ASSETS_DIR / "periphx-hero-devices.png"
THEME_PATH = Path(__file__).with_name("theme.css")

def apply_deadzone(value: float | None, deadzone: float = 0.05) -> float | None:
    if value is None:
        return None
    val = float(value)
    return 0.0 if abs(val) < deadzone else val


def format_input_event(
    event: dict[str, Any], deadzone: float = 0.05, keyboard_layout: str = "QWERTY"
) -> str:
    control = str(event.get("control") or "contrôle inconnu")
    label = control.rsplit(".", 1)[-1].replace("_", " ").title()
    kind = event.get("kind")
    if kind == "key" and control.startswith("keyboard.key."):
        key_name = control.rsplit(".", 1)[-1]
        layout_labels = dict(key for row in keyboard_layout_rows(keyboard_layout) for key in row)
        label = layout_labels.get(key_name, label)
    raw = int(event.get("raw_value") or 0)
    if kind in ("key", "button"):
        state = event.get("state")
        action = {
            "pressed": "pressé",
            "released": "relâché",
            "repeated": "répété",
        }.get(state) or {0: "relâché", 1: "pressé", 2: "répété"}.get(raw, f"val {raw}")
        return f"{label} · {action}"
    norm = event.get("normalized_value")
    if norm is not None:
        filtered = apply_deadzone(norm, deadzone) if kind != "touch" else float(norm)
        return f"{label} · {filtered:+.3f} (brut {raw})"
    return f"{label} · {raw:+d}"


def class_label(device_class: str) -> str:
    return {
        "keyboard": "Clavier",
        "mouse": "Souris",
        "touchpad": "Pavé tactile",
        "gamepad": "Manette",
        "monitor": "Écran",
        "gpu": "GPU",
        "hid": "HID",
    }.get(device_class, "Périphérique")


def class_icon(device_class: str) -> str:
    return {
        "keyboard": "input-keyboard-symbolic",
        "mouse": "input-mouse-symbolic",
        "touchpad": "input-touchpad-symbolic",
        "gamepad": "input-gaming-symbolic",
        "monitor": "video-display-symbolic",
        "gpu": "video-display-symbolic",
        "hid": "drive-removable-media-symbolic",
    }.get(device_class, "computer-symbolic")


def build_keyboard_remap_rule(source_index: int, target_index: int) -> dict[str, Any] | None:
    sources = {1: "KEY_CAPSLOCK", 2: "KEY_LEFTCTRL", 3: "KEY_ESC"}
    targets = {1: "KEY_LEFTCTRL", 2: "KEY_ESC", 3: "KEY_SPACE"}
    source = sources.get(source_index)
    target = targets.get(target_index)
    if source is None or target is None or source == target:
        return None
    return {"source": source, "target": {"type": "key", "code": target}, "enabled": True}


def format_test_key(key_name: str | None) -> str:
    return {
        "Escape": "Échap",
        "space": "Espace",
        "Control_L": "Ctrl gauche",
        "Control_R": "Ctrl droit",
        "Return": "Entrée",
        "BackSpace": "Retour arrière",
    }.get(key_name or "", key_name or "Touche inconnue")


_KEYBOARD_LAYOUTS = {
    "QWERTY": (
        (("escape", "Esc"), ("grave", "`"), ("1", "1"), ("2", "2"), ("3", "3"),
         ("4", "4"), ("5", "5"), ("6", "6"), ("7", "7"), ("8", "8"),
         ("9", "9"), ("0", "0"), ("minus", "-"), ("equal", "="), ("backspace", "⌫")),
        (("tab", "Tab"), ("q", "Q"), ("w", "W"), ("e", "E"), ("r", "R"),
         ("t", "T"), ("y", "Y"), ("u", "U"), ("i", "I"), ("o", "O"),
         ("p", "P"), ("left_bracket", "["), ("right_bracket", "]"), ("backslash", "\\")),
        (("caps_lock", "Caps"), ("a", "A"), ("s", "S"), ("d", "D"), ("f", "F"),
         ("g", "G"), ("h", "H"), ("j", "J"), ("k", "K"), ("l", "L"),
         ("semicolon", ";"), ("apostrophe", "'"), ("enter", "Entrée")),
        (("left_shift", "Shift"), ("non_us_backslash", "<>"), ("z", "Z"), ("x", "X"),
         ("c", "C"), ("v", "V"), ("b", "B"), ("n", "N"), ("m", "M"),
         ("comma", ","), ("dot", "."), ("slash", "/"), ("right_shift", "Shift")),
        (("left_ctrl", "Ctrl"), ("left_meta", "Super"), ("left_alt", "Alt"),
         ("space", "Espace"), ("right_alt", "AltGr"), ("right_meta", "Super"),
         ("menu", "Menu"), ("right_ctrl", "Ctrl")),
    ),
    "AZERTY": (
        (("escape", "Esc"), ("grave", "²"), ("1", "&"), ("2", "é"), ("3", '"'),
         ("4", "'"), ("5", "("), ("6", "-"), ("7", "è"), ("8", "_"),
         ("9", "ç"), ("0", "à"), ("minus", ")"), ("equal", "="), ("backspace", "⌫")),
        (("tab", "Tab"), ("q", "A"), ("w", "Z"), ("e", "E"), ("r", "R"),
         ("t", "T"), ("y", "Y"), ("u", "U"), ("i", "I"), ("o", "O"),
         ("p", "P"), ("left_bracket", "^"), ("right_bracket", "$"), ("backslash", "*")),
        (("caps_lock", "Caps"), ("a", "Q"), ("s", "S"), ("d", "D"), ("f", "F"),
         ("g", "G"), ("h", "H"), ("j", "J"), ("k", "K"), ("l", "L"),
         ("semicolon", "M"), ("apostrophe", "ù"), ("enter", "Entrée")),
        (("left_shift", "Shift"), ("non_us_backslash", "<>"), ("z", "W"), ("x", "X"),
         ("c", "C"), ("v", "V"), ("b", "B"), ("n", "N"), ("m", ","),
         ("comma", ";"), ("dot", ":"), ("slash", "!"), ("right_shift", "Shift")),
        (("left_ctrl", "Ctrl"), ("left_meta", "Super"), ("left_alt", "Alt"),
         ("space", "Espace"), ("right_alt", "AltGr"), ("right_meta", "Super"),
         ("menu", "Menu"), ("right_ctrl", "Ctrl")),
    ),
}


def keyboard_layout_rows(layout: str) -> tuple[tuple[tuple[str, str], ...], ...]:
    """Return printed labels keyed by physical evdev positions."""
    return _KEYBOARD_LAYOUTS.get(layout.upper(), _KEYBOARD_LAYOUTS["QWERTY"])


def periphx_cli_command() -> list[str] | None:
    local = _V3_ROOT / "periphx.py"
    if local.is_file():
        return [sys.executable, str(local)]
    installed = shutil.which("periphx-cli")
    return [installed] if installed else None


def periphx_cli_json(*args: str) -> Any:
    cmd = periphx_cli_command()
    if not cmd:
        raise RuntimeError("CLI PeriphX introuvable")
    result = subprocess.run([*cmd, *args], capture_output=True, text=True, timeout=8, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "opération refusée")
    return json.loads(result.stdout)


def load_theme_css() -> None:
    if not THEME_PATH.is_file():
        return
    provider = Gtk.CssProvider()
    provider.load_from_path(str(THEME_PATH))
    display = Gdk.Display.get_default()
    if display is not None:
        Gtk.StyleContext.add_provider_for_display(
            display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )


class PeriphXWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application):
        super().__init__(application=app, title="PeriphX")
        self.set_default_size(1280, 760)
        self.set_size_request(460, 520)
        self.add_css_class("periphx-window")

        self.active_profile_name = "Balanced"
        self.refresh_interval_seconds = 5
        self.deadzone = 0.05
        self.sensitivity_exp = 1.0
        self.rgb_effect = "Statique"
        self.rgb_color = "#ff2a38"
        self.rgb_brightness = 85

        self._sidebar_compact = False
        self._sidebar_user_override = False
        self._nav_labels: list[Gtk.Label] = []
        self._nav_rows: list[Gtk.ListBoxRow] = []
        self._nav_titles: dict[str, tuple[str, str]] = {}

        self._refresh_in_flight = False
        self._last_refresh_ts = 0.0
        self._last_disp_ts = 0.0
        self._last_bt_ts = 0.0
        self._last_rgb_ts = 0.0
        self._cached_disp: dict[str, Any] | None = None
        self._cached_bt: dict[str, Any] | None = None
        self._cached_rgb: dict[str, Any] | None = None
        self.devices: list[dict[str, Any]] = []
        self.daemon_online = False
        self.last_devices_signature: str | None = None
        self.last_kpi_data: dict[str, Any] = {}

        # Live input test state
        self.test_stop_event = threading.Event()
        self.test_running = False
        self.test_generation = 0
        self.test_session_id: str | None = None
        self.active_input_kind: str | None = None
        self.input_contexts: dict[str, dict[str, Any]] = {}
        self.keyboard_pressed: set[str] = set()
        self.dpad_x = 0.0
        self.dpad_y = 0.0
        self.remap_owned_devices: set[str] = set()
        self.remap_active_devices: set[str] = set()
        self.remap_heartbeat_in_flight = False
        self.uinput_writable = False
        self.macro_owned_names: set[str] = set()
        self.macro_stopping_names: set[str] = set()
        self.macro_heartbeat_in_flight = False
        self.macro_status_in_flight = False
        self.macro_runtime_by_name: dict[str, dict[str, Any]] = {}
        self.window_closing = False
        self.selected_macro_id: str | None = None
        self.macro_actions: list[dict[str, Any]] = []
        self.macro_edit_action_range: tuple[int, int] | None = None
        self.macro_history: list[str] = []

        self.connect("close-request", self._on_close)
        self.connect("notify::default-width", self._on_width_changed)

        root = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        root.append(self._build_sidebar())

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, vexpand=True)
        right.append(self._build_topbar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        pages = [
            ("dashboard", self._build_dashboard()),
            ("devices", self._build_devices()),
            ("mouse", self._build_input_studio("mouse")),
            ("keyboard", self._build_input_studio("keyboard")),
            ("controllers", self._build_controller_studio()),
            ("displays", self._build_displays()),
            ("bluetooth", self._build_bluetooth()),
            ("rgb", self._build_rgb_studio()),
            ("macros", self._build_macro_studio()),
            ("gameperf", self._build_gameperf()),
            ("drivers", self._build_drivers()),
            ("profiles", self._build_profiles()),
            ("diagnostics", self._build_diagnostics()),
            ("settings", self._build_settings()),
        ]
        for page_id, widget in pages:
            self.stack.add_named(widget, page_id)
        right.append(self.stack)
        root.append(right)
        self.set_content(root)

        first_row = self.nav_list.get_row_at_index(0)
        if first_row:
            self.nav_list.select_row(first_row)

        self.refresh_all()
        self._timer_id = GLib.timeout_add_seconds(self.refresh_interval_seconds, self._on_tick)

    # ── Chrome: sidebar & topbar ─────────────────────────────────────────────

    def _build_topbar(self) -> Gtk.Widget:
        header = Adw.HeaderBar()
        header.add_css_class("periphx-header")

        self.sidebar_toggle = Gtk.Button(
            icon_name="sidebar-show-symbolic",
            tooltip_text="Réduire ou développer la barre latérale",
        )
        self.sidebar_toggle.add_css_class("periphx-secondary")
        self.sidebar_toggle.connect("clicked", self._toggle_sidebar)
        header.pack_start(self.sidebar_toggle)

        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, valign=Gtk.Align.CENTER)
        self.topbar_title = Gtk.Label(label="Tableau de bord", xalign=0)
        self.topbar_title.add_css_class("periphx-header-title")
        self.topbar_subtitle = Gtk.Label(label="Centre de contrôle matériel PeriphX", xalign=0)
        self.topbar_subtitle.add_css_class("periphx-header-subtitle")
        title_box.append(self.topbar_title)
        title_box.append(self.topbar_subtitle)
        header.set_title_widget(title_box)

        self.topbar_daemon_pill = status_badge("● Hors ligne", "warn")
        header.pack_end(self.topbar_daemon_pill)

        refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Actualiser les données")
        refresh_btn.add_css_class("periphx-secondary")
        refresh_btn.connect("clicked", lambda _b: self.refresh_all())
        header.pack_end(refresh_btn)
        return header

    def _build_sidebar(self) -> Gtk.Widget:
        self.sidebar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.sidebar_box.set_size_request(220, -1)
        self.sidebar_box.add_css_class("periphx-sidebar")

        # Official PeriphX logo (constrained pixel size — never expands to 482px!)
        brand = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8,
                        margin_top=12, margin_bottom=12, margin_start=12, margin_end=10,
                        valign=Gtk.Align.CENTER)
        if LOGO_PATH.is_file():
            logo = Gtk.Image.new_from_file(str(LOGO_PATH))
            logo.set_pixel_size(28)
            logo.set_halign(Gtk.Align.CENTER)
            logo.set_valign(Gtk.Align.CENTER)
            brand.append(logo)
        self.brand_wordmark = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0, valign=Gtk.Align.CENTER)
        p_lbl = Gtk.Label(label="Periph")
        p_lbl.add_css_class("periphx-brand-title")
        x_lbl = Gtk.Label(label="X")
        x_lbl.add_css_class("periphx-brand-title")
        x_lbl.add_css_class("periphx-brand-accent")
        self.brand_wordmark.append(p_lbl)
        self.brand_wordmark.append(x_lbl)
        brand.append(self.brand_wordmark)
        self.sidebar_box.append(brand)

        self.nav_list = Gtk.ListBox()
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.nav_list.add_css_class("periphx-nav")
        nav_entries = [
            ("dashboard", "Tableau de bord", "view-grid-symbolic", "Vue globale du matériel"),
            ("devices", "Périphériques", "drive-removable-media-symbolic", "Inventaire USB, HID et entrées"),
            ("mouse", "Mouse Studio", "input-mouse-symbolic", "Sensibilité et test en direct"),
            ("keyboard", "Keyboard Studio", "input-keyboard-symbolic", "Touches et test en direct"),
            ("controllers", "Controller Studio", "input-gaming-symbolic", "Boutons, sticks et zones mortes"),
            ("displays", "Écrans", "video-display-symbolic", "Moniteurs Hyprland et DDC/CI"),
            ("bluetooth", "Bluetooth", "bluetooth-active-symbolic", "BlueZ D-Bus et batterie"),
            ("rgb", "RGB Studio", "applications-graphics-symbolic", "Éclairage via OpenRGB SDK"),
            ("macros", "Macro Studio", "input-keyboard-symbolic", "Séquences et déclencheurs déclaratifs"),
            ("gameperf", "Jeux PhysX", "applications-games-symbolic", "Inventaire Steam/Proton et DLL PhysX"),
            ("drivers", "Pilotes", "applications-system-symbolic", "Pilotes et manifests locaux"),
            ("profiles", "Profils", "document-properties-symbolic", "Profils matériels versionnés"),
            ("diagnostics", "Diagnostics", "dialog-information-symbolic", "Dépendances et permissions"),
            ("settings", "Paramètres", "emblem-system-symbolic", "Configuration et sécurité"),
        ]
        self._nav_ids = [item[0] for item in nav_entries]
        for pid, label, icon_name, desc in nav_entries:
            self._nav_titles[pid] = (label, desc)
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10,
                              margin_top=7, margin_bottom=7, margin_start=10, margin_end=8)
            icon = Gtk.Image.new_from_icon_name(icon_name)
            icon.set_pixel_size(16)
            row_box.append(icon)
            lbl = Gtk.Label(label=label, xalign=0, hexpand=True, ellipsize=3)
            self._nav_labels.append(lbl)
            row_box.append(lbl)
            row = Gtk.ListBoxRow()
            row.set_tooltip_text(label)
            row.set_child(row_box)
            self._nav_rows.append(row)
            self.nav_list.append(row)
        self.nav_list.connect("row-selected", self._on_nav_selected)

        nav_scroll = Gtk.ScrolledWindow(vexpand=True)
        nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nav_scroll.set_child(self.nav_list)
        self.sidebar_box.append(nav_scroll)

        # Sidebar footer: version & live daemon status
        self.sidebar_footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.sidebar_footer.add_css_class("periphx-sidebar-footer")
        self.sidebar_version_lbl = Gtk.Label(label=APP_VERSION, xalign=0, hexpand=True)
        self.sidebar_footer.append(self.sidebar_version_lbl)
        self.daemon_pill = status_badge("● Hors ligne", "warn")
        self.sidebar_footer.append(self.daemon_pill)
        self.sidebar_box.append(self.sidebar_footer)
        return self.sidebar_box

    def _toggle_sidebar(self, _btn=None) -> None:
        self._sidebar_user_override = True
        self._set_sidebar_compact(not self._sidebar_compact)

    def _set_sidebar_compact(self, compact: bool) -> None:
        if compact == self._sidebar_compact:
            return
        self._sidebar_compact = compact
        self.sidebar_box.set_size_request(58 if compact else 220, -1)
        self.brand_wordmark.set_visible(not compact)
        self.sidebar_version_lbl.set_visible(not compact)
        self.daemon_pill.set_visible(not compact)
        for lbl in self._nav_labels:
            lbl.set_visible(not compact)

    def _on_width_changed(self, _window, _pspec) -> None:
        width = self.get_width()
        if width <= 0:
            return
        if not self._sidebar_user_override:
            self._set_sidebar_compact(width < 1040)
        if hasattr(self, "_dash_columns"):
            self._dash_columns.set_orientation(
                Gtk.Orientation.VERTICAL if width < 960 else Gtk.Orientation.HORIZONTAL
            )

    def _on_nav_selected(self, _listbox, row) -> None:
        if row is None:
            return
        idx = row.get_index()
        if not (0 <= idx < len(self._nav_ids)):
            return
        page_id = self._nav_ids[idx]
        active_page = {"gamepad": "controllers"}.get(self.active_input_kind, self.active_input_kind)
        if self.test_running and active_page != page_id:
            self._stop_input_test("Test arrêté lors du changement de vue.")
        self.stack.set_visible_child_name(page_id)
        if page_id in self._nav_titles:
            title, desc = self._nav_titles[page_id]
            self.topbar_title.set_text(title)
            self.topbar_subtitle.set_text(desc)
        if page_id == "displays":
            self.refresh_displays()
        elif page_id == "bluetooth":
            self.refresh_bluetooth()
        elif page_id == "rgb":
            self.refresh_rgb()
        elif page_id == "macros":
            self.refresh_macro_studio()
        elif page_id == "drivers":
            self.refresh_drivers()
        elif page_id == "profiles":
            self.refresh_profiles()
        elif page_id == "diagnostics":
            self.refresh_diagnostics()
        elif page_id == "keyboard":
            self._refresh_input_context("keyboard")
            self._refresh_input_studio_status()
        elif page_id == "mouse":
            self._refresh_input_context("mouse")
        elif page_id == "controllers":
            self._refresh_input_context("gamepad")

    def _page_shell(self, title: str, subtitle: str, right_widget: Gtk.Widget | None = None) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18,
                          margin_top=24, margin_bottom=28, margin_start=30, margin_end=30)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        t_lbl = Gtk.Label(label=title, xalign=0)
        t_lbl.add_css_class("periphx-page-title")
        s_lbl = Gtk.Label(label=subtitle, xalign=0, wrap=True)
        s_lbl.add_css_class("periphx-page-subtitle")
        titles.append(t_lbl)
        titles.append(s_lbl)
        head.append(titles)
        if right_widget is not None:
            right_widget.set_valign(Gtk.Align.CENTER)
            head.append(right_widget)
        content.append(head)
        scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        scroll.set_child(content)
        return scroll, content

    def _card(self, extra_css: str | None = None) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.add_css_class("periphx-card")
        if extra_css:
            box.add_css_class(extra_css)
        return box

    def _clear(self, container: Gtk.Widget) -> None:
        while child := container.get_first_child():
            container.remove(child)

    def _section_heading(self, text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text, xalign=0)
        lbl.add_css_class("periphx-section-title")
        return lbl

    # ── 1. Tableau de bord (matches official mockup hero + cards + system) ──

    def _build_dashboard(self) -> Gtk.Widget:
        self.mode_pill = Gtk.Label(label=f"Mode : {self.active_profile_name}")
        self.mode_pill.add_css_class("periphx-mode-pill")
        scroll, content = self._page_shell(
            "Bienvenue sur PeriphX",
            "Votre centre de contrôle universel pour périphériques Linux",
            self.mode_pill,
        )

        # Hero banner uses the peripheral artwork cropped from the supplied mockup.
        hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        hero.add_css_class("periphx-hero")
        overlay = Gtk.Overlay()
        backdrop = Gtk.Box()
        backdrop.set_size_request(-1, 112)
        overlay.set_child(backdrop)
        if HERO_ART_PATH.is_file():
            banner_pic = Gtk.Picture.new_for_filename(str(HERO_ART_PATH))
            banner_pic.set_can_shrink(True)
            banner_pic.set_content_fit(Gtk.ContentFit.CONTAIN)
            banner_pic.set_size_request(300, 112)
            banner_pic.set_halign(Gtk.Align.END)
            banner_pic.set_valign(Gtk.Align.CENTER)
            overlay.add_overlay(banner_pic)
        scrim = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                        valign=Gtk.Align.FILL, halign=Gtk.Align.FILL)
        scrim.add_css_class("periphx-hero-scrim")
        scrim_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12,
                              valign=Gtk.Align.CENTER, halign=Gtk.Align.START,
                              margin_top=12, margin_bottom=12, margin_start=18, margin_end=18)
        logo = Gtk.Image.new_from_file(str(LOGO_PATH)) if LOGO_PATH.is_file() else None
        if logo is not None:
            logo.set_pixel_size(42)
            scrim_inner.append(logo)
        hero_copy = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        hero_t = Gtk.Label(label="Contrôlez. Personnalisez. Jouez.", xalign=0)
        hero_t.add_css_class("periphx-hero-title")
        hero_s = Gtk.Label(label="Une seule application. Tous vos périphériques.", xalign=0)
        hero_s.add_css_class("periphx-hero-subtitle")
        hero_copy.append(hero_t)
        hero_copy.append(hero_s)
        scrim_inner.append(hero_copy)
        scrim.append(scrim_inner)
        overlay.add_overlay(scrim)
        hero.append(overlay)
        content.append(hero)

        # Synthetic hardware KPI indicators (populated from real backends)
        kpi_grid = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            homogeneous=True,
            column_spacing=10,
            row_spacing=10,
            min_children_per_line=1,
            max_children_per_line=5,
        )
        self.kpi_connected = self._make_kpi_card(kpi_grid, "Périphériques", "—")
        self.kpi_attention = self._make_kpi_card(kpi_grid, "Attention", "—")
        self.kpi_bluetooth = self._make_kpi_card(kpi_grid, "Bluetooth", "—")
        self.kpi_displays = self._make_kpi_card(kpi_grid, "Écrans", "—")
        self.kpi_rgb = self._make_kpi_card(kpi_grid, "RGB", "—")
        # Keep the live backend values available, while matching the mockup's
        # cleaner dashboard composition (devices + system summary).
        kpi_grid.set_visible(False)
        content.append(kpi_grid)

        # Responsive split row: horizontal on wide, vertical on narrow
        self._dash_columns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)

        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10, hexpand=True)
        self.dash_devices_title = self._section_heading("Périphériques connectés (0)")
        left_col.append(self.dash_devices_title)
        self.dash_devices_grid = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE,
            homogeneous=True,
            column_spacing=12,
            row_spacing=12,
            min_children_per_line=1,
            max_children_per_line=4,
        )
        left_col.append(self.dash_devices_grid)
        self._dash_columns.append(left_col)

        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right_col.set_size_request(220, -1)

        sys_card = self._card()
        sys_card.append(self._section_heading("Système"))
        self.sys_ram_label = Gtk.Label(label="—", xalign=0)
        self.sys_ram_label.add_css_class("periphx-metric-value")
        self.sys_cpu_label = Gtk.Label(label="—", xalign=0)
        self.sys_cpu_label.add_css_class("periphx-metric-value")
        self.sys_temp_label = Gtk.Label(label="—", xalign=0)
        self.sys_temp_label.add_css_class("periphx-metric-value")
        for lbl_title, widget in (
            ("Mémoire utilisée", self.sys_ram_label),
            ("Processeur", self.sys_cpu_label),
            ("Température", self.sys_temp_label),
        ):
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            cap = Gtk.Label(label=lbl_title, xalign=0)
            cap.add_css_class("periphx-dim")
            row.append(cap)
            row.append(widget)
            sys_card.append(row)
        right_col.append(sys_card)

        notif_card = self._card()
        notif_card.append(self._section_heading("Événements & Alertes"))
        self.dash_notif_label = Gtk.Label(
            label="Détection du matériel en cours…", xalign=0, wrap=True
        )
        self.dash_notif_label.add_css_class("periphx-dim")
        notif_card.append(self.dash_notif_label)
        diag_link = Gtk.Button(label="Ouvrir Diagnostics", halign=Gtk.Align.START)
        diag_link.add_css_class("periphx-secondary")
        diag_link.connect("clicked", lambda _b: self._jump_to("diagnostics"))
        notif_card.append(diag_link)
        right_col.append(notif_card)

        self._dash_columns.append(right_col)
        content.append(self._dash_columns)
        return scroll

    def _make_kpi_card(self, flowbox: Gtk.FlowBox, label: str, value: str) -> Gtk.Label:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        card.add_css_class("periphx-kpi-card")
        cap = Gtk.Label(label=label, xalign=0)
        cap.add_css_class("periphx-kpi-label")
        val = Gtk.Label(label=value, xalign=0)
        val.add_css_class("periphx-kpi-value")
        card.append(cap)
        card.append(val)
        flowbox.append(card)
        return val

    def _jump_to(self, page_id: str) -> None:
        if page_id in self._nav_ids:
            idx = self._nav_ids.index(page_id)
            row = self.nav_list.get_row_at_index(idx)
            if row is not None:
                self.nav_list.select_row(row)

    # ── 2. Périphériques (inventory + rich detail fiche) ─────────────────────

    def _build_devices(self) -> Gtk.Widget:
        self.devices_stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        list_scroll, list_content = self._page_shell(
            "Périphériques",
            "Inventaire physique agrégé par pericored (USB, HID, entrées, écrans, GPU).",
        )
        self.devices_list_box = self._card()
        list_content.append(self.devices_list_box)
        self.devices_stack.add_named(list_scroll, "list")

        detail_scroll, self.device_detail_box = self._page_shell(
            "Inspection matérielle",
            "Métadonnées, interfaces Linux, descripteurs HID et export JSON (lecture seule).",
        )
        self.devices_stack.add_named(detail_scroll, "detail")
        return self.devices_stack

    def _open_device_detail(self, device: dict[str, Any]) -> None:
        self._clear(self.device_detail_box)
        back = Gtk.Button(label="← Retour aux périphériques", halign=Gtk.Align.START)
        back.add_css_class("periphx-secondary")
        back.connect("clicked", lambda _b: self.devices_stack.set_visible_child_name("list"))
        self.device_detail_box.append(back)

        head_card = self._card()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.append(Gtk.Image.new_from_icon_name(class_icon(device.get("class", ""))))
        titles = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
        t = Gtk.Label(label=device.get("name", "Périphérique"), xalign=0, wrap=True)
        t.add_css_class("periphx-page-title")
        s = Gtk.Label(label=f"{class_label(device.get('class', ''))} · {device.get('id', '')}", xalign=0)
        s.add_css_class("periphx-dim")
        titles.append(t)
        titles.append(s)
        row.append(titles)
        row.append(status_badge("Lecture seule", "warn"))
        head_card.append(row)
        self.device_detail_box.append(head_card)

        meta = self._card()
        meta.append(self._section_heading("Identité & Connexion"))
        vid_pid = ":".join(filter(None, (device.get("vendor_id"), device.get("product_id")))) or "—"
        battery = device.get("battery") or {}
        bat_txt = (
            f"{battery['percent']}%" + (" (en charge)" if battery.get("charging") else "")
            if battery.get("percent") is not None else "Non exposée"
        )
        for k, v in (
            ("Fabricant", device.get("manufacturer") or "Inconnu"),
            ("VID:PID", vid_pid),
            ("Numéro de série", device.get("serial") or "—"),
            ("Transport", device.get("connection") or "—"),
            ("Pilote actif", device.get("driver") or "—"),
            ("Batterie", bat_txt),
            ("Nœuds Linux", ", ".join(device.get("nodes") or []) or "—"),
            ("Capacités", ", ".join(device.get("capabilities") or []) or "—"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r.add_css_class("periphx-boxed-row")
            kl = Gtk.Label(label=k, xalign=0)
            kl.add_css_class("periphx-dim")
            kl.set_size_request(160, -1)
            vl = Gtk.Label(label=str(v), xalign=0, wrap=True, selectable=True, hexpand=True)
            r.append(kl)
            r.append(vl)
            meta.append(r)

        export_btn = Gtk.Button(label="Exporter l’inspection JSON", halign=Gtk.Align.START)
        export_btn.add_css_class("periphx-primary")
        export_btn.connect("clicked", self._export_device_json, device)
        meta.append(export_btn)
        self.device_detail_box.append(meta)

        if battery.get("percent") is None and device.get("external", True) and device.get("id"):
            self._append_battery_estimate_card(device)

        # Compatibility matrix card (loaded asynchronously from pericored)
        compat_card = self._card()
        compat_card.append(self._section_heading("Compatibilité matérielle"))
        compat_body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        loading_lbl = Gtk.Label(label="Analyse du profil de compatibilité…", xalign=0)
        loading_lbl.add_css_class("periphx-dim")
        compat_body.append(loading_lbl)
        compat_card.append(compat_body)
        self.device_detail_box.append(compat_card)

        dev_id = device.get("id")
        if dev_id:
            def fetch_compat():
                try:
                    data = ipc.request("get_device_compatibility", {"device_id": dev_id})
                except Exception as err:
                    data = {"error": str(err)}
                GLib.idle_add(self._apply_device_compat, compat_body, data)
            threading.Thread(target=fetch_compat, daemon=True).start()

        self.devices_stack.set_visible_child_name("detail")

    def _apply_device_compat(self, container: Gtk.Box, data: dict[str, Any] | None) -> bool:
        self._clear(container)
        if not data or data.get("error"):
            msg = (data or {}).get("error") or "Compatibilité indisponible (daemon hors ligne ou ancien)."
            lbl = Gtk.Label(label=msg, xalign=0, wrap=True)
            lbl.add_css_class("periphx-dim")
            container.append(lbl)
            return False
        profile = data.get("matched_profile") or "Aucun profil vérifié"
        confidence = data.get("confidence", "unknown")
        flags = ", ".join(data.get("flags") or []) or "Aucun"
        notes = data.get("notes") or ""
        caps = data.get("capabilities") or {}
        for k, v in (
            ("Profil", profile),
            ("Confiance", confidence),
            ("Indicateurs", flags),
            ("Batterie", caps.get("battery", "unknown")),
            ("Remappage", caps.get("remapping", "unknown")),
            ("Axes analogiques", caps.get("analog_axes", "unknown")),
            ("Gyroscope", caps.get("gyro", "unknown")),
            ("Vibration", caps.get("rumble", "unknown")),
            ("RGB", caps.get("rgb", "unknown")),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r.add_css_class("periphx-boxed-row")
            kl = Gtk.Label(label=k, xalign=0)
            kl.add_css_class("periphx-dim")
            kl.set_size_request(160, -1)
            vl = Gtk.Label(label=str(v), xalign=0, wrap=True, hexpand=True)
            r.append(kl)
            r.append(vl)
            container.append(r)
        if notes:
            nl = Gtk.Label(label=notes, xalign=0, wrap=True)
            nl.add_css_class("periphx-dim")
            container.append(nl)
        return False

    def _append_battery_estimate_card(self, device: dict[str, Any]) -> None:
        if not hasattr(self, "battery_estimator"):
            self.battery_estimator = battery_backend.BatteryEstimator.load()
        dev_id = str(device.get("id"))
        dev_name = str(device.get("name") or dev_id)

        card = self._card()
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.append(self._section_heading("Batterie estimée (calibrée)"))
        head.append(Gtk.Box(hexpand=True))
        head.append(status_badge("Estimée · Faible", "warn"))
        card.append(head)

        info_lbl = Gtk.Label(xalign=0, wrap=True)
        info_lbl.add_css_class("periphx-dim")
        card.append(info_lbl)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        controls.append(Gtk.Label(label="Autonomie (h)", xalign=0))
        hours_spin = Gtk.SpinButton.new_with_range(1, 500, 1)
        if self.battery_estimator.has_device(dev_id):
            hours_spin.set_value(self.battery_estimator.estimate(dev_id)["rated_active_hours"])
        else:
            hours_spin.set_value(40)
        controls.append(hours_spin)

        save_btn = Gtk.Button(label="Calibrer")
        save_btn.add_css_class("periphx-secondary")
        charged_btn = Gtk.Button(label="Chargé à 100%")
        charged_btn.add_css_class("periphx-primary")
        controls.append(save_btn)
        controls.append(charged_btn)
        card.append(controls)

        def refresh_label() -> None:
            if not self.battery_estimator.has_device(dev_id):
                info_lbl.set_label(
                    "Aucune mesure matérielle exposée. Calibrez l’autonomie estimée pour activer "
                    "un suivi approximatif (toujours étiqueté « Estimée »)."
                )
                return
            est = self.battery_estimator.estimate(dev_id)
            hint = (
                f" · ⚠ {est['unexpected_disconnects']} déconnexion(s) inattendue(s)"
                if est.get("link_warning")
                else ""
            )
            info_lbl.set_label(
                f"~{est['percentage']}% estimé ({est['remaining_hours_est']:.1f} h / "
                f"{est['rated_active_hours']:.0f} h restantes){hint}. {est['note']}"
            )

        def on_calibrate(_btn: Gtk.Button) -> None:
            self.battery_estimator.register_device(
                dev_id,
                rated_active_hours=float(hours_spin.get_value()),
                name=dev_name,
            )
            try:
                self.battery_estimator.save()
            except (OSError, ValueError) as err:
                self._toast(f"Erreur sauvegarde estimation : {err}")
                return
            refresh_label()
            self.last_devices_signature = ""
            self.refresh_all()
            self._toast("Calibration batterie enregistrée")

        def on_charged(_btn: Gtk.Button) -> None:
            if not self.battery_estimator.has_device(dev_id):
                self.battery_estimator.register_device(
                    dev_id,
                    rated_active_hours=float(hours_spin.get_value()),
                    name=dev_name,
                )
            else:
                self.battery_estimator.mark_charged(dev_id)
            try:
                self.battery_estimator.save()
            except (OSError, ValueError) as err:
                self._toast(f"Erreur sauvegarde estimation : {err}")
                return
            refresh_label()
            self.last_devices_signature = ""
            self.refresh_all()
            self._toast("Batterie estimée remise à 100%")

        save_btn.connect("clicked", on_calibrate)
        charged_btn.connect("clicked", on_charged)
        refresh_label()
        self.device_detail_box.append(card)

    def _export_device_json(self, _btn, device: dict[str, Any]) -> None:
        chooser = Gtk.FileChooserNative(
            title="Exporter l’inspection JSON",
            transient_for=self,
            action=Gtk.FileChooserAction.SAVE,
            accept_label="Exporter",
            cancel_label="Annuler",
        )
        chooser.set_current_name("periphx-inspection.json")
        chooser.connect("response", self._on_export_device_done, device)
        chooser.show()

    def _on_export_device_done(self, chooser, response, device: dict[str, Any]) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if path and not Path(path).is_symlink():
            Path(path).write_text(json.dumps(device, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # ── 3. Mouse Studio & Keyboard Studio ────────────────────────────────────

    def _build_live_input_card(self, kind: str, title: str) -> Gtk.Box:
        card = self._card()
        card.append(self._section_heading(title))
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        selector = Gtk.DropDown.new_from_strings(["Aucun périphérique externe"])
        selector.set_hexpand(True)
        selector.set_sensitive(False)
        toggle = Gtk.Button(label="Démarrer", sensitive=False)
        toggle.add_css_class("periphx-primary")
        toggle.connect("clicked", self._toggle_input_test, kind)
        clear_btn = Gtk.Button(label="Effacer")
        clear_btn.add_css_class("periphx-secondary")
        clear_btn.connect("clicked", self._clear_input_log, kind)
        for widget in (selector, toggle, clear_btn):
            bar.append(widget)
        card.append(bar)
        status = Gtk.Label(
            label="L’écoute démarre uniquement après votre action et reste en lecture seule.",
            xalign=0,
            wrap=True,
        )
        status.add_css_class("periphx-dim")
        card.append(status)
        log = Gtk.Label(label="Aucun événement", xalign=0, yalign=0, wrap=True, selectable=True)
        log.add_css_class("periphx-mono")
        log_scroll = Gtk.ScrolledWindow(min_content_height=104)
        log_scroll.set_child(log)
        card.append(log_scroll)
        self.input_contexts[kind] = {
            "selector": selector,
            "toggle": toggle,
            "status": status,
            "log": log,
            "log_lines": [],
            "devices": [],
        }
        if kind == "keyboard":
            selector.connect("notify::selected", self._update_remap_controls)
        return card

    def _build_input_studio(self, kind: str) -> Gtk.Widget:
        if kind == "mouse":
            scroll, content = self._page_shell(
                "Mouse Studio", "Suivez les mouvements réels et préparez un profil de sensibilité local."
            )
            content.append(self._build_live_input_card("mouse", "Suivi réel de la souris"))
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
            activity = self._card()
            activity.set_hexpand(True)
            activity.append(self._section_heading("Mouvements & boutons en temps réel"))
            self.mouse_metrics = Gtk.Label(label="En attente du suivi", xalign=0)
            self.mouse_metrics.add_css_class("periphx-dim")
            self.mouse_activity = MouseActivityVisualizer(on_update=self._on_mouse_metrics)
            activity.append(self.mouse_activity)
            activity.append(self.mouse_metrics)
            row.append(activity)

            controls = self._card()
            controls.set_hexpand(True)
            controls.append(self._section_heading("Niveaux DPI"))
            dpi_row = Gtk.FlowBox(
                selection_mode=Gtk.SelectionMode.NONE,
                homogeneous=True,
                column_spacing=8,
                row_spacing=8,
                min_children_per_line=3,
                max_children_per_line=5,
            )
            for dpi in ("400", "800", "1600", "3200", "6400"):
                button = Gtk.Button(label=dpi)
                button.set_sensitive(False)
                button.set_tooltip_text("Réglage matériel indisponible sans pilote dédié")
                button.add_css_class("periphx-effect-tile")
                dpi_row.append(button)
            controls.append(dpi_row)
            for label, value in (("Polling Rate", "Non pris en charge"), ("Lift-off Distance", "Non pris en charge")):
                line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                line.add_css_class("periphx-boxed-row")
                name = Gtk.Label(label=label, xalign=0, hexpand=True)
                name.add_css_class("periphx-dim")
                val = Gtk.Label(label=value, xalign=1)
                line.append(name)
                line.append(val)
                controls.append(line)
            note = Gtk.Label(
                label="Les réglages DPI et polling s’activent uniquement avec un pilote matériel validé.",
                xalign=0,
                wrap=True,
            )
            note.add_css_class("periphx-dim")
            controls.append(note)
            row.append(controls)
            content.append(row)

            self._append_hyprland_pointer_card(content)
            return scroll

        scroll, content = self._page_shell(
            "Keyboard Studio", "Visualisez en direct les touches réellement pressées sur votre clavier."
        )
        preview = self._card()
        preview_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        preview_header.append(self._section_heading("Clavier"))
        preview_spacer = Gtk.Box(hexpand=True)
        preview_header.append(preview_spacer)
        preview_header.append(Gtk.Label(label="Disposition visuelle"))
        self.keyboard_layout_selector = Gtk.DropDown.new_from_strings(["QWERTY", "AZERTY"])
        self.keyboard_layout_selector.set_tooltip_text(
            "Change les touches affichées; ne modifie pas la disposition système."
        )
        self.keyboard_layout_selector.connect("notify::selected", self._on_keyboard_layout_changed)
        preview_header.append(self.keyboard_layout_selector)
        preview.append(preview_header)
        self.keyboard_layout_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, halign=Gtk.Align.CENTER)
        preview.append(self.keyboard_layout_box)
        self.keyboard_keys: dict[str, Gtk.Label] = {}
        self._render_keyboard_layout()
        content.append(preview)

        test_zone = self._card()
        test_zone.append(self._section_heading("Zone de test du remappage"))
        test_hint = Gtk.Label(
            label="Après avoir démarré le remappage, cliquez ici puis pressez la touche source. La touche reçue s’affiche sans quitter cette zone.",
            xalign=0,
            wrap=True,
        )
        test_hint.add_css_class("periphx-dim")
        test_zone.append(test_hint)
        test_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.keyboard_test_entry = Gtk.Entry(
            text="Cliquez sur « Tester ici », puis appuyez sur une touche remappée",
            editable=False,
            focusable=True,
            hexpand=True,
        )
        self.keyboard_test_entry.add_css_class("periphx-entry")
        key_controller = Gtk.EventControllerKey()
        key_controller.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_controller.connect("key-pressed", self._on_keyboard_test_key_pressed)
        self.keyboard_test_entry.add_controller(key_controller)
        focus_test = Gtk.Button(label="Tester ici")
        focus_test.add_css_class("periphx-secondary")
        focus_test.connect("clicked", self._focus_keyboard_test)
        test_row.append(self.keyboard_test_entry)
        test_row.append(focus_test)
        test_zone.append(test_row)

        remap = self._card()
        remap.append(self._section_heading("Remappage"))
        remap_line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        remap_line.append(Gtk.Label(label="Touche à remapper"))
        source = Gtk.DropDown.new_from_strings(["Sélectionner une touche", "Caps Lock", "Ctrl gauche", "Échap"])
        source.set_hexpand(True)
        source.connect("notify::selected", self._update_remap_controls)
        remap_line.append(source)
        remap_line.append(Gtk.Label(label="Nouvelle touche"))
        target = Gtk.DropDown.new_from_strings(["Sélectionner une touche", "Ctrl", "Échap", "Espace"])
        target.set_hexpand(True)
        target.connect("notify::selected", self._update_remap_controls)
        remap_line.append(target)
        self.remap_source = source
        self.remap_target = target
        self.remap_apply_button = Gtk.Button(label="Démarrer le remappage")
        self.remap_apply_button.set_sensitive(False)
        self.remap_apply_button.add_css_class("periphx-primary")
        self.remap_apply_button.connect("clicked", self._apply_keyboard_remap)
        remap_line.append(self.remap_apply_button)
        self.remap_stop_button = Gtk.Button(label="Arrêter")
        self.remap_stop_button.add_css_class("periphx-secondary")
        self.remap_stop_button.set_sensitive(False)
        self.remap_stop_button.connect("clicked", self._stop_keyboard_remap)
        remap_line.append(self.remap_stop_button)
        remap.append(remap_line)
        self.remap_status = Gtk.Label(label="Vérification de uinput…", xalign=0, wrap=True)
        self.remap_status.add_css_class("periphx-dim")
        remap.append(self.remap_status)
        content.append(remap)
        content.append(test_zone)
        content.append(self._build_live_input_card("keyboard", "Test des touches en direct"))
        return scroll

    def _on_keyboard_layout_changed(self, *_args) -> None:
        self._render_keyboard_layout()

    def _render_keyboard_layout(self) -> None:
        selected = self.keyboard_layout_selector.get_selected()
        layout = "AZERTY" if selected == 1 else "QWERTY"
        self.keyboard_pressed.clear()
        while (child := self.keyboard_layout_box.get_first_child()) is not None:
            self.keyboard_layout_box.remove(child)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, halign=Gtk.Align.CENTER)
        self.keyboard_keys = {}
        unit_px = 40
        gap_px = 5
        key_height = 38
        # Unit widths per physical evdev position; every row sums to 16.0u so
        # all five rows align flush on both edges like a real keyboard.
        key_units = {
            "backspace": 2.0,
            "tab": 1.75,
            "backslash": 2.25,
            "caps_lock": 2.25,
            "enter": 2.75,
            "left_shift": 2.0,
            "right_shift": 3.0,
            "left_ctrl": 1.5,
            "left_meta": 1.25,
            "left_alt": 1.25,
            "space": 6.5,
            "right_alt": 1.5,
            "right_meta": 1.25,
            "menu": 1.25,
            "right_ctrl": 1.5,
        }
        for row in keyboard_layout_rows(layout):
            row_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=gap_px)
            for event_name, label in row:
                u = key_units.get(event_name, 1.0)
                width_px = round(u * unit_px + (u - 1.0) * gap_px)
                keycap = Gtk.Label(label=label, xalign=0.5, yalign=0.5)
                keycap.add_css_class("periphx-keycap")
                keycap.set_hexpand(False)
                keycap.set_vexpand(False)
                keycap.set_size_request(width_px, key_height)
                row_box.append(keycap)
                self.keyboard_keys[event_name] = keycap
            vbox.append(row_box)
        self.keyboard_layout_box.append(vbox)

    def _focus_keyboard_test(self, _btn) -> None:
        self.keyboard_test_entry.grab_focus()
        self.keyboard_test_entry.set_text("Zone active — appuyez sur une touche")

    def _on_keyboard_test_key_pressed(self, _controller, keyval, _keycode, state) -> bool:
        key_name = Gdk.keyval_name(keyval)
        self.keyboard_test_entry.set_text(f"Touche reçue : {format_test_key(key_name)}")
        has_system_modifier = bool(
            state & (
                Gdk.ModifierType.CONTROL_MASK
                | Gdk.ModifierType.ALT_MASK
                | Gdk.ModifierType.SUPER_MASK
                | Gdk.ModifierType.META_MASK
            )
        )
        if has_system_modifier:
            return False
        # Keep navigation and activation keys inside the focused test zone so
        # testing Tab, arrows, Space, Enter or Escape never shifts focus away.
        return keyval in (
            Gdk.KEY_Escape,
            Gdk.KEY_space,
            Gdk.KEY_Tab,
            Gdk.KEY_ISO_Left_Tab,
            Gdk.KEY_Return,
            Gdk.KEY_KP_Enter,
            Gdk.KEY_Up,
            Gdk.KEY_Down,
            Gdk.KEY_Left,
            Gdk.KEY_Right,
            Gdk.KEY_Home,
            Gdk.KEY_End,
            Gdk.KEY_Page_Up,
            Gdk.KEY_Page_Down,
            Gdk.KEY_BackSpace,
            Gdk.KEY_Delete,
        )

    def _refresh_input_studio_status(self) -> None:
        self.remap_status.set_text("Vérification des permissions et des sessions…")

        def worker():
            try:
                status = ipc.request("get_input_studio_status") or {}
                active = ipc.request("get_active_remappings") or {}
                GLib.idle_add(self._apply_input_studio_status, status, active, None)
            except Exception as err:
                GLib.idle_add(self._apply_input_studio_status, {}, {}, str(err))

        threading.Thread(target=worker, daemon=True).start()

    def _apply_input_studio_status(self, status: dict[str, Any], active: dict[str, Any], error: str | None) -> bool:
        uinput = status.get("uinput") or {}
        self.uinput_writable = bool(uinput.get("writable"))
        sessions = active.get("sessions") or []
        self.remap_active_devices = {
            str(item.get("device_id")) for item in sessions
            if isinstance(item, dict) and item.get("active")
        }
        if error:
            self.remap_status.set_text(f"État indisponible : {error}")
        elif self.uinput_writable:
            self.remap_status.set_text("uinput prêt. Le remappage démarre uniquement après votre clic.")
        else:
            self.remap_status.set_text(
                str(uinput.get("hint") or "Accès à /dev/uinput indisponible. Voir docs/UINPUT-PERMISSIONS.md.")
            )
        self._update_remap_controls()
        return False

    def _update_remap_controls(self, *_args) -> None:
        if not hasattr(self, "remap_apply_button"):
            return
        context = self.input_contexts.get("keyboard") or {}
        devices = context.get("devices") or []
        selector = context.get("selector")
        selected = selector.get_selected() if selector is not None else 0xFFFFFFFF
        device = devices[selected] if selected < len(devices) else None
        rule = build_keyboard_remap_rule(
            self.remap_source.get_selected(), self.remap_target.get_selected()
        )
        device_id = str(device.get("id")) if device else None
        active = bool(device_id and device_id in self.remap_active_devices)
        owned = bool(device_id and device_id in self.remap_owned_devices)
        self.remap_apply_button.set_label("Appliquer" if owned else "Démarrer le remappage")
        self.remap_apply_button.set_sensitive(
            bool(self.uinput_writable and device_id and rule and (not active or owned))
        )
        self.remap_stop_button.set_sensitive(active)

    def _apply_keyboard_remap(self, _btn) -> None:
        context = self.input_contexts.get("keyboard") or {}
        devices = context.get("devices") or []
        selector = context.get("selector")
        selected = selector.get_selected() if selector is not None else 0xFFFFFFFF
        device = devices[selected] if selected < len(devices) else None
        rule = build_keyboard_remap_rule(
            self.remap_source.get_selected(), self.remap_target.get_selected()
        )
        if not self.uinput_writable or device is None or rule is None:
            self.remap_status.set_text("Choisissez un périphérique et deux touches différentes; uinput doit être accessible.")
            return
        device_id = str(device["id"])
        owned = device_id in self.remap_owned_devices
        method = "restart_input_remapping" if owned else "start_input_remapping"
        params: dict[str, Any] = {"device_id": device_id, "rules": [rule]}
        # Suppress the source key so applications receive only its remapped output.
        # Restart owned sessions because uinput capabilities are fixed at creation.
        params["exclusive_grab"] = True
        self.remap_apply_button.set_sensitive(False)
        self.remap_status.set_text("Validation et application du remappage…")

        def worker():
            try:
                ipc.request("validate_remap", {"rules": [rule]})
                if owned:
                    ipc.request("stop_input_remapping", {"device_id": device_id})
                result = ipc.request("start_input_remapping", params)
                GLib.idle_add(self._remap_action_done, device_id, method, result, None)
            except Exception as err:
                GLib.idle_add(self._remap_action_done, device_id, method, None, str(err))

        threading.Thread(target=worker, daemon=True).start()

    def _remap_action_done(
        self, device_id: str, method: str, result: dict[str, Any] | None, error: str | None
    ) -> bool:
        if error:
            if method == "restart_input_remapping":
                self.remap_owned_devices.discard(device_id)
                self.remap_active_devices.discard(device_id)
            self.remap_status.set_text(f"Remappage refusé : {error}")
        else:
            self.remap_owned_devices.add(device_id)
            self.remap_active_devices.add(device_id)
            self.remap_status.set_text(
                f"Remappage actif sur {result.get('device_name', device_id)} · {result.get('rule_count', 0)} règle(s). Le clavier sera libéré à la fermeture de PeriphX."
            )
        self._update_remap_controls()
        return False

    def _stop_keyboard_remap(self, _btn) -> None:
        context = self.input_contexts.get("keyboard") or {}
        devices = context.get("devices") or []
        selector = context.get("selector")
        selected = selector.get_selected() if selector is not None else 0xFFFFFFFF
        device = devices[selected] if selected < len(devices) else None
        device_id = str(device.get("id")) if device else None
        if not device_id:
            return
        self.remap_stop_button.set_sensitive(False)

        def worker():
            try:
                ipc.request("stop_input_remapping", {"device_id": device_id})
                GLib.idle_add(self._remap_stopped, device_id, None)
            except Exception as err:
                GLib.idle_add(self._remap_stopped, device_id, str(err))

        threading.Thread(target=worker, daemon=True).start()

    def _remap_stopped(self, device_id: str, error: str | None) -> bool:
        if error:
            self.remap_status.set_text(f"Arrêt refusé : {error}")
        else:
            self.remap_owned_devices.discard(device_id)
            self.remap_active_devices.discard(device_id)
            self.remap_status.set_text("Session de remappage arrêtée.")
        self._update_remap_controls()
        return False

    def _stop_owned_remappings(self) -> None:
        for device_id in tuple(self.remap_owned_devices):
            _safe_stop_remapping(device_id)
        self.remap_owned_devices.clear()

    def _append_hyprland_pointer_card(self, parent_box: Gtk.Box) -> None:
        card = self._card()
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.append(self._section_heading("Sensibilité & DPI équivalent (Hyprland)"))
        head.append(Gtk.Box(hexpand=True))
        head.append(status_badge("Logiciel · session", "ok"))
        card.append(head)

        desc = Gtk.Label(
            label=(
                "Réglage unifié (courbe + Hyprland input:sensitivity). Échelle exprimée en "
                "DPI équivalent logiciel (base 1000 DPI = 0.00) — ne modifie pas le capteur matériel."
            ),
            xalign=0,
            wrap=True,
        )
        desc.add_css_class("periphx-dim")
        card.append(desc)

        self.sensitivity_curve = SensitivityCurve()
        card.append(self.sensitivity_curve)

        dpi_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dpi_row.append(Gtk.Label(label="DPI équiv."))
        self.hypr_dpi_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 400, 2000, 50)
        self.hypr_dpi_scale.set_value(1000)
        self.hypr_dpi_scale.set_hexpand(True)
        self.hypr_sens_lbl = Gtk.Label(label="~1000 DPI  (sens 0.00)")

        def dpi_to_hypr(dpi: float) -> float:
            return max(-1.0, min(1.0, (dpi - 1000.0) / 1000.0))

        def on_dpi_changed(scale: Gtk.Scale) -> None:
            dpi = float(scale.get_value())
            sens = dpi_to_hypr(dpi)
            self.hypr_sens_lbl.set_text(f"~{int(round(dpi))} DPI  (sens {sens:+.2f})")
            self.sensitivity_exp = max(0.5, min(2.2, 1.0 - sens * 0.45))
            self.sensitivity_curve.set_exponent(self.sensitivity_exp)

        self.hypr_dpi_scale.connect("value-changed", on_dpi_changed)
        dpi_row.append(self.hypr_dpi_scale)
        dpi_row.append(self.hypr_sens_lbl)
        card.append(dpi_row)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        actions.append(Gtk.Label(label="Profil"))
        self.hypr_accel_dd = Gtk.DropDown.new_from_strings(["adaptive", "flat"])
        actions.append(self.hypr_accel_dd)
        actions.append(Gtk.Box(hexpand=True))
        reset_btn = Gtk.Button(label="Réinitialiser (1000 DPI)")
        reset_btn.add_css_class("periphx-secondary")
        apply_btn = Gtk.Button(label="Appliquer (Hyprland)")
        apply_btn.add_css_class("periphx-primary")
        actions.append(reset_btn)
        actions.append(apply_btn)
        card.append(actions)

        self.hypr_pointer_status = Gtk.Label(
            label="Prêt — réglage temporaire de session (non destructif).",
            xalign=0,
            wrap=True,
        )
        self.hypr_pointer_status.add_css_class("periphx-dim")
        card.append(self.hypr_pointer_status)

        def apply_pointer(dpi: float, profile: str) -> None:
            value = dpi_to_hypr(dpi)

            def worker():
                import subprocess
                try:
                    r1 = subprocess.run(
                        ["hyprctl", "keyword", "input:sensitivity", f"{value:.2f}"],
                        capture_output=True, text=True, timeout=2.0,
                    )
                    r2 = subprocess.run(
                        ["hyprctl", "keyword", "input:accel_profile", profile],
                        capture_output=True, text=True, timeout=2.0,
                    )
                    if r1.returncode == 0 and r2.returncode == 0:
                        msg = (
                            f"Appliqué : ~{int(round(dpi))} DPI éq. "
                            f"(sensitivity={value:+.2f}, accel_profile={profile})."
                        )
                    else:
                        msg = f"Erreur hyprctl : {(r1.stderr or r1.stdout or r2.stderr or r2.stdout).strip()}"
                except Exception as err:
                    msg = f"hyprctl indisponible : {err}"
                GLib.idle_add(self.hypr_pointer_status.set_text, msg)
            threading.Thread(target=worker, daemon=True).start()

        def on_apply(_btn: Gtk.Button) -> None:
            profile = "flat" if self.hypr_accel_dd.get_selected() == 1 else "adaptive"
            apply_pointer(float(self.hypr_dpi_scale.get_value()), profile)

        def on_reset(_btn: Gtk.Button) -> None:
            self.hypr_dpi_scale.set_value(1000)
            self.hypr_accel_dd.set_selected(0)
            apply_pointer(1000.0, "adaptive")

        apply_btn.connect("clicked", on_apply)
        reset_btn.connect("clicked", on_reset)
        on_dpi_changed(self.hypr_dpi_scale)
        parent_box.append(card)

    def _on_sens_changed(self, scale: Gtk.Scale) -> None:
        self.sensitivity_exp = scale.get_value()
        self.sens_val_lbl.set_text(f"{self.sensitivity_exp:.2f}")
        self.sensitivity_curve.set_exponent(self.sensitivity_exp)

    def _on_mouse_metrics(self, movement_events: int, clicks: int) -> None:
        if hasattr(self, "mouse_metrics"):
            self.mouse_metrics.set_text(f"Mouvements reçus : {movement_events}  ·  Clics : {clicks}")

    # ── 4. Manettes (Controller Studio with StickVisualizer) ─────────────────

    def _build_controller_studio(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Controller Studio",
            "Suivez boutons et axes réels; la zone morte affichée est un aperçu local.",
        )
        sticks_card = self._card()
        sticks_card.set_hexpand(True)
        sticks_card.append(self._section_heading("Sticks & gâchettes"))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=24, halign=Gtk.Align.CENTER)
        self.stick_left = StickVisualizer("Stick gauche")
        self.stick_right = StickVisualizer("Stick droit")
        self.tilt_indicator = TiltIndicator()
        for label_text, widget in (
            ("Stick gauche", self.stick_left),
            ("Inclinaison / Gyro", self.tilt_indicator),
            ("Stick droit", self.stick_right),
        ):
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, halign=Gtk.Align.CENTER)
            col.append(widget)
            l = Gtk.Label(label=label_text)
            l.add_css_class("periphx-dim")
            col.append(l)
            row.append(col)
        sticks_card.append(row)

        triggers_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.trigger_bar_left = TriggerBar("LT")
        self.trigger_bar_right = TriggerBar("RT")
        triggers_row.append(self.trigger_bar_left)
        triggers_row.append(self.trigger_bar_right)
        sticks_card.append(triggers_row)

        dz_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        dz_row.append(Gtk.Label(label="Zone morte des sticks"))
        self.dz_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 0.35, 0.01)
        self.dz_scale.set_value(self.deadzone)
        self.dz_scale.set_hexpand(True)
        self.dz_scale.connect("value-changed", self._on_deadzone_changed)
        dz_row.append(self.dz_scale)
        self.dz_val_lbl = Gtk.Label(label=f"{int(self.deadzone * 100)} %")
        dz_row.append(self.dz_val_lbl)
        sticks_card.append(dz_row)
        content.append(self._build_live_input_card("gamepad", "Suivi réel des boutons et axes"))
        self.ctrl_bt_repair_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.ctrl_bt_repair_box.set_visible(False)
        content.append(self.ctrl_bt_repair_box)
        model_card = self._card()
        model_card.set_hexpand(True)
        model_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.controller_model_icon = Gtk.Image()
        self.controller_model_icon.set_pixel_size(28)
        self.controller_model_icon.set_visible(False)
        model_header.append(self.controller_model_icon)
        model_header.append(self._section_heading("Aperçu adaptatif de la manette"))
        model_spacer = Gtk.Box(hexpand=True)
        model_header.append(model_spacer)
        model_header.append(Gtk.Label(label="Modèle visuel"))
        self.controller_model_selector = Gtk.DropDown.new_from_strings(
            ["Auto (détecté)", "PlayStation", "Xbox", "Nintendo"]
        )
        self.controller_model_selector.connect("notify::selected", self._on_controller_model_changed)
        model_header.append(self.controller_model_selector)
        model_card.append(model_header)
        self.controller_visual = ControllerVisualizer()
        model_card.append(self.controller_visual)
        self.controller_model_hint = Gtk.Label(
            label="Modèle détecté automatiquement selon le VID/PID et le nom du périphérique.",
            xalign=0,
            wrap=True,
        )
        self.controller_model_hint.add_css_class("periphx-dim")
        model_card.append(self.controller_model_hint)
        content.append(model_card)
        content.append(sticks_card)

        self.gamepad_remap_table: dict[str, str] = {}
        self.gamepad_remap_active_device: str | None = None
        self.controller_buttons: dict[str, Gtk.Label] = {}
        self._append_controller_mapping_studio_card(content)

        self._append_gyro_test_card(content)

        haptic_card = self._card()
        haptic_card.append(self._section_heading("Retour haptique (vibration)"))
        haptic_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        haptic_row.append(Gtk.Label(label="Intensité"))
        self.rumble_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 100, 5)
        self.rumble_scale.set_value(65)
        self.rumble_scale.set_hexpand(True)
        haptic_row.append(self.rumble_scale)
        haptic_row.append(Gtk.Label(label="Durée (ms)"))
        self.rumble_duration_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 150, 1500, 50)
        self.rumble_duration_scale.set_value(450)
        self.rumble_duration_scale.set_size_request(140, -1)
        haptic_row.append(self.rumble_duration_scale)
        self.rumble_test_button = Gtk.Button(label="Tester la vibration")
        self.rumble_test_button.add_css_class("periphx-primary")
        self.rumble_test_button.connect("clicked", self._on_test_gamepad_rumble)
        haptic_row.append(self.rumble_test_button)
        haptic_card.append(haptic_row)
        self.rumble_status = Gtk.Label(
            label="Utilise Linux evdev FF_RUMBLE sur la manette sélectionnée.",
            xalign=0,
            wrap=True,
        )
        self.rumble_status.add_css_class("periphx-dim")
        haptic_card.append(self.rumble_status)
        content.append(haptic_card)

        self.controller_list_box = self._card()
        content.append(self.controller_list_box)
        return scroll

    def _append_controller_mapping_studio_card(self, parent_box: Gtk.Box) -> None:
        self.ctrl_capture = controller_mapping.CaptureStateMachine()
        self.ctrl_profile = controller_mapping.new_profile("Default", preset="Default")
        self.ctrl_map_buttons: dict[str, Gtk.Button] = {}
        self.ctrl_map_labels: dict[str, Gtk.Label] = {}

        card = self._card()
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.append(self._section_heading("Mapping & Remappage"))
        head.append(Gtk.Box(hexpand=True))
        head.append(status_badge("Gyro : non exposé sur ShanWan", "warn"))
        card.append(head)

        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        toolbar.append(Gtk.Label(label="Profil"))
        preset_names = list(controller_mapping.PRESETS.keys())
        self.ctrl_preset_dd = Gtk.DropDown.new_from_strings(preset_names)
        self.ctrl_preset_dd.set_selected(preset_names.index("Default"))
        toolbar.append(self.ctrl_preset_dd)

        toolbar.append(Gtk.Label(label="Conventions"))
        self.ctrl_layout_dd = Gtk.DropDown.new_from_strings(["Xbox", "PlayStation"])
        toolbar.append(self.ctrl_layout_dd)

        save_btn = Gtk.Button(label="Save")
        save_btn.add_css_class("periphx-primary")
        reset_btn = Gtk.Button(label="Reset")
        reset_btn.add_css_class("periphx-secondary")
        cancel_btn = Gtk.Button(label="Annuler capture")
        cancel_btn.add_css_class("periphx-secondary")
        toolbar.append(Gtk.Box(hexpand=True))
        toolbar.append(cancel_btn)
        toolbar.append(reset_btn)
        toolbar.append(save_btn)
        card.append(toolbar)

        self.ctrl_capture_status = Gtk.Label(
            label="Cliquez sur une touche ci-dessous puis appuyez sur le bouton physique de votre manette (avec Test Controller actif).",
            xalign=0,
            wrap=True,
        )
        self.ctrl_capture_status.add_css_class("periphx-dim")
        card.append(self.ctrl_capture_status)

        grid = Gtk.Grid(column_spacing=8, row_spacing=6, column_homogeneous=True)
        for idx, control in enumerate(controller_mapping.LOGICAL_BUTTONS):
            col = idx % 3
            row = idx // 3
            btn = Gtk.Button()
            btn.add_css_class("periphx-secondary")
            inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = Gtk.Label(label=controller_mapping.label_for(control, self.ctrl_profile["layout"]), xalign=0, hexpand=True)
            val = Gtk.Label(label=self.ctrl_profile["mappings"].get(control, "—"), xalign=1)
            val.add_css_class("periphx-dim")
            inner.append(lbl)
            inner.append(val)
            btn.set_child(inner)
            btn.connect("clicked", lambda _b, cid=control: self._start_controller_capture(cid))
            grid.attach(btn, col, row, 1, 1)
            self.ctrl_map_buttons[control] = val
            self.ctrl_map_labels[control] = lbl
        card.append(grid)

        # Single merged execution bar (Internal preview / System uinput)
        exec_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.gp_remap_mode = Gtk.DropDown.new_from_strings([
            "Interne (aperçu)",
            "Système (uinput)",
        ])
        exec_row.append(self.gp_remap_mode)
        self.gp_remap_grab = Gtk.CheckButton(label="Interception exclusive (EVIOCGRAB)")
        self.gp_remap_grab.set_tooltip_text(
            "Uniquement en mode Système (uinput) : masque les boutons physiques aux autres apps."
        )
        exec_row.append(self.gp_remap_grab)
        exec_row.append(Gtk.Box(hexpand=True))
        apply_gp_btn = Gtk.Button(label="Appliquer le profil")
        apply_gp_btn.add_css_class("periphx-primary")
        apply_gp_btn.connect("clicked", self._on_apply_gamepad_remap)
        stop_gp_btn = Gtk.Button(label="Arrêter")
        stop_gp_btn.add_css_class("periphx-secondary")
        stop_gp_btn.connect("clicked", self._on_stop_gamepad_remap)
        exec_row.append(apply_gp_btn)
        exec_row.append(stop_gp_btn)
        card.append(exec_row)

        self.gp_remap_status = Gtk.Label(
            label="Interne : aperçu local. Système : applique le profil via uinput pour tous les jeux.",
            xalign=0,
            wrap=True,
        )
        self.gp_remap_status.add_css_class("periphx-dim")
        card.append(self.gp_remap_status)

        def refresh_mapping_labels(*_args) -> None:
            layout = "playstation" if self.ctrl_layout_dd.get_selected() == 1 else "xbox"
            self.ctrl_profile["layout"] = layout
            for cid in controller_mapping.LOGICAL_BUTTONS:
                self.ctrl_map_labels[cid].set_label(controller_mapping.label_for(cid, layout))
                self.ctrl_map_buttons[cid].set_label(self.ctrl_profile["mappings"].get(cid, "—"))

        def on_preset_changed(*_args) -> None:
            sel = self.ctrl_preset_dd.get_selected()
            if 0 <= sel < len(preset_names):
                pname = preset_names[sel]
                self.ctrl_profile = controller_mapping.new_profile(
                    pname,
                    preset=pname,
                    layout="playstation" if self.ctrl_layout_dd.get_selected() == 1 else "xbox",
                )
                refresh_mapping_labels()

        def on_save(_btn: Gtk.Button) -> None:
            try:
                path = controller_mapping.save_profile(self.ctrl_profile)
                self._toast(f"Profil enregistré : {path.name}")
                self.ctrl_capture_status.set_label(f"Profil « {self.ctrl_profile['name']} » sauvegardé ({path}).")
            except (OSError, ValueError) as err:
                self.ctrl_capture_status.set_label(f"Erreur sauvegarde : {err}")

        def on_reset(_btn: Gtk.Button) -> None:
            self.ctrl_capture.cancel()
            on_preset_changed()
            self.ctrl_capture_status.set_label("Mapping réinitialisé.")

        def on_cancel(_btn: Gtk.Button) -> None:
            self.ctrl_capture.cancel()
            self.ctrl_capture_status.set_label("Capture annulée.")

        self.ctrl_preset_dd.connect("notify::selected", on_preset_changed)
        self.ctrl_layout_dd.connect("notify::selected", refresh_mapping_labels)
        save_btn.connect("clicked", on_save)
        reset_btn.connect("clicked", on_reset)
        cancel_btn.connect("clicked", on_cancel)
        parent_box.append(card)

    def _start_controller_capture(self, logical_id: str) -> None:
        self.ctrl_capture.start(logical_id, self.ctrl_profile["calibration"].get("neutral_offsets"))
        name = controller_mapping.label_for(logical_id, self.ctrl_profile["layout"])
        self.ctrl_capture_status.set_label(f"Press the button you want to assign → {name}")

    def _on_controller_capture_done(self, logical_id: str, physical_code: str) -> None:
        self.ctrl_profile["mappings"][logical_id] = physical_code
        if logical_id in self.ctrl_map_buttons:
            self.ctrl_map_buttons[logical_id].set_label(physical_code)
        name = controller_mapping.label_for(logical_id, self.ctrl_profile["layout"])
        self.ctrl_capture_status.set_label(f"Associé : {name} ← {physical_code} (cliquez Save pour enregistrer).")

    def _find_motion_sensor_node(self) -> str | None:
        context = self.input_contexts.get("gamepad") or {}
        devices = context.get("devices") or []
        idx = context["selector"].get_selected() if context.get("selector") else -1
        candidates: list[dict[str, Any]] = []
        if 0 <= idx < len(devices):
            candidates.append(devices[idx])
        candidates.extend(d for d in self.devices if d.get("class") == "gamepad")
        for dev in candidates:
            for node in dev.get("nodes") or []:
                if not str(node).startswith("/dev/input/event"):
                    continue
                ev_name = Path(str(node)).name
                name_path = Path(f"/sys/class/input/{ev_name}/device/name")
                try:
                    if name_path.is_file():
                        label = name_path.read_text(encoding="utf-8").strip().casefold()
                        if any(k in label for k in ("motion sensor", "accelerometer", "gyroscope")):
                            return str(node)
                except OSError:
                    continue
        return None

    def _append_gyro_test_card(self, parent_box: Gtk.Box) -> None:
        self._gyro_stop_event = threading.Event()
        self._gyro_running = False
        self._gyro_ahrs = gyro_studio.ComplementaryAHRS(alpha=0.96)
        self._gyro_cal_deadline = 0.0
        self._gyro_hz = 0.0
        self._gyro_device_key = "default"

        card = self._card()
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        head.append(self._section_heading("Gyroscope Studio 3D (CC0 GLB · Quaternions)"))
        head.append(Gtk.Box(hexpand=True))
        self.gyro_badge = status_badge("Prêt", "muted")
        head.append(self.gyro_badge)
        card.append(head)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.gyro_preview_3d = GyroPreview3D(lod="lod2")
        body.append(self.gyro_preview_3d)

        stats = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, valign=Gtk.Align.CENTER)
        stats.set_size_request(235, -1)
        self.gyro_pitch_lbl = Gtk.Label(label="Pitch : 0.0°", xalign=0)
        self.gyro_roll_lbl = Gtk.Label(label="Roll  : 0.0°", xalign=0)
        self.gyro_yaw_lbl = Gtk.Label(label="Yaw   : 0.0°", xalign=0)
        self.gyro_rate_lbl = Gtk.Label(label="Gyro (°/s) : X=0  Y=0  Z=0", xalign=0)
        self.gyro_rate_lbl.add_css_class("periphx-dim")
        self.gyro_hz_lbl = Gtk.Label(label="Fréquence : — Hz · Calibration : non", xalign=0)
        self.gyro_hz_lbl.add_css_class("periphx-dim")
        self.gyro_node_lbl = Gtk.Label(label="Source : recherche automatique…", xalign=0, wrap=True)
        self.gyro_node_lbl.add_css_class("periphx-dim")
        self.gyro_xyz_note = Gtk.Label(
            label="Note : la position XYZ absolue nécessite un suivi optique/externe.",
            xalign=0,
            wrap=True,
        )
        self.gyro_xyz_note.add_css_class("periphx-dim")
        for lbl in (
            self.gyro_pitch_lbl,
            self.gyro_roll_lbl,
            self.gyro_yaw_lbl,
            self.gyro_rate_lbl,
            self.gyro_hz_lbl,
            self.gyro_node_lbl,
            self.gyro_xyz_note,
        ):
            stats.append(lbl)
        body.append(stats)
        card.append(body)

        opts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        opts.append(Gtk.Label(label="Détail (générique)"))
        lod_dd = Gtk.DropDown.new_from_strings(["LOD2 (3.3k)", "LOD1 (8.2k)", "LOD0 (15.7k)"])
        lod_codes = ("lod2", "lod1", "lod0")
        lod_dd.connect(
            "notify::selected",
            lambda dd, _p: self.gyro_preview_3d.set_lod(lod_codes[dd.get_selected()])
            if 0 <= dd.get_selected() < len(lod_codes) else None,
        )
        opts.append(lod_dd)

        opts.append(Gtk.Label(label="Caméra"))
        cam_dd = Gtk.DropDown.new_from_strings(["Face", "3/4", "Dessus", "Côté"])
        cam_angles = ((22.0, 0.0), (26.0, 32.0), (75.0, 0.0), (12.0, 75.0))
        cam_dd.set_selected(1)
        self.gyro_preview_3d.set_camera(*cam_angles[1])
        cam_dd.connect(
            "notify::selected",
            lambda dd, _p: self.gyro_preview_3d.set_camera(*cam_angles[dd.get_selected()])
            if 0 <= dd.get_selected() < len(cam_angles) else None,
        )
        opts.append(cam_dd)

        grid_chk = Gtk.CheckButton(label="Grille", active=True)
        grid_chk.connect("toggled", lambda b: self.gyro_preview_3d.set_overlays(show_grid=b.get_active()))
        axes_chk = Gtk.CheckButton(label="Axes XYZ", active=True)
        axes_chk.connect("toggled", lambda b: self.gyro_preview_3d.set_overlays(show_axes=b.get_active()))
        opts.append(grid_chk)
        opts.append(axes_chk)
        card.append(opts)

        # 3D controller model library selector (auto by VID:PID or manual)
        lib_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        lib_row.append(Gtk.Label(label="Bibliothèque 3D"))
        lib_models = gyro_studio.list_library_models()
        lib_labels = ["Auto (VID:PID)"] + [
            f"{m.get('model', m['id'])} ({'installé' if m.get('model_present') else 'générique'})"
            for m in lib_models
        ]
        lib_dd = Gtk.DropDown.new_from_strings(lib_labels)
        lib_row.append(lib_dd)
        self.gyro_model_meta_lbl = Gtk.Label(
            label="Modèle générique CC0 1.0 (3 342 tris) — prêt hors ligne.",
            xalign=0,
            wrap=True,
            hexpand=True,
        )
        self.gyro_model_meta_lbl.add_css_class("periphx-dim")
        lib_row.append(self.gyro_model_meta_lbl)
        card.append(lib_row)

        def on_lib_changed(dd: Gtk.DropDown, _p) -> None:
            sel = dd.get_selected()
            if sel == 0:
                context = self.input_contexts.get("gamepad") or {}
                devs = context.get("devices") or []
                idx = context["selector"].get_selected() if context.get("selector") else -1
                dev = devs[idx] if (0 <= idx < len(devs)) else None
                info = gyro_studio.resolve_model_for_device(dev)
            elif 1 <= sel <= len(lib_models):
                chosen = lib_models[sel - 1]
                info = {
                    **chosen,
                    "model_path": chosen.get("model_path") or str(gyro_studio.lod_path("lod2")),
                    "using_fallback": not chosen.get("model_present"),
                }
            else:
                return
            path = info.get("model_path")
            origin = info.get("origin", "cc0_library")
            is_generic = info.get("id") == "generic" or info.get("using_fallback")
            lod_dd.set_sensitive(bool(is_generic))
            if path:
                self.gyro_preview_3d.set_model_path(path, label=info.get("model", "3D"), origin=origin)
            tag = "CC0" if origin == "cc0_library" else "Communautaire"
            fb = " · repli générique CC0" if info.get("using_fallback") else ""
            self.gyro_model_meta_lbl.set_text(
                f"{info.get('manufacturer', '')} — {info.get('model', '')} · {tag} · {info.get('license', '')}{fb}"
            )

        lib_dd.connect("notify::selected", on_lib_changed)
        self._gyro_refresh_model_cb = lambda: on_lib_changed(lib_dd, None)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.gyro_start_btn = Gtk.Button(label="Démarrer")
        self.gyro_start_btn.add_css_class("periphx-primary")
        self.gyro_stop_btn = Gtk.Button(label="Arrêter")
        self.gyro_stop_btn.add_css_class("periphx-secondary")
        self.gyro_stop_btn.set_sensitive(False)
        calibrate_btn = Gtk.Button(label="Calibrer")
        calibrate_btn.add_css_class("periphx-secondary")
        recenter_btn = Gtk.Button(label="Recentrer")
        recenter_btn.add_css_class("periphx-secondary")
        controls.append(self.gyro_start_btn)
        controls.append(self.gyro_stop_btn)
        controls.append(calibrate_btn)
        controls.append(recenter_btn)
        controls.append(Gtk.Box(hexpand=True))
        card.append(controls)

        self.gyro_start_btn.connect("clicked", lambda *_: self._start_gyro_test())
        self.gyro_stop_btn.connect("clicked", lambda *_: self._stop_gyro_test())
        calibrate_btn.connect("clicked", lambda *_: self._calibrate_gyro())
        recenter_btn.connect("clicked", lambda *_: self._recenter_gyro())
        parent_box.append(card)

    def _calibrate_gyro(self) -> None:
        if not self._gyro_running:
            self.gyro_node_lbl.set_text("Démarrez d’abord le test gyro, posez la manette à plat, puis cliquez Calibrer.")
            return
        self._gyro_ahrs.start_calibration()
        self._gyro_cal_deadline = time.monotonic() + 1.5
        self.gyro_badge.set_text("Calibration…")
        self.gyro_node_lbl.set_text("Gardez la manette immobile pendant 1,5 s…")

    def _recenter_gyro(self) -> None:
        self._gyro_ahrs.recenter()
        self.gyro_preview_3d.update_quaternion(self._gyro_ahrs.display_quaternion(), active=self._gyro_running)
        self.gyro_node_lbl.set_text("Orientation recentrée (biais de calibration inchangé).")

    def _start_gyro_test(self) -> None:
        if self._gyro_running:
            return
        node = self._find_motion_sensor_node()
        if not node:
            self.gyro_node_lbl.set_text("Aucun capteur gyroscope/accéléromètre exposé par cette manette.")
            self.gyro_badge.set_text("Absent")
            return
        if not os.access(node, os.R_OK):
            self.gyro_node_lbl.set_text(f"Accès lecture refusé sur {node} (ajoutez votre utilisateur au groupe input).")
            self.gyro_badge.set_text("Accès refusé")
            return

        self._gyro_device_key = Path(node).name
        self._gyro_ahrs.load_calibration(self._gyro_device_key)
        self._gyro_stop_event.clear()
        self._gyro_running = True
        self._gyro_cal_deadline = 0.0
        self.gyro_start_btn.set_sensitive(False)
        self.gyro_stop_btn.set_sensitive(True)
        self.gyro_node_lbl.set_text(f"Lecture seule : {node}")
        self.gyro_badge.set_text("Actif")

        def worker():
            import fcntl, select, struct
            EVIOCGABS = lambda a: (2 << 30) | (24 << 16) | (ord("E") << 8) | (0x40 + a)
            fmt = "qqHHi"
            ev_size = struct.calcsize(fmt)
            accel = [0.0, 0.0, 8192.0]
            gyro_res = [1024.0, 1024.0, 1024.0]
            gyro_val = [0.0, 0.0, 0.0]
            last_t = time.monotonic()
            last_ui = 0.0
            hz_count = 0
            hz_start = time.monotonic()
            hz_val = 0.0
            fd = None
            try:
                fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK)
                for axis in range(3):
                    buf = bytearray(24)
                    try:
                        fcntl.ioctl(fd, EVIOCGABS(axis), buf)
                        val, _mn, _mx, _fuzz, _flat, _res = struct.unpack("6i", buf)
                        accel[axis] = float(val)
                    except OSError:
                        pass
                for axis in range(3):
                    buf = bytearray(24)
                    try:
                        fcntl.ioctl(fd, EVIOCGABS(3 + axis), buf)
                        _val, _mn, _mx, _fuzz, _flat, res = struct.unpack("6i", buf)
                        if res > 0:
                            gyro_res[axis] = float(res)
                    except OSError:
                        pass
                while not self._gyro_stop_event.is_set():
                    ready, _, _ = select.select([fd], [], [], 0.1)
                    if not ready:
                        continue
                    try:
                        data = os.read(fd, ev_size * 16)
                    except BlockingIOError:
                        continue
                    except OSError as err:
                        GLib.idle_add(self._gyro_error, f"Capteur déconnecté : {err}")
                        break
                    for offset in range(0, len(data) - ev_size + 1, ev_size):
                        _s, _u, etype, code, val = struct.unpack_from(fmt, data, offset)
                        if etype == 3:  # EV_ABS
                            if code in (0, 1, 2):
                                accel[code] = float(val)
                            elif code in (3, 4, 5):
                                gyro_val[code - 3] = float(val) / gyro_res[code - 3]
                        elif etype == 0 and code == 0:  # SYN_REPORT
                            hz_count += 1
                    now = time.monotonic()
                    dt = max(0.0, min(0.1, now - last_t))
                    last_t = now
                    q_disp = self._gyro_ahrs.update(
                        gyro_val[0], gyro_val[1], gyro_val[2],
                        accel[0], accel[1], accel[2],
                        dt,
                    )
                    if self._gyro_ahrs.calibrating and self._gyro_cal_deadline > 0 and now >= self._gyro_cal_deadline:
                        cal_res = self._gyro_ahrs.finish_calibration()
                        if cal_res.get("ok"):
                            try:
                                self._gyro_ahrs.save_calibration(self._gyro_device_key)
                            except (OSError, ValueError):
                                pass
                        GLib.idle_add(self._gyro_calibration_done, cal_res)
                    if now - hz_start >= 1.0:
                        hz_val = hz_count / (now - hz_start)
                        hz_count = 0
                        hz_start = now
                    if now - last_ui >= 0.033:  # 30 FPS cap for modest PCs
                        last_ui = now
                        GLib.idle_add(
                            self._apply_gyro_sample,
                            q_disp,
                            gyro_val[0],
                            gyro_val[1],
                            gyro_val[2],
                            hz_val,
                        )
            except OSError as err:
                GLib.idle_add(self._gyro_error, str(err))
            finally:
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass

        threading.Thread(target=worker, daemon=True).start()

    def _gyro_calibration_done(self, res: dict[str, Any]) -> bool:
        if res.get("ok"):
            self.gyro_badge.set_text("Calibré")
            self.gyro_node_lbl.set_text(
                f"Calibration enregistrée ({res['samples']} éch., biais {res['bias_dps']} °/s)."
            )
        else:
            self.gyro_badge.set_text("Actif")
            self.gyro_node_lbl.set_text(f"Calibration annulée : {res.get('error')}")
        return False

    def _apply_gyro_sample(
        self, q_disp: tuple[float, float, float, float], gx: float, gy: float, gz: float, hz: float
    ) -> bool:
        if not self._gyro_running:
            return False
        dp, dr, dy = gyro_studio.quat_to_euler_deg(q_disp)
        self.gyro_preview_3d.update_quaternion(q_disp, active=True)
        if hasattr(self, "tilt_indicator"):
            self.tilt_indicator.update(pitch=dp / 60.0, roll=dr / 60.0, has_sensor=True)
        self.gyro_pitch_lbl.set_text(f"Pitch : {dp:+.1f}°")
        self.gyro_roll_lbl.set_text(f"Roll  : {dr:+.1f}°")
        self.gyro_yaw_lbl.set_text(f"Yaw   : {dy:+.1f}°")
        self.gyro_rate_lbl.set_text(f"Gyro (°/s) : X={gx:+.0f}  Y={gy:+.0f}  Z={gz:+.0f}")
        cal_txt = "oui" if self._gyro_ahrs.calibrated else "non"
        self.gyro_hz_lbl.set_text(f"Fréquence : {hz:.0f} Hz · Calibration : {cal_txt}")
        return False

    def _gyro_error(self, message: str) -> bool:
        self._stop_gyro_test()
        self.gyro_node_lbl.set_text(message)
        self.gyro_badge.set_text("Arrêté")
        return False

    def _stop_gyro_test(self) -> None:
        if hasattr(self, "_gyro_stop_event"):
            self._gyro_stop_event.set()
        self._gyro_running = False
        if hasattr(self, "gyro_start_btn"):
            self.gyro_start_btn.set_sensitive(True)
        if hasattr(self, "gyro_stop_btn"):
            self.gyro_stop_btn.set_sensitive(False)
        if hasattr(self, "gyro_badge"):
            self.gyro_badge.set_text("Prêt")
        if hasattr(self, "gyro_preview_3d"):
            self.gyro_preview_3d.update_quaternion((1.0, 0.0, 0.0, 0.0), active=False)

    def _gamepad_button_token(self, index: int) -> tuple[str, str]:
        mapping = (
            ("south", "BTN_SOUTH"),
            ("east", "BTN_EAST"),
            ("west", "BTN_WEST"),
            ("north", "BTN_NORTH"),
            ("left_shoulder", "BTN_TL"),
            ("right_shoulder", "BTN_TR"),
            ("select", "BTN_SELECT"),
            ("start", "BTN_START"),
        )
        return mapping[max(0, min(index, len(mapping) - 1))]

    def _on_apply_gamepad_remap(self, _btn) -> None:
        rules = controller_mapping.to_remap_rules(self.ctrl_profile)
        if not rules:
            self.gp_remap_status.set_text(
                "Aucune différence avec le mapping par défaut. Cliquez une touche pour la réassigner."
            )
            return
        if self.gp_remap_mode.get_selected() == 0:
            code_to_tok = {
                "BTN_SOUTH": "south", "BTN_EAST": "east", "BTN_WEST": "west", "BTN_NORTH": "north",
                "BTN_TL": "left_shoulder", "BTN_TR": "right_shoulder",
                "BTN_SELECT": "select", "BTN_START": "start",
            }
            self.gamepad_remap_table.clear()
            for r in rules:
                src_tok = code_to_tok.get(r["source"])
                dst_tok = code_to_tok.get(r["target"]["code"])
                if src_tok and dst_tok:
                    self.gamepad_remap_table[src_tok] = dst_tok
            self.gp_remap_status.set_text(
                f"Remappage interne actif : {len(rules)} règle(s) appliquée(s) (aperçu)."
            )
            return

        context = self.input_contexts.get("gamepad") or {}
        devices = context.get("devices") or []
        idx = context["selector"].get_selected() if context.get("selector") else -1
        if not (0 <= idx < len(devices)):
            self.gp_remap_status.set_text("Aucune manette sélectionnée.")
            return
        dev_id = str(devices[idx].get("id") or "")
        exclusive_grab = bool(self.gp_remap_grab.get_active())
        self.gp_remap_status.set_text(f"Démarrage uinput : {len(rules)} règle(s)…")

        def worker():
            try:
                ipc.request(
                    "start_input_remapping",
                    {
                        "device_id": dev_id,
                        "rules": rules,
                        "exclusive_grab": exclusive_grab,
                    },
                )
                GLib.idle_add(self._finish_gamepad_remap_start, dev_id, f"Remappage système uinput actif : {len(rules)} règle(s).")
            except Exception as err:
                GLib.idle_add(self._finish_gamepad_remap_start, None, f"Erreur uinput : {err}")

        threading.Thread(target=worker, daemon=True).start()

    def _finish_gamepad_remap_start(self, dev_id: str | None, message: str) -> bool:
        if dev_id:
            self.gamepad_remap_active_device = dev_id
        self.gp_remap_status.set_text(message)
        return False

    def _on_stop_gamepad_remap(self, _btn) -> None:
        self.gamepad_remap_table.clear()
        dev_id = self.gamepad_remap_active_device
        self.gamepad_remap_active_device = None
        if not dev_id:
            self.gp_remap_status.set_text("Remappage interne réinitialisé.")
            return
        self.gp_remap_status.set_text("Arrêt du remappage système uinput…")

        def worker():
            try:
                ipc.request("stop_input_remapping", {"device_id": dev_id})
                GLib.idle_add(self.gp_remap_status.set_text, "Remappage système arrêté et manette libérée.")
            except Exception as err:
                GLib.idle_add(self.gp_remap_status.set_text, f"Erreur lors de l’arrêt : {err}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_test_gamepad_rumble(self, _btn) -> None:
        context = self.input_contexts.get("gamepad") or {}
        devices = context.get("devices") or []
        idx = context["selector"].get_selected() if context.get("selector") else -1
        if not (0 <= idx < len(devices)):
            self.rumble_status.set_text("Aucune manette sélectionnée.")
            return
        dev_id = str(devices[idx].get("id") or "")
        pct = float(self.rumble_scale.get_value()) / 100.0
        strong = round(0xFFFF * pct)
        weak = round(0xFFFF * min(1.0, pct * 0.75))
        duration_ms = int(self.rumble_duration_scale.get_value())
        self.rumble_test_button.set_sensitive(False)
        self.rumble_status.set_text(f"Envoi d’une vibration ({round(pct * 100)} %, {duration_ms} ms)…")

        def worker():
            try:
                ipc.request(
                    "test_gamepad_rumble",
                    {
                        "device_id": dev_id,
                        "strong": strong,
                        "weak": weak,
                        "duration_ms": duration_ms,
                    },
                )
                GLib.idle_add(
                    self._finish_gamepad_rumble,
                    f"Test terminé ({round(pct * 100)} %, {duration_ms} ms).",
                )
            except Exception as err:
                GLib.idle_add(self._finish_gamepad_rumble, f"Indisponible : {err}")

        threading.Thread(target=worker, daemon=True).start()

    def _finish_gamepad_rumble(self, message: str) -> bool:
        self.rumble_status.set_text(message)
        self.rumble_test_button.set_sensitive(True)
        return False

    def _on_controller_model_changed(self, *_args) -> None:
        if not hasattr(self, "controller_visual"):
            return
        selected = self.controller_model_selector.get_selected()
        context = self.input_contexts.get("gamepad") or {}
        devices = context.get("devices") or []
        idx = context["selector"].get_selected() if context.get("selector") else 0
        dev = devices[idx] if 0 <= idx < len(devices) else None
        if selected == 1:
            model = "playstation"
            icon_stem = "ps4"
        elif selected == 2:
            model = "xbox"
            icon_stem = "xbox-series-x"
        elif selected == 3:
            model = "nintendo"
            icon_stem = "switch-pro"
        else:
            model = detect_controller_model(dev)
            icon_stem = detect_controller_icon_name(dev)
        self.controller_visual.set_model(model)
        if hasattr(self, "controller_model_icon"):
            icon_path = ASSETS_DIR / "controllers" / f"{icon_stem}-symbolic.svg" if icon_stem else None
            if icon_path and icon_path.is_file():
                self.controller_model_icon.set_from_file(str(icon_path))
                self.controller_model_icon.set_visible(True)
            else:
                self.controller_model_icon.set_visible(False)
        if hasattr(self, "trigger_bar_left") and hasattr(self, "trigger_bar_right"):
            lbl_pair = {
                "playstation": ("L2", "R2"),
                "nintendo": ("ZL", "ZR"),
            }.get(model, ("LT", "RT"))
            self.trigger_bar_left.update(self.trigger_bar_left.value, label=lbl_pair[0])
            self.trigger_bar_right.update(self.trigger_bar_right.value, label=lbl_pair[1])
        label_map = {
            "playstation": "PlayStation (sticks symétriques)",
            "xbox": "Xbox (sticks asymétriques)",
            "nintendo": "Nintendo (sticks asymétriques)",
            "generic": "Générique",
        }
        mode_text = "détecté" if selected == 0 else "sélectionné"
        detail = f" · icône {icon_stem}" if icon_stem else ""
        self.controller_model_hint.set_text(
            f"Modèle visuel {mode_text} : {label_map.get(model, model)}{detail}."
        )

    def _on_deadzone_changed(self, scale: Gtk.Scale) -> None:
        self.deadzone = scale.get_value()
        self.dz_val_lbl.set_text(f"{int(self.deadzone * 100)} %")
        self.stick_left.update(deadzone=self.deadzone)
        self.stick_right.update(deadzone=self.deadzone)
        if hasattr(self, "controller_visual"):
            self.controller_visual.set_deadzone(self.deadzone)

    # ── 5. Écrans ────────────────────────────────────────────────────────────

    def _build_displays(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Écrans",
            "Moniteurs Hyprland, détection DDC/CI et accès direct à MPVpaper Engine.",
        )
        self.displays_status = Gtk.Label(label="Interrogation en attente…", xalign=0)
        self.displays_status.add_css_class("periphx-dim")
        content.append(self.displays_status)
        self.displays_box = self._card()
        content.append(self.displays_box)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        probe_btn = Gtk.Button(label="Actualiser écrans / DDC/CI")
        probe_btn.add_css_class("periphx-secondary")
        probe_btn.connect("clicked", lambda _b: self.refresh_displays())
        mpv_btn = Gtk.Button(label="Ouvrir MPVpaper Engine (Couleurs)")
        mpv_btn.add_css_class("periphx-primary")
        mpv_btn.connect("clicked", self._open_mpvpaper)
        actions.append(probe_btn)
        actions.append(mpv_btn)
        content.append(actions)
        return scroll

    def _open_mpvpaper(self, _btn) -> None:
        cmd = shutil.which("mpvpaper-engine")
        if not cmd:
            self.displays_status.set_text("MPVpaper Engine n'est pas installé.")
            return
        subprocess.Popen([cmd, "--colors"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.displays_status.set_text("MPVpaper Engine (Couleurs) lancé.")

    def refresh_displays(self) -> None:
        self.displays_status.set_text("Interrogation de Hyprland et ddcutil…")
        def worker():
            data = displays.list_monitors()
            ddc = displays.detect_ddc_displays()
            GLib.idle_add(self._apply_displays, data, ddc)
        threading.Thread(target=worker, daemon=True).start()

    def _apply_displays(self, data: dict[str, Any], ddc: dict[str, Any]) -> bool:
        self._clear(self.displays_box)
        monitors = data.get("monitors") or []
        ddc_txt = "DDC/CI prêt" if ddc.get("available") else (ddc.get("error") or "DDC/CI indisponible")
        self.displays_status.set_text(f"{len(monitors)} moniteur(s) · {ddc_txt}")
        if not monitors:
            self.displays_box.append(Gtk.Label(label=data.get("error") or "Aucun moniteur détecté.", xalign=0))
            return False
        for m in monitors:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Image.new_from_icon_name("video-display-symbolic"))
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            info.append(Gtk.Label(label=f"{m.get('name')} · {m.get('make', '')} {m.get('model', '')}".strip(), xalign=0))
            hz = f"{m.get('refresh_rate', 0):.2f} Hz" if m.get("refresh_rate") else ""
            sub = Gtk.Label(
                label=f"{m.get('width')}×{m.get('height')} · {hz} · pos ({m.get('x')}, {m.get('y')}) · échelle {m.get('scale')}",
                xalign=0,
            )
            sub.add_css_class("periphx-dim")
            info.append(sub)
            row.append(info)
            if m.get("focused"):
                row.append(status_badge("Principal", "ok"))
            self.displays_box.append(row)
        return False

    # ── 6. Bluetooth ─────────────────────────────────────────────────────────

    def _build_bluetooth(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Bluetooth",
            "BlueZ D-Bus structuré (repli bluetoothctl) — adaptateurs, batterie et connexion.",
        )
        self.bt_status = Gtk.Label(label="Prêt.", xalign=0)
        self.bt_status.add_css_class("periphx-dim")
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.bt_scan_btn = Gtk.Button(label="Scanner (10 s)")
        self.bt_scan_btn.add_css_class("periphx-primary")
        self.bt_scan_btn.connect("clicked", self._on_bt_scan)
        refresh_btn = Gtk.Button(label="Actualiser")
        refresh_btn.add_css_class("periphx-secondary")
        refresh_btn.connect("clicked", lambda *_: self.refresh_bluetooth())
        settings_btn = Gtk.Button(label="Réglages Bluetooth")
        settings_btn.add_css_class("periphx-secondary")
        settings_btn.connect("clicked", self._open_bt_manager)
        toolbar.append(self.bt_scan_btn)
        toolbar.append(refresh_btn)
        toolbar.append(settings_btn)
        toolbar.append(Gtk.Box(hexpand=True))
        content.append(toolbar)
        content.append(self.bt_status)
        self.bt_box = self._card()
        content.append(self.bt_box)
        return scroll

    def refresh_bluetooth(self) -> None:
        self.bt_status.set_text("Interrogation de BlueZ…")
        def worker():
            GLib.idle_add(self._apply_bluetooth, bluetooth.status())
        threading.Thread(target=worker, daemon=True).start()

    def _apply_bluetooth(self, data: dict[str, Any]) -> bool:
        self._clear(self.bt_box)
        if not data.get("available"):
            self.bt_status.set_text(f"Indisponible : {data.get('error') or 'BlueZ inactif'}")
            return False
        devs = data.get("devices") or []
        self.bt_status.set_text(f"Backend : {data.get('backend')} · {len(data.get('adapters') or [])} adaptateur(s) · {len(devs)} appareil(s)")
        if not devs:
            self.bt_box.append(Gtk.Label(label="Aucun appareil Bluetooth connu.", xalign=0))
            return False
        for d in devs:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Image.new_from_icon_name("bluetooth-active-symbolic"))
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            info.append(Gtk.Label(label=d.get("name") or d.get("address"), xalign=0))
            bat = f" · batterie {d['battery_percent']}%" if d.get("battery_percent") is not None else ""
            sub = Gtk.Label(label=f"{d.get('address')}{bat}", xalign=0)
            sub.add_css_class("periphx-dim")
            info.append(sub)
            row.append(info)
            if bluetooth.needs_pairing_repair(d):
                row.append(status_badge("Appairage incomplet", "warn"))
                repair_btn = Gtk.Button(label="Réparer l’appairage")
                repair_btn.add_css_class("periphx-primary")
                repair_btn.connect("clicked", self._bt_action, "repair_pairing", d.get("address"))
                row.append(repair_btn)
            elif not d.get("paired"):
                row.append(status_badge("Nouveau", "muted"))
                pair_btn = Gtk.Button(label="Appairer & Connecter")
                pair_btn.add_css_class("periphx-primary")
                pair_btn.connect("clicked", self._bt_action, "pair_and_connect", d.get("address"))
                row.append(pair_btn)
            else:
                row.append(status_badge("Connecté" if d.get("connected") else "Déconnecté", "ok" if d.get("connected") else "muted"))
            action = "disconnect" if d.get("connected") else "connect"
            btn = Gtk.Button(label="Déconnecter" if d.get("connected") else "Connecter")
            btn.add_css_class("periphx-secondary")
            btn.connect("clicked", self._bt_action, action, d.get("address"))
            row.append(btn)
            self.bt_box.append(row)
        return False

    def _open_bt_manager(self, _btn: Gtk.Button) -> None:
        import shutil, subprocess
        for cmd in (["blueman-manager"], ["gnome-control-center", "bluetooth"]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.Popen(cmd, start_new_session=True)
                    return
                except OSError:
                    pass
        self._toast("Aucun gestionnaire Bluetooth graphique trouvé (blueman-manager).")

    def _on_bt_scan(self, btn: Gtk.Button) -> None:
        btn.set_sensitive(False)
        self.bt_status.set_text("Recherche Bluetooth en cours (10 s)… Mettez la manette en mode appairage.")

        def worker():
            res = bluetooth.start_discovery()
            if not res.get("ok"):
                GLib.idle_add(self._bt_scan_done, btn, res)
                return
            for _ in range(5):
                time.sleep(2.0)
                GLib.idle_add(self._apply_bluetooth, bluetooth.status())
            bluetooth.stop_discovery()
            GLib.idle_add(self._bt_scan_done, btn, {"ok": True})

        threading.Thread(target=worker, daemon=True).start()

    def _bt_scan_done(self, btn: Gtk.Button, res: dict[str, Any]) -> bool:
        btn.set_sensitive(True)
        if not res.get("ok"):
            self.bt_status.set_text(f"Échec du scan : {res.get('error')}")
        else:
            self.refresh_bluetooth()
        return False

    def _bt_action(self, btn, action: str, mac: str) -> None:
        btn.set_sensitive(False)
        def worker():
            res = getattr(bluetooth, action)(mac)
            GLib.idle_add(self._bt_done, btn, res)
        threading.Thread(target=worker, daemon=True).start()

    def _bt_done(self, btn, res: dict[str, Any]) -> bool:
        btn.set_sensitive(True)
        if not res.get("ok"):
            self.bt_status.set_text(f"Échec : {res.get('error')}")
        elif res.get("message"):
            msg = str(res["message"])
            self.bt_status.set_text(msg)
            self._toast(msg)
            self.refresh_all()
            self.refresh_bluetooth()
        else:
            self.bt_status.set_text(f"Action réussie sur {res.get('address')}.")
            self.refresh_bluetooth()
        return False

    def _update_controller_bt_repair_banner(self, bt_info: dict[str, Any]) -> None:
        if not hasattr(self, "ctrl_bt_repair_box"):
            return
        self._clear(self.ctrl_bt_repair_box)
        unbonded = [
            d for d in (bt_info.get("devices") or [])
            if bluetooth.is_gamepad_device(d) and bluetooth.needs_pairing_repair(d)
        ]
        if not unbonded:
            self.ctrl_bt_repair_box.set_visible(False)
            return
        self.ctrl_bt_repair_box.set_visible(True)
        for d in unbonded:
            card = self._card()
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            title = Gtk.Label(
                label=f"⚠ Manette Bluetooth détectée sans clé complète : {d.get('name') or d.get('address')}",
                xalign=0,
                wrap=True,
            )
            detail = Gtk.Label(
                label=(
                    f"{d.get('address')} · Connected: yes, Bonded: no — Linux ne peut pas créer /dev/input/event*. "
                    "Cliquez « Réparer l’appairage », puis remettez la manette en mode appairage (ex. SHARE + PS)."
                ),
                xalign=0,
                wrap=True,
            )
            detail.add_css_class("periphx-dim")
            info.append(title)
            info.append(detail)
            row.append(info)
            repair_btn = Gtk.Button(label="Réparer l’appairage")
            repair_btn.add_css_class("periphx-primary")
            repair_btn.connect("clicked", self._bt_action, "repair_pairing", d.get("address"))
            row.append(repair_btn)
            card.append(row)
            self.ctrl_bt_repair_box.append(card)

    # ── 7. RGB Studio (matches official mockup with ColorWheel & effects) ───

    def _build_rgb_studio(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "RGB Studio",
            "Détectez les contrôleurs OpenRGB et préparez des préférences de profil locales.",
        )
        self.rgb_status = Gtk.Label(label="", xalign=0, wrap=True)
        self.rgb_status.add_css_class("periphx-dim")
        content.append(self.rgb_status)

        studio_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)

        effects_card = self._card()
        effects_card.set_hexpand(True)
        effects_card.append(self._section_heading("Effets d’éclairage"))
        grid = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
            column_spacing=10, row_spacing=10,
            min_children_per_line=2, max_children_per_line=4,
        )
        self._effect_buttons: dict[str, Gtk.Button] = {}
        for name in ("Statique", "Respiration", "Cycle", "Vague", "Marche", "Réactive", "Spectrum", "Personnalisé"):
            b = Gtk.Button(label=name)
            b.add_css_class("periphx-effect-tile")
            if name == self.rgb_effect:
                b.add_css_class("periphx-effect-tile-active")
            b.connect("clicked", self._select_rgb_effect, name)
            self._effect_buttons[name] = b
            grid.append(b)
        effects_card.append(grid)
        self.rgb_controllers_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        effects_card.append(self.rgb_controllers_box)
        studio_row.append(effects_card)

        wheel_card = self._card()
        wheel_card.append(self._section_heading("Couleur & Luminosité"))
        self.rgb_color_lbl = Gtk.Label(label=self.rgb_color.upper(), xalign=0.5)
        self.rgb_color_lbl.add_css_class("periphx-mono")
        self.color_wheel = ColorWheel(on_color=self._on_rgb_color)
        wheel_card.append(self.color_wheel)
        wheel_card.append(self.rgb_color_lbl)
        self.rgb_bright_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.rgb_bright_scale.set_value(self.rgb_brightness)
        self.rgb_bright_scale.connect("value-changed", self._on_rgb_brightness_changed)
        wheel_card.append(self.rgb_bright_scale)
        studio_row.append(wheel_card)
        content.append(studio_row)
        apply_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.END)
        self.rgb_save_status = Gtk.Label(label="Les choix RGB sont enregistrés dans le profil local.", xalign=1)
        self.rgb_save_status.add_css_class("periphx-dim")
        apply_row.append(self.rgb_save_status)
        save_rgb = Gtk.Button(label="Enregistrer dans le profil")
        save_rgb.add_css_class("periphx-primary")
        save_rgb.connect("clicked", self._save_rgb_to_active_profile)
        apply_row.append(save_rgb)
        content.append(apply_row)
        return scroll

    def _select_rgb_effect(self, _btn, name: str) -> None:
        self.rgb_effect = name
        for key, button in self._effect_buttons.items():
            button.remove_css_class("periphx-effect-tile-active")
            if key == name:
                button.add_css_class("periphx-effect-tile-active")

    def _on_rgb_color(self, hex_color: str) -> None:
        self.rgb_color = hex_color
        self.rgb_color_lbl.set_text(hex_color.upper())

    def _on_rgb_brightness_changed(self, scale: Gtk.Scale) -> None:
        self.rgb_brightness = int(scale.get_value())

    def _save_rgb_to_active_profile(self, _btn) -> None:
        try:
            data = profiles.load_profile(self.active_profile_name)
        except (OSError, ValueError):
            self.rgb_save_status.set_text("Créez ou sélectionnez d’abord un profil local.")
            return
        data["rgb"] = {
            "effect": self.rgb_effect,
            "color": self.rgb_color,
            "brightness": self.rgb_brightness,
        }
        try:
            profiles.save_profile(data)
            self.rgb_save_status.set_text(f"RGB enregistré dans « {self.active_profile_name} ».")
        except (OSError, ValueError) as err:
            self.rgb_save_status.set_text(f"Enregistrement refusé : {err}")

    def refresh_rgb(self) -> None:
        self.rgb_status.set_text("Connexion au serveur OpenRGB SDK…")
        def worker():
            GLib.idle_add(self._apply_rgb, rgb.list_devices())
        threading.Thread(target=worker, daemon=True).start()

    def _apply_rgb(self, data: dict[str, Any]) -> bool:
        self._clear(self.rgb_controllers_box)
        if not data.get("server_running"):
            self.rgb_status.set_text(data.get("error") or "Serveur OpenRGB hors ligne.")
            return False
        devs = data.get("devices") or []
        self.rgb_status.set_text(f"OpenRGB connecté · {len(devs)} contrôleur(s) détecté(s)")
        for d in devs:
            self.rgb_controllers_box.append(Gtk.Label(label=f"• {d.get('name')} ({d.get('vendor', '')})", xalign=0))
        return False

    # ── 8. Pilotes ───────────────────────────────────────────────────────────

    def _build_gameperf(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Jeux PhysX (Steam / Proton)",
            "Inventaire en lecture seule des jeux Steam, préfixes Proton et DLL PhysX. Aucun fichier de jeu n'est modifié.",
        )
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        scan_btn = Gtk.Button(label="Analyser les jeux")
        scan_btn.add_css_class("periphx-primary")
        scan_btn.connect("clicked", self._scan_gameperf)
        bar.append(scan_btn)
        self.gameperf_status = Gtk.Label(
            label="Aucune analyse lancée (aucun polling automatique).",
            xalign=0,
            wrap=True,
            hexpand=True,
        )
        self.gameperf_status.add_css_class("periphx-dim")
        bar.append(self.gameperf_status)
        content.append(bar)

        self.gameperf_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        content.append(self.gameperf_rows)

        note = Gtk.Label(
            label=(
                "Les profils enregistrés sont des préférences locales (0700/0600). "
                "Aucune accélération PhysX n'est appliquée sous Wine/Proton à ce stade."
            ),
            xalign=0,
            wrap=True,
        )
        note.add_css_class("periphx-dim")
        content.append(note)
        return scroll

    def _scan_gameperf(self, _button: Gtk.Button) -> None:
        self.gameperf_status.set_text("Analyse Steam/Proton et empreintes PhysX en cours…")

        def worker() -> None:
            try:
                games = gameperf.scan_steam_games()
                profs = gameperf.load_profiles()
                report = gameperf.build_report(games, profs)
                GLib.idle_add(self._render_gameperf, report, None)
            except (OSError, RuntimeError, ValueError) as error:
                GLib.idle_add(self._render_gameperf, None, str(error))

        threading.Thread(target=worker, daemon=True).start()

    def _render_gameperf(self, report: dict[str, Any] | None, error: str | None) -> bool:
        self._clear(self.gameperf_rows)
        if error:
            self.gameperf_status.set_text(f"Analyse impossible : {error}")
            return False
        games = (report or {}).get("games") or []
        self.gameperf_status.set_text(
            f"{len(games)} jeu(x) trouvé(s) · lecture seule · adaptateur Wine/Proton non implémenté"
        )
        if not games:
            card = self._card()
            lbl = Gtk.Label(
                label="Aucun jeu PhysX détecté dans vos bibliothèques Steam.",
                xalign=0,
                wrap=True,
            )
            lbl.add_css_class("periphx-dim")
            card.append(lbl)
            self.gameperf_rows.append(card)
            return False
        for game in games:
            card = self._card()
            title = Gtk.Label(
                label=f"{game.get('name', 'Jeu')} · AppID {game.get('app_id', '')}",
                xalign=0,
                wrap=True,
            )
            title.add_css_class("periphx-card-title")
            card.append(title)
            prefix_txt = "Préfixe Proton détecté" if game.get("proton_prefix") else "Préfixe Proton non détecté"
            sub = Gtk.Label(
                label=f"{prefix_txt} · {game.get('physx_file_count', 0)} DLL PhysX",
                xalign=0,
                wrap=True,
            )
            sub.add_css_class("periphx-dim")
            card.append(sub)
            for lib in game.get("physx_files") or []:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                name_lbl = Gtk.Label(label=lib.get("name", "DLL"), xalign=0)
                sha = str(lib.get("sha256", ""))
                meta_lbl = Gtk.Label(
                    label=f"{lib.get('scope', '')} · {lib.get('size_bytes', 0)} octets · SHA-256 {sha[:16]}…",
                    xalign=0,
                    wrap=True,
                    hexpand=True,
                )
                meta_lbl.add_css_class("periphx-dim")
                row.append(name_lbl)
                row.append(meta_lbl)
                card.append(row)
            profile = game.get("profile") or {}
            controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            modes = list(gameperf.PROFILE_MODES)
            mode_dd = Gtk.DropDown.new_from_strings(modes)
            sel_mode = profile.get("mode", "original")
            mode_dd.set_selected(modes.index(sel_mode) if sel_mode in modes else 0)
            threads = Gtk.SpinButton.new_with_range(0, 32, 1)
            threads.set_value(profile.get("worker_threads") or 0)
            threads.set_tooltip_text("0 = automatique ; 1 à 32 = threads préférés")
            save_btn = Gtk.Button(label="Enregistrer le profil")
            save_btn.add_css_class("periphx-secondary")
            save_btn.connect(
                "clicked",
                self._save_gameperf_profile,
                game.get("app_id"),
                mode_dd,
                threads,
            )
            controls.append(mode_dd)
            controls.append(threads)
            controls.append(save_btn)
            card.append(controls)
            state_lbl = Gtk.Label(
                label="Profil local non appliqué · nécessite un adaptateur Wine/Proton",
                xalign=0,
                wrap=True,
            )
            state_lbl.add_css_class("periphx-dim")
            card.append(state_lbl)
            self.gameperf_rows.append(card)
        return False

    def _save_gameperf_profile(
        self,
        _button: Gtk.Button,
        app_id: str | None,
        mode_dd: Gtk.DropDown,
        threads: Gtk.SpinButton,
    ) -> None:
        if not app_id:
            self.gameperf_status.set_text("Identifiant Steam absent : profil non enregistré.")
            return
        modes = list(gameperf.PROFILE_MODES)
        idx = mode_dd.get_selected()
        if idx >= len(modes):
            self.gameperf_status.set_text("Mode PhysX invalide.")
            return
        try:
            saved = gameperf.set_profile(
                str(app_id),
                mode=modes[idx],
                worker_threads=threads.get_value_as_int(),
            )
            self.gameperf_status.set_text(
                f"Profil {app_id} enregistré · {saved['mode']} · "
                f"{saved['worker_threads'] or 'auto'} threads · non appliqué"
            )
        except (OSError, RuntimeError, ValueError) as error:
            self.gameperf_status.set_text(f"Échec de l'enregistrement : {error}")

    def _build_drivers(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Pilotes",
            "Pilotes intégrés pericored et manifests JSON locaux (strictement lecture seule).",
        )
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        install_btn = Gtk.Button(label="Installer un manifest")
        install_btn.add_css_class("periphx-primary")
        install_btn.connect("clicked", self._choose_driver, "install")
        update_btn = Gtk.Button(label="Mettre à jour")
        update_btn.add_css_class("periphx-secondary")
        update_btn.connect("clicked", self._choose_driver, "update")
        bar.append(install_btn)
        bar.append(update_btn)
        content.append(bar)
        self.drivers_status = Gtk.Label(label="", xalign=0, wrap=True)
        self.drivers_status.add_css_class("periphx-dim")
        content.append(self.drivers_status)
        self.drivers_box = self._card()
        content.append(self.drivers_box)
        return scroll

    def _choose_driver(self, _btn, action: str) -> None:
        chooser = Gtk.FileChooserNative(
            title="Choisir un manifest de pilote PeriphX",
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
            accept_label="Sélectionner",
            cancel_label="Annuler",
        )
        flt = Gtk.FileFilter(name="Manifest JSON")
        flt.add_pattern("*.json")
        chooser.add_filter(flt)
        chooser.connect("response", self._driver_chosen, action)
        chooser.show()

    def _driver_chosen(self, chooser, response, action: str) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if not path:
            return
        try:
            res = periphx_cli_json("drivers", action, path)
            self.drivers_status.set_text(
                f"Pilote {action} réussi · daemon {'rechargé' if res.get('daemon_reloaded') else 'hors ligne'}"
            )
        except Exception as err:
            self.drivers_status.set_text(f"Échec : {err}")
        self.refresh_drivers()

    def refresh_drivers(self) -> None:
        self._clear(self.drivers_box)
        try:
            manifests = periphx_cli_json("drivers", "list")
        except Exception as err:
            self.drivers_status.set_text(str(err))
            manifests = []
        if not manifests:
            self.drivers_box.append(Gtk.Label(label="Aucun pilote custom installé (pilotes génériques actifs).", xalign=0))
            return
        for m in manifests:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Label(label=m.get("name") or Path(m.get("path", "")).name, xalign=0, hexpand=True))
            row.append(status_badge(
                f"v{m.get('version')}" if m.get("valid") else "Invalide",
                "ok" if m.get("valid") else "error",
            ))
            self.drivers_box.append(row)

    # ── Macro Studio: local library + Rust daemon execution ──────────────────

    def _build_macro_studio(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Macro Studio",
            "Créez des séquences déclaratives, puis exécutez-les via pericored.",
        )
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for label, callback, css in (
            ("+ Nouvelle macro", self._new_macro, "periphx-primary"),
            ("Importer", self._import_macro, "periphx-secondary"),
            ("Exporter", self._export_macro, "periphx-secondary"),
            ("Dupliquer", self._duplicate_macro, "periphx-secondary"),
            ("Supprimer", self._delete_macro, "periphx-secondary"),
        ):
            button = Gtk.Button(label=label)
            button.add_css_class(css)
            button.connect("clicked", callback)
            toolbar.append(button)
        content.append(toolbar)

        self.macro_status_label = Gtk.Label(label="Les macros sont stockées localement.", xalign=0, wrap=True)
        self.macro_status_label.add_css_class("periphx-dim")
        content.append(self.macro_status_label)

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        library_card = self._card()
        library_card.set_size_request(260, -1)
        library_card.set_vexpand(True)
        library_card.append(self._section_heading("Mes macros"))
        library_scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=360)
        self.macro_library_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        library_scroll.set_child(self.macro_library_box)
        library_card.append(library_scroll)
        split.append(library_card)

        editor = self._card()
        editor.set_hexpand(True)
        editor.append(self._section_heading("Définition"))
        self.macro_name_entry = Gtk.Entry(placeholder_text="Nom de la macro")
        self.macro_name_entry.add_css_class("periphx-entry")
        editor.append(self._macro_form_row("Nom", self.macro_name_entry))
        self.macro_description_entry = Gtk.Entry(placeholder_text="Description facultative")
        self.macro_description_entry.add_css_class("periphx-entry")
        editor.append(self._macro_form_row("Description", self.macro_description_entry))

        self.macro_device_type = Gtk.ComboBoxText()
        for value, label in (("keyboard", "Clavier"), ("mouse", "Souris"), ("gamepad", "Manette")):
            self.macro_device_type.append(value, label)
        self.macro_device_type.set_active_id("keyboard")
        self.macro_device_type.connect("changed", self._on_macro_device_type_changed)
        editor.append(self._macro_form_row("Type de périphérique", self.macro_device_type))

        self.macro_trigger_type = Gtk.ComboBoxText()
        for value, label in (
            ("manual", "Exécution manuelle"),
            ("key_down", "Touche pressée"),
            ("key_up", "Touche relâchée"),
            ("key_hold", "Touche maintenue 500 ms"),
            ("button_down", "Bouton pressé"),
            ("axis_threshold", "Seuil d’axe analogique"),
        ):
            self.macro_trigger_type.append(value, label)
        self.macro_trigger_type.set_active_id("manual")
        self.macro_trigger_type.connect("changed", self._on_macro_trigger_changed)
        editor.append(self._macro_form_row("Déclencheur", self.macro_trigger_type))

        self.macro_trigger_code = Gtk.Entry(placeholder_text="KEY_F6, BTN_SOUTH ou ABS_X")
        self.macro_trigger_code.add_css_class("periphx-entry")
        self.macro_trigger_row = self._macro_form_row("Contrôle déclencheur", self.macro_trigger_code)
        editor.append(self.macro_trigger_row)
        self.macro_threshold = Gtk.SpinButton.new_with_range(-1.0, 1.0, 0.05)
        self.macro_threshold.set_digits(2)
        self.macro_threshold.set_value(0.5)
        self.macro_threshold_row = self._macro_form_row("Seuil d’axe", self.macro_threshold)
        editor.append(self.macro_threshold_row)
        self.macro_device = Gtk.ComboBoxText()
        self.macro_device_row = self._macro_form_row("Périphérique", self.macro_device)
        editor.append(self.macro_device_row)

        repeat_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.macro_repeat = Gtk.SpinButton.new_with_range(1, 50, 1)
        self.macro_repeat.set_value(1)
        repeat_row.append(self.macro_repeat)
        repeat_row.append(Gtk.Label(label="répétition(s) · maximum 50", xalign=0))
        editor.append(self._macro_form_row("Répétition", repeat_row))

        enabled_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.macro_enabled = Gtk.Switch(active=True, valign=Gtk.Align.CENTER)
        enabled_row.append(self.macro_enabled)
        enabled_row.append(Gtk.Label(label="Macro activée dans la bibliothèque", xalign=0))
        editor.append(self._macro_form_row("État", enabled_row))

        editor.append(self._section_heading("Séquence d’actions"))
        builder_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.macro_action_kind = Gtk.ComboBoxText()
        for value, label in (
            ("key_tap", "Appuyer puis relâcher une touche"),
            ("key_hold", "Maintenir une touche"),
            ("button_tap", "Appuyer puis relâcher un bouton"),
            ("button_hold", "Maintenir un bouton"),
            ("delay_ms", "Ajouter un délai"),
            ("key_down", "Appuyer une touche"),
            ("key_up", "Relâcher une touche"),
            ("button_down", "Appuyer un bouton"),
            ("button_up", "Relâcher un bouton"),
        ):
            self.macro_action_kind.append(value, label)
        self.macro_action_kind.set_active_id("key_tap")
        self.macro_action_kind.connect("changed", self._on_macro_action_kind_changed)
        builder_row.append(self.macro_action_kind)
        self.macro_action_code = Gtk.Entry(placeholder_text="KEY_A ou BTN_SOUTH", width_chars=16)
        self.macro_action_code.add_css_class("periphx-entry")
        builder_row.append(self.macro_action_code)
        self.macro_action_delay = Gtk.SpinButton.new_with_range(1, 10_000, 25)
        self.macro_action_delay.set_value(100)
        builder_row.append(self.macro_action_delay)
        add_action = Gtk.Button(label="Ajouter à la séquence")
        add_action.add_css_class("periphx-secondary")
        add_action.connect("clicked", self._add_macro_action)
        builder_row.append(add_action)
        editor.append(builder_row)

        sequence_scroll = Gtk.ScrolledWindow(min_content_height=180, max_content_height=260)
        self.macro_sequence_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        sequence_scroll.set_child(self.macro_sequence_box)
        editor.append(sequence_scroll)
        self.macro_preview_label = Gtk.Label(label="Aucune action. La prévisualisation n’exécute rien.", xalign=0, wrap=True)
        self.macro_preview_label.add_css_class("periphx-dim")
        editor.append(self.macro_preview_label)

        self.macro_history_label = Gtk.Label(label="Aucune exécution récente.", xalign=0, wrap=True, selectable=True)
        self.macro_history_label.add_css_class("periphx-dim")
        editor.append(self._section_heading("Activité récente"))
        editor.append(self.macro_history_label)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        save_button = Gtk.Button(label="Enregistrer")
        save_button.add_css_class("periphx-primary")
        save_button.connect("clicked", self._save_macro)
        self.macro_run_button = Gtk.Button(label="Exécuter une fois")
        self.macro_run_button.add_css_class("periphx-primary")
        self.macro_run_button.connect("clicked", self._run_macro)
        self.macro_arm_button = Gtk.Button(label="Armer le déclencheur")
        self.macro_arm_button.add_css_class("periphx-secondary")
        self.macro_arm_button.connect("clicked", self._arm_macro)
        self.macro_stop_button = Gtk.Button(label="Arrêter")
        self.macro_stop_button.add_css_class("periphx-secondary")
        self.macro_stop_button.connect("clicked", self._stop_macro)
        for button in (save_button, self.macro_run_button, self.macro_arm_button, self.macro_stop_button):
            controls.append(button)
        editor.append(controls)
        split.append(editor)
        content.append(split)
        self._on_macro_trigger_changed(self.macro_trigger_type)
        self._on_macro_action_kind_changed(self.macro_action_kind)
        self.refresh_macro_studio()
        return scroll

    def _macro_form_row(self, label: str, widget: Gtk.Widget) -> Gtk.Widget:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("periphx-boxed-row")
        title = Gtk.Label(label=label, xalign=0)
        title.set_size_request(145, -1)
        title.add_css_class("periphx-dim")
        widget.set_hexpand(True)
        row.append(title)
        row.append(widget)
        return row

    def refresh_macro_studio(self) -> None:
        if not hasattr(self, "macro_library_box"):
            return
        self._clear(self.macro_library_box)
        records = macros.list_macros()
        if not records:
            self.macro_library_box.append(Gtk.Label(label="Aucune macro enregistrée.", xalign=0, wrap=True))
        for record in records:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.add_css_class("periphx-boxed-row")
            select = Gtk.Button(label=record.get("name", "Macro invalide"), hexpand=True, halign=Gtk.Align.FILL)
            select.add_css_class("periphx-secondary")
            select.connect("clicked", self._select_macro, record.get("id"))
            row.append(select)
            if record.get("valid") and not record["definition"].get("enabled", True):
                row.append(status_badge("Désactivée", "warn"))
            elif not record.get("valid"):
                row.append(status_badge("JSON invalide", "warn"))
            self.macro_library_box.append(row)
        self._update_macro_device_choices()
        if self.selected_macro_id and any(item.get("id") == self.selected_macro_id for item in records):
            return
        if records and records[0].get("valid"):
            self._select_macro(None, records[0]["id"])
        elif not records:
            self.selected_macro_id = None
            self.macro_name_entry.set_text("")
            self.macro_description_entry.set_text("")
            self.macro_actions = []
            self._render_macro_actions()

    def _select_macro(self, _button, macro_id: str) -> None:
        try:
            record = macros.load_macro(macro_id)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Lecture de la macro refusée : {error}")
            return
        self.selected_macro_id = macro_id
        definition = record["definition"]
        self.macro_name_entry.set_text(record["name"])
        self.macro_description_entry.set_text(record.get("description", ""))
        self.macro_device_type.set_active_id(definition["device_type"])
        self.macro_trigger_type.set_active_id(definition["trigger"]["type"])
        trigger = definition["trigger"]
        trigger_code = trigger.get("key", trigger.get("button", trigger.get("axis", "")))
        self.macro_trigger_code.set_text(trigger_code)
        self.macro_threshold.set_value(float(trigger.get("threshold", 0.5)))
        self.macro_repeat.set_value(definition["repeat"])
        self.macro_enabled.set_active(definition["enabled"])
        self.macro_actions = [dict(action) for action in definition["actions"]]
        self.macro_edit_action_range = None
        self._update_macro_device_choices(record.get("device_id"))
        self._render_macro_actions()
        self._update_macro_runtime_controls()
        self.macro_status_label.set_text(
            f"Macro chargée · ID {macro_id[:8]} · modifiée {record.get('updated_at', 'date inconnue')}"
        )

    def _new_macro(self, _button) -> None:
        try:
            record = macros.create_macro("Nouvelle macro")
            macros.save_macro(record)
        except (OSError, ValueError) as error:
            self.macro_status_label.set_text(f"Création refusée : {error}")
            return
        self.selected_macro_id = record["id"]
        self.refresh_macro_studio()
        self._select_macro(None, record["id"])
        self.macro_name_entry.select_region(0, -1)
        self.macro_name_entry.grab_focus()

    def _macro_definition_from_editor(self, *, allow_draft: bool = True) -> dict[str, Any]:
        name = self.macro_name_entry.get_text().strip()
        trigger_type = self.macro_trigger_type.get_active_id() or "manual"
        trigger_code = self.macro_trigger_code.get_text().strip()
        if trigger_type in {"key_down", "key_up", "key_hold"}:
            trigger = {"type": trigger_type, "key": trigger_code}
        elif trigger_type == "button_down":
            trigger = {"type": trigger_type, "button": trigger_code}
        elif trigger_type == "axis_threshold":
            trigger = {"type": trigger_type, "axis": trigger_code, "threshold": self.macro_threshold.get_value()}
        else:
            trigger = {"type": "manual"}
        definition = {
            "schema_version": 1,
            "name": name,
            "device_type": self.macro_device_type.get_active_id() or "keyboard",
            "trigger": trigger,
            "actions": [dict(action) for action in self.macro_actions],
            "repeat": self.macro_repeat.get_value_as_int(),
            "enabled": self.macro_enabled.get_active(),
        }
        return macros.validate_definition(definition, allow_draft=allow_draft)

    def _macro_record_from_editor(self, *, allow_draft: bool = True) -> dict[str, Any]:
        definition = self._macro_definition_from_editor(allow_draft=allow_draft)
        record = None
        if self.selected_macro_id:
            try:
                record = macros.load_macro(self.selected_macro_id)
            except FileNotFoundError:
                record = None
        if record is None:
            record = macros.create_macro(definition["name"], definition["device_type"])
            self.selected_macro_id = record["id"]
        record["name"] = definition["name"]
        record["description"] = self.macro_description_entry.get_text().strip()
        record["device_id"] = (
            self.macro_device.get_active_id()
            if definition["trigger"]["type"] != "manual"
            else None
        )
        record["definition"] = definition
        return macros.validate_record(record, allow_draft=allow_draft)

    def _save_macro(self, _button) -> None:
        try:
            record = self._macro_record_from_editor()
            macros.save_macro(record)
            if not record["definition"]["enabled"]:
                runtime_name = self._macro_runtime_name(record)
                if runtime_name in self.macro_owned_names:
                    self._stop_macro_name(runtime_name)
            self.macro_status_label.set_text(f"Macro « {record['name']} » enregistrée localement.")
            self.refresh_macro_studio()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Enregistrement refusé : {error}")

    def _macro_runtime_name(self, record: dict[str, Any]) -> str:
        return f"px_{record['id']}"

    def _daemon_macro_definition(self, record: dict[str, Any]) -> dict[str, Any]:
        definition = {**record["definition"], "name": self._macro_runtime_name(record)}
        definition["actions"] = [dict(action) for action in definition["actions"]]
        return definition

    def _run_macro(self, _button) -> None:
        self._start_macro_from_editor("run_macro")

    def _arm_macro(self, _button) -> None:
        self._start_macro_from_editor("start_macro")

    def _start_macro_from_editor(self, method: str) -> None:
        try:
            record = self._macro_record_from_editor(allow_draft=False)
            if not record["definition"]["enabled"]:
                raise ValueError("activez la macro avant de la lancer")
            if method == "run_macro" and record["definition"]["trigger"]["type"] != "manual":
                raise ValueError("choisissez le déclencheur « Exécution manuelle » pour Exécuter")
            if method == "start_macro" and record["definition"]["trigger"]["type"] == "manual":
                raise ValueError("choisissez un déclencheur matériel avant de l’armer")
            if method == "start_macro" and not record.get("device_id"):
                raise ValueError("sélectionnez un périphérique externe compatible")
            macros.save_macro(record)
            definition = self._daemon_macro_definition(record)
            device_id = record.get("device_id")
            runtime_name = definition["name"]
            if runtime_name in self.macro_owned_names:
                raise ValueError("cette macro est déjà active dans cette fenêtre")
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Macro non lancée : {error}")
            return

        self.macro_status_label.set_text("Validation Rust en cours…")
        self.macro_run_button.set_sensitive(False)
        self.macro_arm_button.set_sensitive(False)

        def worker() -> None:
            try:
                valid = ipc.request("validate_macro", definition, timeout=2.0)
                if not isinstance(valid, dict) or not valid.get("valid"):
                    raise RuntimeError("pericored n’a pas confirmé la validation")
                if method == "run_macro":
                    result = ipc.request("run_macro", {"definition": definition}, timeout=5.0)
                else:
                    result = ipc.request(
                        "start_macro", {"device_id": device_id, "definition": definition}, timeout=5.0
                    )
                if self.window_closing:
                    try:
                        ipc.request("stop_macro", {"name": runtime_name}, timeout=1.0)
                    except (OSError, RuntimeError, ValueError):
                        pass
                    return
                GLib.idle_add(self._macro_started, runtime_name, record, result or {}, method)
            except Exception as error:
                if not self.window_closing:
                    GLib.idle_add(self._macro_start_failed, str(error))

        threading.Thread(target=worker, daemon=True).start()

    def _macro_started(self, runtime_name: str, record: dict[str, Any], result: dict[str, Any], method: str) -> bool:
        state = str(result.get("state", "unknown"))
        if state not in {"starting", "running", "active", "completed"}:
            self._macro_start_failed(f"état daemon inattendu : {state}")
            return False
        self.macro_owned_names.add(runtime_name)
        self.macro_runtime_by_name[runtime_name] = dict(result)
        self.macro_status_label.set_text(self._format_macro_runtime(record["name"], result))
        self._update_macro_runtime_controls()
        if state == "completed":
            self._record_macro_history(record["name"], result)
            self._stop_macro_name(runtime_name)
        return False

    def _macro_start_failed(self, message: str) -> bool:
        self.macro_status_label.set_text(f"Échec daemon : {message}")
        self.macro_run_button.set_sensitive(True)
        self.macro_arm_button.set_sensitive(True)
        return False

    def _format_macro_runtime(self, label: str, runtime: dict[str, Any]) -> str:
        state = runtime.get("state", "inconnu")
        actions_total = int(runtime.get("action_count", 0)) * int(runtime.get("repeat", 1))
        completed = int(runtime.get("actions_completed", 0))
        trigger_count = int(runtime.get("trigger_count", 0))
        extra = f" · actions {completed}/{actions_total}" if actions_total else ""
        if trigger_count:
            extra += f" · déclenchements {trigger_count}"
        error = runtime.get("error")
        if error:
            extra += f" · erreur : {error}"
        return f"{label} · état daemon : {state}{extra}"

    def _record_macro_history(self, label: str, runtime: dict[str, Any]) -> None:
        self.macro_history.insert(0, self._format_macro_runtime(label, runtime))
        del self.macro_history[20:]
        self.macro_history_label.set_text("\n".join(self.macro_history) or "Aucune exécution récente.")

    def _update_macro_runtime_controls(self) -> None:
        record_name = self.macro_name_entry.get_text().strip() or "Macro"
        active = False
        if self.selected_macro_id:
            runtime_name = f"px_{self.selected_macro_id}"
            active = runtime_name in self.macro_owned_names
            runtime = self.macro_runtime_by_name.get(runtime_name)
            if runtime:
                self.macro_status_label.set_text(self._format_macro_runtime(record_name, runtime))
        self.macro_run_button.set_sensitive(not active)
        self.macro_arm_button.set_sensitive(not active)
        self.macro_stop_button.set_sensitive(active)

    def _stop_macro(self, _button) -> None:
        if self.selected_macro_id:
            self._stop_macro_name(f"px_{self.selected_macro_id}")

    def _stop_macro_name(self, runtime_name: str) -> None:
        if runtime_name not in self.macro_owned_names or runtime_name in self.macro_stopping_names:
            return
        self.macro_stopping_names.add(runtime_name)

        def worker() -> None:
            try:
                result = ipc.request("stop_macro", {"name": runtime_name}, timeout=2.0)
                GLib.idle_add(self._macro_stopped, runtime_name, result or {})
            except Exception as error:
                GLib.idle_add(self._macro_stop_failed, runtime_name, str(error))

        threading.Thread(target=worker, daemon=True).start()

    def _macro_stopped(self, runtime_name: str, result: dict[str, Any]) -> bool:
        self.macro_stopping_names.discard(runtime_name)
        self.macro_owned_names.discard(runtime_name)
        current = self.macro_runtime_by_name.get(runtime_name, {})
        if result.get("stopped") and current:
            if current.get("state") not in {"completed", "failed", "stopped"}:
                current["state"] = "stopped"
                self.macro_runtime_by_name[runtime_name] = current
                self._record_macro_history(self._macro_label_for_runtime(runtime_name), current)
        self._update_macro_runtime_controls()
        return False

    def _macro_stop_failed(self, runtime_name: str, message: str) -> bool:
        self.macro_stopping_names.discard(runtime_name)
        self.macro_status_label.set_text(f"Arrêt refusé par pericored : {message}")
        self._update_macro_runtime_controls()
        return False

    def _heartbeat_owned_macros(self) -> None:
        if not self.macro_owned_names or self.macro_heartbeat_in_flight:
            return
        self.macro_heartbeat_in_flight = True

        def worker() -> None:
            try:
                ipc.request("heartbeat_macros", timeout=1.0)
                result = ipc.request("get_macro_status", timeout=1.0) or {}
                GLib.idle_add(self._apply_macro_status, result)
            except Exception as error:
                GLib.idle_add(self._macro_status_error, str(error))
            finally:
                GLib.idle_add(self._finish_macro_heartbeat)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_macro_status(self, result: dict[str, Any]) -> bool:
        by_name = {
            str(item.get("name")): item
            for item in result.get("macros", [])
            if isinstance(item, dict) and item.get("name")
        }
        for runtime_name in tuple(self.macro_owned_names):
            runtime = by_name.get(runtime_name)
            if runtime is None:
                previous = self.macro_runtime_by_name.get(runtime_name, {})
                previous["state"] = "stopped"
                previous["error"] = previous.get("error") or "session absente ou expirée"
                self.macro_runtime_by_name[runtime_name] = previous
                self._record_macro_history(previous.get("name", runtime_name), previous)
                self.macro_owned_names.discard(runtime_name)
                continue
            self.macro_runtime_by_name[runtime_name] = dict(runtime)
            if runtime.get("state") in {"completed", "failed", "stopped"}:
                self._record_macro_history(self._macro_label_for_runtime(runtime_name), runtime)
                self._stop_macro_name(runtime_name)
        self._update_macro_runtime_controls()
        return False

    def _macro_label_for_runtime(self, runtime_name: str) -> str:
        macro_id = runtime_name.removeprefix("px_")
        try:
            return macros.load_macro(macro_id)["name"]
        except (OSError, ValueError, json.JSONDecodeError):
            return runtime_name

    def _macro_status_error(self, message: str) -> bool:
        if self.macro_owned_names:
            self.macro_status_label.set_text(
                f"Session conservée sous le bail daemon; état non actualisé : {message}"
            )
        return False

    def _finish_macro_heartbeat(self) -> bool:
        self.macro_heartbeat_in_flight = False
        return False

    def _update_macro_device_choices(self, preferred_id: str | None = None) -> None:
        if not hasattr(self, "macro_device"):
            return
        kind = self.macro_device_type.get_active_id() or "keyboard"
        classes = {"keyboard": {"keyboard"}, "mouse": {"mouse"}, "gamepad": {"gamepad"}}[kind]
        current = preferred_id or self.macro_device.get_active_id()
        self.macro_device.remove_all()
        candidates = [
            device for device in self.devices
            if (device.get("external") or kind == "keyboard")
            and (device.get("class") in classes or classes.intersection(device.get("classes") or []))
        ]
        for device in candidates:
            device_id = str(device.get("id", ""))
            if device_id:
                name = str(device.get("name") or device_id)
                if not device.get("external"):
                    name = f"{name} (Interne)"
                self.macro_device.append(device_id, name)
        if current and any(str(device.get("id")) == current for device in candidates):
            self.macro_device.set_active_id(current)
        elif candidates:
            self.macro_device.set_active(0)
        else:
            self.macro_device.set_active(-1)
        self.macro_device.set_sensitive(bool(candidates))

    def _on_macro_trigger_changed(self, combo) -> None:
        trigger = combo.get_active_id()
        self.macro_trigger_row.set_visible(trigger != "manual")
        self.macro_threshold_row.set_visible(trigger == "axis_threshold")
        self.macro_device_row.set_visible(trigger != "manual")
        if trigger in {"key_down", "key_up", "key_hold"}:
            self.macro_trigger_code.set_placeholder_text("KEY_F6")
        elif trigger == "button_down":
            self.macro_trigger_code.set_placeholder_text("BTN_SOUTH")
        elif trigger == "axis_threshold":
            self.macro_trigger_code.set_placeholder_text("ABS_X")
        self._update_macro_device_choices()

    def _on_macro_device_type_changed(self, *_args) -> None:
        self._update_macro_device_choices()

    def _on_macro_action_kind_changed(self, combo) -> None:
        kind = combo.get_active_id()
        needs_code = kind != "delay_ms"
        self.macro_action_code.set_visible(needs_code)
        self.macro_action_delay.set_visible(kind in {"key_tap", "key_hold", "button_tap", "button_hold", "delay_ms"})
        if kind and kind.startswith("button_"):
            self.macro_action_code.set_placeholder_text("BTN_SOUTH")
        else:
            self.macro_action_code.set_placeholder_text("KEY_A")

    def _add_macro_action(self, _button) -> None:
        kind = self.macro_action_kind.get_active_id() or "key_tap"
        code = self.macro_action_code.get_text().strip()
        delay = self.macro_action_delay.get_value_as_int()
        if kind == "delay_ms":
            additions = [{"type": "delay_ms", "ms": delay}]
        else:
            button = kind.startswith("button_")
            field = "button" if button else "key"
            prefix = "BTN_" if button else "KEY_"
            if not code.startswith(prefix):
                self.macro_status_label.set_text(f"Le code doit commencer par {prefix}.")
                return
            if kind.endswith("_tap") or kind.endswith("_hold"):
                down = "button_down" if button else "key_down"
                up = "button_up" if button else "key_up"
                additions = [{"type": down, field: code}, {"type": "delay_ms", "ms": delay}, {"type": up, field: code}]
            else:
                additions = [{"type": kind, field: code}]
        edit_range = self.macro_edit_action_range
        if edit_range is None:
            self.macro_actions.extend(additions)
        else:
            self.macro_actions[edit_range[0]:edit_range[1]] = additions
            self.macro_edit_action_range = None
        try:
            macros.validate_definition(self._macro_definition_from_editor(), allow_draft=True)
        except ValueError as error:
            # Keep the visible draft, but report the guardrail; save/run performs strict validation.
            self.macro_status_label.set_text(f"Séquence ajoutée comme brouillon : {error}")
        else:
            self.macro_status_label.set_text("Action(s) ajoutée(s); le matériel n’a pas été sollicité.")
        self._render_macro_actions()

    def _render_macro_actions(self) -> None:
        self._clear(self.macro_sequence_box)
        if not self.macro_actions:
            self.macro_sequence_box.append(Gtk.Label(label="La séquence est vide.", xalign=0))
            self.macro_preview_label.set_text("Aucune action. La prévisualisation n’exécute rien.")
            return
        preview: list[str] = []
        for index, action in enumerate(self.macro_actions):
            kind = action["type"]
            field = "button" if kind.startswith("button_") else "key"
            detail = f"{action.get(field, '')}" if kind != "delay_ms" else f"{action.get('ms', 0)} ms"
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            row.add_css_class("periphx-boxed-row")
            label = Gtk.Label(label=f"{index + 1:02d}. {kind} · {detail}", xalign=0, hexpand=True)
            row.append(label)
            for text, operation in (("Modifier", "edit"), ("↑", "up"), ("↓", "down"), ("Retirer", "delete")):
                button = Gtk.Button(label=text)
                button.add_css_class("periphx-secondary")
                button.set_sensitive(not (operation == "up" and index == 0) and not (operation == "down" and index == len(self.macro_actions) - 1))
                button.connect("clicked", self._macro_action_operation, index, operation)
                row.append(button)
            self.macro_sequence_box.append(row)
            preview.append(f"{index + 1}. {kind} ({detail})")
        self.macro_preview_label.set_text("Prévisualisation (aucune exécution) : " + " → ".join(preview))

    def _macro_action_operation(self, _button, index: int, operation: str) -> None:
        if not 0 <= index < len(self.macro_actions):
            return
        if operation == "delete":
            del self.macro_actions[index]
        elif operation == "up" and index > 0:
            self.macro_actions[index - 1], self.macro_actions[index] = self.macro_actions[index], self.macro_actions[index - 1]
        elif operation == "down" and index + 1 < len(self.macro_actions):
            self.macro_actions[index + 1], self.macro_actions[index] = self.macro_actions[index], self.macro_actions[index + 1]
        elif operation == "edit":
            action = self.macro_actions[index]
            kind = action["type"]
            field = "button" if kind.startswith("button_") else "key"
            self.macro_action_kind.set_active_id(kind)
            if kind == "delay_ms":
                self.macro_action_kind.set_active_id("delay_ms")
                self.macro_action_delay.set_value(action["ms"])
                self.macro_edit_action_range = (index, index + 1)
            else:
                code = action[field]
                self.macro_action_code.set_text(code)
                down_kind = "button_down" if field == "button" else "key_down"
                up_kind = "button_up" if field == "button" else "key_up"
                start = end = index
                pair_found = False
                if kind == down_kind:
                    pair_index = index + 1
                    if pair_index < len(self.macro_actions) and self.macro_actions[pair_index].get("type") == "delay_ms":
                        delay = self.macro_actions[pair_index]["ms"]
                        pair_index += 1
                    else:
                        delay = 100
                    if pair_index < len(self.macro_actions):
                        pair = self.macro_actions[pair_index]
                        if pair.get("type") == up_kind and pair.get(field) == code:
                            start, end, pair_found = index, pair_index, True
                elif kind == up_kind:
                    pair_index = index - 1
                    if pair_index >= 0 and self.macro_actions[pair_index].get("type") == "delay_ms":
                        delay = self.macro_actions[pair_index]["ms"]
                        pair_index -= 1
                    else:
                        delay = 100
                    if pair_index >= 0:
                        pair = self.macro_actions[pair_index]
                        if pair.get("type") == down_kind and pair.get(field) == code:
                            start, end, pair_found = pair_index, index, True
                if pair_found:
                    self.macro_action_kind.set_active_id("button_hold" if field == "button" else "key_hold")
                    self.macro_action_delay.set_value(delay)
                else:
                    self.macro_action_kind.set_active_id(kind)
                self.macro_edit_action_range = (start, end + 1)
                self.macro_status_label.set_text("Modifiez les champs d’action puis cliquez sur « Ajouter à la séquence ».")
                return
        self._render_macro_actions()

    def _duplicate_macro(self, _button) -> None:
        if not self.selected_macro_id:
            self.macro_status_label.set_text("Sélectionnez une macro à dupliquer.")
            return
        try:
            source = macros.load_macro(self.selected_macro_id)
            name = f"{source['name'][:55]} copie"
            existing = {item.get("name") for item in macros.list_macros() if item.get("valid")}
            base, suffix = name, 2
            while name in existing:
                name = f"{base[:59]} {suffix}"
                suffix += 1
            duplicate = macros.duplicate_macro(source, name)
            macros.save_macro(duplicate)
            self.selected_macro_id = duplicate["id"]
            self.refresh_macro_studio()
            self._select_macro(None, duplicate["id"])
            self.macro_status_label.set_text(f"Macro dupliquée : « {name} ».")
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Duplication refusée : {error}")

    def _delete_macro(self, _button) -> None:
        if not self.selected_macro_id:
            self.macro_status_label.set_text("Sélectionnez une macro à supprimer.")
            return
        runtime_name = f"px_{self.selected_macro_id}"
        if runtime_name in self.macro_owned_names:
            self.macro_status_label.set_text("Arrêtez d’abord la session daemon avant de supprimer cette macro.")
            return
        try:
            name = macros.load_macro(self.selected_macro_id)["name"]
            macros.delete_macro(self.selected_macro_id)
            self.selected_macro_id = None
            self.macro_status_label.set_text(f"Macro « {name} » supprimée.")
            self.refresh_macro_studio()
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Suppression refusée : {error}")

    def _import_macro(self, _button) -> None:
        chooser = Gtk.FileChooserNative(
            title="Importer une macro PeriphX", transient_for=self,
            action=Gtk.FileChooserAction.OPEN, accept_label="Importer", cancel_label="Annuler",
        )
        file_filter = Gtk.FileFilter(name="Macro JSON")
        file_filter.add_pattern("*.json")
        chooser.add_filter(file_filter)
        chooser.connect("response", self._on_import_macro_done)
        chooser.show()

    def _on_import_macro_done(self, chooser, response) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if not path:
            return
        try:
            record = macros.import_macro_file(path)
            existing = {item.get("name") for item in macros.list_macros() if item.get("valid")}
            if record["name"] in existing:
                base, suffix = f"{record['name'][:55]} import", 2
                name = base
                while name in existing:
                    name = f"{base[:58]} {suffix}"
                    suffix += 1
                record["name"] = name
                record["definition"]["name"] = name
            macros.save_macro(record)
            self.selected_macro_id = record["id"]
            self.refresh_macro_studio()
            self._select_macro(None, record["id"])
            self.macro_status_label.set_text(f"Macro « {record['name']} » importée et validée.")
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Import refusé : {error}")

    def _export_macro(self, _button) -> None:
        if not self.selected_macro_id:
            self.macro_status_label.set_text("Sélectionnez une macro à exporter.")
            return
        chooser = Gtk.FileChooserNative(
            title="Exporter une macro PeriphX", transient_for=self,
            action=Gtk.FileChooserAction.SAVE, accept_label="Exporter", cancel_label="Annuler",
        )
        chooser.set_current_name(f"{self.macro_name_entry.get_text().strip() or 'macro'}.json")
        chooser.connect("response", self._on_export_macro_done)
        chooser.show()

    def _on_export_macro_done(self, chooser, response) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if not path:
            return
        try:
            record = self._macro_record_from_editor()
            macros.export_macro_file(record, path)
            self.macro_status_label.set_text(f"Macro exportée vers {path}.")
        except (OSError, ValueError, json.JSONDecodeError) as error:
            self.macro_status_label.set_text(f"Export refusé : {error}")


    def _build_profiles(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Profile Studio",
            "Gérez vos profils locaux et leurs réglages PeriphX.",
        )
        tabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        for label in ("Mes profils",):
            tab = Gtk.Button(label=label)
            tab.add_css_class("periphx-tab")
            tab.add_css_class("periphx-tab-active")
            tabs.append(tab)
        import_btn = Gtk.Button(label="Importer")
        import_btn.add_css_class("periphx-tab")
        import_btn.connect("clicked", self._import_profile)
        export_btn = Gtk.Button(label="Exporter sélection")
        export_btn.add_css_class("periphx-tab")
        export_btn.connect("clicked", self._export_selected_profile)
        tabs.append(import_btn)
        tabs.append(export_btn)
        content.append(tabs)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.profile_entry = Gtk.Entry(placeholder_text="Nom du profil (ex: gaming, travail)")
        self.profile_entry.add_css_class("periphx-entry")
        self.profile_entry.set_hexpand(True)
        save_btn = Gtk.Button(label="+ Nouveau profil")
        save_btn.add_css_class("periphx-primary")
        save_btn.connect("clicked", self._save_profile)
        bar.append(self.profile_entry)
        bar.append(save_btn)
        content.append(bar)

        self.profile_status = Gtk.Label(label="", xalign=0)
        self.profile_status.add_css_class("periphx-dim")
        content.append(self.profile_status)

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.profiles_box = self._card()
        self.profiles_box.set_size_request(300, -1)
        split.append(self.profiles_box)
        self.profile_detail_box = self._card()
        self.profile_detail_box.set_hexpand(True)
        split.append(self.profile_detail_box)
        content.append(split)
        self.selected_profile_name: str | None = None
        return scroll

    def _quick_profile(self, _btn, name: str) -> None:
        self.profile_entry.set_text(name.lower().replace("é", "e"))
        self._save_profile(None)

    def _save_profile(self, _btn) -> None:
        name = self.profile_entry.get_text().strip()
        if not name:
            self.profile_status.set_text("Entrez un nom de profil.")
            return
        try:
            devices_map = {d["id"]: {"name": d.get("name"), "class": d.get("class")} for d in self.devices if d.get("id")}
            profiles.save_profile({
                "schema_version": 1,
                "name": name,
                "description": "Instantané PeriphX",
                "input": {"deadzone": self.deadzone, "sensitivity_exp": self.sensitivity_exp, "devices": devices_map},
                "rgb": {"effect": self.rgb_effect, "color": self.rgb_color, "brightness": int(self.rgb_bright_scale.get_value())},
            })
            self.active_profile_name = name
            self.mode_pill.set_text(f"Mode : {name}")
            self.profile_status.set_text(f"Profil '{name}' sauvegardé atomiquement.")
            self.refresh_profiles()
        except ValueError as err:
            self.profile_status.set_text(f"Refusé : {err}")

    def refresh_profiles(self) -> None:
        self._clear(self.profiles_box)
        items = profiles.list_profiles()
        if not items:
            self.profiles_box.append(Gtk.Label(label="Aucun profil sauvegardé.", xalign=0, wrap=True))
            self._clear(self.profile_detail_box)
            self.profile_detail_box.append(self._section_heading("Sélectionnez un profil"))
            return
        for item in items:
            name = item.get("name", "")
            row = Gtk.Button()
            row.add_css_class("periphx-profile-row")
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, hexpand=True)
            info.append(Gtk.Label(label=name, xalign=0))
            sub = Gtk.Label(
                label=item.get("description") or (item.get("updated_at", "") if item.get("valid") else item.get("error", "Invalide")),
                xalign=0,
                ellipsize=3,
            )
            sub.add_css_class("periphx-dim")
            info.append(sub)
            row.set_child(info)
            row.connect("clicked", self._select_profile, name)
            self.profiles_box.append(row)
        target = self.selected_profile_name or self.active_profile_name
        if any(item.get("name") == target and item.get("valid") for item in items):
            self._select_profile(None, target)
        else:
            valid = next((item.get("name") for item in items if item.get("valid")), None)
            if valid:
                self._select_profile(None, valid)

    def _select_profile(self, _btn, name: str) -> None:
        try:
            data = profiles.load_profile(name)
        except (OSError, ValueError) as err:
            self.profile_status.set_text(f"Impossible d’ouvrir le profil : {err}")
            return
        input_cfg = data.get("input") if isinstance(data.get("input"), dict) else {}
        rgb_cfg = data.get("rgb") if isinstance(data.get("rgb"), dict) else {}
        try:
            deadzone = float(input_cfg.get("deadzone", 0.05))
            sensitivity = float(input_cfg.get("sensitivity_exp", 1.0))
            brightness = int(rgb_cfg.get("brightness", 85))
        except (TypeError, ValueError):
            self.profile_status.set_text("Profil invalide : réglages numériques mal formés.")
            return
        if not (0.0 <= deadzone <= 0.35 and 0.5 <= sensitivity <= 2.2 and 0 <= brightness <= 100):
            self.profile_status.set_text("Profil invalide : réglages hors limites.")
            return
        self.selected_profile_name = name
        self._clear(self.profile_detail_box)
        head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label=name, xalign=0, hexpand=True)
        title.add_css_class("periphx-section-title")
        head.append(title)
        if name == self.active_profile_name:
            head.append(status_badge("Actif", "ok"))
        self.profile_detail_box.append(head)
        desc = Gtk.Label(label=data.get("description") or "Configuration locale PeriphX", xalign=0, wrap=True)
        desc.add_css_class("periphx-dim")
        self.profile_detail_box.append(desc)

        self.profile_detail_box.append(self._section_heading("Périphériques concernés"))
        devices = input_cfg.get("devices") if isinstance(input_cfg.get("devices"), dict) else {}
        if devices:
            badges = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            for device in devices.values():
                kind = device.get("class", "hid") if isinstance(device, dict) else "hid"
                badge = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
                badge.add_css_class("periphx-device-chip")
                badge.append(Gtk.Image.new_from_icon_name(class_icon(kind)))
                badge.append(Gtk.Label(label=class_label(kind)))
                badges.append(badge)
            self.profile_detail_box.append(badges)
        else:
            empty = Gtk.Label(label="Aucun périphérique associé", xalign=0)
            empty.add_css_class("periphx-dim")
            self.profile_detail_box.append(empty)

        details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for label, value in (
            ("Zone morte", f"{deadzone:.0%}"),
            ("Sensibilité", f"{sensitivity:.2f}"),
            ("Effet RGB", str(rgb_cfg.get("effect", "Statique"))),
            ("Couleur", str(rgb_cfg.get("color", "#ff2a38")).upper()),
        ):
            line = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            line.add_css_class("periphx-boxed-row")
            label_widget = Gtk.Label(label=label, xalign=0, hexpand=True)
            label_widget.add_css_class("periphx-dim")
            line.append(label_widget)
            line.append(Gtk.Label(label=value, xalign=1))
            details.append(line)
        self.profile_detail_box.append(details)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.END)
        duplicate = Gtk.Button(label="Dupliquer")
        duplicate.add_css_class("periphx-secondary")
        duplicate.connect("clicked", self._duplicate_profile, name)
        delete = Gtk.Button(label="Supprimer")
        delete.add_css_class("periphx-secondary")
        delete.connect("clicked", self._delete_profile, name)
        apply = Gtk.Button(label="✓ Appliquer")
        apply.add_css_class("periphx-primary")
        apply.connect("clicked", self._activate_profile, data)
        actions.append(duplicate)
        actions.append(delete)
        actions.append(apply)
        self.profile_detail_box.append(actions)

    def _activate_profile(self, _btn, data: dict[str, Any]) -> None:
        input_cfg = data.get("input") if isinstance(data.get("input"), dict) else {}
        rgb_cfg = data.get("rgb") if isinstance(data.get("rgb"), dict) else {}
        try:
            deadzone = float(input_cfg.get("deadzone", 0.05))
            sensitivity = float(input_cfg.get("sensitivity_exp", 1.0))
            brightness = int(rgb_cfg.get("brightness", 85))
        except (TypeError, ValueError):
            self.profile_status.set_text("Profil invalide : réglages numériques mal formés.")
            return
        if not (0.0 <= deadzone <= 0.35 and 0.5 <= sensitivity <= 2.2 and 0 <= brightness <= 100):
            self.profile_status.set_text("Profil invalide : réglages hors limites.")
            return
        self.active_profile_name = data["name"]
        self.deadzone = max(0.0, min(0.35, deadzone))
        self.sensitivity_exp = max(0.5, min(2.2, sensitivity))
        self.rgb_effect = str(rgb_cfg.get("effect", "Statique"))
        color = str(rgb_cfg.get("color", "#ff2a38"))
        self.rgb_color = color if len(color) == 7 and color.startswith("#") and all(c in "0123456789abcdefABCDEF" for c in color[1:]) else "#ff2a38"
        self.rgb_brightness = max(0, min(100, brightness))
        self.dz_scale.set_value(self.deadzone)
        self.sens_scale.set_value(self.sensitivity_exp)
        self.sens_val_lbl.set_text(f"{self.sensitivity_exp:.2f}")
        self.sensitivity_curve.set_exponent(self.sensitivity_exp)
        self.rgb_bright_scale.set_value(self.rgb_brightness)
        self.rgb_color_lbl.set_text(self.rgb_color.upper())
        for key, button in self._effect_buttons.items():
            button.remove_css_class("periphx-effect-tile-active")
            if key == self.rgb_effect:
                button.add_css_class("periphx-effect-tile-active")
        self.mode_pill.set_text(f"Mode : {self.active_profile_name}")
        self.profile_status.set_text(f"Profil '{self.active_profile_name}' activé pour les réglages locaux.")
        self.refresh_profiles()

    def _duplicate_profile(self, _btn, name: str) -> None:
        try:
            source = profiles.load_profile(name)
            existing = {item.get("name") for item in profiles.list_profiles()}
            base = f"{name[:56]}-copie"
            copy_name = base
            suffix = 2
            while copy_name in existing:
                copy_name = f"{base[:60]}-{suffix}"
                suffix += 1
            source["name"] = copy_name
            source["description"] = f"Copie de {name}"
            profiles.save_profile(source)
            self.selected_profile_name = copy_name
            self.profile_status.set_text(f"Profil dupliqué sous '{copy_name}'.")
            self.refresh_profiles()
        except (OSError, ValueError) as err:
            self.profile_status.set_text(f"Duplication refusée : {err}")

    def _import_profile(self, _btn) -> None:
        chooser = Gtk.FileChooserNative(
            title="Importer un profil PeriphX", transient_for=self,
            action=Gtk.FileChooserAction.OPEN, accept_label="Importer", cancel_label="Annuler",
        )
        file_filter = Gtk.FileFilter(name="Profil JSON")
        file_filter.add_pattern("*.json")
        chooser.add_filter(file_filter)
        chooser.connect("response", self._on_import_profile_done)
        chooser.show()

    def _on_import_profile_done(self, chooser, response) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as stream:
                data = profiles.validate_profile(json.load(stream))
            existing = {item.get("name") for item in profiles.list_profiles()}
            if data["name"] in existing:
                base = f"{data['name'][:56]}-import"
                candidate = base
                suffix = 2
                while candidate in existing:
                    candidate = f"{base[:59]}-{suffix}"
                    suffix += 1
                data["name"] = candidate
            profiles.save_profile(data)
            self.selected_profile_name = data["name"]
            self.profile_status.set_text(f"Profil '{data['name']}' importé.")
            self.refresh_profiles()
        except (OSError, ValueError, json.JSONDecodeError) as err:
            self.profile_status.set_text(f"Import refusé : {err}")

    def _export_selected_profile(self, _btn) -> None:
        name = self.selected_profile_name
        if not name:
            self.profile_status.set_text("Sélectionnez un profil à exporter.")
            return
        chooser = Gtk.FileChooserNative(
            title="Exporter le profil PeriphX", transient_for=self,
            action=Gtk.FileChooserAction.SAVE, accept_label="Exporter", cancel_label="Annuler",
        )
        chooser.set_current_name(f"{name}.json")
        chooser.connect("response", self._on_export_profile_done, name)
        chooser.show()

    def _on_export_profile_done(self, chooser, response, name: str) -> None:
        if response != Gtk.ResponseType.ACCEPT:
            return
        selected = chooser.get_file()
        path = selected.get_path() if selected else None
        if not path:
            return
        try:
            data = profiles.load_profile(name)
            target = Path(path)
            if target.is_symlink():
                raise ValueError("refus d’écrire sur un lien symbolique")
            target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.profile_status.set_text(f"Profil exporté vers {target}.")
        except (OSError, ValueError) as err:
            self.profile_status.set_text(f"Export refusé : {err}")

    def _delete_profile(self, _btn, name: str) -> None:
        try:
            profiles.delete_profile(name)
            if name == self.active_profile_name:
                self.active_profile_name = "Balanced"
                self.mode_pill.set_text("Mode : Balanced")
            self.profile_status.set_text(f"Profil '{name}' supprimé.")
        except (OSError, ValueError) as err:
            self.profile_status.set_text(f"Suppression refusée : {err}")
        self.refresh_profiles()

    # ── 10. Diagnostics ──────────────────────────────────────────────────────

    def _build_diagnostics(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Diagnostics",
            "Vérification lecture seule : daemon, dépendances, permissions Linux.",
        )
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn = Gtk.Button(label="Lancer un diagnostic")
        btn.add_css_class("periphx-primary")
        btn.connect("clicked", lambda _b: self.refresh_diagnostics())
        self.install_deps_btn = Gtk.Button(label="Installer les dépendances manquantes", sensitive=False)
        self.install_deps_btn.add_css_class("periphx-secondary")
        self.install_deps_btn.connect("clicked", self._on_install_missing_deps)
        self.cancel_install_btn = Gtk.Button(label="Annuler")
        self.cancel_install_btn.add_css_class("periphx-secondary")
        self.cancel_install_btn.set_visible(False)
        self.cancel_install_btn.connect("clicked", self._on_cancel_install_deps)
        actions.append(btn)
        actions.append(self.install_deps_btn)
        actions.append(self.cancel_install_btn)
        content.append(actions)
        self.diag_status = Gtk.Label(label="", xalign=0, wrap=True)
        self.diag_status.add_css_class("periphx-dim")
        content.append(self.diag_status)
        self.install_progress = Gtk.ProgressBar(show_text=True)
        self.install_progress.set_visible(False)
        content.append(self.install_progress)
        cli_hint = Gtk.Label(
            label="Astuce : si aucune fenêtre d’authentification n’apparaît, lancez « periphx-cli install-deps » dans un terminal (sans sudo).",
            xalign=0,
            wrap=True,
            selectable=True,
        )
        cli_hint.add_css_class("periphx-dim")
        content.append(cli_hint)
        self._install_proc: subprocess.Popen | None = None
        self._install_cancelled = False
        self.diag_box = self._card()
        content.append(self.diag_box)
        return scroll

    def _on_cancel_install_deps(self, _btn: Gtk.Button) -> None:
        self._install_cancelled = True
        self.cancel_install_btn.set_sensitive(False)
        self.diag_status.set_text("Annulation en cours…")
        proc = self._install_proc
        if proc is not None and proc.poll() is None:
            def force_stop():
                try:
                    proc.terminate()
                    proc.wait(timeout=0.8)
                except subprocess.TimeoutExpired:
                    try:
                        proc.kill()
                    except OSError:
                        pass
                except OSError:
                    pass
                try:
                    if proc.stdout is not None:
                        proc.stdout.close()
                except OSError:
                    pass
            threading.Thread(target=force_stop, daemon=True).start()

    def _on_install_missing_deps(self, button: Gtk.Button) -> None:
        missing = diagnostics.missing_apt_packages()
        if not missing:
            self.diag_status.set_text("Toutes les dépendances optionnelles sont déjà installées.")
            button.set_sensitive(False)
            return
        cmd = diagnostics.install_deps_command(missing, use_pkexec=True)
        if not cmd:
            return
        # Ensure line-buffered output so the progress bar updates in real time
        if cmd[0] == "pkexec" and shutil.which("stdbuf"):
            cmd = [cmd[0], "env", "DEBIAN_FRONTEND=noninteractive", "stdbuf", "-oL", "-eL", *cmd[1:]]
        self._install_cancelled = False
        button.set_sensitive(False)
        self.cancel_install_btn.set_visible(True)
        self.cancel_install_btn.set_sensitive(True)
        self.install_progress.set_visible(True)
        self.install_progress.set_fraction(0.05)
        self.install_progress.set_text("En attente d’authentification…")
        self.diag_status.set_text(f"Installation de : {', '.join(missing)}…")

        def worker():
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                    env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"},
                )
                self._install_proc = proc
                fraction = 0.08
                if proc.stdout is not None:
                    for raw_line in proc.stdout:
                        if self._install_cancelled:
                            break
                        line = raw_line.strip()
                        if not line:
                            continue
                        low = line.casefold()
                        if any(k in low for k in ("get:", "réception", "download")):
                            fraction = min(0.55, fraction + 0.08)
                        elif any(k in low for k in ("unpacking", "dépaquetage")):
                            fraction = max(fraction, 0.65)
                        elif any(k in low for k in ("setting up", "paramétrage")):
                            fraction = max(fraction, 0.85)
                        elif any(k in low for k in ("processing triggers", "traitement")):
                            fraction = max(fraction, 0.94)
                        GLib.idle_add(self._on_install_progress, fraction, line[:90])
                code = proc.wait()
                self._install_proc = None
                if self._install_cancelled:
                    ok = False
                    msg = "Installation annulée."
                else:
                    ok = code == 0
                    msg = (
                        f"Dépendances installées : {', '.join(missing)}"
                        if ok
                        else "Authentification refusée ou installation échouée."
                    )
            except Exception as err:
                self._install_proc = None
                ok = False
                msg = f"Erreur d’installation : {err}"
            GLib.idle_add(self._on_install_deps_done, button, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_install_progress(self, fraction: float, text: str) -> bool:
        self.install_progress.set_fraction(fraction)
        self.install_progress.set_text(f"{int(fraction * 100)} %")
        self.diag_status.set_text(text)
        return False

    def _on_install_deps_done(self, button: Gtk.Button, ok: bool, message: str) -> bool:
        self.cancel_install_btn.set_visible(False)
        self.install_progress.set_fraction(1.0 if ok else 0.0)
        self.install_progress.set_text("Terminé" if ok else ("Annulé" if self._install_cancelled else "Échec"))
        self.diag_status.set_text(message)
        if ok:
            self.refresh_diagnostics()
        else:
            button.set_sensitive(bool(diagnostics.missing_apt_packages()))
        return False

    def refresh_diagnostics(self) -> None:
        self.diag_status.set_text("Analyse en cours…")
        def worker():
            GLib.idle_add(self._apply_diagnostics, diagnostics.collect_report(ipc.request))
        threading.Thread(target=worker, daemon=True).start()

    def _apply_diagnostics(self, report: dict[str, Any]) -> bool:
        self._clear(self.diag_box)
        daemon = report.get("daemon") or {}
        self.diag_status.set_text(
            f"pericored : {'en ligne' if daemon.get('online') else 'hors ligne'} · {report.get('generated_at')}"
        )
        for key, label in (("hidraw", "/dev/hidraw*"), ("input_event", "/dev/input/event*")):
            info = (report.get("permissions") or {}).get(key) or {}
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Label(label=f"Permissions {label}", xalign=0, hexpand=True))
            unr = info.get("unreadable", 0)
            row.append(status_badge(
                f"{info.get('readable', 0)} OK / {unr} refusé(s)",
                "ok" if unr == 0 else "warn",
            ))
            self.diag_box.append(row)
        for dep in report.get("dependencies") or []:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Label(label=f"{dep['command']} — {dep['role']}", xalign=0, hexpand=True))
            row.append(status_badge("Installé" if dep["installed"] else "Absent", "ok" if dep["installed"] else "muted"))
            self.diag_box.append(row)
        missing = diagnostics.missing_apt_packages()
        if hasattr(self, "install_deps_btn"):
            self.install_deps_btn.set_sensitive(bool(missing))
            self.install_deps_btn.set_label(
                f"Installer les manquantes ({len(missing)})" if missing else "Toutes installées"
            )
        return False

    # ── 11. Paramètres ───────────────────────────────────────────────────────

    def _build_settings(self) -> Gtk.Widget:
        scroll, content = self._page_shell(
            "Paramètres",
            "Configuration locale et politique de sécurité PeriphX.",
        )
        card = self._card()
        for k, v in (
            ("Version", APP_VERSION),
            ("Socket IPC", ipc.socket_path()),
            ("Actualisation", f"{self.refresh_interval_seconds} s"),
            ("Zone morte par défaut", f"{int(self.deadzone * 100)} %"),
            ("Politique matérielle", "Lecture seule stricte (aucune écriture HID arbitraire)"),
        ):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r.add_css_class("periphx-boxed-row")
            kl = Gtk.Label(label=k, xalign=0)
            kl.add_css_class("periphx-dim")
            kl.set_size_request(180, -1)
            vl = Gtk.Label(label=v, xalign=0, selectable=True, hexpand=True)
            r.append(kl)
            r.append(vl)
            card.append(r)
        content.append(card)
        return scroll

    # ── Live refresh loop (non-blocking) ─────────────────────────────────────

    def _on_tick(self) -> bool:
        self._heartbeat_owned_remappings()
        self._heartbeat_owned_macros()
        if not self.get_visible():
            return True
        now = time.monotonic()
        # Slow down polling dramatically when the window is unfocused/backgrounded
        min_interval = self.refresh_interval_seconds if self.is_active() else 15.0
        if now - self._last_refresh_ts >= min_interval:
            self.refresh_all()
        return True

    def _heartbeat_owned_remappings(self) -> None:
        if not self.remap_owned_devices or self.remap_heartbeat_in_flight:
            return
        self.remap_heartbeat_in_flight = True

        def worker() -> None:
            try:
                ipc.request("heartbeat_input_remappings", timeout=1.0)
                active = ipc.request("get_active_remappings", timeout=1.0) or {}
                GLib.idle_add(self._apply_remapping_heartbeat, active)
            except Exception:
                # The daemon expires this lease if the GUI cannot renew it.
                pass
            finally:
                GLib.idle_add(self._finish_remap_heartbeat)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_remapping_heartbeat(self, active: dict[str, Any]) -> bool:
        sessions = active.get("sessions") or []
        by_id = {str(item.get("device_id")): item for item in sessions if isinstance(item, dict)}
        self.remap_active_devices = {
            device_id for device_id, item in by_id.items() if item.get("state") == "active"
        }
        for device_id in tuple(self.remap_owned_devices):
            session = by_id.get(device_id)
            if session is None:
                self.remap_owned_devices.discard(device_id)
                self.remap_status.set_text("La session de remappage a été arrêtée ou a expiré.")
            elif session.get("state") == "failed":
                self.remap_status.set_text(f"Échec du remappage : {session.get('error') or 'périphérique indisponible'}")
        self._update_remap_controls()
        return False

    def _finish_remap_heartbeat(self) -> bool:
        self.remap_heartbeat_in_flight = False
        return False

    def refresh_all(self, *, force: bool = False) -> None:
        if self._refresh_in_flight:
            return
        self._refresh_in_flight = True
        page = self.stack.get_visible_child_name() or "dashboard"
        now = time.monotonic()
        self._last_refresh_ts = now

        need_disp = force or self._cached_disp is None or (
            page in {"dashboard", "displays"} and now - self._last_disp_ts >= 15.0
        ) or (now - self._last_disp_ts >= 30.0)
        need_bt = force or self._cached_bt is None or (
            page in {"dashboard", "bluetooth", "controller"} and now - self._last_bt_ts >= 10.0
        ) or (now - self._last_bt_ts >= 30.0)
        rgb_offline = isinstance(self._cached_rgb, dict) and not self._cached_rgb.get("available", False)
        rgb_ttl = 45.0 if rgb_offline else (10.0 if page == "rgb" else 30.0)
        need_rgb = force or self._cached_rgb is None or (now - self._last_rgb_ts >= rgb_ttl)

        def worker():
            devs = ipc.list_devices()
            tel = sysinfo.snapshot()
            ts = time.monotonic()
            disp_info = self._cached_disp
            if need_disp:
                disp_info = displays.list_monitors()
                self._cached_disp = disp_info
                self._last_disp_ts = ts
            bt_info = self._cached_bt
            if need_bt:
                bt_info = bluetooth.status()
                self._cached_bt = bt_info
                self._last_bt_ts = ts
            rgb_info = self._cached_rgb
            if need_rgb:
                rgb_info = rgb.list_devices(timeout=0.35)
                self._cached_rgb = rgb_info
                self._last_rgb_ts = ts
            GLib.idle_add(self._apply_refresh, devs, tel, disp_info, bt_info, rgb_info)
        threading.Thread(target=worker, daemon=True).start()

    def _apply_refresh(
        self,
        devs: list[dict[str, Any]] | None,
        tel: dict[str, Any],
        disp_info: dict[str, Any] | None = None,
        bt_info: dict[str, Any] | None = None,
        rgb_info: dict[str, Any] | None = None,
    ) -> bool:
        self._refresh_in_flight = False
        self.daemon_online = devs is not None
        self.devices = devs if devs is not None else []
        if self.stack.get_visible_child_name() == "macros":
            self._update_macro_device_choices()

        # Daemon status pills (sidebar + topbar)
        pill_text = "● En ligne" if self.daemon_online else "● Hors ligne"
        pill_css = "periphx-badge-ok" if self.daemon_online else "periphx-badge-warn"
        for pill in (self.daemon_pill, self.topbar_daemon_pill):
            pill.set_text(pill_text)
            for css in ("periphx-badge-ok", "periphx-badge-warn"):
                pill.remove_css_class(css)
            pill.add_css_class(pill_css)

        # Synthetic KPI cards from real backends
        self.kpi_connected.set_text(str(len(self.devices)) if self.daemon_online else "—")
        unreadable_hid = 0
        for d in self.devices:
            for node in d.get("nodes") or []:
                if node.startswith("/dev/hidraw") and not os.access(node, os.R_OK):
                    unreadable_hid += 1
                    break
        self.kpi_attention.set_text(str(unreadable_hid) if self.daemon_online else "—")
        if bt_info is not None:
            self.kpi_bluetooth.set_text("Actif" if bt_info.get("available") else "Inactif")
            self._update_controller_bt_repair_banner(bt_info)
        if disp_info is not None:
            mons = disp_info.get("monitors") or []
            self.kpi_displays.set_text(str(len(mons)) if disp_info.get("available") else "—")
        if rgb_info is not None:
            self.kpi_rgb.set_text(
                str(len(rgb_info.get("devices") or [])) if rgb_info.get("server_running") else "Off"
            )

        visible_page = self.stack.get_visible_child_name()
        if visible_page == "rgb" and rgb_info is not None:
            self._apply_rgb(rgb_info)
        elif visible_page == "bluetooth" and bt_info is not None:
            self._apply_bluetooth(bt_info)

        # Real system telemetry on Dashboard
        mem = tel.get("memory") or {}
        if mem.get("used_gb") is not None:
            self.sys_ram_label.set_text(f"{mem['used_gb']} / {mem['total_gb']} GB")
        if tel.get("cpu_percent") is not None:
            self.sys_cpu_label.set_text(f"{tel['cpu_percent']} %")
        if tel.get("temperature_c") is not None:
            self.sys_temp_label.set_text(f"{tel['temperature_c']} °C")

        if self.daemon_online:
            self.dash_notif_label.set_text(
                f"pericored actif · {len(self.devices)} périphérique(s) détecté(s) · lecture seule"
            )
        else:
            self.dash_notif_label.set_text("pericored hors ligne. Démarrez pericored.service.")

        # Update estimated battery usage even when device list is unchanged
        external = [d for d in self.devices if d.get("external")]
        if not hasattr(self, "battery_estimator"):
            self.battery_estimator = battery_backend.BatteryEstimator.load()
        now_mono = time.monotonic()
        last_tick = getattr(self, "_last_battery_tick_ts", None)
        elapsed_s = max(0.0, now_mono - last_tick) if last_tick is not None else 0.0
        self._last_battery_tick_ts = now_mono
        est_dirty = False
        est_sig_parts: list[str] = []
        for d in external:
            bat = d.get("battery") or {}
            dev_id_str = str(d.get("id") or "")
            if not dev_id_str or isinstance(bat.get("percent"), int):
                continue
            if not self.battery_estimator.has_device(dev_id_str):
                default_hours = 20.0 if d.get("class") == "gamepad" else 40.0
                self.battery_estimator.register_device(
                    dev_id_str,
                    rated_active_hours=default_hours,
                    name=str(d.get("name") or dev_id_str),
                )
                est_dirty = True
            elif elapsed_s > 0:
                self.battery_estimator.record_activity(dev_id_str, elapsed_s)
                est_dirty = True
            est_sig_parts.append(f"{dev_id_str}:{self.battery_estimator.estimate(dev_id_str)['percentage']}")
        last_save = getattr(self, "_last_battery_save_ts", 0.0)
        if est_dirty and (now_mono - last_save >= 300.0 or last_save == 0.0):
            try:
                self.battery_estimator.save()
                self._last_battery_save_ts = now_mono
            except (OSError, ValueError):
                pass

        sig = json.dumps({"devices": self.devices, "est": est_sig_parts}, sort_keys=True)
        if sig == self.last_devices_signature:
            return False
        self.last_devices_signature = sig

        # Dashboard cards
        self.dash_devices_title.set_text(f"Périphériques connectés ({len(external)})")
        self._clear(self.dash_devices_grid)
        for d in external[:8]:
            card = self._card("periphx-card-hover")
            battery = d.get("battery") or {}
            bat_pct = battery.get("percent")
            bat_charging = bool(battery.get("charging"))
            dev_id_str = str(d.get("id") or "")
            est = None
            if not isinstance(bat_pct, int) and dev_id_str and self.battery_estimator.has_device(dev_id_str):
                est = self.battery_estimator.estimate(dev_id_str)
            ring_pct = bat_pct if isinstance(bat_pct, int) else (est["percentage"] if est else None)

            header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            overlay = Gtk.Overlay()
            ring = BatteryRing(percent=ring_pct, charging=bat_charging, size=56)
            overlay.set_child(ring)
            icon_img = self._device_icon_image(d, pixel_size=26)
            icon_img.set_halign(Gtk.Align.CENTER)
            icon_img.set_valign(Gtk.Align.CENTER)
            overlay.add_overlay(icon_img)
            header_row.append(overlay)

            bat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.CENTER, hexpand=True)
            if isinstance(bat_pct, int):
                pct_text = f"{bat_pct} %" + (" ⚡" if bat_charging else "")
                pct_lbl = Gtk.Label(label=pct_text, xalign=0)
                pct_lbl.add_css_class("periphx-kpi-value")
                bat_box.append(pct_lbl)
                sub_text = "En charge" if bat_charging else ("Batterie faible" if bat_pct < 20 else "Batterie")
            elif est is not None:
                pct_lbl = Gtk.Label(label=f"~{est['percentage']} %", xalign=0)
                pct_lbl.add_css_class("periphx-kpi-value")
                bat_box.append(pct_lbl)
                sub_text = (
                    "Estimée · ⚠ lien"
                    if est.get("link_warning")
                    else f"Estimée (~{est['remaining_hours_est']:.0f} h)"
                )
            else:
                pct_lbl = Gtk.Label(label="—", xalign=0)
                pct_lbl.add_css_class("periphx-dim")
                bat_box.append(pct_lbl)
                sub_text = "Batterie non exposée"
            sub_lbl = Gtk.Label(label=sub_text, xalign=0)
            sub_lbl.add_css_class("periphx-dim")
            bat_box.append(sub_lbl)
            header_row.append(bat_box)

            card.append(header_row)
            card.append(Gtk.Label(label=class_label(d.get("class", "")), xalign=0))
            name = Gtk.Label(label=d.get("name", "Périphérique"), xalign=0, ellipsize=3)
            name.add_css_class("periphx-dim")
            card.append(name)
            card.append(status_badge("Lecture seule", "warn"))
            btn = Gtk.Button(label="Inspecter →")
            btn.add_css_class("periphx-secondary")
            btn.connect("clicked", lambda _b, dev=d: (self._open_device_detail(dev), self.stack.set_visible_child_name("devices")))
            card.append(btn)
            self.dash_devices_grid.append(card)

        # Full inventory list
        self._clear(self.devices_list_box)
        if not self.devices:
            self.devices_list_box.append(Gtk.Label(label="Aucun périphérique remonté par pericored.", xalign=0))
        for d in self.devices:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(self._device_icon_image(d, pixel_size=24))
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            info.append(Gtk.Label(label=d.get("name", "Périphérique"), xalign=0))
            sub = Gtk.Label(label=f"{class_label(d.get('class', ''))} · {d.get('connection', '')} · {d.get('driver', '')}", xalign=0)
            sub.add_css_class("periphx-dim")
            info.append(sub)
            row.append(info)
            btn = Gtk.Button(label="Inspecter")
            btn.add_css_class("periphx-secondary")
            btn.connect("clicked", lambda _b, dev=d: self._open_device_detail(dev))
            row.append(btn)
            self.devices_list_box.append(row)

        # Controllers list
        self._clear(self.controller_list_box)
        gamepads = [d for d in self.devices if "gamepad" in (d.get("classes") or [d.get("class")])]
        if not gamepads:
            self.controller_list_box.append(Gtk.Label(label="Aucune manette détectée.", xalign=0))
        for g in gamepads:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.add_css_class("periphx-boxed-row")
            row.append(Gtk.Image.new_from_icon_name("input-gaming-symbolic"))
            row.append(Gtk.Label(label=g.get("name", "Manette"), xalign=0, hexpand=True))
            row.append(status_badge("Lecture seule", "warn"))
            self.controller_list_box.append(row)

        for kind in self.input_contexts:
            self._refresh_input_context(kind)
        return False

    def _device_icon_image(self, device: dict[str, Any], pixel_size: int = 24) -> Gtk.Image:
        if device.get("class") == "gamepad" or "gamepad" in (device.get("classes") or []):
            icon_stem = detect_controller_icon_name(device)
            if icon_stem:
                svg_path = ASSETS_DIR / "controllers" / f"{icon_stem}-symbolic.svg"
                if svg_path.is_file():
                    img = Gtk.Image.new_from_file(str(svg_path))
                    img.set_pixel_size(pixel_size)
                    return img
        img = Gtk.Image.new_from_icon_name(class_icon(device.get("class", "")))
        img.set_pixel_size(pixel_size)
        return img

    def _refresh_input_context(self, kind: str) -> None:
        context = self.input_contexts.get(kind)
        if context is None:
            return
        wanted = {
            "mouse": {"mouse", "touchpad"},
            "keyboard": {"keyboard"},
            "gamepad": {"gamepad"},
        }[kind]
        devices = [
            d for d in self.devices
            if (d.get("external") or kind == "keyboard")
            and wanted.intersection(d.get("classes") or [d.get("class")])
        ]
        context["devices"] = devices
        labels = [
            f"{d.get('name')} ({class_label(d.get('class', ''))}{' · Interne' if not d.get('external') else ''})"
            for d in devices
        ]
        empty_label = "Aucun clavier détecté" if kind == "keyboard" else "Aucun périphérique externe"
        context["selector"].set_model(Gtk.StringList.new(labels or [empty_label]))
        context["selector"].set_sensitive(bool(devices) and not (self.test_running and self.active_input_kind == kind))
        context["toggle"].set_sensitive(bool(devices) or (self.test_running and self.active_input_kind == kind))
        if kind == "gamepad" and hasattr(self, "controller_visual"):
            self._on_controller_model_changed()

    # ── Live evdev input tests (explicit start, read-only stream) ────────────

    def _clear_input_log(self, _btn=None, kind: str | None = None) -> None:
        context = self.input_contexts.get(kind or self.active_input_kind or "")
        if context is None:
            return
        context["log_lines"].clear()
        context["log"].set_text("Aucun événement")

    def _toggle_input_test(self, _btn, kind: str) -> None:
        if self.test_running:
            self._stop_input_test("Test arrêté.")
            return
        context = self.input_contexts.get(kind)
        if context is None:
            return
        idx = context["selector"].get_selected()
        devices = context["devices"]
        if idx >= len(devices):
            return
        dev = devices[idx]
        self.active_input_kind = kind
        self.test_running = True
        self.test_generation += 1
        gen = self.test_generation
        self.test_stop_event = threading.Event()
        stop_event = self.test_stop_event
        self.test_session_id = f"gui-{os.getpid()}-{gen}"
        sid = self.test_session_id
        context["selector"].set_sensitive(False)
        context["toggle"].set_label("Arrêter")
        context["status"].set_text(f"Écoute active sur {dev.get('name')} (lecture seule)…")

        def worker():
            try:
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as cli:
                    cli.settimeout(0.3)
                    cli.connect(ipc.socket_path())
                    cli.sendall((json.dumps({
                        "method": "start_input_test",
                        "request_id": sid,
                        "params": {"device_id": dev["id"]},
                    }) + "\n").encode())
                    buf = b""
                    while not stop_event.is_set():
                        try:
                            chunk = cli.recv(65536)
                        except socket.timeout:
                            continue
                        if not chunk:
                            break
                        buf += chunk
                        lines = buf.split(b"\n")
                        buf = lines.pop()
                        events = []
                        for line in lines:
                            if not line:
                                continue
                            payload = json.loads(line)
                            if payload.get("event") == "input":
                                events.append(payload)
                        if events:
                            GLib.idle_add(self._append_input_events, gen, kind, events)
            except Exception as err:
                GLib.idle_add(self._input_test_failed, gen, kind, str(err))

        threading.Thread(target=worker, daemon=True).start()

    def _input_test_failed(self, gen: int, kind: str, message: str) -> bool:
        if gen == self.test_generation and self.test_running and self.active_input_kind == kind:
            self._stop_input_test(f"Indisponible : {message}")
        return False

    def _append_input_events(self, gen: int, kind: str, events: list[dict[str, Any]]) -> bool:
        if gen != self.test_generation or not self.test_running or self.active_input_kind != kind:
            return False
        context = self.input_contexts.get(kind)
        if context is None:
            return False
        lines = context["log_lines"]
        for ev in events:
            keyboard_layout = "QWERTY"
            if kind == "keyboard" and hasattr(self, "keyboard_layout_selector"):
                keyboard_layout = "AZERTY" if self.keyboard_layout_selector.get_selected() == 1 else "QWERTY"
            txt = format_input_event(ev, self.deadzone, keyboard_layout)
            lines.append(f"{time.strftime('%H:%M:%S')}  {txt}")
            ctl = str(ev.get("control") or "")
            norm = ev.get("normalized_value")
            if kind == "keyboard" and ctl.startswith("keyboard.key."):
                key = ctl.rsplit(".", 1)[-1]
                if key in self.keyboard_keys:
                    if ev.get("state") in ("pressed", "repeated"):
                        self.keyboard_pressed.add(key)
                    else:
                        self.keyboard_pressed.discard(key)
                    keycap = self.keyboard_keys[key]
                    is_pressed = any(
                        active in self.keyboard_keys and self.keyboard_keys[active] is keycap
                        for active in self.keyboard_pressed
                    )
                    if is_pressed:
                        keycap.add_css_class("periphx-keycap-active")
                    else:
                        keycap.remove_css_class("periphx-keycap-active")
            if kind == "gamepad":
                if getattr(self, "ctrl_capture", None) is not None and self.ctrl_capture.active:
                    captured = self.ctrl_capture.feed_event(ev)
                    if captured is not None:
                        logical_id, physical_code = captured
                        self._on_controller_capture_done(logical_id, physical_code)
                button_map = {
                    "south": "A", "east": "B", "west": "X", "north": "Y",
                    "left_shoulder": "LB", "right_shoulder": "RB",
                    "left_trigger": "LT", "right_trigger": "RT",
                    "left_stick": "LS", "right_stick": "RS",
                    "select": "View", "start": "Menu", "mode": "Mode",
                }
                for token, label in button_map.items():
                    if ctl.endswith(f"button.{token}"):
                        mapped_tok = getattr(self, "gamepad_remap_table", {}).get(token, token)
                        mapped_label = button_map.get(mapped_tok, label)
                        is_pressed = ev.get("state") in ("pressed", "repeated")
                        if mapped_label in self.controller_buttons:
                            self.controller_buttons[mapped_label].set_text(
                                "Pressé" if is_pressed else "En attente"
                            )
                        if hasattr(self, "controller_visual"):
                            self.controller_visual.set_button(mapped_tok, is_pressed)
                        if mapped_tok == "left_trigger" and hasattr(self, "trigger_bar_left"):
                            self.trigger_bar_left.update(1.0 if is_pressed else 0.0)
                        elif mapped_tok == "right_trigger" and hasattr(self, "trigger_bar_right"):
                            self.trigger_bar_right.update(1.0 if is_pressed else 0.0)
                if ctl in ("gamepad.trigger.left", "gamepad.trigger.right") and norm is not None:
                    side = "left" if ctl.endswith("left") else "right"
                    label = "LT" if side == "left" else "RT"
                    value = max(0.0, norm)
                    if label in self.controller_buttons:
                        self.controller_buttons[label].set_text(f"{round(value * 100)} %")
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_trigger(side, value)
                    if side == "left" and hasattr(self, "trigger_bar_left"):
                        self.trigger_bar_left.update(value)
                    elif side == "right" and hasattr(self, "trigger_bar_right"):
                        self.trigger_bar_right.update(value)
                if ctl in ("gamepad.dpad.x", "gamepad.dpad.y") and norm is not None:
                    if ctl.endswith("x"):
                        self.dpad_x = norm
                    else:
                        self.dpad_y = norm
                    horizontal = "←" if self.dpad_x < -0.1 else "→" if self.dpad_x > 0.1 else ""
                    vertical = "↑" if self.dpad_y < -0.1 else "↓" if self.dpad_y > 0.1 else ""
                    if "D-pad" in self.controller_buttons:
                        self.controller_buttons["D-pad"].set_text(horizontal + vertical or "Centre")
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_dpad(self.dpad_x, self.dpad_y)
            if kind == "gamepad" and norm is not None:
                dz_val = apply_deadzone(norm, self.deadzone)
                if ctl == "gamepad.stick.left.x":
                    self.stick_left.update(x=dz_val)
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_stick("left", x=dz_val)
                elif ctl == "gamepad.stick.left.y":
                    self.stick_left.update(y=dz_val)
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_stick("left", y=dz_val)
                elif ctl == "gamepad.stick.right.x":
                    self.stick_right.update(x=dz_val)
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_stick("right", x=dz_val)
                elif ctl == "gamepad.stick.right.y":
                    self.stick_right.update(y=dz_val)
                    if hasattr(self, "controller_visual"):
                        self.controller_visual.set_stick("right", y=dz_val)
            if kind == "mouse" and hasattr(self, "mouse_activity"):
                self.mouse_activity.update_event(
                    ctl,
                    raw_value=int(ev.get("raw_value") or 0),
                    state=ev.get("state"),
                    normalized=float(norm) if norm is not None else None,
                )
        del lines[:-50]
        context["log"].set_text("\n".join(reversed(lines)) or "Aucun événement")
        return False

    def _stop_input_test(self, message: str | None = None) -> bool:
        self.test_stop_event.set()
        sid = self.test_session_id
        kind = self.active_input_kind
        self.test_session_id = None
        if sid:
            threading.Thread(target=lambda: _safe_stop(sid), daemon=True).start()
        self.test_generation += 1
        self.test_running = False
        if kind and kind in self.input_contexts:
            context = self.input_contexts[kind]
            context["toggle"].set_label("Démarrer")
            context["selector"].set_sensitive(bool(context["devices"]))
            if message:
                context["status"].set_text(message)
        if kind == "keyboard":
            self.keyboard_pressed.clear()
            for key in self.keyboard_keys.values():
                key.remove_css_class("periphx-keycap-active")
        elif kind == "gamepad":
            self.dpad_x = self.dpad_y = 0.0
            for label in self.controller_buttons.values():
                label.set_text("En attente")
            self.stick_left.update(x=0.0, y=0.0)
            self.stick_right.update(x=0.0, y=0.0)
        elif kind == "mouse" and hasattr(self, "mouse_activity"):
            self.mouse_activity.reset()
        self.active_input_kind = None
        return False

    def _on_close(self, _window) -> bool:
        self.window_closing = True
        self._stop_input_test()
        self._stop_gyro_test()
        self._stop_owned_remappings()
        self._stop_owned_macros()
        return False

    def _stop_owned_macros(self) -> None:
        for runtime_name in tuple(self.macro_owned_names):
            try:
                ipc.request("stop_macro", {"name": runtime_name}, timeout=1.0)
            except (OSError, RuntimeError, ValueError):
                # The daemon lease remains the fallback if IPC is unavailable.
                pass
        self.macro_owned_names.clear()
        self.macro_stopping_names.clear()

def _safe_stop(session_id: str) -> None:
    try:
        ipc.request("stop_input_test", {"session_id": session_id}, request_id=f"stop-{session_id}")
    except Exception:
        pass


def _safe_stop_remapping(device_id: str) -> None:
    try:
        ipc.request("stop_input_remapping", {"device_id": device_id}, timeout=0.4)
    except Exception:
        pass


class PeriphXApplication(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID)

    def do_startup(self):
        Adw.Application.do_startup(self)
        load_theme_css()

    def do_activate(self):
        win = self.props.active_window or PeriphXWindow(self)
        win.present()


def main() -> int:
    return PeriphXApplication().run()
