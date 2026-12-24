"""Non-GTK facade used by the v2 GUI.

All potentially slow work is exposed as ordinary methods so the GTK layer can run
it in its worker pool.  This module never creates windows or starts playback while
being imported.
"""

from __future__ import annotations

from pathlib import Path
from copy import deepcopy
import shutil
import subprocess
from typing import Iterable
from urllib.parse import urlsplit

from .discovery_download import DiscoveryDownloader
from mpvpaper_download import DownloadOutcome, VIDEO_EXTENSIONS
from .config import load_config, save_config
from .history import HistoryManager
from .ipc import EngineClient, EngineIPCError, EngineUnavailableError
from .library import Library
from .models import MediaType, OutputMode, PlaylistMode, Wallpaper
from .metadata import MEDIA_EXTENSIONS
from .monitors import MonitorError, MonitorInfo, detect_all_monitors, detect_monitors
from .hud_layers import HudLayerError, detect_layers, panel_rects
from .hud import font_status, effective_hud, merge_hud, normalized_hud, _palette, preview_settings
from .hud_scene import geometry as hud_geometry, logical_screen
import threading
from .paths import EnginePaths
from .playlists import PlaylistManager
from .recommendations import RecommendationEngine
from .theme_sync import ThemeSync
from .youtube_provider import is_youtube_url


DEFAULT_LIBRARY_ROOTS = (
    Path.home() / "Pictures" / "Wallpapers" / "Live",
    Path.home() / "Pictures" / "Wallpapers",
    Path.home() / "Pictures" / "wallpapers",
    Path.home() / "Videos" / "Wallpapers",
    Path.home() / "Videos" / "wallpapers",
)


