from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest import mock


MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))
from mpvpaper_engine.gui_backend import GuiBackend  # noqa: E402
from mpvpaper_engine.library import Library  # noqa: E402
from mpvpaper_engine.metadata import MediaMetadata  # noqa: E402
from mpvpaper_engine.models import MediaType  # noqa: E402
from mpvpaper_engine.monitors import MonitorInfo  # noqa: E402
from mpvpaper_engine.hud_layers import HudLayer  # noqa: E402
from mpvpaper_engine.hud_positioning import Rect  # noqa: E402
from mpvpaper_engine.paths import EnginePaths  # noqa: E402


def paths(root):
    root = Path(root)
    return EnginePaths.from_environment({
        "HOME": str(root), "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"), "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_RUNTIME_DIR": str(root / "runtime"),
    })


class GuiBackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "wallpapers"
        self.root.mkdir()
        self.paths = paths(self.temp.name)
        probe = lambda _path: MediaMetadata(
            MediaType.VIDEO, 12, 1920, 1080, 30, "h264", None, 1000
        )
        self.library = Library(self.paths, probe=probe)
        self.client = mock.Mock()
        self.theme_sync = mock.Mock()
        self.theme_sync.apply.return_value.reason = "theme sync is off"
        self.backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [], library_roots=(self.root,),
            theme_sync=self.theme_sync,
        )
        media = self.root / "night.mp4"
        media.write_bytes(b"video")
        self.wallpaper = self.library.import_file(media)

    def tearDown(self):
        self.temp.cleanup()

    def test_search_and_persistent_favorite_share_library(self):
        self.assertEqual(self.backend.search("night")[0].id, self.wallpaper.id)
        self.backend.set_favorite(self.wallpaper.id, True)
        self.assertEqual(self.backend.search(favorites=True)[0].id, self.wallpaper.id)

    def test_delete_trashes_optimized_media_even_with_custom_library_roots(self):
        import subprocess
        optimized_root = self.paths.cache_home / "media-optimized"
        optimized_root.mkdir(parents=True)
        optimized_file = optimized_root / "wallpaper-1080p-H264-test.mp4"
        optimized_file.write_bytes(b"optimized video")
        wallpaper = self.library.import_file(
            optimized_file, source="optimized", title="Wallpaper (1080p H264)"
        )

        self.client.get_state.return_value = {"outputs": {}}
        self.library.trash_runner = mock.Mock(
            return_value=subprocess.CompletedProcess([], 0, "", "")
        )

        self.backend.delete_wallpaper(wallpaper.id)

        self.library.trash_runner.assert_called_once()
        command = self.library.trash_runner.call_args.args[0]
        self.assertEqual(command[:2], ["gio", "trash"])
        self.assertEqual(command[2], str(optimized_file.resolve()))

    def test_delete_trashes_unassigned_wallpaper_and_hides_it(self):
        import subprocess
        self.client.get_state.return_value = {"outputs": {}}
        self.library.trash_runner = mock.Mock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        self.backend.delete_wallpaper(self.wallpaper.id)
        self.library.trash_runner.assert_called_once()
        self.assertEqual(self.backend.search(), [])

    def test_delete_refuses_configured_or_current_wallpaper(self):
        from mpvpaper_engine.library import LibraryError
        from mpvpaper_engine.config import save_config
        self.client.get_state.return_value = {"outputs": {"DP-1": {"path": str(self.wallpaper.path)}}}
        self.library.trash_runner = mock.Mock()
        with self.assertRaises(LibraryError):
            self.backend.delete_wallpaper(self.wallpaper.id)
        self.client.get_state.return_value = {"outputs": {}}
        self.backend.config.outputs["*"] = {"wallpaper": str(self.wallpaper.path)}
        save_config(self.backend.config, self.paths)
        with self.assertRaises(LibraryError):
            self.backend.delete_wallpaper(self.wallpaper.id)
        self.library.trash_runner.assert_not_called()

    def test_delete_protects_legacy_playback(self):
        from mpvpaper_engine.library import LibraryError
        self.client.get_state.return_value = {"outputs": {}}
        self.paths.runtime_home.mkdir(parents=True)
        (self.paths.runtime_home / "all.sock").touch()
        with mock.patch("mpvpaper_engine.playback.MpvClient") as client:
            client.return_value.get_property.return_value = str(self.wallpaper.path)
            with self.assertRaises(LibraryError):
                self.backend.delete_wallpaper(self.wallpaper.id)

    def test_apply_uses_engine_and_records_history(self):
        self.client.play.return_value = {"strategy": "loadfile"}
        result = self.backend.apply(self.wallpaper.id, "DP-1")
        self.assertEqual(result["strategy"], "loadfile")
        self.client.play.assert_called_once_with("DP-1", str(self.wallpaper.path))
        self.theme_sync.apply.assert_called_once_with(
            self.wallpaper.path, mode="on_apply", profile="balanced"
        )
        self.assertEqual(self.backend.history.list(output="DP-1")[0].wallpaper_id,
                         self.wallpaper.id)
        saved = json.loads(self.paths.config_file.read_text())
        self.assertEqual(
            saved["outputs"]["DP-1"]["wallpaper"], str(self.wallpaper.path)
        )
        self.assertTrue(saved["outputs"]["DP-1"]["autostart"])
        self.assertEqual(saved["outputs"]["DP-1"]["fit_mode"], "cover")
        self.client.request.assert_called_once_with("save_playback_settings", {
            "output": "DP-1", "settings": {"performance_profile": "balanced", "fit_mode": "cover"},
        })

    def test_apply_persists_selected_fit_mode(self):
        self.client.play.return_value = {"strategy": "loadfile"}

        self.backend.apply(self.wallpaper.id, "DP-1", fit_mode="contain")

        self.assertEqual(self.backend.config.outputs["DP-1"]["fit_mode"], "contain")
        self.client.request.assert_called_once_with("save_playback_settings", {
            "output": "DP-1", "settings": {"performance_profile": "balanced", "fit_mode": "contain"},
        })

    def test_apply_rejects_unknown_fit_mode_before_side_effects(self):
        with self.assertRaisesRegex(ValueError, "dimensionnement"):
            self.backend.apply(self.wallpaper.id, "DP-1", fit_mode="invalid")
        self.client.play.assert_not_called()
        self.client.request.assert_not_called()

    def test_theme_sync_failure_does_not_reverse_successful_apply(self):
        self.client.play.return_value = {"strategy": "loadfile"}
        self.theme_sync.apply.side_effect = RuntimeError("palette tool failed")

        result = self.backend.apply(self.wallpaper.id, "DP-1")

        self.assertEqual(result["strategy"], "loadfile")
        self.assertEqual(result["theme_sync"], "Theme sync failed: palette tool failed")
        self.assertEqual(self.backend.history.list(output="DP-1")[0].wallpaper_id,
                         self.wallpaper.id)

    def test_failed_apply_is_not_saved_or_reported_as_success(self):
        self.backend.monitor_detector = lambda: [MonitorInfo("DP-1")]
        self.client.play.return_value = {"persisted": True, "outputs": {"DP-1": {"ok": False, "error": "blocked"}}}
        with self.assertRaisesRegex(RuntimeError, "Aucun fond appliqué.*blocked"):
            self.backend.apply(self.wallpaper.id, "*")
        self.assertFalse(self.backend.history.list(output="DP-1"))
        saved = json.loads(self.paths.config_file.read_text())
        self.assertNotIn("*", saved["outputs"])
        self.theme_sync.apply.assert_not_called()

    def test_apply_without_hyprland_outputs_fails_before_saving(self):
        self.backend.monitor_detector = lambda: []
        with self.assertRaisesRegex(ValueError, "Hyprland Wayland"):
            self.backend.apply(self.wallpaper.id, "*")
        self.assertFalse(self.paths.config_file.exists())
        self.client.play.assert_not_called()
        self.theme_sync.apply.assert_not_called()

    def test_outputs_preserve_monitor_detection_diagnostic(self):
        from mpvpaper_engine.monitors import MonitorError
        self.backend.monitor_detector = mock.Mock(side_effect=MonitorError("Hyprland not running"))
        self.assertEqual(self.backend.outputs(), [])
        self.assertEqual(self.backend.monitor_error, "Hyprland not running")

    def test_successful_monitor_detection_clears_old_diagnostic(self):
        self.backend.monitor_error = "old detection failure"
        self.backend.monitor_detector = lambda: [MonitorInfo("DP-1", width=1920, height=1080)]
        self.assertEqual([monitor.name for monitor in self.backend.outputs()], ["DP-1"])
        self.assertIsNone(self.backend.monitor_error)

    def test_individual_apply_removes_stale_wildcard(self):
        self.backend.monitor_detector = lambda: [MonitorInfo("DP-1"), MonitorInfo("DP-2")]
        self.client.play.return_value = {}
        self.backend.apply(self.wallpaper.id, "*")
        self.backend.apply(self.wallpaper.id, "DP-1")
        saved = json.loads(self.paths.config_file.read_text())
        self.assertEqual(saved["outputs"]["DP-2"]["wallpaper"], str(self.wallpaper.path))
        self.assertNotIn("*", saved["outputs"])
        self.assertEqual(saved["mode"], "independent")

    def test_live_controls_are_dispatched_to_single_backend(self):
        self.backend.playback("volume", "DP-1", 33)
        self.backend.playback("profile", "DP-1", "eco")
        self.client.set_volume.assert_called_once_with("DP-1", 33)
        self.client.set_performance_profile.assert_called_once_with("DP-1", "eco")

    def test_all_outputs_controls_report_partial_errors(self):
        self.backend.monitor_detector = lambda: [MonitorInfo("DP-1"), MonitorInfo("DP-2")]
        self.client.pause.side_effect = [RuntimeError("scene unsupported"), {"paused": True}]
        result = self.backend.playback("pause", "*")
        self.assertFalse(result["outputs"]["DP-1"]["ok"])
        self.assertTrue(result["outputs"]["DP-2"]["ok"])
        self.assertEqual(self.client.pause.call_args_list, [mock.call("DP-1"), mock.call("DP-2")])

    def test_shared_legacy_player_keeps_wildcard_controls(self):
        with mock.patch("mpvpaper_engine.playback.mpv_socket_candidates", return_value=[mock.Mock()]), \
             mock.patch("mpvpaper_engine.playback.MpvClient") as mpv:
            mpv.return_value.get_property.return_value = "/live.mp4"
            self.backend.playback("pause", "*")
        self.client.pause.assert_called_once_with("*")

    def test_control_matrix(self):
        controls = [("pause", "pause", None), ("resume", "resume", None),
                    ("stop", "stop", None), ("restart", "restart", None),
                    ("speed", "set_speed", 1.25), ("volume", "set_volume", 40),
                    ("mute", "set_mute", False), ("loop", "set_loop", False),
                    ("profile", "set_performance_profile", "quality"),
                    ("color", "set_color", {"saturation": 20})]
        for action, method, value in controls:
            with self.subTest(action=action):
                self.client.reset_mock()
                self.backend.playback(action, "DP-1", value)
                getattr(self.client, method).assert_called_once_with(*(["DP-1"] if value is None else ["DP-1", value]))

    def test_fit_mode_saves_then_updates_active_player(self):
        result = self.backend.playback("fit", "DP-1", "contain")

        self.client.request.assert_called_once_with("save_playback_settings", {
            "output": "DP-1", "settings": {"fit_mode": "contain"},
        })
        self.client.set_fit.assert_called_once_with("DP-1", "contain")
        self.assertEqual(result, self.client.set_fit.return_value)

    def test_fit_mode_rejects_invalid_value_before_persisting(self):
        with self.assertRaises(ValueError):
            self.backend.playback("fit", "DP-1", "invalid")
        self.client.request.assert_not_called()
        self.client.set_fit.assert_not_called()

    def test_save_uses_service_for_memory_and_disk_consistency(self):
        self.backend.playback("save", "DP-1", {"speed": 1.25})
        self.client.request.assert_called_once_with("save_playback_settings",
            {"output": "DP-1", "settings": {"speed": 1.25}})

    def test_hud_settings_are_saved_and_sent_to_engine(self):
        settings = {
            "enabled": False,
            "position": {"x": 0.25, "y": 0.4},
            "scale": 1.2,
            "opacity": 0.8,
            "username": "テスト",
            "elements": {"time": False},
        }

        self.backend.configure_hud(settings)

        saved = self.backend.hud_settings()
        for key, value in settings.items():
            if key == "elements":
                self.assertFalse(saved[key]["time"])
            else:
                self.assertEqual(saved[key], value)
        self.client.configure_hud.assert_called_once_with(saved)
        self.assertEqual(
            json.loads(self.paths.config_file.read_text())["ui"]["hud"], saved
        )

    def test_hud_preview_facade_does_not_persist_and_commit_does(self):
        settings = {"enabled": True, "position": {"x": 0.7, "y": 0.6}}
        self.backend.preview_hud("DP-1", settings)
        self.client.preview_hud.assert_called_once_with("DP-1", settings)
        self.assertFalse(self.paths.config_file.exists())

        self.backend.clear_hud_preview("DP-1")
        self.client.clear_hud_preview.assert_called_once_with("DP-1")
        self.backend.commit_hud_preview(settings)
        self.client.configure_hud.assert_called_once_with(self.backend.hud_settings())
        self.assertTrue(self.paths.config_file.exists())

    def test_hud_partial_edit_keeps_colors_and_other_screen_settings(self):
        self.backend.configure_hud({"colors": {"mode": "custom", "custom": {"accent": "#123456"}},
                                    "outputs": {"DP-2": {"scale": 1.7}}})
        self.backend.configure_hud({"position": {"x": .73}})
        saved = self.backend.hud_settings()
        self.assertEqual(saved["colors"]["custom"]["accent"], "#123456")
        self.assertEqual(saved["outputs"]["DP-2"]["scale"], 1.7)
        self.assertEqual(saved["position"]["x"], .73)
        self.assertEqual(saved["position"]["y"], .3)

    def test_stale_preview_cannot_override_apply_or_cancel(self):
        revision = self.backend.reserve_hud_preview()
        self.backend.commit_hud_preview({"position": {"x": .8}})
        response = self.backend.preview_hud("*", {"position": {"x": .1}}, revision)
        self.assertTrue(response["stale"])
        self.client.preview_hud.assert_not_called()
        revision = self.backend.reserve_hud_preview()
        self.backend.clear_hud_preview("*")
        self.assertTrue(self.backend.preview_hud("*", {}, revision)["stale"])
        self.client.preview_hud.assert_not_called()

    def test_hud_editor_and_renderer_share_scaled_geometry(self):
        from mpvpaper_engine.hud_scene import geometry, logical_screen
        monitor = MonitorInfo("DP-1", 3840, 2160, x=-1920, y=0, scale=2)
        self.backend.monitor_detector = lambda: [monitor]
        self.backend.layer_detector = lambda: []
        settings = {"enabled": True, "position": {"x": .4, "y": .6},
                    "anchor": "bottom-right", "scale": .75, "snap": False, "avoid_layers": False}
        state = self.backend.hud_editor_preview_data("DP-1", settings)
        expected = geometry(settings, logical_screen(monitor))["rect"]
        self.assertEqual(state["monitor"]["width"], 1920)
        self.assertEqual(state["hud_rect"], {"x": expected.x + 1920, "y": expected.y,
                                             "width": expected.width, "height": expected.height})

    def test_hud_save_preserves_wallpaper_changed_by_another_client(self):
        from mpvpaper_engine.config import load_config, save_config
        self.backend.configure_hud({"scale": 1.1})
        external = load_config(self.paths)
        external.outputs["DP-9"] = {"wallpaper": "/new/wallpaper.png"}
        save_config(external, self.paths)
        self.backend.configure_hud({"opacity": .7})
        saved = load_config(self.paths)
        self.assertEqual(saved.outputs["DP-9"]["wallpaper"], "/new/wallpaper.png")

    def test_hud_editor_state_exposes_geometry_layers_and_safe_area(self):
        monitor = MonitorInfo("eDP-1", 1920, 1080, x=0, y=0, focused=True)
        layer = HudLayer("eDP-1", "waybar", Rect(0, 0, 1920, 36), "top")
        backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [monitor], layer_detector=lambda: [layer],
            library_roots=(self.root,), theme_sync=self.theme_sync,
        )
        state = backend.hud_editor_state("eDP-1")
        self.assertEqual(state["monitor"]["width"], 1920)
        self.assertEqual(state["layers"][0]["height"], 36)
        self.assertEqual(state["safe_area"]["y"], 60)
        self.assertAlmostEqual(state["ratio"], 1920 / 1080)

    def test_hud_editor_wildcard_uses_focused_monitor_and_handles_no_monitors(self):
        monitor = MonitorInfo("HDMI-A-1", 2560, 1440, focused=True)
        backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [monitor], layer_detector=lambda: [],
            library_roots=(self.root,), theme_sync=self.theme_sync,
        )
        self.assertEqual(backend.hud_editor_state("*")["monitor"]["name"], "HDMI-A-1")
        empty = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [], layer_detector=lambda: [],
            library_roots=(self.root,), theme_sync=self.theme_sync,
        )
        self.assertIsNone(empty.hud_editor_state("*")["monitor"])

    def test_hud_editor_apply_persists_selected_output_override(self):
        settings = {"enabled": True, "position": {"x": 0.8, "y": 0.6}}
        self.backend.commit_hud_preview(settings, "HDMI-A-1")
        saved = json.loads(self.paths.config_file.read_text())
        self.assertEqual(saved["ui"]["hud"]["outputs"]["HDMI-A-1"], settings)
        self.client.configure_hud.assert_called_once()

    def test_youtube_url_is_forwarded_to_ytdlp_without_rights_fields(self):
        from mpvpaper_download import DownloadOutcome
        downloader = mock.Mock()
        video = self.root / "video.mp4"
        video.write_bytes(b"video")
        downloader.download.return_value = DownloadOutcome(video, "ok", "yt-dlp")
        backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [], library_roots=(self.root,),
            theme_sync=self.theme_sync, downloader=downloader,
        )

        result = backend.download_discovery_page(
            "https://www.youtube.com/watch?v=jpjmIVt5KI4", "wallpaper", 1080,
            source="youtube", source_url="https://www.youtube.com/watch?v=jpjmIVt5KI4",
        )

        self.assertIsInstance(result, DownloadOutcome)
        self.assertEqual(result.path, video)
        downloader.download.assert_called_once()

    def test_youtube_url_is_forwarded_to_yt_dlp_and_indexed(self):
        from mpvpaper_download import DownloadOutcome
        video = self.root / "youtube-wallpaper.mp4"
        video.write_bytes(b"video")
        self.backend.downloader = mock.Mock()
        self.backend.downloader.download.return_value = DownloadOutcome(
            video, "Vidéo téléchargée · 1080p obtenus · plafond 1440p", "yt-dlp"
        )

        result = self.backend.download_discovery_page(
            "https://youtu.be/jpjmIVt5KI4", "Wallpaper", 1440,
            source="youtube", source_url="https://www.youtube.com/watch?v=jpjmIVt5KI4",
            creator="Creator", license="Permission écrite",
        )

        self.assertEqual(result.path, video)
        self.backend.downloader.download.assert_called_once()
        args, kwargs = self.backend.downloader.download.call_args
        self.assertEqual(args[:3], ("https://youtu.be/jpjmIVt5KI4", "Wallpaper", 1440))
        self.assertEqual(kwargs["preferred_codecs"], ())
        item = self.library.get_by_path(video)
        self.assertEqual(item.source, "youtube")
        self.assertEqual(item.source_url, "https://www.youtube.com/watch?v=jpjmIVt5KI4")
        self.assertEqual(item.license, "Permission écrite")

    def test_default_library_roots_include_managed_scenes_folder(self):
        backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [], theme_sync=self.theme_sync,
        )
        self.assertIn(self.paths.scenes_dir, backend.library_roots)

    def test_default_library_roots_include_managed_scenes_folder(self):
        backend = GuiBackend(
            self.paths, library=self.library, client=self.client,
            monitor_detector=lambda: [], theme_sync=self.theme_sync,
        )
        self.assertIn(self.paths.scenes_dir, backend.library_roots)

    def test_external_download_indexes_only_the_downloaded_file(self):
        from mpvpaper_download import DownloadOutcome
        downloaded = self.root / "external.jpg"
        downloaded.write_bytes(b"image")
        self.backend.downloader = mock.Mock()
        self.backend.downloader.download.return_value = DownloadOutcome(
            downloaded, "ok", "direct", creator="Wallpaper Artist",
            like_count=27,
        )
        with mock.patch.object(self.library, "scan") as scan:
            result = self.backend.download_discovery_page(
                "https://wallpapercave.com/categories/anime-manga", "Anime", 1080
            )
        self.assertEqual(result.path, downloaded)
        scan.assert_not_called()
        item = self.library.get_by_path(downloaded)
        self.assertEqual(item.creator, "Wallpaper Artist")
        self.assertEqual(item.like_count, 27)
        self.assertEqual(
            item.source_url,
            "https://wallpapercave.com/categories/anime-manga",
        )

    def test_direct_video_download_persists_provider_attribution(self):
        from mpvpaper_download import DownloadOutcome

        direct_url = "https://creator.example/download/wallpaper.mp4"
        video = self.root / "creator-wallpaper.mp4"
        video.write_bytes(b"video")
        self.backend.downloader = mock.Mock()
        self.backend.downloader.download.return_value = DownloadOutcome(
            video, "ok", "direct"
        )

        result = self.backend.download_discovery_page(
            direct_url,
            "Creator wallpaper",
            source="youtube",
            source_url="https://www.youtube.com/watch?v=jpjmIVt5KI4",
            creator="Creator",
            license="Creator permission",
            media_suffix_hint=".mp4",
            destination_dir=self.root,
        )

        self.assertEqual(result.path, video)
        self.backend.downloader.download.assert_called_once()
        kwargs = self.backend.downloader.download.call_args.kwargs
        self.assertEqual(kwargs["media_suffix_hint"], ".mp4")
        self.assertEqual(kwargs["destination_dir"], self.root)
        item = self.library.get_by_path(video)
        self.assertEqual(item.source, "youtube")
        self.assertEqual(item.source_url, "https://www.youtube.com/watch?v=jpjmIVt5KI4")
        self.assertEqual(item.creator, "Creator")
        self.assertEqual(item.license, "Creator permission")
        self.assertEqual(item.title, "Creator wallpaper")

    def test_other_provider_metadata_is_saved_with_original_url(self):
        from mpvpaper_download import DownloadOutcome
        video = self.root / "provider-video.mp4"
        video.write_bytes(b"video")
        original_url = "https://www.tiktok.com/@creator/video/123"
        self.backend.downloader = mock.Mock()
        self.backend.downloader.download.return_value = DownloadOutcome(video, "ok", "yt-dlp")

        result = self.backend.download_discovery_page(
            original_url, "Creator clip", 720, source="TikTok",
            source_url=original_url, creator="Creator",
        )

        self.assertEqual(result.path, video)
        item = self.library.get_by_path(video)
        self.assertEqual(item.source, "TikTok")
        self.assertEqual(item.source_url, original_url)
        self.assertEqual(item.title, "Creator clip")
        self.assertEqual(item.creator, "Creator")

    def test_direct_video_url_requires_https(self):
        self.backend.downloader = mock.Mock()
        result = self.backend.download_discovery_page(
            "http://cdn.example/wallpaper.mp4", "Wallpaper", 1080,
        )
        self.assertEqual(result.source, "https-required")
        self.backend.downloader.download.assert_not_called()

    def test_youtube_url_download_does_not_require_creator_file(self):
        self.backend.downloader = mock.Mock()
        video = self.root / "video.mp4"
        video.write_bytes(b"video")
        from mpvpaper_download import DownloadOutcome
        self.backend.downloader.download.return_value = DownloadOutcome(video, "ok", "yt-dlp")

        result = self.backend.download_discovery_page(
            "https://www.youtube.com/watch?v=jpjmIVt5KI4",
            "Creator wallpaper",
            source="youtube",
            source_url="https://www.youtube.com/watch?v=jpjmIVt5KI4",
        )

        self.assertEqual(result.path, video)
        self.backend.downloader.download.assert_called_once()

    def test_youtube_local_import_preserves_source_and_attribution(self):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir()
        source = downloads / "creator-wallpaper.mp4"
        source.write_bytes(b"video")

        imported = self.backend.import_discovery_file(
            source,
            source="youtube",
            source_url="https://www.youtube.com/watch?v=jpjmIVt5KI4",
            title="Creator wallpaper",
            creator="Creator",
            license="Creator permission",
        )

        self.assertEqual(imported.source, "youtube")
        self.assertEqual(
            imported.source_url,
            "https://www.youtube.com/watch?v=jpjmIVt5KI4",
        )
        self.assertEqual(imported.title, "Creator wallpaper")
        self.assertEqual(imported.creator, "Creator")
        self.assertEqual(imported.license, "Creator permission")

    def test_browser_download_import_is_copied_into_library_without_overwriting(self):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir()
        source = downloads / "night.mp4"
        source.write_bytes(b"browser download")
        existing = self.root / "night.mp4"
        existing.write_bytes(b"existing library media")

        imported = self.backend.import_discovery_file(
            source, source_url="https://wall.example/page"
        )

        self.assertEqual(imported.path, self.root / "night-2.mp4")
        self.assertEqual(imported.path.read_bytes(), b"browser download")
        self.assertEqual(existing.read_bytes(), b"existing library media")
        self.assertEqual(source.read_bytes(), b"browser download")
        self.assertEqual(imported.source_url, "https://wall.example/page")

    def test_browser_download_import_rejects_unsupported_files(self):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir()
        source = downloads / "notes.txt"
        source.write_text("not media", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "image ou une vidéo"):
            self.backend.import_discovery_file(source)

        self.assertEqual(list(self.root.iterdir()), [self.root / "night.mp4"])

    def test_browser_download_import_removes_copy_if_library_registration_fails(self):
        downloads = Path(self.temp.name) / "Downloads"
        downloads.mkdir()
        source = downloads / "wallpaper.jpg"
        source.write_bytes(b"image")

        with mock.patch.object(
            self.library, "import_file", side_effect=ValueError("invalid media")
        ), self.assertRaisesRegex(ValueError, "invalid media"):
            self.backend.import_discovery_file(source)

        self.assertFalse((self.root / "wallpaper.jpg").exists())

    def test_cancelled_download_removes_result_without_importing(self):
        import threading
        from mpvpaper_download import DownloadOutcome
        downloaded = self.root / "cancelled.jpg"
        downloaded.write_bytes(b"image")
        event = threading.Event()
        self.backend.downloader = mock.Mock()

        def finish_then_cancel(*_args, **_kwargs):
            event.set()
            return DownloadOutcome(downloaded, "ok", "direct")

        self.backend.downloader.download.side_effect = finish_then_cancel
        with mock.patch.object(self.library, "import_file") as import_file:
            result = self.backend.download_discovery_page(
                "https://wallpapercave.com/categories/anime-manga", "Anime", 1080,
                cancel_event=event,
            )
        self.assertEqual(result.source, "cancelled")
        self.assertFalse(downloaded.exists())
        import_file.assert_not_called()

    def test_playlist_next_is_functional(self):
        playlist = self.backend.create_playlist("Night")
        self.backend.add_to_playlist(playlist.id, self.wallpaper.id)
        selected, _result = self.backend.play_next(playlist.id, "DP-1")
        self.assertEqual(selected.id, self.wallpaper.id)
        self.assertEqual(self.backend.history.list()[0].reason, "playlist")

    def test_apply_lockscreen_and_screensaver_without_desktop(self):
        thumb = self.root / "thumb.jpg"
        thumb.write_bytes(b"img")
        self.backend.ensure_thumbnail = mock.Mock(return_value=thumb)
        adapter = mock.Mock()
        adapter.apply_screensaver.return_value = {"ok": True}
        adapter.apply_lockscreen.return_value = {"ok": True}
        self.backend.system_adapter = adapter

        result = self.backend.apply(
            self.wallpaper.id,
            "DP-1",
            apply_targets=("screensaver", "lockscreen"),
        )

        self.client.play.assert_not_called()
        adapter.apply_screensaver.assert_called_once_with(str(thumb))
        adapter.apply_lockscreen.assert_called_once_with(str(thumb))
        self.assertEqual(result["screensaver"], {"ok": True})
        self.assertEqual(result["lockscreen"], {"ok": True})

    def test_apply_requires_at_least_one_target(self):
        with self.assertRaises(ValueError):
            self.backend.apply(self.wallpaper.id, "DP-1", apply_targets=())

    def test_apply_all_targets_runs_desktop_screensaver_and_lockscreen(self):
        import base64
        image = self.root / "wall.png"
        image.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        ))
        with mock.patch.object(
            self.library,
            "probe",
            return_value=MediaMetadata(MediaType.IMAGE, None, 1, 1, None, None, None, 67),
        ):
            item = self.library.import_file(image)
        self.client.play.return_value = {"ok": True}
        adapter = mock.Mock()
        adapter.apply_screensaver.return_value = {"ok": True}
        adapter.apply_lockscreen.return_value = {"ok": True}
        self.backend.system_adapter = adapter

        result = self.backend.apply(
            item.id,
            "DP-1",
            apply_targets=("desktop", "screensaver", "lockscreen"),
        )

        self.client.play.assert_called_once_with("DP-1", str(image))
        adapter.apply_screensaver.assert_called_once_with(str(image))
        adapter.apply_lockscreen.assert_called_once_with(str(image))
        self.assertIn("screensaver", result)
        self.assertIn("lockscreen", result)

    def test_list_and_restore_from_trash(self):
        image = self.root / "restore-me.png"
        image.write_bytes(b"pngdata")
        trash_dir = self.backend._trash_dir()
        (trash_dir / "files").mkdir(parents=True, exist_ok=True)
        (trash_dir / "info").mkdir(parents=True, exist_ok=True)
        (trash_dir / "files" / "restore-me.png").write_bytes(image.read_bytes())
        image.unlink()
        (trash_dir / "info" / "restore-me.png.trashinfo").write_text(
            f"[Trash Info]\nPath={image}\nDeletionDate=2026-12-14T20:00:00\n",
            encoding="utf-8",
        )

        items = self.backend.list_trash()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "restore-me.png")

        restored = self.backend.restore_from_trash("restore-me.png")
        self.assertTrue(image.is_file())
        self.assertEqual(restored.path, image.resolve())
        self.assertEqual(self.backend.list_trash(), [])

    def test_restore_scene_project_from_trash(self):
        scene_dir = self.root / "restore-scene"
        trash_dir = self.backend._trash_dir()
        trashed_scene = trash_dir / "files" / "restore-scene"
        trashed_scene.mkdir(parents=True, exist_ok=True)
        (trashed_scene / "project.json").write_text(
            '{"title":"Restored Scene","type":"scene","file":"scene.pkg"}',
            encoding="utf-8",
        )
        (trashed_scene / "scene.pkg").write_bytes(b"pkg")
        (trash_dir / "info").mkdir(parents=True, exist_ok=True)
        (trash_dir / "info" / "restore-scene.trashinfo").write_text(
            f"[Trash Info]\nPath={scene_dir}\nDeletionDate=2026-12-14T20:05:00\n",
            encoding="utf-8",
        )

        restored = self.backend.restore_from_trash("restore-scene")
        self.assertTrue(scene_dir.is_dir())
        self.assertEqual(restored.path, scene_dir.resolve())
        self.assertEqual(restored.media_type.value, "scene")
        self.assertEqual(self.backend.list_trash(), [])

    def test_optimize_video_queues_task_and_preserves_original(self):
        queued = {"task_id": "task-123", "state": "queued"}
        self.client.media_optimize.return_value = queued

        result = self.backend.optimize_video(
            self.wallpaper.id,
            resolution="1080p",
            codec="h264",
        )

        self.assertEqual(result, queued)
        self.assertTrue(self.wallpaper.path.is_file())
        self.client.media_optimize.assert_called_once_with({
            "file_path": str(self.wallpaper.path), "resolution": "1080p",
            "fps": "original", "codec": "h264", "compression": "medium",
            "format": "mp4", "confirmed_lossy": True,
        })

    def test_decoding_status_reports_hardware_or_software(self):
        self.assertFalse(self.backend.decoding_status("DP-1")["active"])

        sock = self.paths.mpv_socket("DP-1")
        sock.parent.mkdir(parents=True, exist_ok=True)
        import socket as pysock
        server = pysock.socket(pysock.AF_UNIX, pysock.SOCK_STREAM)
        server.bind(str(sock))
        server.listen(1)
        try:
            with mock.patch("mpvpaper_engine.playback.MpvClient.get_property", side_effect=["vaapi", "h264", 60.0]):
                info = self.backend.decoding_status("DP-1")
            self.assertTrue(info["active"])
            self.assertTrue(info["hardware_active"])
            self.assertIn("vaapi", info["label"])

            with mock.patch("mpvpaper_engine.playback.MpvClient.get_property", side_effect=["no", "av1", 24.0]):
                sw = self.backend.decoding_status("DP-1")
            self.assertTrue(sw["active"])
            self.assertFalse(sw["hardware_active"])
            self.assertIn("logiciel", sw["label"])
        finally:
            server.close()


if __name__ == "__main__":
    unittest.main()
