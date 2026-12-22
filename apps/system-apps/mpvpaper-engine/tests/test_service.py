import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest import mock


MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))
from mpvpaper_engine.ipc import (  # noqa: E402
    EngineAlreadyRunningError,
    EngineClient,
    EngineProtocolError,
)
from mpvpaper_engine import __version__  # noqa: E402
from mpvpaper_engine.paths import EnginePaths  # noqa: E402
from mpvpaper_engine.service import EngineService  # noqa: E402
from mpvpaper_engine.service import initial_state_from_config  # noqa: E402
from mpvpaper_engine.config import normalize_v2_config  # noqa: E402
from mpvpaper_engine.state import read_state  # noqa: E402


def temporary_paths(root):
    root = Path(root)
    return EnginePaths.from_environment({
        "HOME": str(root / "home"), "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"), "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_RUNTIME_DIR": str(root / "runtime"),
    })


class ServiceTests(unittest.TestCase):
    def setUp(self):
        # Never create desktop windows or alter the user's graphical session.
        overlay = mock.patch("mpvpaper_engine.playback.DesktopHud", autospec=True)
        self.overlay = overlay.start().return_value
        self.addCleanup(overlay.stop)
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = temporary_paths(self.temporary.name)
        self.paths.config_home.mkdir(parents=True)
        self.paths.config_file.write_text(json.dumps({
            "output": "eDP-1",
            "wallpaper": "/wallpapers/laptop.mp4",
            "volume": 12,
            "assignments": {
                "eDP-1": {"wallpaper": "/wallpapers/laptop.mp4", "volume": 12},
                "HDMI-A-1": {"wallpaper": "/wallpapers/external.png", "volume": 34, "loop": False},
            },
        }), encoding="utf-8")
        self.service = EngineService(self.paths)
        runtime_backend = mock.patch(
            "mpvpaper_engine.runtimes.runtime_manager.RuntimeManager._media_backend",
            return_value=("mpvpaper", True, []),
        )
        runtime_backend.start()
        self.addCleanup(runtime_backend.stop)
        systemd = mock.Mock()
        systemd.unit_status.return_value = "inactive"
        systemd.details.return_value = {"state": "inactive", "description": "", "process": 0}
        self.service.runtimes.systemd = systemd
        self.service.runtimes.lwe.systemd = systemd
        self.service.runtimes.mpv.start = mock.Mock(return_value="systemd")
        self.service.playback.systemd = systemd
        from mpvpaper_engine.monitors import MonitorInfo
        self.service.runtimes.monitor_detector = lambda: [MonitorInfo("eDP-1")]
        self.service._monitor_events = lambda: None

    def test_default_library_roots_include_optimized_media_cache(self):
        optimized_root = self.paths.cache_home / "media-optimized"
        self.assertIn(optimized_root, self.service._default_library_roots())

    def test_save_playback_settings_preserves_wallpaper_and_updates_runtime_config(self):
        from mpvpaper_engine.config import load_config
        settings = {"speed": 1.5, "volume": 30, "muted": False,
                    "loop": False, "performance_profile": "quality", "fit_mode": "contain"}
        self.service._save_playback_settings({"output": "eDP-1", "settings": settings})
        saved = load_config(self.paths).outputs["eDP-1"]
        self.assertEqual(saved["wallpaper"], "/wallpapers/laptop.mp4")
        for key, value in settings.items():
            self.assertEqual(saved[key], value)
            self.assertEqual(self.service.playback.config.outputs["eDP-1"][key], value)

    def test_save_rejects_invalid_values_without_changing_disk(self):
        from mpvpaper_engine.ipc import RPCError
        before = self.paths.config_file.read_bytes()
        for settings in ({"speed": float("nan")}, {"speed": 99}, {"muted": "false"},
                         {"wallpaper": "/other"}, {"performance_profile": "invalid"},
                         {"fit_mode": "invalid"}):
            with self.assertRaises(RPCError):
                self.service._save_playback_settings({"output": "eDP-1", "settings": settings})
        self.assertEqual(before, self.paths.config_file.read_bytes())

    def tearDown(self):
        self.service.shutdown()
        self.temporary.cleanup()

    def test_service_startup(self):
        self.service.start()
        self.assertTrue(self.service.server.running)

    def test_config_is_loaded_without_migration(self):
        before = self.paths.config_file.read_bytes()
        self.assertEqual(set(self.service.config.outputs), {"eDP-1", "HDMI-A-1"})
        self.assertEqual(self.paths.config_file.read_bytes(), before)

    def test_initial_state_is_prudent(self):
        state = self.service.state.snapshot()
        output = state.outputs["eDP-1"]
        self.assertEqual(output.status.value, "stopped")
        self.assertIsNone(output.position)
        self.assertIsNone(output.duration)
        self.assertEqual(str(output.path), "/wallpapers/laptop.mp4")

    def test_wildcard_is_not_a_runtime_output(self):
        config = normalize_v2_config({
            "schema_version": 2,
            "outputs": {
                "*": {"wallpaper": "/wallpapers/all.mp4"},
                "eDP-1": {"wallpaper": "/wallpapers/laptop.mp4"},
            },
        })
        state = initial_state_from_config(config)
        self.assertNotIn("*", state.outputs)
        self.assertIn("eDP-1", state.outputs)

    def test_ping(self):
        self.service.start()
        self.assertEqual(EngineClient(self.paths).ping(), {"pong": True})

    def test_get_version(self):
        self.service.start()
        version = EngineClient(self.paths).get_version()
        self.assertEqual(version["engine"], __version__)
        self.assertEqual(version["protocol"], 1)
        self.assertEqual(version["state"], 1)

    def test_list_outputs(self):
        self.service.start()
        self.assertEqual(EngineClient(self.paths).list_outputs(), ["HDMI-A-1", "eDP-1"])

    def test_get_output_state(self):
        self.service.start()
        output = EngineClient(self.paths).get_output_state("HDMI-A-1")
        self.assertEqual(output["path"], "/wallpapers/external.png")
        self.assertEqual(output["volume"], 34)
        self.assertFalse(output["loop"])

    def test_loop_control_updates_inspector_state(self):
        self.service._require_mpv = mock.Mock()
        self.service.playback.set_loop = mock.Mock()
        result = self.service._set_loop({"output": "eDP-1", "enabled": False})
        self.assertEqual(result, {"loop": False})
        self.assertFalse(self.service._get_output_state({"output": "eDP-1"})["loop"])

    def test_unknown_output_returns_error(self):
        self.service.start()
        with self.assertRaises(EngineProtocolError) as caught:
            EngineClient(self.paths).get_output_state("DP-9")
        self.assertEqual(caught.exception.code, "output_not_found")

    def test_state_file_created_with_running_status(self):
        self.service.start()
        self.assertEqual(read_state(self.paths).service_status, "running")

    def test_start_reconstructs_preexisting_wallpaper_once(self):
        self.paths.mpv_socket_dir.mkdir(parents=True)
        existing = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        existing.bind(str(self.paths.mpv_socket("eDP-1")))
        self.service.playback.get_state = mock.Mock()
        try:
            self.service.start()
            self.service.playback.get_state.assert_called_once_with("eDP-1")
        finally:
            existing.close()

    def test_start_restores_existing_saved_wallpaper(self):
        wallpaper = self.paths.config_home / "saved.mp4"
        wallpaper.write_bytes(b"video")
        self.service.config.outputs = {
            "eDP-1": {"wallpaper": str(wallpaper), "autostart": True},
        }
        self.service.playback.play = mock.Mock(return_value="loadfile")

        self.service.start()

        self.service.playback.play.assert_not_called()
        self.service.runtimes.mpv.start.assert_called_once()
        self.assertEqual(self.service.runtimes.mpv.start.call_args.args[0], "eDP-1")
        self.assertEqual(self.service.runtimes.mpv.start.call_args.args[1].path, wallpaper)

    def test_restore_same_does_not_start_stale_individual_wallpapers(self):
        from mpvpaper_engine.models import OutputMode
        wallpaper = self.paths.config_home / "saved.mp4"
        wallpaper.write_bytes(b"video")
        self.service.config.mode = OutputMode.SAME
        self.service.config.outputs = {
            "DP-1": {"wallpaper": str(wallpaper)},
            "DP-2": {"wallpaper": str(wallpaper)},
            "*": {"wallpaper": str(wallpaper)},
        }
        self.service.playback.play = mock.Mock()
        self.service._restore_configured_wallpapers()
        self.service.playback.play.assert_not_called()
        self.service.runtimes.mpv.start.assert_called_once()
        self.assertEqual(self.service.runtimes.mpv.start.call_args.args[0], "eDP-1")
        self.assertEqual(self.service.runtimes.mpv.start.call_args.args[1].path, wallpaper)

    def test_restore_independent_ignores_stale_wildcard(self):
        from mpvpaper_engine.monitors import MonitorInfo
        self.service.runtimes.monitor_detector = lambda: [MonitorInfo("DP-1"), MonitorInfo("DP-2")]
        from mpvpaper_engine.models import OutputMode
        wallpaper = self.paths.config_home / "saved.mp4"
        wallpaper.write_bytes(b"video")
        self.service.config.mode = OutputMode.INDEPENDENT
        self.service.config.outputs = {
            "DP-1": {"wallpaper": str(wallpaper)},
            "DP-2": {"wallpaper": str(wallpaper)},
            "*": {"wallpaper": str(wallpaper)},
        }
        self.service.playback.play = mock.Mock()
        self.service._restore_configured_wallpapers()
        self.service.playback.play.assert_not_called()
        self.assertEqual(
            [call.args[0] for call in self.service.runtimes.mpv.start.call_args_list],
            ["DP-1", "DP-2"],
        )
        self.assertEqual(
            [call.args[1].path for call in self.service.runtimes.mpv.start.call_args_list],
            [wallpaper, wallpaper],
        )

    def test_single_instance(self):
        self.service.start()
        second = EngineService(self.paths)
        with self.assertRaises(EngineAlreadyRunningError):
            second.start()
        second.shutdown()

    def test_request_shutdown_sets_event_without_signal(self):
        self.service.request_shutdown()
        self.assertTrue(self.service._stop_event.is_set())

    def test_shutdown_removes_socket_and_keeps_stopped_snapshot(self):
        self.service.start()
        self.service.shutdown()
        self.assertFalse(self.paths.engine_socket.exists())
        self.assertEqual(read_state(self.paths).service_status, "stopped")

    def test_shutdown_closes_task_manager(self):
        self.service.start()
        with mock.patch.object(self.service.task_manager, "shutdown", wraps=self.service.task_manager.shutdown) as shutdown:
            self.service.shutdown()
        shutdown.assert_called_once_with()

    def test_playback_pause_and_seek_are_dispatched(self):
        self.service.playback.pause = mock.Mock()
        self.service.playback.seek = mock.Mock()
        self.service.start()
        client = EngineClient(self.paths)
        self.assertEqual(client.pause("eDP-1"), {"paused": True})
        self.assertEqual(client.seek("eDP-1", 8.5), {"position": 8.5})
        self.service.playback.pause.assert_called_once_with("eDP-1")
        self.service.playback.seek.assert_called_once_with("eDP-1", 8.5)

    def test_playback_live_settings_are_dispatched(self):
        self.service.playback.set_volume = mock.Mock(return_value=100)
        self.service.playback.set_speed = mock.Mock(return_value=0.5)
        self.service.start()
        client = EngineClient(self.paths)
        self.assertEqual(client.set_volume("eDP-1", 200), {"volume": 100})
        self.assertEqual(client.set_speed("eDP-1", 0.5), {"speed": 0.5})

    def test_playback_invalid_parameters_are_structured_errors(self):
        self.service.start()
        with self.assertRaises(EngineProtocolError) as caught:
            EngineClient(self.paths).request("set_mute", {
                "output": "eDP-1", "muted": "false",
            })
        self.assertEqual(caught.exception.code, "playback_error")

    def test_hud_preview_is_ipc_only_and_does_not_change_config_file(self):
        self.service.playback.preview_hud = mock.Mock(
            return_value={"previewed": ["eDP-1"]}
        )
        self.service.start()
        before = self.paths.config_file.read_bytes()
        persistent = self.service.config.ui["hud"]
        result = EngineClient(self.paths).preview_hud(
            "eDP-1", {"enabled": True, "position": {"x": 0.8, "y": 0.4}}
        )
        self.assertEqual(result, {"previewed": ["eDP-1"]})
        self.service.playback.preview_hud.assert_called_once()
        self.assertEqual(self.paths.config_file.read_bytes(), before)
        self.assertEqual(self.service.config.ui["hud"], persistent)

    def test_clear_hud_preview_is_dispatched(self):
        self.service.playback.clear_hud_preview = mock.Mock(
            return_value={"cleared": ["eDP-1"]}
        )
        self.service.start()
        self.assertEqual(
            EngineClient(self.paths).clear_hud_preview("eDP-1"),
            {"cleared": ["eDP-1"]},
        )
        self.service.playback.clear_hud_preview.assert_called_once_with("eDP-1")


if __name__ == "__main__":
    unittest.main()
