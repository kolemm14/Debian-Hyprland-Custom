"""GTK4/libadwaita application for MPVpaper Engine."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sys
import threading
import time
from copy import deepcopy
from pathlib import Path
from urllib.parse import urlsplit

import gi

gi.require_version("Adw", "1")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, GObject, Gtk

from .cache import CacheManager
from .gui_backend import GuiBackend
from .gui_scrolling import allow_page_scroll, scrolled_window
from .config import HUD_DEFAULTS
from . import dependency_advisor
from .hud import HUD_MODELS
from .hud_scene import draw as draw_hud
from .hud_positioning import Rect
from .metadata import MEDIA_EXTENSIONS
from .hud_editor_geometry import (
    canvas_from_normalized, canvas_transform, normalized_from_canvas,
)
from .models import Wallpaper
from .profiles import recommended_gui_workers
from .recommendations import Recommendation
from .youtube_provider import YouTubeProvider, is_youtube_url
from .i18n import LANGUAGES, set_language, tr
from mpvpaper_download import VIDEO_EXTENSIONS


WebKit = None


def _load_webkit():
    gi.require_version("WebKit", "6.0")
    from gi.repository import WebKit as webkit

    return webkit


APP_ID = "io.github.kebemouhamet08.MPVpaperEngine.V2"
DOWNLOAD_PROFILES = (
    ("Auto · matériel détecté", 0, ("avc1",)),
    ("Eco · 720p · H.264 préféré", 720, ("avc1",)),
    ("Balanced · 720p · H.264 préféré", 720, ("avc1",)),
    ("Performance · 1080p", 1080, ("avc1",)),
    ("Ultra · 4K · AV1 / HEVC préférés", 2160, ("av01", "hev1", "hvc1", "avc1")),
)
DISCOVER_SOURCES = (
    ("WallpaperCave · Anime / Manga", "https://wallpapercave.com/categories/anime-manga"),
    ("WallpaperFlare · Personnes", "https://www.wallpaperflare.com/search?wallpaper=real+people"),
    ("TeshiiSan · YouTube", "https://www.youtube.com/@TeshiiSan"),
    ("Alpha Coders", "https://wall.alphacoders.com/"),
    ("Wallpaper MOB", "https://fr.wallpaper.mob.org/pc/"),
    ("HDQwalls", "https://hdqwalls.com/"),
    ("MotionBGS", "https://motionbgs.com/"),
    ("MoeWalls", "https://moewalls.com/"),
    ("Steam Workshop", "https://steamcommunity.com/app/431960/workshop/"),
)
AD_DOMAINS = (
    "doubleclick.net", "googlesyndication.com", "googleadservices.com",
    "adservice.google.com", "amazon-adsystem.com", "adnxs.com", "criteo.com",
    "criteo.net", "taboola.com", "outbrain.com", "popads.net", "popcash.net",
    "propellerads.com", "exoclick.com", "juicyads.com", "trafficjunky.net",
)
ADBLOCK_CSS = """
  .adsbygoogle, .advertisement, .ad-container, .ad-wrapper, [data-ad-slot],
  [id^="google_ads"], [id^="div-gpt-ad"], iframe[src*="doubleclick.net"],
  iframe[src*="googlesyndication.com"], [class*="popup-ad"] {
    display: none !important; visibility: hidden !important;
  }