class GuiBackend:
    """One shared backend for Library, Favorites, Recent and Playlists pages."""

    def __init__(
        self,
        paths: EnginePaths | None = None,
        *,
        library: Library | None = None,
        client: EngineClient | None = None,
        monitor_detector=detect_all_monitors,
        layer_detector=detect_layers,
        theme_sync: ThemeSync | None = None,
        recommendations: RecommendationEngine | None = None,
        downloader: DiscoveryDownloader | None = None,
        library_roots: Iterable[Path] | None = None,
        system_adapter=None,
    ):
        self.paths = paths or EnginePaths.from_environment()
        self.config = load_config(self.paths)
        self._hud_lock = threading.RLock()
        self._hud_revision = 0
        self.hud_live = False
        self.library = library or Library(self.paths)
        self.client = client or EngineClient(self.paths)
        self.playlists = PlaylistManager(self.library)
        self.history = HistoryManager(self.library)
        self.monitor_detector = monitor_detector
        self.monitor_error: str | None = None
        self.layer_detector = layer_detector
        self.theme_sync = theme_sync or ThemeSync(self.paths)
        self.recommendations = recommendations or RecommendationEngine(self.paths)
        roots = (
            (*DEFAULT_LIBRARY_ROOTS, self.paths.scenes_dir)
            if library_roots is None
            else tuple(library_roots)
        )
        optimized_root = self.paths.cache_home / "media-optimized"
        roots = (*roots, optimized_root)
        self.library_roots = tuple(
            dict.fromkeys(Path(root).expanduser() for root in roots)
        )
        self.downloader = downloader or DiscoveryDownloader(self.library_roots[0])
        self.system_adapter = system_adapter

    def hud_settings(self) -> dict:
        hud = self.config.ui.get("hud", {})
        return deepcopy(hud) if isinstance(hud, dict) else {}

    def configure_hud(self, settings: dict) -> dict:
        with self._hud_lock:
            self._hud_revision += 1
            return self._save_hud(settings)

    def _save_hud(self, settings: dict) -> dict:
        if not isinstance(settings, dict):
            raise ValueError("les réglages HUD doivent être un objet JSON")
        candidate = load_config(self.paths) if self.paths.config_file.exists() else deepcopy(self.config)
        if candidate.load_error:
            raise ValueError(candidate.load_error)
        candidate.ui["hud"] = normalized_hud(merge_hud(candidate.ui.get("hud", {}), settings))
        save_config(candidate, self.paths)
        self.config = candidate
        try:
            result = self.client.configure_hud(self.config.ui["hud"])
            self.hud_live = isinstance(result, dict) and result.get("live", False) is True
        except (EngineIPCError, OSError, TimeoutError):
            # The configuration remains saved when the session service is offline.
            self.hud_live = False
        return self.hud_settings()

    def refresh_hud(self) -> dict:
        return self.client.refresh_hud("*")

    def reserve_hud_preview(self):
        with self._hud_lock:
            self._hud_revision += 1
            return self._hud_revision

    def preview_hud(self, output: str, settings: dict, revision=None) -> dict:
        if not isinstance(settings, dict):
            raise ValueError("les réglages HUD doivent être un objet JSON")
        with self._hud_lock:
            if revision is not None and revision != self._hud_revision:
                return {"previewed": [], "stale": True}
            return self.client.preview_hud(output, settings)

    def clear_hud_preview(self, output: str = "*") -> dict:
        with self._hud_lock:
            self._hud_revision += 1
            return self.client.clear_hud_preview(output)

    def commit_hud_preview(self, settings: dict, output: str = "*") -> dict:
        if not isinstance(settings, dict):
            raise ValueError("les réglages HUD doivent être un objet JSON")
        return self.configure_hud(settings if output == "*" else {"outputs": {output: settings}})

    def hud_editor_outputs(self) -> list[dict]:
        return [
            {"name": "*", "label": "Tous les écrans (*)"},
            *[
                {
                    "name": monitor.name,
                    "label": monitor.name,
                    "width": monitor.width,
                    "height": monitor.height,
                }
                for monitor in self.outputs()
            ],
        ]

    def hud_editor_state(self, output: str = "*") -> dict:
        monitors = self.outputs()
        monitor = self._hud_monitor(monitors, output)
        settings = self._hud_effective_settings(output)
        if monitor is None or not monitor.width or not monitor.height:
            return {
                "output": output, "settings": settings, "monitor": None,
                "layers": [], "safe_area": None, "ratio": None,
            }
        screen = logical_screen(monitor)
        layers = self._hud_layers(monitor.name)
        panels = panel_rects(layers, monitor.name)
        render_settings = normalized_hud(effective_hud(self.hud_settings(), monitor.name))
        result = self._hud_geometry(output, render_settings, monitor, screen, panels)
        result["settings"] = settings
        return result

    def hud_editor_preview_data(self, output: str, settings: dict) -> dict:
        if not isinstance(settings, dict):
            raise ValueError("les réglages HUD doivent être un objet JSON")
        monitors = self.outputs()
        monitor = self._hud_monitor(monitors, output)
        if monitor is None or not monitor.width or not monitor.height:
            return self.hud_editor_state(output)
        screen = logical_screen(monitor)
        panels = panel_rects(self._hud_layers(monitor.name), monitor.name)
        render_settings = preview_settings(self.hud_settings(), monitor.name, {output: settings})
        return self._hud_geometry(output, render_settings, monitor, screen, panels)

    def _hud_monitor(self, monitors: list[MonitorInfo], output: str):
        if output != "*":
            return next((item for item in monitors if item.name == output), None)
        return next((item for item in monitors if item.focused), monitors[0] if monitors else None)

    def _hud_effective_settings(self, output: str) -> dict:
        return normalized_hud(effective_hud(self.hud_settings(), output))

    def _hud_layers(self, monitor: str):
        try:
            return self.layer_detector()
        except HudLayerError:
            return []

    def _hud_geometry(self, output, settings, monitor, screen, panels):
        settings = normalized_hud(settings)
        layout = hud_geometry(settings, screen, panels)
        area = layout["safe_area"]
        fonts = font_status()

        def relative(rect):
            return {
                "x": rect.x - screen.x, "y": rect.y - screen.y,
                "width": rect.width, "height": rect.height,
            }
        return {
            "output": output,
            "settings": deepcopy(settings),
            "render_settings": deepcopy(settings),
            "palette": _palette(self.paths.config_home.parent / "waybar" / "panel-colors.css"),
            "monitor": {
                "name": monitor.name, "x": monitor.x or 0, "y": monitor.y or 0,
                "width": screen.width, "height": screen.height,
                "scale": monitor.scale, "focused": monitor.focused,
            },
            "ratio": screen.width / screen.height,
            "layers": [relative(rect) for rect in panels],
            "safe_area": relative(area),
            "hud_rect": relative(layout["rect"]),
            "positioning": {
                "resolved": layout["resolved"],
                "collision": layout["collision"],
                "snapped": layout["snapped"],
                "limited": layout["limited"],
            },
            "fonts": fonts,
        }

    def hub_url(self) -> str:
        """Read the summary only when the user clicks Hub with my tastes."""
        from .hub_profile import build_profile, hub_url
        return hub_url(build_profile(self.paths))

    def recommendation_data(self, *, exclude_uris=()) -> dict:
        """Return one coherent snapshot for the Discover suggestions page."""
        settings = self.recommendations.settings()
        return {
            "settings": settings,
            "sources": self.recommendations.sources(),
            "items": self.recommendations.recommend(
                limit=settings["limit"],
                enabled_sources=settings["enabled_sources"],
                exclude_uris=exclude_uris,
            ),
        }

    def recommendation_thumbnail(self, uri: str):
        return self.recommendations.fetch_thumbnail(uri)

    def configure_recommendations(self, *, enabled_sources, limit: int) -> dict:
        return self.recommendations.configure(
            enabled_sources=enabled_sources, limit=limit
        )

    def recommendation_feedback(self, uri: str, value: int) -> None:
        self.recommendations.feedback(uri, value)

    def like_discovery_page(self, uri: str, title: str) -> None:
        self.recommendations.like(uri, title)

    def discovery_download_profile(self):
        return self.downloader.profile()

    def discovery_download_diagnostics(self):
        return self.downloader.diagnostics()

    def download_discovery_page(self, uri: str, title: str, height: int = 0,
                                *, firefox=False, preferred_codecs=(), cancel_event=None,
                                progress_callback=None, detail_callback=None,
                                conversion_callback=None, phase_callback=None,
                                cancel_callback=None, source="discovery",
                                source_url=None, creator=None, license=None,
                                media_suffix_hint=None, destination_dir=None):
        try:
            parsed_uri = urlsplit(uri)
        except ValueError:
            parsed_uri = None
        if (
            parsed_uri is None or parsed_uri.scheme.casefold() not in {"http", "https"}
            or not parsed_uri.hostname or parsed_uri.username or parsed_uri.password
        ):
            return DownloadOutcome(None, "Collez une URL HTTP(S) valide.", "invalid-url")
        if is_youtube_url(uri) and media_suffix_hint is not None:
            return DownloadOutcome(None, "Une URL YouTube doit être traitée par yt-dlp.", "invalid-youtube-source")
        if (
            parsed_uri.scheme.casefold() != "https"
            and Path(parsed_uri.path).suffix.casefold() in VIDEO_EXTENSIONS
        ):
            return DownloadOutcome(
                None, "Un lien direct vers un fichier vidéo doit utiliser HTTPS.",
                "https-required",
            )
        options = {"firefox": firefox, "preferred_codecs": tuple(preferred_codecs)}
        hooks = {
            "cancel_event": cancel_event,
            "progress_callback": progress_callback,
            "detail_callback": detail_callback,
            "conversion_callback": conversion_callback,
            "phase_callback": phase_callback,
            "cancel_callback": cancel_callback,
        }
        options.update({key: value for key, value in hooks.items() if value is not None})
        if media_suffix_hint is not None:
            options["media_suffix_hint"] = media_suffix_hint
        if destination_dir is not None:
            options["destination_dir"] = destination_dir
        result = self.downloader.download(uri, title, height, **options)
        if cancel_event is not None and cancel_event.is_set():
            if result.path is not None:
                Path(result.path).unlink(missing_ok=True)
            return DownloadOutcome(None, "Téléchargement annulé", "cancelled")
        if result.path is not None and result.path.is_file():
            if phase_callback:
                phase_callback("Ajout à la bibliothèque Engine…")
            self.library.import_file(
                result.path, source=source,
                source_url=uri if source_url is None else source_url,
                creator=result.creator if creator is None else creator,
                like_count=result.like_count, license=license, title=title,
            )
        return result

    def import_discovery_file(
        self, path: str | Path, *, source_url: str | None = None,
        source: str = "discovery", title: str | None = None,
        creator: str | None = None, license: str | None = None,
    ) -> Wallpaper:
        """Copy a browser-downloaded media file into the managed discovery library."""
        source_path = Path(path).expanduser().resolve()
        if not source_path.is_file() or source_path.suffix.casefold() not in MEDIA_EXTENSIONS:
            raise ValueError("Le fichier choisi n’est pas une image ou une vidéo prise en charge.")

        library_dir = self.downloader.library_dir.expanduser().resolve()
        library_dir.mkdir(parents=True, exist_ok=True)
        try:
            source_path.relative_to(library_dir)
        except ValueError:
            destination = library_dir / source_path.name
            suffix_number = 2
            while destination.exists():
                destination = library_dir / (
                    f"{source_path.stem}-{suffix_number}{source_path.suffix}"
                )
                suffix_number += 1
            try:
                shutil.copy2(source_path, destination)
            except OSError:
                destination.unlink(missing_ok=True)
                raise
        else:
            destination = source_path

        try:
            return self.library.import_file(
                destination, source=source, source_url=source_url,
                title=title, creator=creator, license=license,
            )
        except Exception:
            if destination != source_path:
                destination.unlink(missing_ok=True)
            raise

    def import_steam_local(self, uri):
        from .steam_local import installed_project
        project = installed_project(uri)
        if project is None:
            return None
        # Register in place: Steam owns this directory and continues to update it.
        return self.library.import_project(project.path)

    def refresh_library(self, *, scan: bool = True) -> list[Wallpaper]:
        if scan:
            self.library.scan(self.library_roots)
        return self.library.list()

    def ensure_thumbnail(self, wallpaper_id: int) -> Path:
        wallpaper = self._wallpaper(wallpaper_id)
        if wallpaper.thumbnail_path is not None and wallpaper.thumbnail_path.is_file():
            return wallpaper.thumbnail_path
        return self.library.rebuild_thumbnail(wallpaper_id)

    def search(
        self, query: str = "", *, kind: str = "all", favorites: bool = False
    ) -> list[Wallpaper]:
        media_type = None if kind == "all" else MediaType(kind)
        return self.library.search(
            query, media_type=media_type, favorites_only=favorites
        )

    def outputs(self) -> list[MonitorInfo]:
        try:
            monitors = self.monitor_detector()
        except MonitorError as error:
            self.monitor_error = str(error)
            return []
        self.monitor_error = None
        return monitors

    def import_project(self, path):
        return self.library.import_project(Path(path))

    def runtime_diagnostic(self, wallpaper_id):
        item = self._wallpaper(wallpaper_id)
        return self.client.request("runtime_diagnose", {"wallpaper": str(item.path)})

    def _resolve_static_wallpaper_path(self, wallpaper: Wallpaper) -> Path:
        if wallpaper.media_type == MediaType.IMAGE and wallpaper.path.is_file():
            return wallpaper.path
        if wallpaper.thumbnail_path and wallpaper.thumbnail_path.is_file():
            return wallpaper.thumbnail_path
        thumb = self.ensure_thumbnail(wallpaper.id)
        if thumb and thumb.is_file():
            return thumb
        raise ValueError(
            "Aucune image ou miniature disponible pour l’écran de veille ou de verrouillage."
        )

    def apply(
        self, wallpaper_id: int, output: str, *,
        theme_mode: str = "on_apply", performance_profile: str = "balanced",
        fit_mode: str = "cover",
        apply_targets: tuple[str, ...] | list[str] = ("desktop",),
    ) -> dict:
        if fit_mode not in {"cover", "contain", "stretch"}:
            raise ValueError("mode de dimensionnement invalide")
        selected_targets = tuple(
            target for target in apply_targets
            if target in {"desktop", "screensaver", "lockscreen"}
        )
        if not selected_targets:
            raise ValueError(
                "Sélectionnez au moins une destination : Bureau, Écran de veille ou Écran de verrouillage."
            )
        wallpaper = self._wallpaper(wallpaper_id)
        result: dict = {}
        if "desktop" in selected_targets:
            targets = [output]
            if output == "*":
                targets = [item.name for item in self.outputs()]
                if not targets:
                    raise ValueError(
                        "Aucun écran détecté (Hyprland Wayland, KDE Plasma, GNOME ou XFCE). Vérifiez la session graphique et les outils de détection d’écrans."
                    )
            candidate = load_config(self.paths)
            candidate.theme_sync["mode"] = theme_mode
            save_config(candidate, self.paths)
            def play_selected():
                if wallpaper.media_type in {MediaType.IMAGE, MediaType.VIDEO}:
                    for target in targets:
                        self.client.request("save_playback_settings", {"output": target,
                            "settings": {"performance_profile": performance_profile,
                                         "fit_mode": fit_mode}})
                return self.client.play(output, str(wallpaper.path))
            try:
                result = play_selected()
            except EngineUnavailableError:
                subprocess.run(
                    [
                        "systemctl", "--user", "import-environment",
                        "WAYLAND_DISPLAY", "DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE",
                        "XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "XDG_SESSION_TYPE",
                        "DESKTOP_SESSION", "KDE_FULL_SESSION", "KDE_SESSION_VERSION",
                        "DBUS_SESSION_BUS_ADDRESS",
                    ],
                    check=False,
                    capture_output=True,
                )
                subprocess.run(
                    ["systemctl", "--user", "start", "mpvpaper-engine.service"],
                    check=True,
                )
                result = play_selected()
            successful = result.get("outputs")
            if isinstance(successful, dict):
                targets = [target for target in targets if successful.get(target, {}).get("ok")]
                if not targets:
                    errors = " · ".join(f"{screen}: {value.get('error', 'échec')}"
                                        for screen, value in successful.items() if not value.get("ok"))
                    raise RuntimeError("Aucun fond appliqué" + (f" — {errors}" if errors else " : aucun écran disponible"))
            if result.get("persisted") is True:
                self.config = load_config(self.paths)
                for target in targets:
                    self._save_wallpaper_selection(target, wallpaper.path, performance_profile, fit_mode)
            else:
                self._save_wallpaper_selection(output, wallpaper.path, performance_profile, fit_mode)
            for target in targets:
                self.history.start(wallpaper.id, target, "manual")
            theme_reason = "Theme sync unavailable for project wallpapers"
            if wallpaper.media_type in {MediaType.IMAGE, MediaType.VIDEO} and targets and not result.get("theme_sync_managed"):
                try:
                    theme_reason = self.theme_sync.apply(
                        wallpaper.path, mode=theme_mode, profile=performance_profile).reason
                except Exception as error:
                    # Playback has already succeeded; a palette integration must
                    # not turn that success into an apparent apply failure.
                    theme_reason = f"Theme sync failed: {error}"
            try:
                for target in targets:
                    self.client.refresh_hud(target)
            except (EngineIPCError, OSError, TimeoutError):
                pass
            result = {**result, "theme_sync": theme_reason}

        if "screensaver" in selected_targets or "lockscreen" in selected_targets:
            from .system_integration import get_adapter
            adapter = self.system_adapter or get_adapter()
            static_path = self._resolve_static_wallpaper_path(wallpaper)
            if "screensaver" in selected_targets:
                result["screensaver"] = adapter.apply_screensaver(str(static_path))
            if "lockscreen" in selected_targets:
                result["lockscreen"] = adapter.apply_lockscreen(str(static_path))

        return result

    def _save_wallpaper_selection(
        self, output: str, wallpaper: Path, performance_profile: str, fit_mode: str,
    ) -> None:
        profile = {
            "wallpaper": str(wallpaper),
            "performance_profile": performance_profile,
            "fit_mode": fit_mode,
            "autostart": True,
            "enabled": True,
        }
        self.config.outputs[output] = {
            **self.config.outputs.get(output, {}),
            **profile,
        }
        self.config.selected_output = output
        self.config.selected_profile = {
            **self.config.selected_profile,
            **profile,
        }
        if output == "*":
            for monitor in self.outputs():
                self.config.outputs[monitor.name] = {
                    **self.config.outputs.get(monitor.name, {}), **profile,
                }
            self.config.mode = OutputMode.SAME
        else:
            self.config.mode = OutputMode.INDEPENDENT
            self.config.outputs.pop("*", None)
        save_config(self.config, self.paths)

    def set_favorite(self, wallpaper_id: int, favorite: bool) -> Wallpaper:
        return self.library.set_favorite(wallpaper_id, favorite)

    def rename_wallpaper(self, wallpaper_id: int, new_name: str, *, rename_file: bool = True) -> Wallpaper:
        roots = (*self.library_roots, self.paths.data_home / "wallpapers", self.downloader.library_dir)
        return self.library.rename_wallpaper(
            wallpaper_id,
            new_name,
            rename_file=rename_file,
            library_roots=roots,
        )

    def delete_wallpapers(self, wallpaper_ids: list[int]) -> dict:
        deleted: list[int] = []
        errors: list[str] = []
        for wid in dict.fromkeys(int(x) for x in wallpaper_ids):
            try:
                self.delete_wallpaper(wid)
                deleted.append(wid)
            except Exception as error:
                errors.append(str(error))
        return {"deleted": deleted, "errors": errors}

    def delete_wallpaper(self, wallpaper_id: int) -> None:
        from .playback import MpvClient
        from .state import read_state, state_to_dict

        config = load_config(self.paths)
        if config.load_error:
            raise ValueError(config.load_error)
        protected = [Path(value["wallpaper"]) for value in config.outputs.values()
                     if value.get("wallpaper")]
        try:
            state = self.client.get_state()
        except EngineUnavailableError:
            state = state_to_dict(read_state(self.paths))
        protected.extend(Path(value["path"]) for value in state.get("outputs", {}).values()
                         if value.get("path"))
        # Legacy playback can coexist with an idle service after an upgrade.
        for socket_path in (*self.paths.runtime_home.glob("*.sock"),
                            *self.paths.mpv_socket_dir.glob("*.sock")):
            if socket_path.name == "engine.sock":
                continue
            try:
                active = MpvClient(socket_path, timeout=1).get_property("path")
            except (OSError, RuntimeError, TimeoutError):
                continue
            if isinstance(active, str) and active:
                protected.append(Path(active))
        self.library.delete_to_trash(wallpaper_id, library_roots=self.library_roots,
                                     protected_paths=protected)

    def _trash_dir(self) -> Path:
        return self.paths.data_home.parent / "Trash"

    @staticmethod
    def _parse_trashinfo(info_file: Path) -> tuple[Path | None, str]:
        from urllib.parse import unquote
        orig_path = None
        deletion_date = ""
        try:
            for line in info_file.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("Path="):
                    orig_path = Path(unquote(line[5:].strip()))
                elif line.startswith("DeletionDate="):
                    deletion_date = line[13:].strip()
        except OSError:
            return None, ""
        return orig_path, deletion_date

    def list_trash(self) -> list[dict]:
        trash = self._trash_dir()
        info_dir = trash / "info"
        files_dir = trash / "files"
        if not info_dir.is_dir() or not files_dir.is_dir():
            return []
        roots = [Path(root).expanduser().resolve() for root in self.library_roots]
        items = []
        for info_file in sorted(info_dir.glob("*.trashinfo")):
            name = info_file.name[:-len(".trashinfo")]
            trashed_file = files_dir / name
            if not trashed_file.exists():
                continue
            orig_path, deletion_date = self._parse_trashinfo(info_file)
            if orig_path is None:
                continue
            resolved = orig_path.expanduser().resolve()
            if not any(root in resolved.parents for root in roots):
                continue
            items.append({
                "name": name,
                "title": orig_path.name,
                "original_path": str(orig_path),
                "deletion_date": deletion_date.replace("T", " "),
            })
        items.sort(key=lambda item: item["deletion_date"], reverse=True)
        return items

    def restore_from_trash(self, trash_name: str) -> Wallpaper:
        import shutil
        if not trash_name or "/" in trash_name or "\\" in trash_name or trash_name in {".", ".."}:
            raise ValueError("Nom d'élément invalide.")
        trash = self._trash_dir()
        info_file = trash / "info" / f"{trash_name}.trashinfo"
        trashed_file = trash / "files" / trash_name
        if not info_file.is_file() or not trashed_file.exists():
            raise FileNotFoundError("Élément introuvable dans la corbeille.")
        orig_path, _ = self._parse_trashinfo(info_file)
        if orig_path is None:
            raise ValueError("Métadonnées de corbeille invalides.")
        dest = orig_path.expanduser()
        if dest.exists():
            raise FileExistsError(f"Le fichier existe déjà : {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(trashed_file), str(dest))
        info_file.unlink(missing_ok=True)
        return self.library.import_project(dest)

    def optimize_video(
        self,
        wallpaper_id: int,
        *,
        resolution: str = "1080p",
        codec: str = "h264",
        runner=subprocess.run,
    ) -> dict:
        wallpaper = self._wallpaper(wallpaper_id)
        if wallpaper.media_type != MediaType.VIDEO:
            raise ValueError("L’optimisation vidéo s’applique uniquement aux fonds vidéo.")
        # Use the service TaskManager so the UI never runs FFmpeg itself and the
        # conversion inherits task cancellation, cache, and output validation.
        return self.client.media_optimize({
            "file_path": str(wallpaper.path), "resolution": resolution,
            "fps": "original", "codec": codec, "compression": "medium",
            "format": "mp4", "confirmed_lossy": True,
        })

    def decoding_status(self, output: str = "*") -> dict:
        from .playback import MpvClient, mpv_socket_candidates

        targets = [output]
        if output == "*":
            monitors = self.outputs()
            targets = [item.name for item in monitors] if monitors else ["*"]

        for target in targets:
            for socket_path in mpv_socket_candidates(self.paths, target):
                if not socket_path.is_socket():
                    continue
                client = MpvClient(socket_path, timeout=1)
                try:
                    hwdec = client.get_property("hwdec-current")
                    codec = client.get_property("video-codec") or ""
                    fps = client.get_property("estimated-vf-fps")
                except (OSError, RuntimeError, TimeoutError):
                    continue
                hwdec_str = str(hwdec or "no")
                hardware_active = bool(hwdec_str and hwdec_str.lower() != "no")
                codec_str = str(codec).strip() or "inconnu"
                fps_part = f" · {fps:.0f} FPS" if isinstance(fps, (int, float)) and fps > 0 else ""
                if hardware_active:
                    label = f"Décodage matériel réussi ({hwdec_str} · {codec_str}{fps_part})"
                else:
                    label = f"Décodage logiciel CPU ({codec_str}{fps_part})"
                return {
                    "active": True,
                    "output": target,
                    "hardware_active": hardware_active,
                    "hwdec_current": hwdec_str,
                    "video_codec": codec_str,
                    "fps": fps,
                    "label": label,
                }
        return {
            "active": False,
            "output": output,
            "hardware_active": False,
            "hwdec_current": None,
            "video_codec": None,
            "fps": None,
            "label": "Décodage : aucun lecteur vidéo actif",
        }

    def playback(self, action: str, output: str, value=None) -> dict:
        wildcard_active = False
        if output == "*" and action != "save":
            from .playback import MpvClient, mpv_socket_candidates
            for path in mpv_socket_candidates(self.paths, "*"):
                if path.is_socket():
                    try:
                        wildcard_active = bool(MpvClient(path, timeout=1).get_property("path"))
                    except (OSError, RuntimeError, TimeoutError):
                        continue
                    if wildcard_active:
                        break
        if output == "*" and action not in {"stop", "restart"} and not wildcard_active:
            targets = [monitor.name for monitor in self.outputs()]
            if not targets:
                raise ValueError(
                    "Aucun écran détecté (Hyprland Wayland, KDE Plasma, GNOME ou XFCE). Vérifiez la session graphique et les outils de détection d’écrans."
                )
            results = {}
            for target in targets:
                try:
                    results[target] = {"ok": True, "result": self.playback(action, target, value)}
                except (EngineIPCError, OSError, ValueError, RuntimeError) as error:
                    results[target] = {"ok": False, "error": str(error)}
            return {"outputs": results}
        operations = {
            "save": lambda: self.client.request("save_playback_settings", {"output": output, "settings": dict(value)}),
            "stop": lambda: self.client.stop(output),
            "pause": lambda: self.client.pause(output),
            "resume": lambda: self.client.resume(output),
            "restart": lambda: self.client.restart(output),
            "volume": lambda: self.client.set_volume(output, int(value)),
            "mute": lambda: self.client.set_mute(output, bool(value)),
            "speed": lambda: self.client.set_speed(output, float(value)),
            "loop": lambda: self.client.set_loop(output, bool(value)),
            "fit": lambda: self._set_fit_mode(output, str(value)),
            "profile": lambda: self.client.set_performance_profile(output, str(value)),
            "color": lambda: self.client.set_color(output, dict(value)),
        }
        try:
            operation = operations[action]
        except KeyError as error:
            raise ValueError("unsupported GUI playback action") from error
        return operation()

    def _set_fit_mode(self, output: str, mode: str):
        if mode not in {"cover", "contain", "stretch"}:
            raise ValueError("mode de dimensionnement invalide")
        self.client.request(
            "save_playback_settings",
            {"output": output, "settings": {"fit_mode": mode}},
        )
        return self.client.set_fit(output, mode)

    def create_playlist(
        self,
        name: str,
        mode: str = "sequential",
        interval: int | None = None,
        *,
        description: str = "",
        image_duration_seconds: int = 600,
        video_repeat_policy: str = "auto",
        transition_type: str = "fade",
        transition_duration_ms: int = 500,
        loop_playlist: bool = True,
    ):
        return self.playlists.create(
            name,
            PlaylistMode(mode),
            interval,
            description=description,
            image_duration_seconds=image_duration_seconds,
            video_repeat_policy=video_repeat_policy,
            transition_type=transition_type,
            transition_duration_ms=transition_duration_ms,
            loop_playlist=loop_playlist,
        )

    def update_playlist(self, playlist_id: int, **kwargs):
        return self.playlists.update(playlist_id, **kwargs)

    def rename_playlist(self, playlist_id: int, name: str):
        return self.playlists.rename(playlist_id, name)

    def delete_playlist(self, playlist_id: int) -> None:
        self.playlists.delete(playlist_id)

    def playlist_summary(self, playlist_id: int) -> dict:
        return self.playlists.summary(playlist_id)

    def add_to_playlist(self, playlist_id: int, wallpaper_id: int, *, weight: float = 1.0) -> None:
        self.playlists.add(playlist_id, wallpaper_id, weight=weight)

    def add_many_to_playlist(self, playlist_id: int, wallpaper_ids: list[int], *, weight: float = 1.0) -> int:
        return self.playlists.add_many(playlist_id, wallpaper_ids, weight=weight)

    def remove_from_playlist(self, playlist_id: int, wallpaper_id: int) -> None:
        self.playlists.remove(playlist_id, wallpaper_id)

    def reorder_playlist(self, playlist_id: int, wallpaper_ids: list[int]) -> None:
        self.playlists.reorder(playlist_id, wallpaper_ids)

    def move_playlist_item(self, playlist_id: int, wallpaper_id: int, new_index: int) -> list[int]:
        return self.playlists.move_item(playlist_id, wallpaper_id, new_index)

    def start_playlist_rotation(self, playlist_id: int, output: str) -> dict:
        return self.client.rotation_start_playlist(output, playlist_id)

    def start_global_rotation(self, scope: str, output: str, **options) -> dict:
        return self.client.rotation_start_global(output, scope, **options)

    def rotation_action(self, action: str, output: str) -> dict:
        actions = {
            "pause": lambda: self.client.rotation_pause(output),
            "resume": lambda: self.client.rotation_resume(output),
            "stop": lambda: self.client.rotation_stop(output),
            "next": lambda: self.client.rotation_next(output),
            "prev": lambda: self.client.rotation_prev(output),
            "status": lambda: self.client.rotation_status(output),
        }
        if action not in actions:
            raise ValueError(f"unsupported rotation action: {action}")
        return actions[action]()

    def rotation_status_all(self) -> dict:
        try:
            return self.client.rotation_status_all()
        except (EngineIPCError, OSError, TimeoutError):
            return {}

    def transition_capabilities(self, output: str | None = None) -> dict:
        from .transitions import detect_transition_capabilities
        try:
            return self.client.transitions_capabilities(output)
        except (EngineIPCError, OSError, TimeoutError):
            return detect_transition_capabilities(has_mpv_ipc=False)

    def recover_missing_media(self) -> dict:
        return self.library.recover_missing(self.library_roots)

    def recovery_candidates(self, wallpaper_id: int) -> dict:
        return self.library.find_recovery_candidates(wallpaper_id, self.library_roots)

    def apply_media_recovery(self, wallpaper_id: int, new_path: Path | str) -> Wallpaper:
        return self.library.apply_recovery(wallpaper_id, Path(new_path))

    def play_next(self, playlist_id: int, output: str, current_id: int | None = None):
        wallpaper = self.playlists.next(
            playlist_id, current_id=current_id, output=output
        )
        if wallpaper is None:
            return None
        result = self.client.play(output, str(wallpaper.path))
        self.history.start(wallpaper.id, output, "playlist")
        return wallpaper, result

    def _wallpaper(self, wallpaper_id: int) -> Wallpaper:
        wallpaper = self.library.get(wallpaper_id)
        if wallpaper is None or wallpaper.missing:
            raise KeyError(wallpaper_id)
        return wallpaper