"""
PAGES = (
    ("library", "Bibliothèque", "folder-pictures-symbolic"),
    ("live", "Live · vidéos", "video-x-generic-symbolic"),
    ("images", "Images", "image-x-generic-symbolic"),
    ("scenes", "Scènes · moteur externe", "applications-graphics-symbolic"),
    ("discover", "Découvrir", "system-search-symbolic"),
    ("youtube", "YouTube", "media-playback-start-symbolic"),
    ("favorites", "Favoris", "emblem-favorite-symbolic"),
    ("playlists", "Playlists", "view-list-symbolic"),
    ("recent", "Récents", "document-open-recent-symbolic"),
    ("trash", "Corbeille", "user-trash-symbolic"),
    ("monitors", "Écrans", "video-display-symbolic"),
    ("settings", "Réglages", "preferences-system-symbolic"),
    ("hud-editor", "Desktop HUD Editor", "view-fullscreen-symbolic"),
)

STYLE = """
window.engine-window { background: #101116; color: #f5f6f8; }
window.engine-window navigation-split-view,
window.engine-window .sidebar-pane { background: #14161c; }
window.engine-window headerbar { background: #17191f; color: #f5f6f8; box-shadow: none; }
window.engine-window label { color: #f5f6f8; }
window.engine-window .dim-label { color: #aeb3bf; }
window.engine-window entry,
window.engine-window searchentry,
window.engine-window dropdown { background: #252831; color: #f5f6f8; }
.app-sidebar { background: #14161c; border-right: 1px solid #2b2f39; padding: 12px 8px; }
.navigation-sidebar { background: transparent; }
.navigation-sidebar row { margin: 3px 2px; padding: 2px; border-radius: 8px; }
.navigation-sidebar row:hover { background: #20232b; }
.navigation-sidebar row:selected { background: #34232b; }
.navigation-sidebar row:selected image { color: #ff5b80; }
.page-title { font-weight: 800; }
.library-count { padding: 5px 10px; border-radius: 99px; background: #20232b; }
.wallpaper-grid { background: transparent; }
.wallpaper-card-child { padding: 0; border-radius: 9px; }
.wallpaper-card {
  padding: 8px; border-radius: 9px; background: #1b1e25;
  border: 1px solid #30343e;
}
.wallpaper-card:hover { background: #242832; border-color: #e23864; }
.recommendation-card { padding: 9px; border-radius: 9px; background: #1b1e25;
  border: 1px solid #30343e; }
.recommendation-card:hover { border-color: #ff5277; }
.discover-toolbar { padding: 8px; border-radius: 9px; background: #1b1e25; }
.source-picker { padding: 5px; border-radius: 9px; background: #17191f; }
.ai-badge { padding: 5px 9px; border-radius: 99px; background: #3b202a; color: #ff7896; }
.wallpaper-thumbnail { background: #090a0d; border-radius: 6px; }
.card-details { font-size: 0.88em; }
.inspector-pane { background: #17191f; border-left: 1px solid #30343e; }
.inspector-preview { background: #090a0d; border-radius: 8px; border: 1px solid #30343e; }
.inspector-section { padding: 10px; border-radius: 8px; background: #1d2027; }
button.suggested-action { background: #ff5277; color: #19080d; font-weight: 700; }
button.suggested-action:hover { background: #ff6f8e; }
button { border-radius: 7px; transition: background-color 180ms ease, color 180ms ease; }
button.success-download { background: #35c98a; color: #071c13; font-weight: 800; }
button.success-like { background: #ff5277; color: #240811; font-weight: 800; }
scale highlight { background: #ff5277; }
.engine-scroll > scrollbar.vertical slider { min-width: 10px; min-height: 36px; }
.download-progress { min-height: 20px; }
.download-progress trough { min-height: 12px; border-radius: 8px; }
.download-progress progress { min-height: 12px; border-radius: 8px; background: #ff5277; }
switch:checked { background: #ff5277; }
"""


class AsyncTasks:
    def __init__(self, workers=None):
        workers = recommended_gui_workers() if workers is None else workers
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="mpvpaper-gui")

    def run(self, operation, success, failure):
        future = self.pool.submit(operation)

        def completed(done):
            try:
                result = done.result()
            except Exception as error:  # UI boundary: show the useful message.
                GLib.idle_add(failure, error)
            else:
                GLib.idle_add(success, result)

        future.add_done_callback(completed)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


def _details(item: Wallpaper) -> str:
    resolution = f"{item.width}×{item.height}" if item.width and item.height else "résolution inconnue"
    fps = f" · {item.fps:g} FPS" if item.fps else ""
    duration = f" · {int(item.duration // 60)}:{int(item.duration % 60):02d}" if item.duration else ""
    return f"{resolution}{fps}{duration}"


def _attribution_details(item: Wallpaper) -> str:
    creator = item.creator or "Inconnu"
    likes = (
        f"{item.like_count:,}".replace(",", " ")
        if item.like_count is not None else "Inconnu"
    )
    source = item.source_url or (
        "Fichier local" if item.source == "local" else item.source
    )
    added = item.date_added.strftime("%Y-%m-%d")
    return (
        f"Créateur : {creator}\n"
        f"J’aime à l’import : {likes}\n"
        f"Licence / autorisation : {item.license or 'Inconnue'}\n"
        f"Source : {source}\n"
        f"Ajouté : {added}"
    )


def _set_scaled_picture(picture: Gtk.Picture, path: Path, width: int = 320, height: int = 180) -> None:
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(str(path), width, height, True)
        if pixbuf is not None:
            picture.set_paintable(Gdk.Texture.new_for_pixbuf(pixbuf))
            return
    except Exception:
        pass
    picture.set_filename(str(path))


class WallpaperCard(Gtk.FlowBoxChild):
    def __init__(self, item: Wallpaper, selected, activated, context):
        super().__init__()
        self.item = item
        self.set_size_request(220, -1)
        self.set_hexpand(True)
        self.set_halign(Gtk.Align.FILL)
        self.set_valign(Gtk.Align.START)
        self.add_css_class("wallpaper-card-child")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7,
                      hexpand=True, css_classes=["wallpaper-card"])
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True,
                              hexpand=True, vexpand=True)
        preview = item.thumbnail_path if item.thumbnail_path and item.thumbnail_path.is_file() else (
            item.path if item.media_type.value == "image" else None
        )
        if preview:
            _set_scaled_picture(picture, preview, 320, 180)
        picture.add_css_class("wallpaper-thumbnail")
        frame = Gtk.AspectFrame(ratio=16 / 9, obey_child=False,
                                hexpand=True, child=picture)
        frame.set_size_request(210, 118)
        frame.add_css_class("wallpaper-frame")
        box.append(frame)
        title = ("★ " if item.favorite else "") + item.title
        box.append(Gtk.Label(label=title, xalign=0, ellipsize=3, max_width_chars=28,
                             css_classes=["heading"]))
        box.append(Gtk.Label(label=_details(item), xalign=0, ellipsize=3,
                             css_classes=["dim-label", "card-details"]))
        self.set_child(box)
        click = Gtk.GestureClick(button=0)
        click.connect("pressed", self._pressed, selected, activated, context)
        self.add_controller(click)

    def _pressed(self, gesture, count, x, y, selected, activated, context):
        button = gesture.get_current_button()
        if button == 3:
            context(self, x, y)
        elif count == 2:
            activated(self.item)
        else:
            selected(self.item)


class RecommendationCard(Gtk.FlowBoxChild):
    def __init__(self, item: Recommendation, opened, feedback, downloaded):
        super().__init__()
        self.set_size_request(235, -1)
        self.set_hexpand(True)
        self.set_halign(Gtk.Align.FILL)
        self.set_valign(Gtk.Align.START)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7,
                      hexpand=True, css_classes=["recommendation-card"])
        picture = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True,
                              hexpand=True, vexpand=True,
                              css_classes=["wallpaper-thumbnail"])
        self.picture = picture
        self.item = item
        if item.thumbnail.is_file():
            _set_scaled_picture(picture, item.thumbnail, 320, 180)
        frame = Gtk.AspectFrame(ratio=16 / 9, obey_child=False, child=picture,
                                hexpand=True)
        frame.set_size_request(220, 124)
        box.append(frame)
        box.append(Gtk.Label(label=item.title, xalign=0, ellipsize=3,
                             max_width_chars=34, css_classes=["heading"]))
        tags = " · ".join(item.tags[:4]) or "sans catégorie"
        box.append(Gtk.Label(
            label=tr(f"{item.source}  •  {item.rating:.1f}/5\n{tags}"), xalign=0,
            ellipsize=3, max_width_chars=38,
            css_classes=["dim-label", "card-details"],
        ))
        actions = Gtk.Box(spacing=6, homogeneous=True)
        open_button = Gtk.Button(label=tr("Voir"), hexpand=True,
                                 css_classes=["suggested-action"])
        open_button.connect("clicked", lambda _button: opened(item.uri))
        download = Gtk.Button(label=tr("↓ Télécharger"),
                              tooltip_text=tr("Ajouter à la bibliothèque"))
        download.connect("clicked", lambda button: downloaded(item, button))
        dislike = Gtk.Button(label=tr("Moins"),
                             tooltip_text=tr("Moins de fonds comme celui-ci"))
        dislike.connect("clicked", lambda button: feedback(item.uri, -1, button))
        like = Gtk.Button(label=tr("♥ Aimer"),
                          tooltip_text=tr("Aimer et adapter les suggestions"))
        like.connect("clicked", lambda button: feedback(item.uri, 1, button))
        actions.append(open_button)
        actions.append(download)
        actions.append(dislike)
        actions.append(like)
        box.append(actions)
        self.set_child(box)


class EngineWindow(Adw.ApplicationWindow):
    def __init__(self, app, backend=None):
        super().__init__(application=app, title=tr("MPVpaper Engine"))
        self.backend = backend or GuiBackend()
        self.language = self.backend.config.ui.get("language", "system")
        if not isinstance(self.language, str) or self.language not in LANGUAGES:
            self.language = "system"
        set_language(self.language)
        self.tasks = AsyncTasks()
        self.download_tasks = AsyncTasks(workers=1)
        self.commands = AsyncTasks(workers=1)
        self.download_in_progress = False
        self.download_progress_bars = []
        self.download_cancel_buttons = []
        self._library_generation = 0
        self._wallpaper_render_generation = 0
        self._download_cancel_event = threading.Event()
        self._download_cancel_callback = None
        self._download_is_determinate = False
        self._download_progress_source = 0
        self._download_progress_last = (0, time.monotonic())
        self.youtube_provider = YouTubeProvider()
        self.youtube_info = None
        self._youtube_lookup_generation = 0
        self._youtube_lookup_value = None
        self.youtube_destination = Path(self.backend.downloader.library_dir).expanduser()
        self.selected: Wallpaper | None = None
        self.cards: list[WallpaperCard] = []
        self.thumbnail_requests: set[int] = set()
        self.last_failed_download = None
        self._adblock_ready = False
        self._pending_browser_uri: str | None = None
        self._suspended_browser_uri: str | None = None
        self._syncing_source_picker = False
        self._steam_wait_token = None
        self._steam_wait_timer = 0
        self.discover_sources = DISCOVER_SOURCES
        self.output_names = ["*"]
        self.set_default_size(1280, 760)
        self.set_size_request(560, 440)
        self.add_css_class("engine-window")
        self._dynamic_theme_provider = None
        self._dependency_prompt_shown = False
        self.connect("close-request", self._close)
        self._build()
        self._apply_dynamic_theme_css()
        self.reload(scan=True)
        self.refresh_outputs()

    @staticmethod
    def _button_busy(button, text):
        content = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        spinner = Gtk.Spinner(spinning=True)
        content.append(spinner)
        content.append(Gtk.Label(label=text))
        button.set_child(content)
        button.set_sensitive(False)

    @staticmethod
    def _restore_label(button, text):
        button.set_child(None)
        button.set_label(text)
        button.set_sensitive(True)

    def _success_animation(self, button, text, css_class, restore, after=None):
        button.set_child(None)
        button.set_label(text)
        button.set_sensitive(True)
        button.add_css_class(css_class)
        state = {"step": 0}

        def pulse():
            state["step"] += 1
            if state["step"] >= 6:
                button.remove_css_class(css_class)
                restore()
                if after is not None:
                    after()
                return False
            if state["step"] % 2:
                button.remove_css_class(css_class)
            else:
                button.add_css_class(css_class)
            return True

        GLib.timeout_add(180, pulse)

    def _build(self):
        self.pages = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        self.library_flow = self._grid_page("library", "Votre bibliothèque")
        self.type_flows = {
            name: self._grid_page(name, title)
            for name, _kind, title in (("live", "video", "Live · fonds vidéo"),
                                       ("images", "image", "Images"),
                                       ("scenes", "scene", "Scènes · linux-wallpaperengine requis"))
        }
        self.favorite_flow = self._grid_page("favorites", "Vos favoris")
        self.pages.add_named(self._discover_page(), "discover")
        self.pages.add_named(self._youtube_page(), "youtube")
        self.pages.add_named(self._playlists_page(), "playlists")
        self.pages.add_named(self._recent_page(), "recent")
        self.pages.add_named(self._trash_page(), "trash")
        self.pages.add_named(self._monitors_page(), "monitors")
        self.pages.add_named(self._settings_page(), "settings")
        self.pages.add_named(self._hud_editor_page(), "hud-editor")

        content_toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(True)
        self.sidebar_toggle = Gtk.ToggleButton(
            icon_name="sidebar-show-left-symbolic",
            active=True,
            tooltip_text=tr("Afficher ou masquer la navigation"),
        )
        header.pack_start(self.sidebar_toggle)
        self.search = Gtk.SearchEntry(placeholder_text=tr("Rechercher"), hexpand=True)
        self.search.set_size_request(180, -1)
        self.search.connect("search-changed", lambda _entry: self.reload(scan=False))
        self.media_filter = Gtk.DropDown.new_from_strings(
            [tr("Tous les médias"), tr("Live · vidéos"), tr("Images"), tr("Scènes"), tr("Projets Web")]
        )
        self.media_filter.set_tooltip_text(tr("Filtrer les types de fonds et projets"))
        self.media_filter.connect("notify::selected", lambda *_args: self.reload(scan=False))
        self.inspector_toggle = Gtk.ToggleButton(
            icon_name="sidebar-show-right-symbolic",
            active=True,
            tooltip_text=tr("Afficher ou masquer l’inspecteur"),
        )
        header.pack_end(self.inspector_toggle)
        refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=tr("Actualiser"))
        refresh.connect("clicked", lambda _button: self.reload(scan=True))
        header.pack_end(refresh)
        content_toolbar.add_top_bar(header)

        self.page_filter_bar = Gtk.Box(
            spacing=8, margin_start=12, margin_end=12, margin_top=6, margin_bottom=2,
        )
        self.page_filter_bar.append(self.search)
        self.page_filter_bar.append(self.media_filter)
        content_toolbar.add_top_bar(self.page_filter_bar)

        status_strip = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=4, margin_bottom=4)
        status_strip.add_css_class("engine-status-strip")
        self.applied_summary = Gtk.Label(
            label=tr("Actif : aucun fond détecté"),
            xalign=0, ellipsize=3, hexpand=True, css_classes=["caption", "dim-label"],
        )
        self.download_summary = Gtk.Label(
            label=tr(f"Dossier : {Path(self.backend.downloader.library_dir).expanduser()}"),
            xalign=1, ellipsize=3, css_classes=["caption", "dim-label"],
        )
        status_strip.append(self.applied_summary)
        status_strip.append(self.download_summary)
        content_toolbar.add_top_bar(status_strip)
        content_toolbar.set_content(self.pages)

        overlay = Adw.OverlaySplitView()
        overlay.set_content(content_toolbar)
        overlay.set_sidebar(self._inspector())
        overlay.set_sidebar_position(Gtk.PackType.END)
        overlay.set_min_sidebar_width(280)
        overlay.set_max_sidebar_width(390)
        overlay.set_show_sidebar(True)
        self.inspector_split = overlay
        self.inspector_toggle.bind_property(
            "active", overlay, "show-sidebar",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )

        sidebar_page = Adw.NavigationPage(title=tr("Navigation"), child=self._sidebar())
        content_page = Adw.NavigationPage(title=tr("Bibliothèque"), child=overlay)
        split = Adw.NavigationSplitView(sidebar=sidebar_page, content=content_page)
        split.set_min_sidebar_width(185)
        split.set_max_sidebar_width(240)
        split.set_show_content(True)
        self.navigation_split = split
        self.sidebar_toggle.connect(
            "toggled",
            lambda btn: split.set_collapsed(not btn.get_active()),
        )

        bp_inspector = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 1120sp"))
        bp_inspector.add_setter(overlay, "collapsed", True)
        self.add_breakpoint(bp_inspector)

        bp_nav = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 780sp"))
        bp_nav.add_setter(split, "collapsed", True)
        self.add_breakpoint(bp_nav)

        self.set_content(split)

    def _sidebar(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.add_css_class("app-sidebar")
        # The supplied artwork includes an outer square margin. Crop that
        # margin in the widget and clip the artwork to its rounded tile.
        logo = Gtk.Box()
        logo.set_size_request(64, 64)
        logo.set_halign(Gtk.Align.START)
        logo.set_valign(Gtk.Align.START)
        logo.set_margin_start(8)
        logo.set_tooltip_text(tr("MPVpaper Engine"))
        logo.add_css_class("engine-brand-icon")
        icon_file = Path(__file__).resolve().parents[1] / "icons/mpvpaper-engine.png"
        if not icon_file.is_file():
            icon_file = Path.home() / ".local/share/icons/mpvpaper-engine.png"
        if icon_file.is_file():
            icon_style = Gtk.CssProvider()
            icon_style.load_from_string(
                '.engine-brand-icon { min-width: 64px; min-height: 64px; '
                'border-radius: 12px; border: none; box-shadow: none; '
                'background-color: transparent; background-image: url("'
                + icon_file.as_uri() + '"); background-size: 125% 125%; '
                'background-position: center; background-repeat: no-repeat; }'
            )
            logo.get_style_context().add_provider(
                icon_style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )
        box.append(logo)
        title = Gtk.Label(label=tr("MPVpaper Engine"), xalign=0, margin_start=8,
                          css_classes=["title-2"])
        box.append(title)
        navigation = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE,
                                 css_classes=["navigation-sidebar"])
        self.navigation = navigation
        for name, label, icon in PAGES:
            label = tr(label)
            row = Adw.ActionRow(title=label, activatable=True)
            row.page_name = name
            row.add_prefix(Gtk.Image(icon_name=icon))
            navigation.append(row)
            if name == "library":
                navigation.select_row(row)
        navigation.connect("row-selected", self._page_selected)
        box.append(navigation)
        return box

    def _grid_page(self, name, title):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                        margin_top=22, margin_bottom=22, margin_start=24, margin_end=24)
        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        heading.append(Gtk.Label(label=title, xalign=0, hexpand=True,
                                 css_classes=["title-1", "page-title"]))
        count = Gtk.Label(label="", css_classes=["dim-label", "library-count"])
        heading.append(count)
        outer.append(heading)
        if name == "library":
            self.library_count = count
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
                           column_spacing=14, row_spacing=16, min_children_per_line=2,
                           max_children_per_line=3, valign=Gtk.Align.START,
                           halign=Gtk.Align.FILL, hexpand=True)
        flow.add_css_class("wallpaper-grid")
        scroll = scrolled_window(vexpand=True, hexpand=True, child=flow,
                                    hscrollbar_policy=Gtk.PolicyType.NEVER,
                                    vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        outer.append(scroll)
        self.pages.add_named(outer, name)
        return flow

    def _discover_page(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                        margin_top=16, margin_bottom=16,
                        margin_start=18, margin_end=18)
        heading = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        heading.set_halign(Gtk.Align.END)
        self.discover_stack = Gtk.Stack(
            transition_type=Gtk.StackTransitionType.CROSSFADE,
            vexpand=True, hexpand=True,
        )
        switcher = Gtk.StackSwitcher(stack=self.discover_stack)
        heading.append(switcher)
        outer.append(heading)
        self._browser_placeholder = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=10,
            halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
        )
        self._browser_placeholder_status = Gtk.Label(
            label=tr("Le navigateur démarre uniquement à la demande."),
            css_classes=["dim-label"],
            wrap=True,
        )
        self._browser_placeholder.append(self._browser_placeholder_status)
        open_browser = Gtk.Button(
            label=tr("Ouvrir le navigateur intégré"),
            css_classes=["suggested-action"],
        )
        open_browser.connect("clicked", lambda *_: self._initialize_browser())
        self._browser_placeholder.append(open_browser)
        self.discover_stack.add_titled(self._browser_placeholder, "browser", "Navigateur intégré")
        self._browser_initialized = False
        self.discover_stack.add_titled(
            self._suggestions_page(), "suggestions", "Pour vous"
        )
        # Keep WebKit and its renderer processes out of the normal browsing-free
        # path. The browser is initialized only after an explicit tab selection.
        self.discover_stack.set_visible_child_name("suggestions")
        self.discover_stack.connect("notify::visible-child-name", self._discover_tab_changed)
        outer.append(self.discover_stack)
        return outer

    def _youtube_page(self):
        page = self._empty_page(
            tr("YouTube"),
            tr("Consultez les informations publiques, puis importez un fichier fourni "
            "par le créateur ou par une source autorisée. Engine ne télécharge pas "
            "les flux YouTube."),
        )
        self.youtube_url = Gtk.Entry(
            placeholder_text=tr("https://www.youtube.com/watch?v=…"),
            hexpand=True,
        )
        self.youtube_url.connect("changed", self._youtube_url_changed)
        self.youtube_url.connect("activate", lambda *_args: self._youtube_lookup())
        lookup_row = Gtk.Box(spacing=8)
        lookup_row.append(self.youtube_url)
        lookup = Gtk.Button(label=tr("Afficher les informations"))
        lookup.connect("clicked", lambda *_args: self._youtube_lookup())
        lookup_row.append(lookup)
        page.append(self._settings_row(tr("URL YouTube"), lookup_row))

        self.youtube_thumbnail = Gtk.Picture(
            content_fit=Gtk.ContentFit.CONTAIN,
            can_shrink=True,
            height_request=190,
            css_classes=["inspector-preview"],
        )
        page.append(self.youtube_thumbnail)
        self.youtube_title = Gtk.Label(
            label=tr("Titre : Inconnu"), xalign=0, wrap=True,
            css_classes=["heading"],
        )
        self.youtube_channel = Gtk.Label(
            label=tr("Chaîne : Inconnue"), xalign=0, wrap=True,
            css_classes=["dim-label"],
        )
        self.youtube_duration = Gtk.Label(
            label=tr("Durée : indisponible via les métadonnées officielles"),
            xalign=0, wrap=True, css_classes=["dim-label"],
        )
        page.append(self.youtube_title)
        page.append(self.youtube_channel)
        page.append(self.youtube_duration)

        source = Gtk.Box(spacing=8)
        self.youtube_open_button = Gtk.Button(label=tr("Ouvrir sur YouTube"))
        self.youtube_open_button.set_sensitive(False)
        self.youtube_open_button.connect("clicked", self._youtube_open)
        source.append(self.youtube_open_button)
        page.append(source)

        self.youtube_media_url = Gtk.Entry(
            placeholder_text=tr("Lien HTTPS direct du fichier vidéo fourni par le créateur"),
            hexpand=True,
        )
        self.youtube_media_url.connect(
            "changed", lambda *_args: self._youtube_update_actions()
        )
        page.append(self._settings_row(
            tr("Fichier autorisé (facultatif)"), self.youtube_media_url
        ))
        self.youtube_license = Gtk.Entry(
            placeholder_text=tr("Licence ou autorisation (ex. accord du créateur)"),
            hexpand=True,
        )
        self.youtube_license.connect(
            "changed", lambda *_args: self._youtube_update_actions()
        )
        page.append(self._settings_row(tr("Licence / autorisation"), self.youtube_license))
        self.youtube_rights = Gtk.CheckButton(
            label=tr("Je confirme être autorisé à importer ce fichier et à l’utiliser.")
        )
        self.youtube_rights.connect(
            "toggled", lambda *_args: self._youtube_update_actions()
        )
        page.append(self.youtube_rights)

        destination = Gtk.Box(spacing=8)
        self.youtube_destination_label = Gtk.Label(
            label=tr(f"Dossier : {self.youtube_destination}"),
            xalign=0, wrap=True, hexpand=True, css_classes=["dim-label"],
        )
        destination.append(self.youtube_destination_label)
        choose_destination = Gtk.Button(label=tr("Choisir le dossier…"))
        choose_destination.connect("clicked", self._youtube_choose_destination)
        destination.append(choose_destination)
        page.append(destination)

        self.youtube_add_button = Gtk.Button(
            label=tr("Télécharger / Importer"),
            css_classes=["suggested-action"],
        )
        self.youtube_add_button.set_sensitive(False)
        self.youtube_add_button.connect("clicked", self._youtube_add)
        page.append(self.youtube_add_button)
        self.youtube_progress = Gtk.ProgressBar(
            show_text=True, text=tr("Téléchargement en cours…"),
            hexpand=True, visible=False, css_classes=["download-progress"],
        )
        page.append(self._download_progress_row(self.youtube_progress))
        self.youtube_status = Gtk.Label(
            label=tr("Aucun téléchargement YouTube direct n’est proposé."),
            xalign=0, wrap=True, css_classes=["dim-label"],
        )
        page.append(self.youtube_status)
        return scrolled_window(child=page, vexpand=True,
                               hscrollbar_policy=Gtk.PolicyType.NEVER)

    def _discover_tab_changed(self, stack, _property):
        if not self._browser_initialized:
            return
        if stack.get_visible_child_name() == "browser":
            self._start_browser()
        else:
            self._suspend_browser()

    def _youtube_url_changed(self, _entry):
        self._youtube_lookup_generation += 1
        self.youtube_info = None
        self._youtube_lookup_value = None
        self.youtube_media_url.set_text("")
        self.youtube_license.set_text("")
        self.youtube_rights.set_active(False)
        self.youtube_title.set_text(tr("Titre : Inconnu"))
        self.youtube_channel.set_text(tr("Chaîne : Inconnue"))
        self.youtube_duration.set_text(
            tr("Durée : indisponible via les métadonnées officielles")
        )
        self.youtube_thumbnail.set_paintable(None)
        self.youtube_open_button.set_sensitive(False)
        self._youtube_update_actions()

    def _youtube_lookup(self):
        uri = self.youtube_url.get_text().strip()
        if not uri:
            self.youtube_status.set_text(tr("Collez une URL YouTube."))
            return
        self._youtube_lookup_generation += 1
        generation = self._youtube_lookup_generation
        self._youtube_lookup_value = uri
        self.youtube_status.set_text(tr("Lecture des métadonnées publiques YouTube…"))
        self.tasks.run(
            lambda: self.youtube_provider.fetch(uri),
            lambda info: self._youtube_info_ready(generation, info),
            lambda error: self._youtube_info_failed(generation, error),
        )

    def _youtube_info_ready(self, generation, info):
        if (
            generation != self._youtube_lookup_generation
            or self.youtube_url.get_text().strip() != self._youtube_lookup_value
        ):
            return False
        self.youtube_info = info
        self.youtube_title.set_text(tr(f"Titre : {info.title or 'Inconnu'}"))
        self.youtube_channel.set_text(
            tr(f"Chaîne : {info.channel or 'Inconnue'}")
        )
        self.youtube_duration.set_text(
            tr("Durée : indisponible via les métadonnées officielles")
        )
        if info.thumbnail_data:
            try:
                self.youtube_thumbnail.set_paintable(
                    Gdk.Texture.new_from_bytes(GLib.Bytes.new(info.thumbnail_data))
                )
            except (GLib.Error, ValueError) as error:
                self.youtube_thumbnail.set_paintable(None)
                info_error = f"Miniature non affichable : {error}"
            else:
                info_error = None
        else:
            self.youtube_thumbnail.set_paintable(None)
            info_error = info.thumbnail_error
        self.youtube_open_button.set_sensitive(True)
        if info_error:
            self.youtube_status.set_text(
                tr(f"Informations chargées. {info_error}")
            )
        else:
            self.youtube_status.set_text(
                tr("Informations publiques chargées. La durée et la licence ne sont "
                "pas fournies par oEmbed.")
            )
        self._youtube_update_actions()
        return False

    def _youtube_info_failed(self, generation, error):
        if generation == self._youtube_lookup_generation:
            self.youtube_status.set_text(
                tr(f"Informations YouTube indisponibles : {error}")
            )
        return False

    def _youtube_open(self, _button):
        if self.youtube_info is None:
            return
        try:
            opened = Gio.AppInfo.launch_default_for_uri(
                self.youtube_info.url, None
            )
            if not opened:
                raise RuntimeError("Aucun navigateur n’a accepté l’adresse.")
        except (GLib.Error, RuntimeError) as error:
            self.youtube_status.set_text(
                tr(f"Impossible d’ouvrir YouTube : {error}")
            )

    def _youtube_update_actions(self):
        if not hasattr(self, "youtube_add_button"):
            return
        enabled = (
            self.youtube_info is not None
            and self.youtube_rights.get_active()
            and bool(self.youtube_license.get_text().strip())
            and not self.download_in_progress
        )
        self.youtube_add_button.set_sensitive(enabled)

    def _youtube_choose_destination(self, _button):
        chooser = Gtk.FileChooserNative(
            title=tr("Choisir le dossier de destination"),
            transient_for=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER,
            accept_label="Choisir",
            cancel_label="Annuler",
        )

        def selected(dialog, response):
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                file = dialog.get_file()
                path = file.get_path() if file is not None else None
                if not path:
                    self.youtube_status.set_text(
                        tr("Impossible d’accéder au dossier sélectionné.")
                    )
                    return
                self.youtube_destination = Path(path).expanduser().resolve()
                self.youtube_destination_label.set_text(
                    tr(f"Dossier : {self.youtube_destination}")
                )
            finally:
                dialog.destroy()

        chooser.connect("response", selected)
        chooser.show()

    def _youtube_add(self, _button):
        if self.youtube_info is None:
            self.youtube_status.set_text(
                tr("Affichez d’abord les informations de la vidéo YouTube.")
            )
            return
        if not self.youtube_rights.get_active():
            self.youtube_status.set_text(
                tr("Confirmez votre autorisation avant d’importer un fichier.")
            )
            return
        license_text = self.youtube_license.get_text().strip()
        if not license_text:
            self.youtube_status.set_text(
                tr("Indiquez la licence ou l’autorisation du créateur.")
            )
            return
        media_uri = self.youtube_media_url.get_text().strip()
        if media_uri:
            try:
                parsed = urlsplit(media_uri)
            except ValueError:
                self.youtube_status.set_text(tr("Le lien du fichier vidéo est invalide."))
                return
            suffix = Path(parsed.path).suffix.casefold()
            if (
                parsed.scheme != "https"
                or not parsed.hostname
                or parsed.username
                or parsed.password
                or is_youtube_url(media_uri)
                or suffix not in VIDEO_EXTENSIONS
            ):
                self.youtube_status.set_text(
                    tr("Le lien doit être HTTPS, pointer directement vers un fichier "
                    "vidéo fourni par le créateur et ne pas être une URL YouTube.")
                )
                return
            self._youtube_start_download(media_uri, suffix, license_text)
        else:
            self._youtube_choose_file(license_text)

    def _youtube_choose_file(self, license_text):
        chooser = Gtk.FileChooserNative(
            title=tr("Importer le fichier vidéo autorisé"),
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
            accept_label="Importer",
            cancel_label="Annuler",
        )
        video_filter = Gtk.FileFilter()
        video_filter.set_name("Fichiers vidéo pris en charge")
        for suffix in sorted(VIDEO_EXTENSIONS):
            video_filter.add_pattern(f"*{suffix}")
            video_filter.add_pattern(f"*{suffix.upper()}")
        chooser.add_filter(video_filter)

        def selected(dialog, response):
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                file = dialog.get_file()
                path = file.get_path() if file is not None else None
                if not path:
                    self.youtube_status.set_text(
                        tr("Impossible d’accéder au fichier sélectionné localement.")
                    )
                    return
                self.youtube_add_button.set_sensitive(False)
                self.youtube_status.set_text(
                    tr("Import du fichier vidéo autorisé dans la bibliothèque…")
                )

                def imported(item):
                    self.youtube_status.set_text(
                        tr(f"Importé : {item.path.name} · licence : "
                        f"{item.license or 'Inconnue'}")
                    )
                    self.select(item)
                    self._youtube_update_actions()
                    return False

                def failed(error):
                    self.youtube_status.set_text(tr(f"Import impossible : {error}"))
                    self._youtube_update_actions()
                    return False

                info = self.youtube_info
                self.tasks.run(
                    lambda: self.backend.import_discovery_file(
                        path, source_url=info.url, source="youtube",
                        title=info.title, creator=info.channel,
                        license=license_text,
                    ),
                    imported,
                    failed,
                )
            finally:
                dialog.destroy()

        chooser.connect("response", selected)
        chooser.show()

    def _youtube_start_download(self, uri, suffix, license_text):
        if self.download_in_progress:
            self.youtube_status.set_text(
                tr("Un seul téléchargement à la fois ; attendez la tâche en cours.")
            )
            return
        info = self.youtube_info
        self.download_in_progress = True
        self._begin_download_progress()
        self.youtube_add_button.set_sensitive(False)
        self.youtube_status.set_text(
            tr("Téléchargement du fichier direct fourni par le créateur…")
        )

        def operation():
            outcome = self.backend.download_discovery_page(
                uri, info.title, 0, source="youtube",
                source_url=info.url, creator=info.channel,
                license=license_text, media_suffix_hint=suffix,
                destination_dir=self.youtube_destination,
                cancel_event=self._download_cancel_event,
                progress_callback=lambda downloaded, total: GLib.idle_add(
                    self._set_download_bytes, downloaded, total
                ),
                phase_callback=lambda phase: GLib.idle_add(
                    self._set_download_phase, phase
                ),
                cancel_callback=self._set_download_cancel_callback,
            )
            item = (
                self.backend.library.get_by_path(outcome.path)
                if outcome.path is not None else None
            )
            return outcome, item

        self.download_tasks.run(
            operation, self._youtube_download_finished,
            self._youtube_download_failed,
        )

    def _youtube_download_finished(self, result):
        self.download_in_progress = False
        self._end_download_progress()
        outcome, item = result
        if outcome.path is None:
            if outcome.source == "cancelled":
                self.youtube_status.set_text(
                    tr("Téléchargement annulé. Relancez-le pour reprendre si la source "
                    "autorise la reprise HTTP.")
                )
            else:
                self.youtube_status.set_text(
                    tr(f"Téléchargement impossible : {outcome.message}")
                )
        elif item is None:
            self.youtube_status.set_text(
                tr("Fichier reçu, mais il n’a pas pu être retrouvé dans la bibliothèque.")
            )
        else:
            self.youtube_status.set_text(
                tr(f"Importé : {item.path.name} · licence : "
                f"{item.license or 'Inconnue'}")
            )
            self.select(item)
        self._youtube_update_actions()
        return False

    def _youtube_download_failed(self, error):
        self.download_in_progress = False
        self._end_download_progress()
        self.youtube_status.set_text(tr(f"Téléchargement impossible : {error}"))
        self._youtube_update_actions()
        return False

    def _suspend_browser(self):
        if not self._browser_initialized:
            return
        uri = self.discover_web.get_uri() or ""
        if uri and uri != "about:blank":
            self._suspended_browser_uri = uri
            self.discover_web.stop_loading()
            self.discover_web.load_uri("about:blank")

    def _initialize_browser(self):
        global WebKit
        if self._browser_initialized:
            return
        if WebKit is None:
            try:
                WebKit = _load_webkit()
            except (ImportError, ValueError) as error:
                self._browser_placeholder_status.set_text(
                    tr(f"Navigateur indisponible (WebKitGTK 6.0) : {error}")
                )
                return
        self.discover_stack.remove(self._browser_placeholder)
        self.discover_stack.add_titled(self._browser_page(), "browser", "Navigateur intégré")
        self._browser_initialized = True
        self.discover_stack.set_visible_child_name("browser")
        self._compile_adblock_filter()
        if not self._adblock_ready:
            self.browser_status.set_text(tr("Préparation du navigateur intégré…"))
        else:
            self._start_browser()

    def _browser_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6,
                          css_classes=["discover-toolbar"])
        for icon, label, callback in (
            ("go-previous-symbolic", "Retour", lambda *_: self.discover_web.go_back()),
            ("go-next-symbolic", "Avancer", lambda *_: self.discover_web.go_forward()),
            ("view-refresh-symbolic", "Actualiser", lambda *_: self.discover_web.reload()),
        ):
            button = Gtk.Button(icon_name=icon, tooltip_text=label)
            button.connect("clicked", callback)
            toolbar.append(button)
        self.discover_source_picker = Gtk.DropDown.new_from_strings(
            [tr("Choisir une source…"), *[label for label, _uri in DISCOVER_SOURCES]]
        )
        self.discover_source_picker.set_tooltip_text(tr("Ouvrir une source dans le navigateur intégré"))
        self.discover_source_picker.connect("notify::selected", self._browser_source_changed)
        self.discover_source_picker.set_hexpand(True)
        toolbar.append(self.discover_source_picker)
        box.append(toolbar)
        actions = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
            column_spacing=6, row_spacing=6, min_children_per_line=1,
            max_children_per_line=4, css_classes=["discover-toolbar"],
        )
        self.download_quality = Gtk.DropDown.new_from_strings(
            [label for label, _height, _codecs in DOWNLOAD_PROFILES]
        )
        self.download_quality.set_tooltip_text(tr("Profil de téléchargement : résolution maximale et codecs préférés"))
        self.download_quality.connect("notify::selected", self._download_profile_changed)
        self.download_quality.set_size_request(220, -1)
        actions.append(self.download_quality)
        self.adblock_button = Gtk.ToggleButton(label=tr("Bloquer les pubs"), active=True)
        self.adblock_button.set_tooltip_text(tr("Filtrer les domaines publicitaires dans le navigateur intégré"))
        self.adblock_button.connect("toggled", self._adblock_toggled)
        actions.append(self.adblock_button)
        self.browser_external_button = Gtk.Button(
            label=tr("Ouvrir dans Firefox"),
            tooltip_text=tr("Utiliser Firefox si le site bloque le navigateur intégré (Cloudflare, connexion, vérification)."),
        )
        self.browser_external_button.connect("clicked", self._open_in_firefox)
        actions.append(self.browser_external_button)
        self.browser_like_button = Gtk.Button(label="♥", tooltip_text=tr("Ajouter cette page à Pour vous"))
        self.browser_like_button.connect("clicked", self._like_current_page)
        actions.append(self.browser_like_button)
        self.download_button = Gtk.Button(label=tr("Télécharger dans la bibliothèque"))
        self.download_button.connect("clicked", self._download_current_page)
        actions.append(self.download_button)
        self.browser_import_button = Gtk.Button(
            label=tr("Importer un fichier"), visible=False,
            tooltip_text=tr("Importer dans la bibliothèque un média téléchargé dans Firefox."),
        )
        self.browser_import_button.connect("clicked", self._import_browser_file)
        actions.append(self.browser_import_button)
        self.steam_open_button = Gtk.Button(label=tr("Ouvrir dans Steam"), visible=False)
        self.steam_open_button.connect("clicked", self._open_steam_local)
        actions.append(self.steam_open_button)
        self.browser_firefox_retry = Gtk.Button(label=tr("Réessayer avec Firefox"), visible=False)
        self.browser_firefox_retry.connect("clicked", self._retry_download_with_firefox)
        actions.append(self.browser_firefox_retry)
        box.append(actions)
        self.discover_address = Gtk.Entry(placeholder_text=tr("Adresse du site ou recherche Web…"), hexpand=True)
        self.discover_address.connect("activate", self._browser_address_activated)
        box.append(self.discover_address)
        self.discover_web = WebKit.WebView(
            vexpand=True, hexpand=True
        )
        self.discover_web.connect("load-changed", self._browser_load_changed)
        self.discover_web.connect("load-failed", self._browser_load_failed)
        self.discover_web.connect("decide-policy", self._browser_decide_policy)
        self.discover_web.connect("notify::uri", self._browser_uri_changed)
        try:
            session = self.discover_web.get_network_session()
            if session is not None:
                session.connect("download-started", self._on_webkit_download_started)
        except Exception:
            pass
        self.web_content = self.discover_web.get_user_content_manager()
        box.append(self.discover_web)
        self.browser_download_progress = Gtk.ProgressBar(
            show_text=True, text=tr("Téléchargement en cours…"), hexpand=True,
            visible=False, css_classes=["download-progress"],
        )
        self.download_progress_bars.append(self.browser_download_progress)
        box.append(self._download_progress_row(self.browser_download_progress))
        self.browser_status = Gtk.Label(
            label=tr("Navigateur intégré prêt à explorer les sources compatibles."),
            xalign=0, ellipsize=3, hexpand=True, css_classes=["dim-label"],
        )
        box.append(self.browser_status)
        return box

    def _suggestions_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        description = Gtk.Box(spacing=10)
        description.append(Gtk.Label(label=tr("Mes goûts locaux"), css_classes=["ai-badge"]))
        description.append(Gtk.Label(
            label=tr("Classe les fonds selon vos préférences locales et les sources activées."),
            xalign=0, wrap=True, hexpand=True, css_classes=["dim-label"],
        ))
        box.append(description)
        controls = Gtk.Box(spacing=10, css_classes=["discover-toolbar"])
        controls.append(Gtk.Label(label=tr("Nombre"), css_classes=["heading"]))
        adjustment = Gtk.Adjustment(value=16, lower=4, upper=60,
                                    step_increment=1, page_increment=4)
        self.suggestion_count = allow_page_scroll(Gtk.SpinButton(adjustment=adjustment, numeric=True))
        self.suggestion_count.set_width_chars(3)
        controls.append(self.suggestion_count)
        controls.append(Gtk.Label(label=tr("Qualité"), css_classes=["heading"]))
        self.suggestion_download_quality = Gtk.DropDown.new_from_strings(
            [label for label, _height, _codecs in DOWNLOAD_PROFILES]
        )
        self.suggestion_download_quality.set_tooltip_text(
            tr("Qualité utilisée par les boutons Télécharger")
        )
        controls.append(self.suggestion_download_quality)
        refresh = Gtk.Button(label=tr("Mettre à jour"), icon_name="view-refresh-symbolic",
                             css_classes=["suggested-action"])
        refresh.connect("clicked", self._save_and_load_recommendations)
        controls.append(refresh)
        self.suggestion_status = Gtk.Label(label="", xalign=0, hexpand=True,
                                           ellipsize=3, css_classes=["dim-label"])
        controls.append(self.suggestion_status)
        self.suggestion_firefox_retry = Gtk.Button(
            label=tr("Réessayer avec Firefox"), visible=False,
            tooltip_text=tr("Utiliser temporairement la session Firefox"),
        )
        self.suggestion_firefox_retry.connect(
            "clicked", self._retry_download_with_firefox
        )
        controls.append(self.suggestion_firefox_retry)
        box.append(controls)
        self.suggestion_download_progress = Gtk.ProgressBar(
            show_text=True, text=tr("Téléchargement en cours…"), hexpand=True,
            visible=False, css_classes=["download-progress"],
        )
        self.download_progress_bars.append(self.suggestion_download_progress)
        box.append(self._download_progress_row(self.suggestion_download_progress))
        box.append(Gtk.Label(label=tr("Sources utilisées"), xalign=0,
                             css_classes=["heading"]))
        self.source_controls = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
            column_spacing=8, row_spacing=6, min_children_per_line=1,
            max_children_per_line=5, css_classes=["source-picker"],
        )
        box.append(self.source_controls)
        box.append(Gtk.Label(label=tr("Sites à explorer · téléchargement depuis leur page"), xalign=0,
                             css_classes=["heading"]))
        source_links = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=False,
            column_spacing=8, row_spacing=6, min_children_per_line=1,
            max_children_per_line=4, css_classes=["source-picker"],
        )
        for label, uri in DISCOVER_SOURCES:
            button = Gtk.Button(label=label)
            button.connect("clicked", lambda _button, target=uri: self._open_embedded_source(target))
            source_links.append(button)
        box.append(source_links)
        self.suggestion_flow = Gtk.FlowBox(
            selection_mode=Gtk.SelectionMode.NONE, homogeneous=True,
            column_spacing=14, row_spacing=14, min_children_per_line=2,
            max_children_per_line=4, valign=Gtk.Align.START,
            halign=Gtk.Align.FILL, hexpand=True,
        )
        scroll = scrolled_window(
            child=self.suggestion_flow, vexpand=True, hexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
        )
        box.append(scroll)
        self.recommendations_loaded = False
        self.recommendations_loading = False
        self.recommendation_sources = {}
        self.recommendation_seen = set()
        self.recommendation_filter = None
        return box

    def _browser_load_failed(self, webview, load_event, failing_uri, error):
        if self._is_cloudflare_challenge(webview, failing_uri):
            self.browser_import_button.set_visible(True)
            self.browser_firefox_retry.set_visible(False)
            self.download_button.set_sensitive(False)
            self.download_button.set_tooltip_text(
                tr("Télécharge le média dans Firefox, puis importe le fichier ici.")
            )
            self.browser_status.set_text(
                tr("Cloudflare bloque le navigateur intégré. Termine la vérification dans Firefox, télécharge le média, puis importe-le ici ; les cookies ne sont pas partagés.")
            )
        else:
            self.browser_status.set_text(tr(f"Le navigateur intégré n’a pas pu charger la page : {error.message}"))
        return False

    def _browser_source_changed(self, dropdown, _param):
        if self._syncing_source_picker:
            return
        index = dropdown.get_selected()
        source_index = index - 1
        if 0 <= source_index < len(self.discover_sources):
            uri = self.discover_sources[source_index][1]
            self._open_embedded_source(uri)

    def _open_embedded_source(self, uri):
        parsed = urlsplit(uri)
        if parsed.scheme != "https" or not parsed.hostname:
            if self._browser_initialized:
                self.browser_status.set_text(tr("Adresse de source refusée"))
            return
        self._pending_browser_uri = uri
        self.discover_stack.set_visible_child_name("browser")
        self._initialize_browser()
        if not self._adblock_ready:
            self.browser_status.set_text(tr("Préparation du navigateur et du bloqueur…"))
        elif self.discover_web.get_uri() != uri:
            self._pending_browser_uri = None
            self.discover_web.load_uri(uri)

    def _browser_address_activated(self, entry):
        value = entry.get_text().strip()
        if not value:
            return
        if "://" not in value:
            value = "https://www.google.com/search?q=" + GLib.uri_escape_string(value, None, True)
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            self.browser_status.set_text(tr("Seules les adresses HTTP(S) sont autorisées"))
            return
        self._pending_browser_uri = value
        self._start_browser()

    def _browser_uri_changed(self, webview, _param):
        uri = webview.get_uri() or ""
        self.browser_import_button.set_visible(False)
        self.discover_address.set_text(uri)
        parsed_uri = urlsplit(uri)
        hostname = (parsed_uri.hostname or "").casefold()
        source_index = next((index for index, (_label, source_uri) in enumerate(DISCOVER_SOURCES)
                             if source_uri and (urlsplit(source_uri).hostname or "").casefold() == hostname), None)
        if source_index is not None and self.discover_source_picker.get_selected() != source_index + 1:
            self._syncing_source_picker = True
            self.discover_source_picker.set_selected(source_index + 1)
            self._syncing_source_picker = False
        youtube = self._is_youtube_uri(uri)
        self.download_button.set_sensitive(not youtube)
        from mpvpaper_download import steam_workshop_id
        steam = bool(steam_workshop_id(webview.get_uri() or ""))
        self.steam_open_button.set_visible(steam)
        self.browser_import_button.set_visible(youtube)
        self.download_button.set_tooltip_text(
            "Importer le projet téléchargé par Steam" if steam else
            "Téléchargement direct désactivé pour YouTube." if youtube else
            "Télécharger dans la bibliothèque"
        )

    def _browser_load_changed(self, webview, event):
        if event == WebKit.LoadEvent.FINISHED:
            if self._is_cloudflare_challenge(webview, webview.get_uri() or ""):
                self.browser_import_button.set_visible(True)
                self.browser_firefox_retry.set_visible(False)
                self.download_button.set_sensitive(False)
                self.download_button.set_tooltip_text(
                    tr("Télécharge le média dans Firefox, puis importe le fichier ici.")
                )
                self.browser_status.set_text(
                    tr("Cloudflare bloque le navigateur intégré. Termine la vérification dans Firefox, télécharge le média, puis importe-le ici ; les cookies ne sont pas partagés.")
                )
            else:
                uri = webview.get_uri() or ""
                youtube = self._is_youtube_uri(uri)
                self.browser_import_button.set_visible(youtube)
                self.download_button.set_sensitive(not youtube)
                self.download_button.set_tooltip_text(
                    "Téléchargement direct désactivé pour YouTube."
                    if youtube else None
                )
                self.browser_status.set_text(
                    "Téléchargement direct YouTube désactivé. Importer un fichier local."
                    if youtube else webview.get_title() or "Page chargée"
                )

    @staticmethod
    def _is_youtube_uri(uri):
        hostname = (urlsplit(uri).hostname or "").casefold()
        return (
            hostname == "youtube.com"
            or hostname.endswith(".youtube.com")
            or hostname == "youtu.be"
        )

    @staticmethod
    def _is_cloudflare_challenge(webview, uri):
        title = (webview.get_title() or "").casefold()
        path = urlsplit(uri).path.casefold()
        markers = (
            "just a moment", "checking your browser", "verify you are human",
            "attention required", "security verification", "un instant",
        )
        return "/cdn-cgi/challenge-platform" in path or any(token in title for token in markers)

    def _browser_decide_policy(self, _webview, decision, decision_type):
        if decision_type == WebKit.PolicyDecisionType.RESPONSE:
            response = decision.get_response()
            uri = response.get_uri() if response is not None else ""
            mime = (response.get_mime_type() or "").casefold() if response is not None else ""
            path_lower = urlsplit(uri).path.casefold()
            downloadable_ext = (
                ".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi",
                ".png", ".jpg", ".jpeg", ".webp", ".avif", ".bmp", ".zip", ".pkg",
            )
            if (
                not decision.is_mime_type_supported()
                or mime.startswith("video/")
                or mime in {"application/octet-stream", "application/zip", "application/x-zip-compressed"}
                or path_lower.endswith(downloadable_ext)
            ):
                decision.download()
                return True
            return False
        if decision_type not in {
            WebKit.PolicyDecisionType.NEW_WINDOW_ACTION,
            WebKit.PolicyDecisionType.NAVIGATION_ACTION,
        }:
            return False
        action = decision.get_navigation_action()
        uri = action.get_request().get_uri()
        parsed = urlsplit(uri)
        if uri == "about:blank":
            return False
        if parsed.scheme in {"http", "https"} and parsed.hostname:
            if decision_type == WebKit.PolicyDecisionType.NAVIGATION_ACTION:
                return False
            self.discover_web.load_uri(uri)
            decision.ignore()
            return True
        decision.ignore()
        return True

    def _on_webkit_download_started(self, _session, download):
        library_dir = Path(self.backend.downloader.library_dir).expanduser()
        library_dir.mkdir(parents=True, exist_ok=True)
        req = download.get_request()
        source_uri = req.get_uri() if req is not None else ""
        page_uri = self.discover_web.get_uri() if hasattr(self, "discover_web") else source_uri

        def choose_destination(_dl, suggested_filename):
            clean = Path(suggested_filename or "wallpaper.mp4").name
            target = library_dir / clean
            idx = 2
            while target.exists():
                target = library_dir / f"{Path(clean).stem}-{idx}{Path(clean).suffix}"
                idx += 1
            download.set_destination(target.as_uri())
            self._webkit_download_target = target
            if hasattr(self, "download_summary"):
                self.download_summary.set_text(tr(f"Téléchargement → {target}"))
            if hasattr(self, "browser_status"):
                self.browser_status.set_text(tr(f"Téléchargement vers {target}…"))
            if hasattr(self, "browser_download_progress"):
                self.browser_download_progress.set_text(tr(f"Téléchargement : {target.name}"))
                self.browser_download_progress.set_fraction(0.0)
                self.browser_download_progress.set_visible(True)
            return True

        def on_progress(_dl, _pspec):
            frac = max(0.0, min(1.0, float(download.get_estimated_progress())))
            if hasattr(self, "browser_download_progress"):
                self.browser_download_progress.set_fraction(frac)
                self.browser_download_progress.set_text(tr(f"Téléchargement : {round(frac * 100)} %"))
            if hasattr(self, "download_summary"):
                target = getattr(self, "_webkit_download_target", library_dir)
                self.download_summary.set_text(tr(f"Téléchargement ({round(frac * 100)} %) → {target}"))

        def on_finished(_dl):
            target = getattr(self, "_webkit_download_target", None)
            if hasattr(self, "browser_download_progress"):
                self.browser_download_progress.set_visible(False)
            if hasattr(self, "download_summary"):
                self.download_summary.set_text(tr(f"Dossier : {library_dir}"))
            if target is not None and target.is_file():
                try:
                    self.backend.import_discovery_file(
                        target,
                        source_url=page_uri or source_uri,
                        source="discovery",
                        title=target.stem,
                    )
                    self.reload(scan=False)
                    if hasattr(self, "browser_status"):
                        self.browser_status.set_text(tr(f"Téléchargé et importé dans {target}"))
                except Exception as err:
                    if hasattr(self, "browser_status"):
                        self.browser_status.set_text(tr(f"Enregistré dans {target} ({err})"))

        def on_failed(_dl, error):
            if hasattr(self, "browser_download_progress"):
                self.browser_download_progress.set_visible(False)
            if hasattr(self, "download_summary"):
                self.download_summary.set_text(tr(f"Dossier : {library_dir}"))
            if hasattr(self, "browser_status"):
                self.browser_status.set_text(tr(f"Échec du téléchargement : {error.message}"))

        download.connect("decide-destination", choose_destination)
        download.connect("notify::estimated-progress", on_progress)
        download.connect("finished", on_finished)
        download.connect("failed", on_failed)

    def _compile_adblock_filter(self):
        rules = [{
            "trigger": {"url-filter": f".*{domain.replace('.', r'\.') }.*"},
            "action": {"type": "block"},
        } for domain in AD_DOMAINS]
        try:
            directory = self.backend.paths.cache_home / "adblock"
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.adblock_store = WebKit.UserContentFilterStore.new(str(directory))
            self.adblock_store.save(
                "mpvpaper-engine-ads",
                GLib.Bytes.new(json.dumps(rules).encode()),
                None, self._adblock_filter_ready,
            )
        except (OSError, GLib.Error) as error:
            self._adblock_ready = True
            self.browser_status.set_text(tr(f"Bloqueur réseau indisponible : {error}"))
            self._start_browser()

    def _adblock_filter_ready(self, store, result):
        try:
            self.adblock_filter = store.save_finish(result)
        except GLib.Error as error:
            self._adblock_ready = True
            self.browser_status.set_text(
                tr(f"Bloqueur réseau indisponible : {error.message}")
            )
            self._start_browser()
            return
        if self.adblock_button.get_active():
            self.web_content.add_filter(self.adblock_filter)
            self.web_content.add_style_sheet(WebKit.UserStyleSheet.new(
                ADBLOCK_CSS, WebKit.UserContentInjectedFrames.ALL_FRAMES,
                WebKit.UserStyleLevel.USER, None, None,
            ))
        self._adblock_ready = True
        self._start_browser()

    def _start_browser(self):
        if not self._adblock_ready:
            return
        if self._pending_browser_uri:
            uri = self._pending_browser_uri
            self._pending_browser_uri = None
            self.discover_web.load_uri(uri)
        elif self._suspended_browser_uri:
            uri = self._suspended_browser_uri
            self._suspended_browser_uri = None
            self.discover_web.load_uri(uri)
        elif not self.discover_web.get_uri():
            self.browser_status.set_text(tr("Choisissez une source ou saisissez une adresse pour charger une page."))

    def _adblock_toggled(self, button):
        if not hasattr(self, "web_content"):
            return
        self.web_content.remove_all_filters()
        self.web_content.remove_all_style_sheets()
        if button.get_active():
            self.web_content.add_style_sheet(WebKit.UserStyleSheet.new(
                ADBLOCK_CSS, WebKit.UserContentInjectedFrames.ALL_FRAMES,
                WebKit.UserStyleLevel.USER, None, None,
            ))
            if self.adblock_filter is not None:
                self.web_content.add_filter(self.adblock_filter)
            button.set_tooltip_text(tr("Blocage des publicités actif"))
            self.browser_status.set_text(tr("Publicités et fenêtres intrusives bloquées"))
        else:
            button.set_tooltip_text(tr("Blocage des publicités désactivé"))
            self.browser_status.set_text(tr("Blocage des publicités désactivé"))
        if (hasattr(self, "suggestion_adblock")
                and self.suggestion_adblock.get_active() != button.get_active()):
            self.suggestion_adblock.handler_block_by_func(
                self._suggestion_adblock_toggled
            )
            self.suggestion_adblock.set_active(button.get_active())
            self.suggestion_adblock.handler_unblock_by_func(
                self._suggestion_adblock_toggled
            )
        if self.discover_web.get_uri():
            self.discover_web.reload()

    def _suggestion_adblock_toggled(self, button):
        if self.adblock_button.get_active() != button.get_active():
            self.adblock_button.set_active(button.get_active())
        state = "actif" if button.get_active() else "désactivé"
        self.suggestion_status.set_text(tr(f"Adblock {state} dans le navigateur intégré"))

    def _download_profile_ready(self, profile):
        self.download_quality.set_tooltip_text(
            tr(f"Auto : {profile.target_height}p · {profile.reason}. Les téléchargements restent une action manuelle.")
        )
        return False

    def _download_profile_changed(self, dropdown, _param):
        index = dropdown.get_selected()
        if index == 0:
            self.tasks.run(self.backend.discovery_download_profile,
                           self._download_profile_ready,
                           lambda error: self.browser_status.set_text(
                               tr(f"Détection matérielle indisponible : {error}")))
        elif index < len(DOWNLOAD_PROFILES):
            label, height, codecs = DOWNLOAD_PROFILES[index]
            self.download_quality.set_tooltip_text(
                tr(f"{label} · plafond {height}p · codecs préférés : {', '.join(codecs) or 'source'}")
            )

    def _download_current_page(self, _button):
        uri = self.discover_web.get_uri()
        if not uri:
            return
        if self._is_cloudflare_challenge(self.discover_web, uri):
            self.browser_status.set_text(
                tr("Cloudflare bloque cette page. Télécharge le média dans Firefox, puis importe-le ici.")
            )
            return
        title = self.discover_web.get_title() or "wallpaper"
        self._start_download(uri, title)

    def _import_browser_file(self, _button):
        chooser = Gtk.FileChooserNative(
            title=tr("Importer un média téléchargé dans Firefox"),
            transient_for=self,
            action=Gtk.FileChooserAction.OPEN,
            accept_label="Importer",
            cancel_label="Annuler",
        )
        media_filter = Gtk.FileFilter()
        media_filter.set_name("Images et vidéos prises en charge")
        for suffix in sorted(MEDIA_EXTENSIONS):
            media_filter.add_pattern(f"*{suffix}")
            media_filter.add_pattern(f"*{suffix.upper()}")
        chooser.add_filter(media_filter)

        def selected(dialog, response):
            try:
                if response != Gtk.ResponseType.ACCEPT:
                    return
                file = dialog.get_file()
                path = file.get_path() if file is not None else None
                if not path:
                    self.browser_status.set_text(
                        tr("Impossible d’accéder au fichier sélectionné localement.")
                    )
                    return
                self.browser_import_button.set_sensitive(False)
                self.browser_status.set_text(tr("Import du média dans la bibliothèque…"))
                source_url = self.discover_web.get_uri() or None

                def imported(item):
                    self.browser_import_button.set_sensitive(True)
                    self.browser_status.set_text(
                        tr(f"Ajouté à la bibliothèque : {item.path.name}")
                    )
                    self.reload(scan=False)
                    return False

                def failed(error):
                    self.browser_import_button.set_sensitive(True)
                    self.browser_status.set_text(tr(f"Import impossible : {error}"))
                    return False

                self.tasks.run(
                    lambda: self.backend.import_discovery_file(
                        path, source_url=source_url
                    ),
                    imported,
                    failed,
                )
            finally:
                dialog.destroy()

        chooser.connect("response", selected)
        chooser.show()

    def _download_progress_row(self, progress):
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.append(progress)
        cancel = Gtk.Button(label=tr("Annuler"), visible=False)
        cancel.connect("clicked", self._cancel_download)
        row.append(cancel)
        self.download_cancel_buttons.append(cancel)
        return row

    def _download_discovery_operation(self, uri, title, height, *, firefox=False,
                                      preferred_codecs=()):
        return self.backend.download_discovery_page(
            uri, title, height, firefox=firefox,
            preferred_codecs=preferred_codecs,
            cancel_event=self._download_cancel_event,
            progress_callback=lambda downloaded, total: GLib.idle_add(
                self._set_download_bytes, downloaded, total
            ),
            phase_callback=lambda phase: GLib.idle_add(
                self._set_download_phase, phase
            ),
            cancel_callback=self._set_download_cancel_callback,
        )

    def _set_download_cancel_callback(self, callback):
        self._download_cancel_callback = callback
        if self._download_cancel_event.is_set():
            callback()

    def _cancel_download(self, _button):
        if not self.download_in_progress or self._download_cancel_event.is_set():
            return
        self._download_cancel_event.set()
        callback = self._download_cancel_callback
        if callback is not None:
            callback()
        for button in self.download_cancel_buttons:
            button.set_sensitive(False)
        for status in (self.browser_status, self.suggestion_status):
            if status:
                status.set_text(tr("Annulation du téléchargement…"))
        for progress in self.download_progress_bars:
            if progress.get_visible():
                progress.set_text(tr("Annulation…"))

    @staticmethod
    def _size_text(size):
        return f"{size / (1024 * 1024):.1f} MiB" if size >= 1024 * 1024 else f"{size / 1024:.0f} KiB"

    def _set_download_bytes(self, downloaded, total):
        if not self.download_in_progress:
            return GLib.SOURCE_REMOVE
        now = time.monotonic()
        previous_bytes, previous_time = self._download_progress_last
        elapsed = max(now - previous_time, 0.001)
        speed = max(0, downloaded - previous_bytes) / elapsed
        self._download_progress_last = (downloaded, now)
        if total > 0:
            self._download_is_determinate = True
            if self._download_progress_source:
                GLib.source_remove(self._download_progress_source)
                self._download_progress_source = 0
            fraction = min(1.0, max(0.0, downloaded / total))
            text = (
                f"Téléchargement {round(fraction * 100)} % · "
                f"{self._size_text(downloaded)} / {self._size_text(total)} · "
                f"{speed / (1024 * 1024):.1f} MiB/s"
            )
            for progress in self.download_progress_bars:
                if progress.get_visible():
                    progress.set_fraction(fraction)
                    progress.set_text(text)
        else:
            text = (
                f"Téléchargement · {self._size_text(downloaded)} · "
                f"{speed / (1024 * 1024):.1f} MiB/s"
            )
            for progress in self.download_progress_bars:
                if progress.get_visible():
                    progress.set_text(text)
        return GLib.SOURCE_REMOVE

    def _set_download_phase(self, phase):
        if not self.download_in_progress:
            return GLib.SOURCE_REMOVE
        for progress in self.download_progress_bars:
            if progress.get_visible():
                progress.set_text(phase)
        for status in (
            getattr(self, "browser_status", None),
            getattr(self, "suggestion_status", None),
            getattr(self, "youtube_status", None),
        ):
            if status:
                status.set_text(phase)
        if phase.startswith("Ajout à la bibliothèque"):
            for button in self.download_cancel_buttons:
                button.set_sensitive(False)
        return GLib.SOURCE_REMOVE

    def _begin_download_progress(self):
        self._download_cancel_event = threading.Event()
        self._download_cancel_callback = None
        self._download_is_determinate = False
        self._download_progress_last = (0, time.monotonic())
        if hasattr(self, "download_summary"):
            self.download_summary.set_text(
                tr(f"Téléchargement en cours → {Path(self.backend.downloader.library_dir).expanduser()}")
            )
        for progress in self.download_progress_bars:
            progress.set_text(tr("Préparation de la source…"))
            progress.set_fraction(0)
            progress.set_visible(True)
        for button in self.download_cancel_buttons:
            button.set_sensitive(True)
            button.set_visible(True)
        if not self._download_progress_source:
            self._download_progress_source = GLib.timeout_add(
                100, self._pulse_download_progress
            )

    def _pulse_download_progress(self):
        if not self.download_in_progress:
            self._download_progress_source = 0
            return GLib.SOURCE_REMOVE
        if self._download_is_determinate:
            self._download_progress_source = 0
            return GLib.SOURCE_REMOVE
        for progress in self.download_progress_bars:
            if progress.get_visible():
                progress.pulse()
        return GLib.SOURCE_CONTINUE

    def _end_download_progress(self):
        if hasattr(self, "download_summary"):
            self.download_summary.set_text(
                tr(f"Dossier : {Path(self.backend.downloader.library_dir).expanduser()}")
            )
        if self._download_progress_source:
            GLib.source_remove(self._download_progress_source)
            self._download_progress_source = 0
        for progress in self.download_progress_bars:
            progress.set_visible(False)
        for button in self.download_cancel_buttons:
            button.set_visible(False)
        self._download_cancel_callback = None

    def _download_address(self, _button):
        uri = self.discover_address.get_text().strip()
        if not uri or "://" not in uri:
            self.browser_status.set_text(
                tr("Collez une URL complète avant de télécharger")
            )
            return
        title = self.discover_web.get_title() or "wallpaper"
        if uri != self.discover_web.get_uri():
            title = "wallpaper"
        self._start_download(uri, title)

    def _start_download(self, uri, title):
        from mpvpaper_download import steam_workshop_id
        if steam_workshop_id(uri):
            self._watch_steam_local(uri)
            return
        if self.download_in_progress:
            self.browser_status.set_text(tr("Un seul téléchargement à la fois ; attends la fin du téléchargement en cours."))
            return
        self.download_in_progress = True
        self._begin_download_progress()
        self._cancel_steam_wait(silent=True)
        _label, height, codecs = DOWNLOAD_PROFILES[self.download_quality.get_selected()]
        target = "automatique" if height == 0 else f"{height}p"
        self.pending_download = (uri, title, height, codecs, "browser")
        self.browser_firefox_retry.set_visible(False)
        self._button_busy(self.download_button, "Téléchargement…")
        self.browser_status.set_text(tr(f"Téléchargement en cours · qualité {target}…"))
        self.download_tasks.run(
            lambda: self._download_discovery_operation(
                uri, title, height, preferred_codecs=codecs
            ),
            self._download_finished, self._download_failed,
        )

    def _open_steam_local(self, _button):
        from mpvpaper_download import steam_workshop_id
        uri = self.discover_address.get_text().strip()
        item_id = steam_workshop_id(uri)
        if not item_id:
            self.browser_status.set_text(tr("Ouvrez la fiche d’un fond Steam Workshop."))
            return
        try:
            if Gio.AppInfo.get_default_for_uri_scheme("steam") is None:
                raise RuntimeError("Installez le client Steam graphique ; SteamCMD seul ne suffit pas.")
            opened = Gio.AppInfo.launch_default_for_uri(
                f"steam://url/CommunityFilePage/{item_id}", None)
            if not opened:
                raise RuntimeError("Aucun client Steam n’a accepté la demande.")
        except (GLib.Error, RuntimeError) as error:
            self.browser_status.set_text(tr(f"Impossible d’ouvrir Steam : {error}"))
            return
        self._watch_steam_local(uri)

    def _cancel_steam_wait(self, *, silent=False):
        self._steam_wait_token = None
        if self._steam_wait_timer:
            GLib.source_remove(self._steam_wait_timer)
            self._steam_wait_timer = 0
        steam_cancel_button = getattr(self, "steam_cancel_button", None)
        if steam_cancel_button is not None:
            steam_cancel_button.set_visible(False)
        if not silent:
            self.browser_status.set_text(tr("Attente annulée. Le téléchargement dans Steam continue."))

    def _watch_steam_local(self, uri):
        from mpvpaper_download import steam_workshop_id
        self._cancel_steam_wait(silent=True)
        token = object()
        self._steam_wait_token = token
        deadline = GLib.get_monotonic_time() + 300 * 1_000_000
        steam_cancel_button = getattr(self, "steam_cancel_button", None)
        if steam_cancel_button is not None:
            steam_cancel_button.set_visible(True)
        self.browser_firefox_retry.set_visible(False)
        self.browser_status.set_text(
            tr(f"Steam #{steam_workshop_id(uri)} : abonnez-vous et terminez le téléchargement dans Steam. Attente locale : 5 min."))

        def failed(error):
            if self._steam_wait_token is token:
                self._cancel_steam_wait(silent=True)
                self.browser_status.set_text(tr(f"Import Steam impossible : {error}"))
            return False

        def checked(item):
            if self._steam_wait_token is not token:
                return False
            if item is not None:
                self._cancel_steam_wait(silent=True)
                note = " · rendu Web désactivé" if item.media_type.value == "web" else (
                    " · nécessite linux-wallpaperengine" if item.media_type.value == "scene" else "")
                self.browser_status.set_text(tr(f"Importé depuis Steam : {item.title}{note}"))
                self.reload(scan=False)
                self.select(item)
            elif GLib.get_monotonic_time() >= deadline:
                self._cancel_steam_wait(silent=True)
                self.browser_status.set_text(
                    tr("Steam n’a pas terminé ce projet. Vérifiez sa file de téléchargements, puis relancez l’import."))
            else:
                self._steam_wait_timer = GLib.timeout_add_seconds(3, check)
            return False

        def check():
            self._steam_wait_timer = 0
            if self._steam_wait_token is token:
                self.tasks.run(lambda: self.backend.import_steam_local(uri), checked, failed)
            return False

        check()

    def _download_finished(self, outcome):
        self.download_in_progress = False
        self._end_download_progress()
        if outcome.path is None:
            self.download_button.set_child(None)
            self.download_button.set_icon_name("document-save-symbolic")
            self.download_button.set_sensitive(True)
            if outcome.source == "cancelled":
                self.browser_status.set_text(tr("Téléchargement annulé. Le fichier partiel a été supprimé."))
            else:
                self.browser_status.set_text(tr(f"Téléchargement impossible : {outcome.message}"))
            if outcome.source == "authentication-required":
                self.last_failed_download = self.pending_download
                self.browser_firefox_retry.set_visible(True)
        else:
            self.browser_firefox_retry.set_visible(False)
            self.browser_status.set_text(
                tr(f"Ajouté à la bibliothèque : {outcome.path.name}")
            )
            self._success_animation(
                self.download_button, "✓ Téléchargé", "success-download",
                lambda: self.download_button.set_icon_name("document-save-symbolic"),
            )
            self.reload(scan=False)
        return False

    def _download_failed(self, error):
        self.download_in_progress = False
        self._end_download_progress()
        self.download_button.set_child(None)
        self.download_button.set_icon_name("document-save-symbolic")
        self.download_button.set_sensitive(True)
        if self._download_cancel_event.is_set():
            self.browser_status.set_text(tr("Téléchargement annulé. Le fichier partiel a été supprimé."))
        else:
            self.browser_status.set_text(tr(f"Téléchargement impossible : {error}"))
        return False

    def _retry_download_with_firefox(self, button):
        if self.last_failed_download is None:
            return
        if self.download_in_progress:
            self.browser_status.set_text(tr("Un seul téléchargement à la fois ; attends la tâche en cours."))
            return
        self.download_in_progress = True
        self._begin_download_progress()
        uri, title, height, codecs, scope = self.last_failed_download
        self._button_busy(button, "Session Firefox…")
        status = (self.browser_status if scope == "browser"
                  else self.suggestion_status)
        status.set_text(tr("Nouvel essai avec la session Firefox…"))

        def finished(outcome):
            self.download_in_progress = False
            self._end_download_progress()
            self._restore_label(button, "Réessayer avec Firefox")
            if outcome.path is None:
                status.set_text(tr(f"Échec avec Firefox : {outcome.message}"))
                button.set_visible(True)
            else:
                status.set_text(tr(f"Ajouté à la bibliothèque : {outcome.path.name}"))
                self._success_animation(
                    button, "✓ Téléchargé", "success-download",
                    lambda: self._restore_label(button, "Réessayer avec Firefox"),
                    after=lambda: button.set_visible(False),
                )
                self.last_failed_download = None
                self.reload(scan=False)
            return False

        def failed(error):
            self.download_in_progress = False
            self._end_download_progress()
            self._restore_label(button, "Réessayer avec Firefox")
            status.set_text(tr(f"Échec avec Firefox : {error}"))
            return False

        self.download_tasks.run(
            lambda: self._download_discovery_operation(
                uri, title, height, firefox=True, preferred_codecs=codecs
            ),
            finished, failed,
        )

    def _like_current_page(self, button):
        uri = self.discover_web.get_uri()
        if not uri:
            return
        title = self.discover_web.get_title() or uri
        self._button_busy(button, "Enregistrement…")
        self.browser_status.set_text(tr("Préférence enregistrée…"))

        def done(_result):
            self.recommendations_loaded = False
            self.browser_status.set_text(tr("Aimé ♥ · les suggestions ont été adaptées"))
            self._success_animation(
                button, "♥ Aimé ✓", "success-like",
                lambda: button.set_icon_name("emblem-favorite-symbolic"),
            )
            return False

        def failed(error):
            button.set_child(None)
            button.set_icon_name("emblem-favorite-symbolic")
            button.set_sensitive(True)
            self.browser_status.set_text(tr(f"Impossible d’aimer cette page : {error}"))
            return False

        self.tasks.run(
            lambda: self.backend.like_discovery_page(uri, title), done, failed
        )

    def _open_in_firefox(self, _button):
        uri = self.discover_web.get_uri() or self.discover_sources[0][1]
        try:
            if GLib.find_program_in_path("firefox"):
                Gio.Subprocess.new(["firefox", uri], Gio.SubprocessFlags.NONE)
                if self._is_cloudflare_challenge(self.discover_web, uri):
                    self.browser_status.set_text(
                        tr("Dans Firefox, termine la vérification, télécharge le média, puis importe le fichier ici ; les cookies ne sont pas partagés.")
                    )
                else:
                    self.browser_status.set_text(tr("Page envoyée à Firefox"))
            else:
                Gio.AppInfo.launch_default_for_uri(uri, None)
                if self._is_cloudflare_challenge(self.discover_web, uri):
                    self.browser_status.set_text(
                        tr("Dans le navigateur ouvert, termine la vérification, télécharge le média, puis importe le fichier ici.")
                    )
                else:
                    self.browser_status.set_text(tr("Firefox absent : navigateur par défaut utilisé"))
        except GLib.Error as error:
            self.browser_status.set_text(tr(f"Ouverture impossible : {error.message}"))

    def _load_recommendations(self):
        if self.recommendations_loading:
            return
        self.recommendations_loading = True
        self.suggestion_status.set_text(tr("Analyse locale des suggestions…"))
        self.tasks.run(
            lambda: self.backend.recommendation_data(
                exclude_uris=self.recommendation_seen
            ),
            self._recommendations_ready,
            self._recommendations_failed,
        )

    def _save_and_load_recommendations(self, _button=None):
        enabled = [source for source, control in self.recommendation_sources.items()
                   if control.get_active()]
        limit = self.suggestion_count.get_value_as_int()
        requested_filter = (tuple(sorted(enabled)), limit)
        if self.recommendation_filter is not None and requested_filter != self.recommendation_filter:
            self.recommendation_seen.clear()
        self.recommendations_loading = True
        self.suggestion_status.set_text(tr("Recherche de nouveaux fonds…"))

        def update():
            self.backend.configure_recommendations(
                enabled_sources=enabled, limit=limit
            )
            return self.backend.recommendation_data(
                exclude_uris=self.recommendation_seen
            )

        self.tasks.run(update, self._recommendations_ready,
                       self._recommendations_failed)

    def _recommendations_ready(self, data):
        self.recommendations_loading = False
        self.recommendations_loaded = True
        settings = data["settings"]
        self.recommendation_filter = (
            tuple(sorted(settings["enabled_sources"])), settings["limit"]
        )
        self.suggestion_count.set_value(settings["limit"])
        while child := self.source_controls.get_first_child():
            self.source_controls.remove(child)
        self.recommendation_sources = {}
        for source, count in data["sources"].items():
            control = Gtk.CheckButton(label=tr(f"{source} ({count})"))
            control.set_active(source in settings["enabled_sources"])
            self.source_controls.append(control)
            self.recommendation_sources[source] = control
        while child := self.suggestion_flow.get_first_child():
            self.suggestion_flow.remove(child)
        cards = []
        for item in data["items"]:
            card = RecommendationCard(
                item, self._open_recommendation, self._recommendation_feedback,
                self._download_recommendation,
            )
            self.suggestion_flow.append(card)
            cards.append(card)
            self.recommendation_seen.add(item.uri)
            if not item.thumbnail.is_file():
                self.tasks.run(
                    lambda uri=item.uri: self.backend.recommendation_thumbnail(uri),
                    lambda path, target=card: self._recommendation_thumbnail_ready(target, path),
                    lambda _error: False,
                )
        active_count = len(settings["enabled_sources"])
        self.suggestion_status.set_text(
            tr(f"{len(data['items'])} résultats · {active_count} source(s) active(s)")
        )
        if not data["items"]:
            self.suggestion_status.set_text(
                tr("Tous les fonds de ces sources ont déjà été affichés. Active d’autres sources ou modifie les filtres.")
            )
        return False

    @staticmethod
    def _recommendation_thumbnail_ready(card, path):
        if path and path.is_file():
            _set_scaled_picture(card.picture, path, 480, 270)
        return False

    def _recommendations_failed(self, error):
        self.recommendations_loading = False
        self.suggestion_status.set_text(tr(f"Suggestions indisponibles : {error}"))
        return False

    def _open_recommendation(self, uri):
        self._open_embedded_source(uri)

    def _recommendation_feedback(self, uri, value, button):
        initial_label = "♥ Aimer" if value > 0 else "Moins"
        self._button_busy(button, "Enregistrement…")
        self.suggestion_status.set_text(tr("Votre préférence améliore les prochains résultats…"))

        def update():
            self.backend.recommendation_feedback(uri, value)
            return self.backend.recommendation_data(
                exclude_uris=self.recommendation_seen
            )

        def ready(data):
            if value > 0:
                self.suggestion_status.set_text(tr("Aimé ♥ · suggestions adaptées"))
                self._success_animation(
                    button, "♥ Aimé ✓", "success-like",
                    lambda: self._restore_label(button, initial_label),
                    after=lambda: self._recommendations_ready(data),
                )
            else:
                self._recommendations_ready(data)
            return False

        def failed(error):
            self._restore_label(button, initial_label)
            return self._recommendations_failed(error)

        self.tasks.run(update, ready, failed)

    def _download_recommendation(self, item, button):
        hostname = (urlsplit(item.uri).hostname or "").casefold()
        if hostname == "youtube.com" or hostname.endswith(".youtube.com") or hostname == "youtu.be":
            self.suggestion_status.set_text(
                tr("Le téléchargement YouTube est désactivé ; utilisez les options officielles de la plateforme.")
            )
            return
        if self.download_in_progress:
            self.suggestion_status.set_text(tr("Un seul téléchargement à la fois ; attends la fin de la tâche en cours."))
            return
        self.download_in_progress = True
        self._begin_download_progress()
        self._button_busy(button, "Téléchargement…")
        _label, height, codecs = DOWNLOAD_PROFILES[
            self.suggestion_download_quality.get_selected()
        ]
        target = "automatique" if height == 0 else f"{height}p"
        self.suggestion_status.set_text(
            tr(f"Téléchargement de « {item.title} » · qualité {target}…")
        )
        self.suggestion_firefox_retry.set_visible(False)

        def finished(outcome):
            self.download_in_progress = False
            self._end_download_progress()
            if outcome.path is None:
                self._restore_label(button, "↓ Télécharger")
                self.suggestion_status.set_text(
                    tr(f"Téléchargement impossible : {outcome.message}")
                )
                if outcome.source == "authentication-required":
                    self.last_failed_download = (
                        item.uri, item.title, height, codecs, "suggestion"
                    )
                    self.suggestion_firefox_retry.set_visible(True)
            else:
                self.suggestion_firefox_retry.set_visible(False)
                self.suggestion_status.set_text(
                    tr(f"Ajouté à la bibliothèque : {outcome.path.name}")
                )
                self._success_animation(
                    button, "✓ Téléchargé", "success-download",
                    lambda: self._restore_label(button, "↓ Télécharger"),
                )
                self.reload(scan=False)
            return False

        def failed(error):
            self.download_in_progress = False
            self._end_download_progress()
            self._restore_label(button, "↓ Télécharger")
            self.suggestion_status.set_text(tr(f"Téléchargement impossible : {error}"))
            return False

        self.download_tasks.run(
            lambda: self._download_discovery_operation(
                item.uri, item.title, height, preferred_codecs=codecs
            ),
            finished, failed,
        )

    def _playlists_page(self):
        box = self._empty_page(tr("Playlists"), tr("Créez une liste puis ajoutez-y le wallpaper sélectionné."))
        controls = Gtk.Box(spacing=8)
        self.playlist_name = Gtk.Entry(placeholder_text=tr("Nom de la playlist"), hexpand=True)
        create = Gtk.Button(label=tr("Créer"), css_classes=["suggested-action"])
        create.connect("clicked", self._create_playlist)
        controls.append(self.playlist_name)
        controls.append(create)
        box.append(controls)
        self.playlist_list = Gtk.ListBox(css_classes=["boxed-list"])
        box.append(self.playlist_list)
        return scrolled_window(child=box)

    def _recent_page(self):
        box = self._empty_page(tr("Récents"), tr("Historique local par date et écran."))
        self.recent_list = Gtk.ListBox(css_classes=["boxed-list"])
        box.append(self.recent_list)
        return scrolled_window(child=box)

    def _trash_page(self):
        box = self._empty_page(tr("Corbeille"), tr("Fonds supprimés de la bibliothèque. Restaurez-les pour les récupérer."))
        refresh = Gtk.Button(label=tr("Actualiser la corbeille"), halign=Gtk.Align.START)
        refresh.connect("clicked", lambda _button: self._refresh_trash())
        box.append(refresh)
        self.trash_status = Gtk.Label(label="", xalign=0, wrap=True, css_classes=["dim-label"])
        box.append(self.trash_status)
        self.trash_list = Gtk.ListBox(css_classes=["boxed-list"])
        box.append(self.trash_list)
        return scrolled_window(child=box)

    def _monitors_page(self):
        box = self._empty_page(tr("Écrans"), tr("Écrans du bureau actif, sans polling continu."))
        refresh = Gtk.Button(label=tr("Actualiser les écrans"), halign=Gtk.Align.START)
        refresh.connect("clicked", lambda _button: self.refresh_outputs())
        box.append(refresh)
        self.monitor_status = Gtk.Label(label=tr("Détection des écrans…"), xalign=0,
                                        wrap=True, css_classes=["dim-label"])
        box.append(self.monitor_status)
        self.monitor_list = Gtk.ListBox(css_classes=["boxed-list"])
        box.append(self.monitor_list)
        return scrolled_window(child=box)

    def _settings_page(self):
        box = self._empty_page(tr("Réglages"), tr("Cache, téléchargement, thème, automatisation et options avancées."))
        box.append(Gtk.Label(label=tr("Langue"), xalign=0, css_classes=["title-2"]))
        language_labels = [tr("Langue du système"), tr("Français"), tr("English")]
        self.language_dropdown = Gtk.DropDown.new_from_strings(language_labels)
        self.language_dropdown.set_selected({"system": 0, "fr": 1, "en": 2}[self.language])
        self.language_dropdown.connect("notify::selected", self._save_language_preference)
        box.append(self._settings_row(tr("Langue"), self.language_dropdown))
        self.language_restart_hint = Gtk.Label(
            label=tr("Redémarrez l’application pour appliquer la langue choisie."),
            xalign=0, wrap=True, css_classes=["dim-label"],
        )
        box.append(self.language_restart_hint)
        box.append(Gtk.Separator(margin_top=8, margin_bottom=4))
        box.append(Gtk.Label(label=tr("Intégration GNOME Wayland d’Engine"), xalign=0,
                             css_classes=["title-2"]))
        self.gnome_integration_status = Gtk.Label(
            label=tr("Engine utilise MPV avec une extension GNOME dédiée pour placer le rendu derrière le bureau."),
            xalign=0, wrap=True, css_classes=["dim-label"],
        )
        box.append(self.gnome_integration_status)
        gnome_integration = Gtk.Button(
            label=tr("Installer et activer l’intégration Engine"), halign=Gtk.Align.START
        )
        gnome_integration.connect("clicked", self._confirm_gnome_integration)
        try:
            from .system_integration import detect_environment
            current_env = detect_environment()
            on_gnome_wayland = current_env.desktop == "GNOME" and current_env.session_type == "wayland"
        except Exception:
            on_gnome_wayland = False
        gnome_integration.set_sensitive(on_gnome_wayland)
        if not on_gnome_wayland:
            self.gnome_integration_status.set_text(
                tr("Cette intégration s’installe depuis une session GNOME Wayland active.")
            )
        box.append(gnome_integration)
        box.append(Gtk.Separator(margin_top=8, margin_bottom=4))
        box.append(Gtk.Label(label=tr("Dépendances système"), xalign=0,
                             css_classes=["title-2"]))
        dependencies = Gtk.Button(label=tr("Vérifier les dépendances manquantes"),
                                  halign=Gtk.Align.START)
        dependencies.connect("clicked", self._check_dependencies_from_settings)
        box.append(dependencies)
        box.append(self._hud_settings_section())
        self.cache_label = Gtk.Label(label=tr("Cache : calcul à la demande"), xalign=0)
        box.append(self.cache_label)
        calculate = Gtk.Button(label=tr("Mesurer le cache"), halign=Gtk.Align.START)
        calculate.connect("clicked", self._cache_stats)
        box.append(calculate)
        box.append(Gtk.Separator(margin_top=8, margin_bottom=4))
        box.append(Gtk.Label(label=tr("Téléchargeur YouTube"), xalign=0,
                             css_classes=["title-2"]))
        self.downloader_diagnostic = Gtk.Label(
            label=tr("Diagnostic à la demande"), xalign=0, selectable=True,
            wrap=True, css_classes=["dim-label"],
        )
        box.append(self.downloader_diagnostic)
        diagnose = Gtk.Button(label=tr("Diagnostiquer le téléchargeur"),
                              halign=Gtk.Align.START)
        diagnose.connect("clicked", self._diagnose_downloader)
        box.append(diagnose)
        scroll = scrolled_window(
            vexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.AUTOMATIC,
        )
        scroll.set_child(box)
        return scroll

    def _save_language_preference(self, dropdown, _pspec=None):
        selected = dropdown.get_selected()
        language = ("system", "fr", "en")[selected] if selected < 3 else "system"
        if language == self.language:
            return
        from .config import save_config

        previous = self.backend.config.ui.get("language", "system")
        self.backend.config.ui["language"] = language
        try:
            save_config(self.backend.config, self.backend.paths)
        except OSError as error:
            if previous == "system":
                self.backend.config.ui.pop("language", None)
            else:
                self.backend.config.ui["language"] = previous
            self.language_dropdown.set_selected({"system": 0, "fr": 1, "en": 2}[self.language])
            self.language_restart_hint.set_text(tr(f"{tr('Enregistrement impossible : ')}{error}"))
            return
        self.language = language
        set_language(language)
        self.language_restart_hint.set_text(
            tr("Langue enregistrée. Redémarrez l’application pour appliquer le changement.")
        )

    def _confirm_gnome_integration(self, _button=None):
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=tr("Activer l’intégration Engine dans GNOME ?"),
            body=(tr("Engine installera son extension utilisateur dans ~/.local/share/gnome-shell/extensions "
                  "et demandera à GNOME de l’activer. Elle place le lecteur MPV Engine dans le fond "
                  "du Shell. Aucun fichier d’extension existant ne sera remplacé. Cette intégration utilise "
                  "des API internes de GNOME Shell et peut nécessiter une reconnexion après mise à jour de GNOME.")),
        )
        dialog.add_response("later", "Plus tard")
        dialog.add_response("install", "Installer et activer")
        dialog.set_response_appearance("install", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("later")
        dialog.set_close_response("later")

        def response(_dialog, choice):
            if choice != "install":
                return
            self.gnome_integration_status.set_text(tr("Installation de l’extension Engine en cours…"))
            from .system_integration import install_desktop_integrations
            source_root = Path(__file__).resolve().parents[1] / "integrations"
            self.tasks.run(
                lambda: install_desktop_integrations(source_root, enable=True),
                self._gnome_integration_installed,
                self._gnome_integration_failed,
            )

        dialog.connect("response", response)
        dialog.present()

    def _gnome_integration_installed(self, result):
        if result.get("enabled"):
            self.gnome_integration_status.set_text(
                tr("Extension Engine activée. Actualisez les écrans; une reconnexion GNOME peut être requise.")
            )
        else:
            self.gnome_integration_status.set_text(
                tr(f"Extension copiée dans {result.get('path')}, mais GNOME demande une activation ou une reconnexion.")
            )
        self.refresh_outputs()
        return False

    def _gnome_integration_failed(self, error):
        self.gnome_integration_status.set_text(tr(f"Installation de l’intégration GNOME impossible : {error}"))
        return False

    def _check_dependencies_from_settings(self, _button=None):
        self._dependency_prompt_shown = False
        self.check_runtime_dependencies()

    def _hud_editor_page(self):
        self.hud_editor_output = Gtk.DropDown.new_from_strings([tr("Réglages globaux (*)")])
        self.hud_editor_output.connect("notify::selected", self._hud_editor_output_changed)
        self.hud_editor_info = Gtk.Label(xalign=0, css_classes=["dim-label"])
        self.hud_editor_canvas = Gtk.DrawingArea(content_width=320, content_height=360,
                                               hexpand=True)
        self.hud_editor_canvas.set_draw_func(self._draw_hud_editor)
        self.hud_editor_drag = Gtk.GestureDrag()
        self.hud_editor_drag.connect("drag-begin", self._hud_editor_drag_begin)
        self.hud_editor_drag.connect("drag-update", self._hud_editor_drag_update)
        self.hud_editor_drag.connect("drag-end", self._hud_editor_drag_end)
        self.hud_editor_canvas.add_controller(self.hud_editor_drag)

        page = self._empty_page(
            tr("Desktop HUD Editor"),
            tr("Widgets indépendants du fond d’écran. Aperçu temporaire ; Appliquer pour enregistrer."),
        )
        page.append(self._settings_row(tr("Écran"), self.hud_editor_output))
        self.hud_editor_model = Gtk.DropDown.new_from_strings(list(HUD_MODELS.values()))
        self.hud_editor_model.connect("notify::selected", self._hud_editor_model_changed)
        page.append(self._settings_row(tr("Modèle visuel"), self.hud_editor_model))
        page.append(Gtk.LinkButton(
            uri="https://github.com/hugo-sants/rain-clock-gnome",
            label=tr("Dédicace : Rain Clock GNOME — Hugo Santos (@hugo-sants)"),
            halign=Gtk.Align.START,
        ))
        page.append(self.hud_editor_info)
        page.append(self.hud_editor_canvas)

        self.hud_editor_enabled = Gtk.Switch(halign=Gtk.Align.END)
        self.hud_editor_enabled.connect("notify::active", self._hud_editor_changed)
        self.hud_editor_x = self._hud_editor_scale(0.0, 1.0, 0.001)
        self.hud_editor_y = self._hud_editor_scale(0.0, 1.0, 0.001)
        self.hud_editor_scale = self._hud_editor_scale(0.5, 2.0, 0.05)
        self.hud_editor_opacity = self._hud_editor_scale(0.0, 1.0, 0.01)
        self.hud_editor_x.connect("value-changed", self._hud_editor_changed)
        self.hud_editor_y.connect("value-changed", self._hud_editor_changed)
        self.hud_editor_scale.connect("value-changed", self._hud_editor_changed)
        self.hud_editor_opacity.connect("value-changed", self._hud_editor_changed)
        self.hud_editor_x_value = Gtk.Label(xalign=0, css_classes=["dim-label"])
        self.hud_editor_y_value = Gtk.Label(xalign=0, css_classes=["dim-label"])
        page.append(self._settings_row(tr("Position X"), self.hud_editor_x))
        page.append(self.hud_editor_x_value)
        page.append(self._settings_row(tr("Position Y"), self.hud_editor_y))
        page.append(self.hud_editor_y_value)

        presets = Gtk.FlowBox(max_children_per_line=3, row_spacing=4, column_spacing=4)
        for label, x, y in (
            ("Top Left", .12, .16), ("Top Center", .5, .16), ("Top Right", .88, .16),
            ("Center Left", .12, .5), ("Center", .5, .5), ("Center Right", .88, .5),
            ("Bottom Left", .12, .84), ("Bottom Center", .5, .84), ("Bottom Right", .88, .84),
        ):
            button = Gtk.Button(label=label)
            button.connect("clicked", self._hud_editor_preset, x, y)
            presets.insert(button, -1)
        page.append(Gtk.Label(label=tr("Presets"), xalign=0, css_classes=["heading"]))
        page.append(presets)

        anchors = ["top-left", "top", "top-right", "left", "center", "right",
                   "bottom-left", "bottom", "bottom-right"]
        self.hud_editor_anchor = Gtk.DropDown.new_from_strings(anchors)
        self.hud_editor_anchor.connect("notify::selected", self._hud_editor_changed)
        page.append(self._settings_row(tr("Anchor"), self.hud_editor_anchor))

        self.hud_editor_avoid = Gtk.CheckButton(label=tr("Éviter les panneaux (peut ajuster la position)"), active=True)
        self.hud_editor_snap = Gtk.CheckButton(label=tr("Alignement automatique"), active=True)
        self.hud_editor_margin = Gtk.SpinButton.new_with_range(0, 200, 1)
        self.hud_editor_avoid.connect("toggled", self._hud_editor_changed)
        self.hud_editor_snap.connect("toggled", self._hud_editor_changed)
        self.hud_editor_margin.connect("value-changed", self._hud_editor_changed)
        page.append(self.hud_editor_avoid)
        page.append(self.hud_editor_snap)
        page.append(self._settings_row(tr("Marge (pixels logiques)"), self.hud_editor_margin))
        page.append(self._settings_row(tr("Échelle"), self.hud_editor_scale))
        page.append(self._settings_row(tr("Opacité"), self.hud_editor_opacity))
        self.hud_editor_24h = Gtk.Switch(halign=Gtk.Align.END)
        self.hud_editor_24h.connect("notify::active", self._hud_editor_changed)
        page.append(self._settings_row(tr("Heure sur 24 h"), self.hud_editor_24h))
        self.hud_editor_date_format = Gtk.DropDown.new_from_strings(
            [tr("Date textuelle"), tr("Date numérique")]
        )
        self.hud_editor_date_format.connect("notify::selected", self._hud_editor_changed)
        page.append(self._settings_row(tr("Format de date"), self.hud_editor_date_format))

        self.hud_editor_elements = {}
        for name, label in (
            ("greeting", "Greeting"), ("day", "Day / Anurati"), ("time", "Time"),
            ("date", "Date"), ("japanese", "Japanese greeting"),
            ("decorative_lines", "Decorative lines"),
        ):
            control = Gtk.CheckButton(label=label, active=True)
            control.connect("toggled", self._hud_editor_changed)
            self.hud_editor_elements[name] = control
            page.append(control)
        self.hud_editor_username = Gtk.Entry(placeholder_text=tr("ムハメト・ケベ"))
        self.hud_editor_username.connect("changed", self._hud_editor_changed)
        page.append(self._settings_row(tr("Username"), self.hud_editor_username))

        self.hud_editor_colors = Gtk.DropDown.new_from_strings([tr("Palette du bureau"), tr("Couleurs fixes personnalisées")])
        self.hud_editor_colors.connect("notify::selected", self._hud_editor_changed)
        page.append(self._settings_row(tr("Colors"), self.hud_editor_colors))
        self.hud_editor_color_entries = {}
        for key, label in (("primary", "Primary"), ("secondary", "Secondary"),
                           ("accent", "Accent"), ("lines", "Lines")):
            if hasattr(Gtk, "ColorDialogButton"):
                entry = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog())
                entry.connect("notify::rgba", self._hud_editor_changed)
            else:
                entry = Gtk.Entry(placeholder_text=tr("#RRGGBB"))
                entry.connect("changed", self._hud_editor_changed)
            self.hud_editor_color_entries[key] = entry
            page.append(self._settings_row(label, entry))

        actions = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        reset = Gtk.Button(label=tr("Valeurs par défaut"))
        cancel = Gtk.Button(label=tr("Annuler"))
        apply = Gtk.Button(label=tr("Appliquer"), css_classes=["suggested-action"])
        reset.connect("clicked", self._hud_editor_reset)
        cancel.connect("clicked", self._hud_editor_cancel)
        apply.connect("clicked", self._hud_editor_apply)
        self.hud_editor_apply_button = apply
        actions.append(reset)
        actions.append(cancel)
        actions.append(apply)
        self.hud_editor_status = Gtk.Label(xalign=0, css_classes=["dim-label"])
        page.append(self.hud_editor_status)
        page.append(actions)
        self._hud_editor_pending = 0
        self._hud_editor_revision = 0
        self.hud_editor_output_names = ["*"]
        self._hud_editor_dragging = False
        self._hud_editor_drag_start = (0.5, 0.5)
        self._hud_editor_settings = {}
        self._hud_editor_persistent_settings = {}
        self._hud_editor_dirty = False
        self._hud_editor_loading = False
        return scrolled_window(child=page, vexpand=True,
                                  hscrollbar_policy=Gtk.PolicyType.NEVER)

    @staticmethod
    def _hud_editor_scale(minimum, maximum, step):
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, minimum, maximum, step)
        scale.set_digits(3)
        return scale

    def _hud_editor_output_name(self):
        index = self.hud_editor_output.get_selected()
        return self.hud_editor_output_names[index] if index < len(self.hud_editor_output_names) else "*"

    def _hud_editor_output_changed(self, *_args):
        if self._hud_editor_loading:
            return
        old = getattr(self, "_hud_editor_active_output", "*")
        if old != self._hud_editor_output_name():
            try:
                self.backend.clear_hud_preview(old)
            except Exception as error:
                self._failed(error)
        self._hud_editor_load(self._hud_editor_output_name())

    def _hud_editor_load(self, output):
        if self._hud_editor_pending:
            GLib.source_remove(self._hud_editor_pending)
            self._hud_editor_pending = 0
        self._hud_editor_revision = self.backend.reserve_hud_preview()
        self._hud_editor_active_output = output
        self._hud_editor_loading = True
        state = self.backend.hud_editor_state(output)
        self._hud_editor_dirty = False
        self._hud_editor_set_controls(state["settings"])
        self._hud_editor_settings = self._hud_editor_collect()
        self._hud_editor_persistent_settings = deepcopy(self._hud_editor_settings)
        self._hud_editor_update_canvas(state)
        self._hud_editor_loading = False
        self._hud_editor_update_dirty()

    def _hud_editor_set_controls(self, settings):
        position = settings.get("position", {})
        self.hud_editor_enabled.set_active(settings.get("enabled", True) is True)
        self.hud_editor_x.set_value(float(position.get("x", .18)))
        self.hud_editor_y.set_value(float(position.get("y", .30)))
        self.hud_editor_scale.set_value(float(settings.get("scale", 1.0)))
        self.hud_editor_opacity.set_value(float(settings.get("opacity", 1.0)))
        models = list(HUD_MODELS)
        model = settings.get("model", "classic")
        self.hud_editor_model.set_selected(models.index(model) if model in models else 0)
        self.hud_editor_24h.set_active(settings.get("use_24h", False) is True)
        self.hud_editor_date_format.set_selected(
            1 if settings.get("date_format") == "numeric" else 0
        )
        anchors = ["top-left", "top", "top-right", "left", "center", "right",
                   "bottom-left", "bottom", "bottom-right"]
        self.hud_editor_anchor.set_selected(
            anchors.index(settings.get("anchor", "center"))
            if settings.get("anchor", "center") in anchors else 4
        )
        self.hud_editor_avoid.set_active(settings.get("avoid_layers", True) is not False)
        self.hud_editor_snap.set_active(settings.get("snap", True) is not False)
        self.hud_editor_margin.set_value(float(settings.get("safe_margin", 24)))
        elements = settings.get("elements", {})
        for name, control in self.hud_editor_elements.items():
            control.set_active(elements.get(name, True) is not False)
        self.hud_editor_username.set_text(str(settings.get("username", "ムハメト・ケベ")))
        colors = settings.get("colors", {})
        modes = {"wallpaper": 0, "system": 0, "custom": 1}
        self.hud_editor_colors.set_selected(modes.get(colors.get("mode"), 0))
        custom = colors.get("custom", {}) if isinstance(colors, dict) else {}
        for key, entry in self.hud_editor_color_entries.items():
            value = custom.get(
                key, custom.get({"primary": "text", "secondary": "muted"}.get(key, key), "")
            )
            if hasattr(entry, "set_rgba"):
                rgba = Gdk.RGBA()
                defaults = {"primary": "#FFFFFF", "secondary": "#CCCCCC", "accent": "#FF5577", "lines": "#CCCCCC"}
                rgba.parse(value if isinstance(value, str) and value else defaults[key])
                entry.set_rgba(rgba)
            else:
                entry.set_text(str(value))
        self._hud_editor_update_model_controls()

    def _hud_editor_model_changed(self, *_args):
        self._hud_editor_update_model_controls()
        self._hud_editor_changed()

    def _hud_editor_update_model_controls(self):
        if not hasattr(self, "hud_editor_elements"):
            return
        model = list(HUD_MODELS)[self.hud_editor_model.get_selected()]
        classic = model == "classic"
        for name in ("japanese",):
            self.hud_editor_elements[name].set_sensitive(classic)
        self.hud_editor_elements["greeting"].set_sensitive(
            model in {"classic", "summit", "madara"}
        )
        self.hud_editor_elements["decorative_lines"].set_sensitive(
            model in {"classic", "summit"}
        )
        self.hud_editor_username.set_sensitive(classic)

    def _hud_editor_collect(self):
        anchors = ["top-left", "top", "top-right", "left", "center", "right",
                   "bottom-left", "bottom", "bottom-right"]
        mode = ("system", "custom")[self.hud_editor_colors.get_selected()]
        custom = {}
        for key, entry in self.hud_editor_color_entries.items():
            if hasattr(entry, "get_rgba"):
                rgba = entry.get_rgba()
                custom[key] = (
                    f"#{round(rgba.red * 255):02X}{round(rgba.green * 255):02X}"
                    f"{round(rgba.blue * 255):02X}"
                )
            else:
                custom[key] = entry.get_text()
        return {
            "enabled": self.hud_editor_enabled.get_active(),
            "model": list(HUD_MODELS)[self.hud_editor_model.get_selected()],
            "use_24h": self.hud_editor_24h.get_active(),
            "date_format": (
                "numeric" if self.hud_editor_date_format.get_selected() == 1 else "text"
            ),
            "position": {"x": self.hud_editor_x.get_value(), "y": self.hud_editor_y.get_value()},
            "anchor": anchors[self.hud_editor_anchor.get_selected()],
            "safe_margin": int(self.hud_editor_margin.get_value()),
            "avoid_layers": self.hud_editor_avoid.get_active(),
            "snap": self.hud_editor_snap.get_active(),
            "scale": self.hud_editor_scale.get_value(),
            "opacity": self.hud_editor_opacity.get_value(),
            "username": self.hud_editor_username.get_text()[:80],
            "elements": {name: control.get_active()
                         for name, control in self.hud_editor_elements.items()},
            "colors": {
                "mode": mode,
                "custom": custom,
            },
        }

    def _hud_editor_changed(self, *_args):
        if self._hud_editor_loading:
            return
        self._hud_editor_revision = self.backend.reserve_hud_preview()
        self._hud_editor_settings = self._hud_editor_collect()
        self._hud_editor_dirty = self._hud_editor_settings != self._hud_editor_persistent_settings
        self._hud_editor_update_dirty()
        if self._hud_editor_pending:
            GLib.source_remove(self._hud_editor_pending)
        self._hud_editor_pending = GLib.timeout_add(75, self._hud_editor_preview)

    def _hud_editor_preview_immediately(self):
        if self._hud_editor_pending:
            GLib.source_remove(self._hud_editor_pending)
            self._hud_editor_pending = 0
        self._hud_editor_preview()

    def _hud_editor_preview(self):
        self._hud_editor_pending = 0
        output = self._hud_editor_active_output
        settings = deepcopy(self._hud_editor_settings)
        revision = self._hud_editor_revision
        self.tasks.run(
            lambda: (self.backend.hud_editor_preview_data(output, settings),
                     self.backend.preview_hud(output, settings, revision)),
            lambda result: self._hud_editor_preview_done(result[0], revision, result[1]),
            self._failed,
        )
        return False

    def _hud_editor_preview_done(self, data, revision, response):
        if revision != self._hud_editor_revision:
            return False
        self._hud_editor_update_canvas(data)
        if not response.get("previewed"):
            self.hud_editor_status.set_text(tr("Aperçu local uniquement : vérifier le service et le support HUD Wayland."))
        return False

    def _hud_editor_update_dirty(self):
        if hasattr(self, "hud_editor_apply_button"):
            self.hud_editor_apply_button.set_sensitive(self._hud_editor_dirty)
        if hasattr(self, "hud_editor_x_value"):
            self.hud_editor_x_value.set_text(tr(f"X = {self.hud_editor_x.get_value():.3f}"))
            self.hud_editor_y_value.set_text(tr(f"Y = {self.hud_editor_y.get_value():.3f}"))

    def _hud_editor_drag_begin(self, _gesture, x, y):
        if self._hud_editor_loading or not getattr(self, "_hud_editor_data", {}).get("monitor"):
            return
        monitor = self._hud_editor_data["monitor"]
        width = max(1, self.hud_editor_canvas.get_width())
        height = max(1, self.hud_editor_canvas.get_height())
        rect = self._hud_editor_data.get("hud_rect")
        if not rect:
            return
        ox, oy, scale = canvas_transform(monitor, width, height)
        if not (ox + rect["x"] * scale <= x <= ox + (rect["x"] + rect["width"]) * scale
                and oy + rect["y"] * scale <= y <= oy + (rect["y"] + rect["height"]) * scale):
            return
        position = self._hud_editor_data["positioning"]["resolved"]
        self._hud_editor_dragging = True
        self._hud_editor_drag_start = (
            float(position.get("x", 0.5)), float(position.get("y", 0.5))
        )

    def _hud_editor_drag_update(self, _gesture, offset_x, offset_y):
        if not self._hud_editor_dragging:
            return
        monitor = self._hud_editor_data.get("monitor")
        if not monitor:
            return
        width = max(1, self.hud_editor_canvas.get_width())
        height = max(1, self.hud_editor_canvas.get_height())
        start_x, start_y = canvas_from_normalized(
            *self._hud_editor_drag_start, monitor, width, height
        )
        x, y = normalized_from_canvas(
            start_x + offset_x, start_y + offset_y, monitor, width, height
        )
        self._hud_editor_loading = True
        self.hud_editor_x.set_value(x)
        self.hud_editor_y.set_value(y)
        self._hud_editor_loading = False
        self._hud_editor_changed()

    def _hud_editor_drag_end(self, gesture, offset_x, offset_y):
        if not self._hud_editor_dragging:
            return
        self._hud_editor_drag_update(gesture, offset_x, offset_y)
        self._hud_editor_dragging = False
        self._hud_editor_preview_immediately()

    def _hud_editor_preset(self, _button, x, y):
        self.hud_editor_x.set_value(x)
        self.hud_editor_y.set_value(y)

    def _hud_editor_reset(self, _button):
        self._hud_editor_loading = True
        self._hud_editor_set_controls(HUD_DEFAULTS)
        self._hud_editor_loading = False
        self._hud_editor_changed()

    def _hud_editor_cancel(self, _button):
        if self._hud_editor_pending:
            GLib.source_remove(self._hud_editor_pending)
            self._hud_editor_pending = 0
        output = self._hud_editor_active_output
        self._hud_editor_revision = self.backend.reserve_hud_preview()
        try:
            self.backend.clear_hud_preview(output)
            self._hud_editor_load(output)
            self.hud_editor_status.set_text(tr("Aperçu annulé."))
        except Exception as error:
            self.hud_editor_status.set_text(tr(f"Annulation impossible : {error}"))

    def _hud_editor_apply(self, _button):
        if self._hud_editor_pending:
            GLib.source_remove(self._hud_editor_pending)
            self._hud_editor_pending = 0
        settings = self._hud_editor_collect()
        self._hud_editor_revision = self.backend.reserve_hud_preview()
        try:
            self.backend.commit_hud_preview(settings, self._hud_editor_active_output)
        except Exception as error:
            self.hud_editor_status.set_text(tr(f"Enregistrement impossible : {error}"))
            return
        self._hud_editor_persistent_settings = deepcopy(settings)
        self._hud_editor_dirty = False
        self._hud_editor_update_dirty()
        self._hud_editor_load(self._hud_editor_active_output)
        self.hud_editor_status.set_text("HUD enregistré et appliqué." if self.backend.hud_live
                                        else "HUD enregistré. Le service HUD doit être démarré pour l’afficher.")

    def _hud_editor_update_canvas(self, data):
        self._hud_editor_data = data
        monitor = data.get("monitor")
        if monitor:
            self.hud_editor_info.set_text(
                tr(f"{monitor['name']} · {monitor['width']}×{monitor['height']} · "
                f"ratio {data['ratio']:.3f}")
            )
        else:
            self.hud_editor_info.set_text(tr("Aucun moniteur détecté."))
        positioning = data.get("positioning", {})
        resolved = positioning.get("resolved", {})
        self.hud_editor_status.set_text(tr("Aperçu temporaire — Appliquer pour enregistrer."))
        if positioning.get("limited"):
            self.hud_editor_status.set_text(tr("Le HUD dépasse l’écran : réduire l’échelle pour le voir entièrement."))
        elif positioning.get("collision"):
            self.hud_editor_status.set_text(
                tr(f"Position ajustée pour les panneaux : X={resolved['x']:.3f}, Y={resolved['y']:.3f}. "
                "Désactiver l’évitement pour conserver la position exacte."))
        elif positioning.get("snapped"):
            self.hud_editor_status.set_text(tr("Position alignée par snap."))
        fonts = data.get("fonts", {})
        render_settings = data.get("render_settings", data.get("settings", {}))
        model = render_settings.get("model", "classic")
        required_fonts = {
            "classic": ("Anurati",),
            "mond": ("Anurati", "Poppins"),
            "summit": ("Electroharmonix", "Outfit"),
            "meenimal": ("Google Sans", "Gilroy-Bold", "Gilroy-SemiBold"),
            "madara": ("Anurati", "Poppins"),
        }[model]
        missing_fonts = [name for name in required_fonts if fonts and not fonts.get(name, True)]
        if missing_fonts:
            self.hud_editor_status.set_text(
                tr(f"Polices absentes ({', '.join(missing_fonts)}) : fallback actif. "
                "Relancer l’installateur pour les ajouter."))
        self._hud_editor_update_dirty()
        self.hud_editor_canvas.queue_draw()

    def _draw_hud_editor(self, _area, context, width, height):
        data = getattr(self, "_hud_editor_data", {})
        monitor = data.get("monitor")
        if not monitor:
            return
        ox, oy, scale = canvas_transform(monitor, width, height)
        context.rectangle(ox, oy, monitor["width"] * scale, monitor["height"] * scale)
        context.set_source_rgba(0.06, 0.07, 0.09, 1)
        context.fill()
        for rect in data.get("layers", []):
            context.rectangle(ox + rect["x"] * scale, oy + rect["y"] * scale,
                              rect["width"] * scale, rect["height"] * scale)
            context.set_source_rgba(0.85, 0.18, 0.35, 0.35)
            context.fill()
        safe = data.get("safe_area")
        if safe:
            context.rectangle(ox + safe["x"] * scale, oy + safe["y"] * scale,
                              safe["width"] * scale, safe["height"] * scale)
            context.set_source_rgba(0.25, 0.75, 0.55, 0.7)
            context.set_line_width(2)
            context.stroke()
        settings = data.get("render_settings", data.get("settings", {}))
        rect = data.get("hud_rect")
        if rect:
            context.save()
            context.rectangle(ox, oy, monitor["width"] * scale, monitor["height"] * scale)
            context.clip()
            context.translate(ox, oy)
            context.scale(scale, scale)
            draw_hud(context, settings, Rect(**rect), data.get("palette"))
            context.restore()

    def _hud_settings_section(self):
        section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10,
                          css_classes=["inspector-section"])
        section.append(Gtk.Label(label=tr("Desktop HUD"), xalign=0,
                                 css_classes=["title-2"]))
        section.append(Gtk.Label(
            label=tr("Horloge et textes indépendants de la lecture du fond d’écran. Les réglages sont réunis dans un seul éditeur."),
            xalign=0, wrap=True, css_classes=["dim-label"],
        ))

        button = Gtk.Button(label=tr("Ouvrir l’éditeur HUD"))
        button.connect("clicked", self._open_hud_editor)
        section.append(button)
        return section

    def _open_hud_editor(self, _button):
        row = self.navigation.get_first_child()
        while row is not None:
            if row.page_name == "hud-editor":
                self.navigation.select_row(row)
                return
            row = row.get_next_sibling()

    @staticmethod
    def _settings_row(label, child):
        allow_page_scroll(child)
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        row.append(Gtk.Label(label=label, xalign=0, css_classes=["heading"]))
        row.append(child)
        return row

    @staticmethod
    def _empty_page(title, subtitle):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=20, margin_bottom=20, margin_start=20, margin_end=20)
        box.append(Gtk.Label(label=title, xalign=0, css_classes=["title-1"]))
        box.append(Gtk.Label(label=subtitle, xalign=0, wrap=True,
                             css_classes=["dim-label"]))
        return box

    def _inspector(self):
        scroll = scrolled_window(width_request=350)
        scroll.add_css_class("inspector-pane")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                      margin_top=20, margin_bottom=20, margin_start=18, margin_end=18)
        box.append(Gtk.Label(label=tr("Inspecteur"), xalign=0, css_classes=["title-2"]))
        self.preview = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, height_request=190,
                                   css_classes=["inspector-preview"])
        box.append(self.preview)
        self.selected_label = Gtk.Label(label=tr("Sélectionnez un wallpaper"), xalign=0,
                                        wrap=True, css_classes=["heading"])
        self.media_details = Gtk.Label(label="", xalign=0, wrap=True,
                                       css_classes=["dim-label"])
        box.append(self.selected_label)
        box.append(self.media_details)
        self.attribution_details = Gtk.Label(
            label="", xalign=0, wrap=True, selectable=True,
            css_classes=["dim-label"],
        )
        box.append(self.attribution_details)
        self.runtime_details = Gtk.Label(label="", xalign=0, wrap=True, css_classes=["dim-label"])
        box.append(self.runtime_details)
        self.decoding_status = Gtk.Label(label=tr("Décodage : en attente"), xalign=0, wrap=True, css_classes=["dim-label"])
        box.append(self.decoding_status)
        import_project = Gtk.Button(label=tr("Ajouter un projet local…"))
        import_project.connect("clicked", self._choose_project)
        box.append(import_project)
        self.output = Gtk.DropDown.new_from_strings([tr("Tous les écrans (*)")])
        self.output.connect("notify::selected", self._fit_mode_for_output_changed)
        box.append(self._section("Écran", self.output))
        self.output_status = Gtk.Label(label=tr("Détection des écrans…"), xalign=0,
                                       wrap=True, css_classes=["dim-label"])
        box.append(self.output_status)
        self.target_desktop = Gtk.CheckButton(label=tr("Bureau"), active=True)
        self.target_screensaver = Gtk.CheckButton(label=tr("Écran de veille"), active=False)
        self.target_lockscreen = Gtk.CheckButton(label=tr("Écran de verrouillage"), active=False)
        targets_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        targets_box.append(self.target_desktop)
        targets_box.append(self.target_screensaver)
        targets_box.append(self.target_lockscreen)
        box.append(self._section("Appliquer sur", targets_box))
        box.append(Gtk.Label(
            label=tr("Sous GNOME, la veille utilise le délai d’inactivité et l’image fixe de l’écran de verrouillage; GNOME ne propose pas de fond animé distinct pour la veille."),
            xalign=0, wrap=True, css_classes=["dim-label"],
        ))
        fit_modes = ["cover", "contain", "stretch"]
        fit_labels = ["Remplir l’écran (recadrer)", "Afficher l’image entière", "Étendre l’image"]
        self.fit_mode = Gtk.DropDown.new_from_strings(fit_labels)
        saved_fit_mode = self.backend.config.selected_profile.get("fit_mode", "cover")
        self.fit_mode.set_selected(fit_modes.index(saved_fit_mode) if saved_fit_mode in fit_modes else 0)
        self.fit_mode.connect("notify::selected", self._fit_mode_changed)
        box.append(self._section("Dimensionnement des images et vidéos", self.fit_mode))
        apply_button = Gtk.Button(label=tr("Appliquer le fond"),
                                  css_classes=["suggested-action", "pill"])
        self.apply_button = apply_button
        apply_button.connect("clicked", self._action_clicked, "apply")
        box.append(apply_button)
        box.append(Gtk.Label(label=tr("Lecture du fond actif sur l’écran choisi"), xalign=0, wrap=True))
        buttons = Gtk.Box(spacing=6, homogeneous=True)
        for label, action in (("Pause", "pause"), ("Reprendre", "resume"),
                              ("Relancer", "restart"), ("Arrêter", "stop")):
            button = Gtk.Button(label=label)
            button.connect("clicked", self._action_clicked, action)
            buttons.append(button)
        box.append(buttons)
        self.favorite = Gtk.ToggleButton(label=tr("☆ Favori"))
        self.favorite.connect("toggled", self._favorite_changed)
        box.append(self.favorite)
        self.delete_button = Gtk.Button(label=tr("Mettre à la corbeille…"),
                                        css_classes=["destructive-action"], sensitive=False)
        self.delete_button.connect("clicked", lambda _button: self._confirm_delete(self.selected))
        box.append(self.delete_button)
        self.optimize_button = Gtk.Button(label=tr("Optimiser en 1080p H.264"), sensitive=False)
        self.optimize_button.set_tooltip_text(
            tr("Convertir une vidéo lourde (ex. 4K AV1) en 1080p H.264 décodée matériellement (VA-API) sans supprimer l’original")
        )
        self.optimize_button.connect("clicked", lambda _button: self._optimize_selected())
        box.append(self.optimize_button)
        self.volume = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        self.volume.set_value(0)
        self.volume.connect("change-value", self._scale_changed, "volume")
        box.append(self._section("Volume", self.volume))
        self.speed = Gtk.DropDown.new_from_strings(["0.5×", "0.75×", "1×", "1.25×", "1.5×"])
        self.speed.set_selected(2)
        self.speed.connect("notify::selected", self._speed_changed)
        box.append(self._section("Vitesse", self.speed))
        self.mute = Gtk.Switch(active=True, halign=Gtk.Align.START)
        self.mute.connect("notify::active", self._switch_changed, "mute")
        self.loop = Gtk.Switch(active=True, halign=Gtk.Align.START)
        self.loop.connect("notify::active", self._switch_changed, "loop")
        box.append(self._section("Muet", self.mute))
        box.append(self._section("Boucle", self.loop))
        self.profile = Gtk.DropDown.new_from_strings([
            tr("AUTO · Détection matérielle"), tr("ECO · 24 FPS · 720p max"),
            tr("BALANCED · 30 FPS · 720p max"), tr("PERFORMANCE · 60 FPS · 1440p max"),
            tr("ULTRA · sans limite de rendu"), tr("QUALITY · qualité sans limite"),
        ])
        self.profile.set_tooltip_text(
            tr("Auto choisit une limite selon la mémoire, le GPU, les écrans et l’alimentation. "
               "Le décodage matériel réel dépend du fichier et du pilote.")
        )
        self.profile.connect("notify::selected", self._profile_changed)
        box.append(self._section("Performance", self.profile))
        self.theme_mode = Gtk.DropDown.new_from_strings([tr("Désactivé"), tr("À l’application"), tr("Toujours")])
        mode = self.backend.config.theme_sync.get("mode", "on_apply")
        self.theme_mode.set_selected(("off", "on_apply", "always").index(mode) if mode in {"off", "on_apply", "always"} else 1)
        box.append(self._section("Synchronisation du thème", self.theme_mode))
        self.saturation = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -100, 100, 1)
        self.saturation.connect("change-value", self._color_changed)
        box.append(self._section("Couleurs · saturation", self.saturation))
        save = Gtk.Button(label=tr("Enregistrer les réglages de lecture"))
        save.set_tooltip_text(tr("Mémoriser volume, muet, vitesse, boucle et performance pour les prochaines lectures"))
        save.connect("clicked", self._save_playback_settings)
        box.append(save)
        self.status = Gtk.Label(label="", xalign=0, wrap=True, css_classes=["dim-label"])
        box.append(self.status)
        scroll.set_child(box)
        return scroll

    @staticmethod
    def _section(title, child):
        allow_page_scroll(child)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6,
                      css_classes=["inspector-section"])
        box.append(Gtk.Label(label=title, xalign=0, css_classes=["heading"]))
        box.append(child)
        return box

    def _page_selected(self, _list, row):
        if row is None:
            return
        if row.page_name != "discover":
            self._suspend_browser()
        self.pages.set_visible_child_name(row.page_name)
        show_page_filters = row.page_name in {"library", "favorites", "live", "images", "scenes"}
        self.page_filter_bar.set_visible(show_page_filters)
        self.search.set_visible(show_page_filters)
        self.media_filter.set_visible(row.page_name in {"library", "favorites"})
        self.inspector_split.set_show_sidebar(
            row.page_name in {"library", "favorites", "live", "images", "scenes"}
        )
        if row.page_name in {"library", "favorites", "live", "images", "scenes"}:
            self.reload(scan=False)
        elif row.page_name == "discover":
            if self._browser_initialized and self.discover_stack.get_visible_child_name() == "browser":
                self._start_browser()
            if not self.recommendations_loaded:
                self._load_recommendations()
        elif row.page_name == "playlists":
            self._refresh_playlists()
        elif row.page_name == "recent":
            self._refresh_recent()
        elif row.page_name == "trash":
            self._refresh_trash()
        elif row.page_name == "monitors":
            self.refresh_outputs()
        elif row.page_name == "settings":
            self._diagnose_downloader()
        elif row.page_name == "hud-editor":
            self._hud_editor_load(self._hud_editor_output_name())

    def reload(self, *, scan):
        self._library_generation += 1
        generation = self._library_generation
        self._wallpaper_render_generation += 1
        query = self.search.get_text() if hasattr(self, "search") else ""
        kinds = ("all", "video", "image", "scene", "web")
        kind = kinds[self.media_filter.get_selected()] if hasattr(self, "media_filter") else "all"
        page = self.pages.get_visible_child_name()
        self._busy("Chargement de la bibliothèque…")
        self.tasks.run(
            lambda: self._load_library_data(scan, query, kind, page),
            lambda result: self._library_loaded(generation, result),
            lambda error: self._library_failed(generation, error),
        )

    def _load_library_data(self, scan, query, kind, page):
        if scan:
            self.backend.refresh_library(scan=True)
        if page == "favorites":
            items = self.backend.search(query, kind=kind, favorites=True)
        elif page in self.type_flows:
            media_kind = {"live": "video", "images": "image", "scenes": "scene"}[page]
            items = self.backend.search(query, kind=media_kind)
        else:
            page = "library"
            items = self.backend.search(query, kind=kind)
        return page, items

    def _library_loaded(self, generation, result):
        if generation != self._library_generation:
            return False
        page, items = result
        if page != self.pages.get_visible_child_name():
            return False
        flow = {
            "library": self.library_flow,
            "favorites": self.favorite_flow,
            **self.type_flows,
        }[page]
        self._fill_flow(flow, items)
        if page == "library":
            self.library_count.set_text(tr(f"{len(items)} média(s)"))
        self._busy(f"{len(items)} wallpaper(s)")
        return False

    def _library_failed(self, generation, error):
        if generation != self._library_generation:
            return False
        return self._failed(error)

    def _fill_flow(self, flow, items):
        self._wallpaper_render_generation += 1
        generation = self._wallpaper_render_generation
        position = 0
        while child := flow.get_first_child():
            flow.remove(child)

        def append_batch():
            nonlocal position
            if generation != self._wallpaper_render_generation:
                return False
            stop = min(position + 24, len(items))
            for item in items[position:stop]:
                flow.append(
                    WallpaperCard(item, self.select, self.apply_item, self._context_menu)
                )
            position = stop
            return position < len(items)

        GLib.idle_add(append_batch)

    def select(self, item):
        self.selected = item
        self.apply_button.set_sensitive(item.media_type.value in {"video", "image"})
        self.delete_button.set_sensitive(True)
        if hasattr(self, "optimize_button"):
            self.optimize_button.set_sensitive(item.media_type.value == "video")
        self.selected_label.set_text(item.title)
        self.media_details.set_text(_details(item))
        self.attribution_details.set_text(_attribution_details(item))
        self.runtime_details.set_text(tr("Diagnostic runtime…"))
        self.tasks.run(lambda: self.backend.runtime_diagnostic(item.id),
                       lambda result: self._runtime_diagnostic_loaded(item.id, result), self._failed)
        self.favorite.handler_block_by_func(self._favorite_changed)
        self.favorite.set_active(item.favorite)
        self.favorite.set_label("★ Favori" if item.favorite else "☆ Favori")
        self.favorite.handler_unblock_by_func(self._favorite_changed)
        preview = item.thumbnail_path if item.thumbnail_path and item.thumbnail_path.is_file() else (
            item.path if item.media_type.value == "image" else None
        )
        if preview:
            _set_scaled_picture(self.preview, preview, 640, 360)
        else:
            self.preview.set_paintable(None)
            if item.media_type.value in {"video", "image"} and item.id not in self.thumbnail_requests:
                self.thumbnail_requests.add(item.id)
                self.tasks.run(
                    lambda: self.backend.ensure_thumbnail(item.id),
                    lambda path, item_id=item.id: self._thumbnail_loaded(item_id, path),
                    self._failed,
                )

    def _choose_project(self, _button):
        chooser = Gtk.FileChooserNative(title=tr("Dossier du projet Wallpaper Engine"), transient_for=self,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER,
                                       accept_label="Ajouter", cancel_label="Annuler")
        def selected(dialog, response):
            if response == Gtk.ResponseType.ACCEPT:
                path = dialog.get_file().get_path()
                self.tasks.run(lambda: self.backend.import_project(path),
                               lambda item: (self.reload(scan=False), self.select(item)), self._failed)
            dialog.destroy()
        chooser.connect("response", selected)
        chooser.show()

    def _runtime_diagnostic_loaded(self, wallpaper_id, result):
        if self.selected is None or self.selected.id != wallpaper_id:
            return False
        self.apply_button.set_sensitive(bool(result.get("runtime_ready")))
        self.runtime_details.set_text(
            tr(f"Type : {result.get('type', 'unknown')}\n"
            f"Moteur : {result.get('runtime') or 'indéterminé'}\n"
            f"Runtime : {'disponible' if result.get('runtime_available') else 'indisponible'}\n"
            f"Prêt : {'oui' if result.get('runtime_ready') else 'non'}\n"
            f"Compatibilité : { {'unknown': 'inconnue', 'incompatible': 'incompatible', 'compatible': 'compatible', 'partial': 'partielle'}.get(result.get('compatibility'), 'inconnue')}\n"
            f"{result.get('reason') or ''}"))
        return False

    def _thumbnail_loaded(self, item_id, path):
        self.thumbnail_requests.discard(item_id)
        if self.selected is not None and self.selected.id == item_id:
            _set_scaled_picture(self.preview, path, 640, 360)
        self.reload(scan=False)
        return False

    def _selected_apply_targets(self):
        targets = []
        if getattr(self, "target_desktop", None) is None or self.target_desktop.get_active():
            targets.append("desktop")
        if getattr(self, "target_screensaver", None) is not None and self.target_screensaver.get_active():
            targets.append("screensaver")
        if getattr(self, "target_lockscreen", None) is not None and self.target_lockscreen.get_active():
            targets.append("lockscreen")
        return tuple(targets)

    def apply_item(self, item):
        self.select(item)
        apply_targets = self._selected_apply_targets()
        if not apply_targets:
            self.status.set_text(tr("Sélectionnez au moins une destination : Bureau, Veille ou Verrouillage."))
            return
        theme_modes = ("off", "on_apply", "always")
        profiles = ("auto", "eco", "balanced", "performance", "ultra", "quality")
        output = self._output()
        theme = theme_modes[self.theme_mode.get_selected()]
        profile = profiles[self.profile.get_selected()]
        fit_mode = ("cover", "contain", "stretch")[self.fit_mode.get_selected()]
        self._dispatch(
            lambda: self.backend.apply(
                item.id, output,
                theme_mode=theme,
                performance_profile=profile,
                fit_mode=fit_mode,
                apply_targets=apply_targets,
            ),
            "Demande traitée — consultez les résultats par écran",
            after=lambda: (
                getattr(self, "_refresh_decoding_status", lambda: None)(),
                self._update_applied_summary(item, output),
                self._apply_dynamic_theme_css(),
            ),
        )

    def _context_menu(self, card, x, y):
        menu = Gtk.Popover()
        menu.set_parent(card)
        actions = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        button = Gtk.Button(label=tr("Ajouter à la première playlist"))
        button.connect("clicked", lambda _button: self._add_first_playlist(card.item))
        actions.append(button)
        delete = Gtk.Button(label=tr("Mettre à la corbeille…"), css_classes=["destructive-action"])
        delete.connect("clicked", lambda _button: (menu.popdown(), self._confirm_delete(card.item)))
        actions.append(delete)
        menu.set_child(actions)
        menu.popup()

    def _confirm_delete(self, item):
        if item is None:
            return
        dialog = Adw.MessageDialog(
            transient_for=self, heading=tr("Supprimer ce fond d’écran ?"),
            body=tr(f"{item.title}\n\n{item.path}\n\nLe fichier (ou le dossier du projet) sera déplacé dans la corbeille. Les fonds affectés à un écran sont protégés."))
        dialog.add_response("cancel", "Annuler")
        dialog.add_response("delete", "Mettre à la corbeille")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        def response(_dialog, choice):
            if choice == "delete":
                self._dispatch(lambda: self.backend.delete_wallpaper(item.id),
                               "Fond déplacé dans la corbeille", refresh=True,
                               after=lambda: self._deleted(item.id))
        dialog.connect("response", response)
        dialog.present()

    def _deleted(self, wallpaper_id):
        if self.selected is not None and self.selected.id == wallpaper_id:
            self.selected = None
            self.delete_button.set_sensitive(False)
            if hasattr(self, "optimize_button"):
                self.optimize_button.set_sensitive(False)
            self.selected_label.set_text(tr("Sélectionnez un wallpaper"))
            self.preview.set_paintable(None)
            self.media_details.set_text("")
            self.attribution_details.set_text("")
            self.runtime_details.set_text("")

    def _optimize_selected(self):
        if not self.selected:
            return
        wallpaper_id = self.selected.id
        self._dispatch(
            lambda: self.backend.optimize_video(wallpaper_id, resolution="1080p", codec="h264"),
            tr("Optimisation H.264 demandée au service; l’original reste disponible"),
            refresh=True,
        )

    def _action_clicked(self, _button, action):
        if action == "apply":
            if self.selected:
                self.apply_item(self.selected)
            return
        self._playback_action(action, message=f"{action} envoyé")

    def _favorite_changed(self, button):
        if not self.selected:
            return
        value = button.get_active()
        button.set_label("★ Favori" if value else "☆ Favori")
        wallpaper_id = self.selected.id
        self._dispatch(lambda: self.backend.set_favorite(wallpaper_id, value),
                       "Favori enregistré", refresh=True)

    def _scale_changed(self, _scale, _scroll, value, action):
        clamped = max(0, min(100, int(round(value)))) if action == "volume" else value
        self._playback_action(action, clamped)
        return False

    def _speed_changed(self, dropdown, _param):
        values = (0.5, 0.75, 1.0, 1.25, 1.5)
        self._playback_action("speed", values[dropdown.get_selected()], "Vitesse appliquée")

    def _switch_changed(self, switch, _param, action):
        self._playback_action(action, switch.get_active())

    def _profile_changed(self, dropdown, _param):
        values = ("auto", "eco", "balanced", "performance", "ultra", "quality")
        self._playback_action("profile", values[dropdown.get_selected()], "Profil appliqué")

    def _color_changed(self, _scale, _scroll, value):
        color = {"name": "GUI", "saturation": max(-100, min(100, int(round(value))))}
        self._playback_action("color", color, "Couleurs appliquées")
        return False

    def _save_playback_settings(self, _button):
        settings = {"volume": int(self.volume.get_value()), "muted": self.mute.get_active(),
                    "speed": (0.5, 0.75, 1.0, 1.25, 1.5)[self.speed.get_selected()],
                    "loop": self.loop.get_active(),
                    "performance_profile": ("auto", "eco", "balanced", "performance", "ultra", "quality")[self.profile.get_selected()]}
        self._playback_action("save", settings, "Réglages enregistrés pour les prochaines lectures")

    def _playback_action(self, action, value=None, message="Réglage appliqué"):
        output = self._output()
        self._dispatch(
            lambda: self.backend.playback(action, output, value),
            message,
            after=getattr(self, "_refresh_decoding_status", None),
        )

    def _refresh_decoding_status(self):
        if not hasattr(self, "decoding_status"):
            return
        output = self._output()
        self.tasks.run(
            lambda: self.backend.decoding_status(output),
            self._decoding_status_loaded,
            lambda _err: False,
        )

    def _decoding_status_loaded(self, info):
        if hasattr(self, "decoding_status") and isinstance(info, dict):
            self.decoding_status.set_text(info.get("label") or "Décodage : inconnu")
        return False

    def _output(self):
        index = self.output.get_selected()
        return self.output_names[index] if index < len(self.output_names) else "*"

    def _fit_mode_for_output_changed(self, *_args):
        if not hasattr(self, "fit_mode"):
            return
        output = self._output()
        outputs = self.backend.config.outputs
        profile = outputs.get(output, {}) if output != "*" else self.backend.config.selected_profile
        fit_modes = ("cover", "contain", "stretch")
        mode = profile.get("fit_mode", "cover")
        self.fit_mode.set_selected(fit_modes.index(mode) if mode in fit_modes else 0)

    def _fit_mode_changed(self, dropdown, _param):
        modes = ("cover", "contain", "stretch")
        index = dropdown.get_selected()
        if 0 <= index < len(modes):
            self._playback_action("fit", modes[index], "Dimensionnement appliqué et enregistré")

    def refresh_outputs(self):
        self.tasks.run(self.backend.outputs, self._outputs_loaded, self._failed)

    def _outputs_loaded(self, monitors):
        self.output_names = ["*", *(item.name for item in monitors)]
        labels = ["Tous les écrans (*)", *(item.name for item in monitors)]
        self.output.set_model(Gtk.StringList.new(labels))
        self._update_applied_summary()
        diagnostic = getattr(self.backend, "monitor_error", None)
        unsupported_desktop = False
        missing_backend = False
        try:
            from .system_integration import detect_environment
            env_info = detect_environment()
            desktop_label = f"{env_info.desktop} ({env_info.video_backend})"
            unsupported_desktop = not env_info.supports_video_wallpaper and env_info.compositor != "hyprland"
            missing_backend = not env_info.supports_video_wallpaper
            if hasattr(self, "fit_mode"):
                fit_supported = env_info.video_backend in {
                    "mpvpaper", "plasma_plugin", "gnome_wayland", "x11_mpv",
                }
                self.fit_mode.set_sensitive(fit_supported)
                if not fit_supported and env_info.video_backend == "walpe":
                    self.fit_mode.set_tooltip_text(
                        tr("WalPE ne permet pas encore de choisir le mode de cadrage depuis Engine.")
                    )
            if hasattr(self, "gnome_integration_status") and env_info.desktop == "GNOME" and env_info.session_type == "wayland":
                self.gnome_integration_status.set_text(
                    "Extension Engine installée et active. Le lecteur MPV et son état restent gérés par Engine."
                    if env_info.video_backend == "gnome_wayland" else
                    "Extension Engine active, mais MPV est absent. Installez MPV pour lire les fonds GNOME Wayland."
                    if env_info.extension_enabled else
                    "Extension Engine absente ou inactive. Installez-la et activez-la ici pour lire les fonds GNOME Wayland."
                )
        except Exception:
            desktop_label = "bureau"
        if unsupported_desktop:
            if env_info.desktop == "GNOME" and env_info.session_type == "wayland":
                status = (
                    "MPV est requis pour lire les fonds d’écran GNOME Wayland. Installez-le depuis "
                    "Réglages → Dépendances système."
                    if env_info.extension_enabled else
                    "L’intégration native Engine n’est pas active. Ouvrez Réglages → "
                    "Intégration GNOME Wayland d’Engine pour l’installer et l’activer."
                )
            else:
                status = f"Aucun moteur Engine n’est configuré pour {desktop_label}."
        elif missing_backend:
            status = "mpvpaper est requis pour appliquer un fond d’écran sous Hyprland."
        elif diagnostic:
            status = f"Détection impossible : {diagnostic}"
        elif not monitors:
            status = f"Aucun écran compatible détecté sur {desktop_label}. Vérifiez la session graphique active."
        else:
            status = f"{len(monitors)} écran(s) détecté(s) — {desktop_label}."
        self.output_status.set_text(status)
        self._refresh_decoding_status()
        if hasattr(self, "monitor_status"):
            self.monitor_status.set_text(status)
        while child := self.monitor_list.get_first_child():
            self.monitor_list.remove(child)
        for monitor in monitors:
            resolution = f"{monitor.width or '?'}×{monitor.height or '?'} · {monitor.refresh_rate or '?'} Hz"
            self.monitor_list.append(Adw.ActionRow(title=monitor.name, subtitle=resolution))
        if hasattr(self, "hud_editor_output"):
            names = ["*", *(item.name for item in monitors)]
            if names != self.hud_editor_output_names:
                previous = self._hud_editor_output_name()
                self._hud_editor_loading = True
                self.hud_editor_output_names = names
                self.hud_editor_output.set_model(Gtk.StringList.new(
                    ["Réglages globaux (*)", *(item.name for item in monitors)]))
                self.hud_editor_output.set_selected(names.index(previous) if previous in names else 0)
                self._hud_editor_loading = False
                if previous not in names or not self._hud_editor_settings:
                    self._hud_editor_output_changed()
        return False

    def _create_playlist(self, _button):
        name = self.playlist_name.get_text().strip()
        if name:
            self._dispatch(lambda: self.backend.create_playlist(name), "Playlist créée",
                           after=self._refresh_playlists)

    def _refresh_playlists(self):
        self.tasks.run(
            lambda: [(playlist, len(self.backend.playlists.items(playlist.id)))
                     for playlist in self.backend.playlists.list()],
            self._playlists_loaded, self._failed,
        )

    def _playlists_loaded(self, playlists):
        while child := self.playlist_list.get_first_child():
            self.playlist_list.remove(child)
        for playlist, count in playlists:
            row = Adw.ActionRow(title=playlist.name,
                                subtitle=tr(f"{count} élément(s) · {playlist.mode.value}"))
            play = Gtk.Button(icon_name="media-skip-forward-symbolic", valign=Gtk.Align.CENTER)
            play.connect("clicked", lambda _button, pid=playlist.id: self._play_next(pid))
            row.add_suffix(play)
            self.playlist_list.append(row)
        return False

    def _add_first_playlist(self, item):
        def add():
            lists = self.backend.playlists.list()
            if not lists:
                raise ValueError("Créez d’abord une playlist")
            return self.backend.add_to_playlist(lists[0].id, item.id)
        self._dispatch(add,
                       "Ajouté à la playlist", after=self._refresh_playlists)

    def _play_next(self, playlist_id):
        self._dispatch(lambda: self.backend.play_next(playlist_id, self._output()),
                       "Wallpaper suivant appliqué", after=self._refresh_recent)

    def _refresh_recent(self):
        def load():
            result = []
            for entry in self.backend.history.list(limit=100):
                wallpaper = (self.backend.library.get(entry.wallpaper_id)
                             if entry.wallpaper_id else None)
                result.append((entry, wallpaper))
            return result
        self.tasks.run(load, self._recent_loaded, self._failed)

    def _recent_loaded(self, entries):
        while child := self.recent_list.get_first_child():
            self.recent_list.remove(child)
        for entry, wallpaper in entries:
            self.recent_list.append(Adw.ActionRow(
                title=wallpaper.title if wallpaper else "Wallpaper indisponible",
                subtitle=tr(f"{entry.output} · {entry.started_at:%Y-%m-%d %H:%M} · {entry.reason}"),
            ))
        return False

    def _refresh_trash(self):
        self.trash_status.set_text(tr("Chargement de la corbeille…"))
        self.tasks.run(self.backend.list_trash, self._trash_loaded, self._failed)

    def _trash_loaded(self, items):
        while child := self.trash_list.get_first_child():
            self.trash_list.remove(child)
        if not items:
            self.trash_status.set_text(tr("La corbeille est vide pour vos dossiers de bibliothèque."))
            return False
        self.trash_status.set_text(tr(f"{len(items)} élément(s) dans la corbeille."))
        for entry in items:
            row = Adw.ActionRow(
                title=entry["title"],
                subtitle=tr(f"{entry['original_path']} · {entry['deletion_date']}"),
            )
            restore = Gtk.Button(label=tr("Restaurer"), valign=Gtk.Align.CENTER, css_classes=["suggested-action"])
            restore.connect("clicked", lambda _button, name=entry["name"]: self._restore_trash_item(name))
            row.add_suffix(restore)
            self.trash_list.append(row)
        return False

    def _restore_trash_item(self, trash_name):
        self._dispatch(
            lambda: self.backend.restore_from_trash(trash_name),
            "Élément restauré dans la bibliothèque",
            after=self._refresh_trash,
        )

    def _cache_stats(self, _button):
        manager = CacheManager(self.backend.paths)
        self.tasks.run(manager.stats, self._cache_loaded, self._failed)

    def _cache_loaded(self, stats):
        size = stats["total_size"]
        self.cache_label.set_text(tr(f"Cache : {size / (1024 * 1024):.1f} MiB"))
        return False

    def _diagnose_downloader(self, _button=None):
        self.downloader_diagnostic.set_text(tr("Vérification du téléchargeur…"))
        self.tasks.run(
            self.backend.discovery_download_diagnostics,
            self._downloader_diagnostic_ready,
            lambda error: self.downloader_diagnostic.set_text(tr(f"Erreur : {error}")) or False,
        )

    def _downloader_diagnostic_ready(self, data):
        mark = lambda value: "✓" if value else "✗"
        profile = data["profile"]
        self.downloader_diagnostic.set_text(
            tr(f"yt-dlp  {mark(data['yt_dlp'])}  {data['yt_dlp_version']}\n"
            f"Environnement privé  {mark(data['private_environment'])}\n"
            f"Runtime JavaScript  {mark(data['javascript_runtime'])}  "
            f"{data['javascript_runtime_name']} {data['javascript_runtime_version']}\n"
            f"FFmpeg  {mark(data['ffmpeg'])}\n"
            f"Session Firefox  {mark(data['firefox_session'])}\n"
            f"Qualité automatique  {profile.target_height}p · {profile.reason}")
        )
        return False

    def _dispatch(self, operation, message, *, refresh=False, after=None):
        self._busy("Application…")

        def done(_result):
            text = message
            if isinstance(_result, dict) and isinstance(_result.get("outputs"), dict):
                text = " · ".join(f"{screen}: " + ("OK" if result.get("ok") else result.get("error", "échec"))
                                  for screen, result in _result["outputs"].items() if isinstance(result, dict)) or message
            self._busy(text)
            if refresh:
                self.reload(scan=False)
            if after:
                after()
            return False

        self.commands.run(operation, done, self._failed)

    def _busy(self, text):
        self.status.set_text(text)

    def _failed(self, error):
        self._busy(f"Erreur : {error}")
        return False

    def _apply_dynamic_theme_css(self):
        palette_file = self.backend.paths.palette_dir / "current.json"
        if not palette_file.is_file():
            return
        try:
            data = json.loads(palette_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        colors = data.get("colors") if isinstance(data, dict) else None
        accent = colors[0] if isinstance(colors, list) and colors else None
        if not isinstance(accent, str) or not accent.startswith("#"):
            return
        display = Gdk.Display.get_default()
        if display is None:
            return
        if self._dynamic_theme_provider is None:
            self._dynamic_theme_provider = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(
                display, self._dynamic_theme_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 2
            )
        self._dynamic_theme_provider.load_from_string(
            f"@define-color accent_bg_color {accent}; @define-color accent_color {accent};"
        )

    def _update_applied_summary(self, item=None, output="*"):
        if not hasattr(self, "applied_summary"):
            return
        try:
            from .system_integration import detect_environment
            env_info = detect_environment()
            env_tag = f"{env_info.desktop} · {env_info.video_backend}"
        except Exception:
            env_tag = "bureau"
        if item is not None:
            kind_label = {"image": "Image", "video": "Vidéo", "scene": "Scène", "web": "Web"}.get(
                item.media_type.value, item.media_type.value
            )
            self.applied_summary.set_text(
                tr(f"Actif ({env_tag}) · {kind_label} · {output} : {item.title}")
            )
            return
        self.applied_summary.set_text(tr(f"Bureau ({env_tag}) · prêt"))

    def _close(self, _window):
        self._library_generation += 1
        self._wallpaper_render_generation += 1
        if self.download_in_progress:
            self._download_cancel_event.set()
            callback = self._download_cancel_callback
            if callback is not None:
                try:
                    callback()
                except Exception:
                    pass
        self.download_in_progress = False
        self._end_download_progress()
        self._cancel_steam_wait(silent=True)
        if hasattr(self, "_hud_editor_active_output"):
            if self._hud_editor_pending:
                GLib.source_remove(self._hud_editor_pending)
                self._hud_editor_pending = 0
            self._hud_editor_revision = self.backend.reserve_hud_preview()
            try:
                self.backend.clear_hud_preview(self._hud_editor_active_output)
            except Exception:
                pass
        self.commands.close()
        self.download_tasks.close()
        self.tasks.close()
        # Adw.Application can remain registered on the session bus after its
        # only window closes, so a later launch is sent to an invisible process.
        # Quit the GUI process after GTK finishes destroying this window; the
        # wallpaper renderer is managed by the separate user service.
        application = self.get_application()
        if application is not None:
            GLib.idle_add(
                lambda: (application.quit(), GLib.SOURCE_REMOVE)[1]
            )
        return False

    def check_runtime_dependencies(self):
        """Offer a deliberate Polkit-mediated install for missing runtime packages."""
        if self._dependency_prompt_shown:
            return False
        self._dependency_prompt_shown = True
        try:
            diagnostics = dependency_advisor.inspect_dependencies()
        except Exception as error:
            self._dependency_prompt_shown = False
            self.output_status.set_text(tr(f"Vérification des dépendances impossible : {error}"))
            return False
        required = diagnostics["missing_required"]
        optional = diagnostics["missing_optional"]
        if not required and not optional:
            return False

        all_missing = required + optional
        lines = [f"• {item['package']} — {item['reason']}" for item in all_missing]
        body = "Dépendances manquantes :\n" + "\n".join(lines)
        if diagnostics["installable"]:
            body += "\n\nL’installation sera demandée via le gestionnaire de paquets du système."
        else:
            packages = " ".join(dict.fromkeys(item["package"] for item in all_missing))
            manager = diagnostics.get("recommended_install_command")
            if manager == "apt-get":
                command = f"sudo apt-get install --no-install-recommends -y -- {packages}"
            elif manager == "dnf":
                command = f"sudo dnf install -y -- {packages}"
            elif manager == "pacman":
                command = f"sudo pacman -S --needed {packages}"
            else:
                command = packages
            body += ("\n\nAucune élévation Polkit utilisable n’a été détectée. "
                     f"Commande suggérée (à exécuter vous-même) : {command}")

        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=tr("Compléter les dépendances de MPVpaper Engine ?"),
            body=body,
        )
        if diagnostics["installable"]:
            if required:
                dialog.add_response("required", "Installer les requises")
                dialog.set_response_appearance("required", Adw.ResponseAppearance.SUGGESTED)
            dialog.add_response("all", "Tout installer" if required else "Installer")
        dialog.add_response("later", "Plus tard")
        dialog.set_default_response("later")
        dialog.set_close_response("later")

        def response(_dialog, choice):
            if choice not in {"required", "all"}:
                if required:
                    self.output_status.set_text(
                        tr("Dépendances requises manquantes — choisissez l’installation pour activer les fonctions concernées.")
                    )
                return
            try:
                command = dependency_advisor.install_command(
                    diagnostics, include_optional=choice == "all"
                )
            except (ValueError, OSError) as error:
                self.output_status.set_text(tr(f"Installation indisponible : {error}"))
                return
            if not command:
                self._dependencies_installed("Aucun paquet à installer.")
                return
            self.output_status.set_text(
                tr("Installation des dépendances en cours… Confirmez la demande Polkit.")
            )
            self.tasks.run(
                lambda: dependency_advisor.run_install(command),
                self._dependencies_installed,
                self._dependency_install_failed,
            )

        dialog.connect("response", response)
        dialog.present()
        return False

    def _dependencies_installed(self, _result):
        self.output_status.set_text(tr("Dépendances installées — actualisation des écrans et runtimes…"))
        GLib.timeout_add(100, self._refresh_after_dependency_install)
        return False

    def _refresh_after_dependency_install(self):
        self.refresh_outputs()
        try:
            diagnostics = dependency_advisor.inspect_dependencies()
        except Exception as error:
            self.output_status.set_text(tr(f"Nouvelle vérification impossible : {error}"))
            return False
        missing = diagnostics["missing_required"]
        if missing:
            packages = ", ".join(dict.fromkeys(item["package"] for item in missing))
            self.output_status.set_text(tr(f"Certaines dépendances requises restent absentes : {packages}"))
        else:
            optional = diagnostics["missing_optional"]
            if optional:
                packages = ", ".join(dict.fromkeys(item["package"] for item in optional))
                self.output_status.set_text(
                    tr(f"Dépendances requises disponibles. Options facultatives absentes : {packages}")
                )
            else:
                self.output_status.set_text(tr("Dépendances requises disponibles."))
        return False

    def _dependency_install_failed(self, error):
        self.output_status.set_text(tr(f"Installation refusée ou échouée : {error}"))
        return False


class EngineApplication(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self.colors_mode = False

    def do_startup(self):
        Adw.Application.do_startup(self)
        display = Gdk.Display.get_default()
        if display is not None:
            icon_theme = Gtk.IconTheme.get_for_display(display)
            for icon_dir in (
                Path.home() / ".local/share/icons",
                Path(__file__).resolve().parents[1] / "icons",
            ):
                if icon_dir.is_dir():
                    icon_theme.add_search_path(str(icon_dir))
        Gtk.Window.set_default_icon_name("mpvpaper-engine")
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.DEFAULT)
        provider = Gtk.CssProvider()
        provider.load_from_string(STYLE)
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def do_activate(self):
        window = self.props.active_window or EngineWindow(self)
        if self.colors_mode:
            for row in self._navigation_rows(window):
                if row.page_name == "settings":
                    window.navigation.select_row(row)
                    break
            self.colors_mode = False
        window.present()
        GLib.idle_add(window.check_runtime_dependencies)

    def do_command_line(self, command_line):
        arguments = command_line.get_arguments()[1:]
        unknown = [argument for argument in arguments if argument != "--colors"]
        if unknown:
            command_line.printerr(
                f"Argument(s) GUI non pris en charge : {' '.join(unknown)}\n"
            )
            return 2
        self.colors_mode = "--colors" in arguments
        self.activate()
        return 0

    @staticmethod
    def _navigation_rows(window):
        row = window.navigation.get_first_child()
        while row is not None:
            yield row
            row = row.get_next_sibling()


def main(argv=None) -> int:
    arguments = sys.argv if argv is None else [sys.argv[0], *argv]
    return EngineApplication().run(arguments)
