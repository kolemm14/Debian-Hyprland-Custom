import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MODULE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE_DIR))

from mpvpaper_engine.config import normalize_v2_config  # noqa: E402
from mpvpaper_engine.desktop_player import (  # noqa: E402
    MpvIpcShimServer,
    parse_geometry,
    parse_mpv_options_string,
    run_gnome_wayland_player,
)
from mpvpaper_engine.models import PlaybackStatus  # noqa: E402
from mpvpaper_engine.monitors import (  # noqa: E402
    MonitorError,
    MonitorInfo,
    detect_all_monitors,
    detect_desktop_monitors,
    detect_kde_monitors,
    detect_niri_monitors,
    detect_sway_monitors,
    detect_wlr_randr_monitors,
    detect_xrandr_monitors,
)
from mpvpaper_engine.paths import EnginePaths  # noqa: E402
from mpvpaper_engine.playback import MpvClient, PlaybackController, PlaybackError  # noqa: E402
from mpvpaper_engine.plasma_wallpaper import PlasmaWallpaperController  # noqa: E402
from mpvpaper_engine.state import EngineState, StateStore  # noqa: E402
from mpvpaper_engine.system_integration import (  # noqa: E402
    DesktopEnvironmentInfo,
    GNOME_EXTENSION_UUID,
    PLASMA_WALLPAPER_PLUGIN_ID,
    detect_environment,
    install_desktop_integrations,
)
from mpvpaper_engine.systemd import SystemdManager  # noqa: E402


class FakeIpcBackend:
    def __init__(self, path: Path):
        self.props = {
            "path": str(path),
            "pause": False,
            "time-pos": 1.5,
            "duration": 10.0,
            "volume": 25,
            "mute": False,
            "speed": 1.0,
            "loop-file": "inf",
        }
        self.seeks = []
        self.loaded = []

    def get_property(self, name: str):
        return self.props.get(name)

    def set_property(self, name: str, value):
        self.props[name] = value

    def loadfile(self, path: Path):
        self.loaded.append(Path(path))
        self.props["path"] = str(path)

    def seek(self, seconds: float, mode: str = "absolute"):
        self.seeks.append((seconds, mode))
        if mode == "absolute":
            self.props["time-pos"] = seconds

    def quit(self):
        pass


class MultiDesktopEnvironmentTests(unittest.TestCase):
    def test_gnome_extension_tracks_live_monitor_geometry(self):
        extension = (
            MODULE_DIR / "integrations/gnome-shell"
            / "mpvpaper-engine-bg@kebemouhamet08.github.io/extension.js"
        ).read_text(encoding="utf-8")
        self.assertIn("metaWindow.connect('size-changed'", extension)
        self.assertIn("Main.layoutManager.connect('monitors-changed'", extension)
        self.assertIn("Main.layoutManager?.disconnect(id)", extension)
        self.assertIn("Main.layoutManager?.monitors?.[monitorIndex]", extension)
        self.assertIn("this._actor.set_size(width, height)", extension)
        self.assertIn("backgroundGroup.add_child(actor)", extension)
        self.assertNotIn("Clutter.Clone", extension)
        self.assertNotIn("_createBackgroundActor", extension)

    def test_gnome_extension_enabled_rejects_inactive_and_disabled(self):
        from mpvpaper_engine.system_integration import is_gnome_extension_enabled
        for output in (
            "State: INACTIVE\nEnabled: No\n",
            "State: DISABLED\n",
            "État: INACTIF\n",
            "State: ERROR\n",
        ):
            runner = mock.Mock(return_value=subprocess.CompletedProcess([], 0, output, ""))
            self.assertFalse(
                is_gnome_extension_enabled(
                    runner=runner,
                    which=lambda c: "/usr/bin/gnome-extensions" if c == "gnome-extensions" else None,
                ),
                msg=f"Expected False for {output!r}",
            )
        for output in ("State: ENABLED\n", "State: ACTIVE\nEnabled: Yes\n", "État: ACTIVÉ\n"):
            runner = mock.Mock(return_value=subprocess.CompletedProcess([], 0, output, ""))
            self.assertTrue(
                is_gnome_extension_enabled(
                    runner=runner,
                    which=lambda c: "/usr/bin/gnome-extensions" if c == "gnome-extensions" else None,
                ),
                msg=f"Expected True for {output!r}",
            )

    def test_detect_xfce_x11_and_wayland(self):
        xfce_x11 = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "x11"},
            which=lambda c: f"/usr/bin/{c}" if c in {"mpv", "xflock4"} else None,
        )
        self.assertEqual(xfce_x11.desktop, "XFCE")
        self.assertEqual(xfce_x11.compositor, "xfwm4")
        self.assertEqual(xfce_x11.video_backend, "x11_mpv")
        self.assertFalse(xfce_x11.supports_layer_shell)
        self.assertTrue(xfce_x11.supports_video_wallpaper)

        xfce_wl = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "wayland"},
            which=lambda c: f"/usr/bin/{c}" if c == "mpv" else None,
        )
        self.assertEqual(xfce_wl.desktop, "XFCE")
        self.assertEqual(xfce_wl.video_backend, "unsupported")
        self.assertFalse(xfce_wl.supports_layer_shell)
        self.assertIn("expérimentale", xfce_wl.details)

    def test_set_performance_profile_preserves_desktop_player_backend(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = EnginePaths.from_environment({
                "HOME": str(root / "home"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
                "XDG_CACHE_HOME": str(root / "cache"),
                "XDG_RUNTIME_DIR": str(root / "runtime"),
            })
            media = root / "clip.mp4"
            media.write_bytes(b"mp4")
            config = normalize_v2_config({"schema_version": 2, "outputs": {"HDMI-1": {"wallpaper": str(media)}}})
            systemd = mock.Mock()
            x11_env = DesktopEnvironmentInfo(
                desktop="XFCE", session_type="x11",
                lock_supported=False, screensaver_supported=False,
                detected_lock_tool=None, detected_idle_tool=None,
                details="XFCE", compositor="xfwm4", video_backend="x11_mpv",
                supports_video_wallpaper=True,
            )
            controller = PlaybackController(
                config, paths, systemd=systemd,
                monitor_detector=lambda: [MonitorInfo("HDMI-1", 1920, 1080, 60.0, 0, 0)],
                env_detector=lambda: x11_env,
            )
            controller.set_performance_profile("HDMI-1", "balanced")
            kwargs = systemd.start_output.call_args.kwargs
            self.assertEqual(kwargs["backend"], "x11_mpv")
            self.assertEqual(kwargs["socket_path"], paths.mpv_socket("HDMI-1"))
            self.assertEqual(kwargs["geometry"], (0, 0, 1920, 1080))

    def test_gnome_wayland_uses_native_mpv_with_engine_ipc_and_geometry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "wallpaper.mkv"
            media.touch()
            socket_path = root / "runtime" / "wallpaper.sock"
            process = mock.Mock()
            process.poll.return_value = 0
            process.wait.return_value = 0
            with mock.patch("mpvpaper_engine.desktop_player.shutil.which", return_value="/usr/bin/mpv"), \
                 mock.patch("mpvpaper_engine.desktop_player.subprocess.Popen", return_value=process) as popen, \
                 mock.patch("mpvpaper_engine.desktop_player.signal.signal"):
                result = run_gnome_wayland_player(
                    "eDP-1", media, socket_path,
                    "hwdec=auto-safe vd-lavc-dr=yes", (0, 0, 1920, 1080),
                )

            self.assertEqual(result, 0)
            command = popen.call_args.args[0]
            self.assertEqual(command[:7], [
                "/usr/bin/mpv", "--no-config", "--no-border", "--osc=no", "--force-window=yes",
                "--geometry=1920x1080",
                "--title=mpvpaper-engine-bg:eDP-1@0,0,1920x1080",
            ])
            self.assertIn(f"--input-ipc-server={socket_path}", command)
            self.assertIn("--hwdec=auto-safe", command)
            self.assertEqual(command[-1], str(media))

    def test_gnome_wayland_uses_detected_non_full_hd_output_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "wallpaper.mkv"
            media.touch()
            process = mock.Mock()
            process.poll.return_value = 0
            process.wait.return_value = 0
            with mock.patch("mpvpaper_engine.desktop_player.shutil.which", return_value="/usr/bin/mpv"), \
                 mock.patch("mpvpaper_engine.desktop_player.subprocess.Popen", return_value=process) as popen, \
                 mock.patch("mpvpaper_engine.desktop_player.signal.signal"):
                result = run_gnome_wayland_player(
                    "DP-1", media, root / "wallpaper.sock", "", (1920, 0, 2560, 1440),
                )

            command = popen.call_args.args[0]
            self.assertEqual(result, 0)
            self.assertIn("--geometry=2560x1440", command)
            self.assertIn("--title=mpvpaper-engine-bg:DP-1@1920,0,2560x1440", command)

    def test_gnome_wayland_without_geometry_leaves_window_size_unset(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            media = root / "wallpaper.mkv"
            media.touch()
            process = mock.Mock()
            process.poll.return_value = 0
            process.wait.return_value = 0
            with mock.patch("mpvpaper_engine.desktop_player.shutil.which", return_value="/usr/bin/mpv"), \
                 mock.patch("mpvpaper_engine.desktop_player.subprocess.Popen", return_value=process) as popen, \
                 mock.patch("mpvpaper_engine.desktop_player.signal.signal"):
                result = run_gnome_wayland_player(
                    "eDP-1", media, root / "wallpaper.sock", "", None,
                )

            command = popen.call_args.args[0]
            self.assertEqual(result, 0)
            self.assertFalse(any(arg.startswith("--geometry=") for arg in command))

    def test_detect_wlroots_sway_and_niri(self):
        sway = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "sway", "SWAYSOCK": "/run/user/1000/sway.sock"},
            which=lambda c: f"/usr/bin/{c}" if c in {"mpvpaper", "swaylock"} else None,
        )
        self.assertEqual(sway.desktop, "Sway")
        self.assertEqual(sway.compositor, "sway")
        self.assertEqual(sway.video_backend, "unsupported")
        self.assertTrue(sway.supports_layer_shell)
        self.assertFalse(sway.supports_video_wallpaper)

        niri = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "niri", "XDG_SESSION_TYPE": "wayland"},
            which=lambda c: f"/usr/bin/{c}" if c == "mpvpaper" else None,
        )
        self.assertEqual(niri.desktop, "Niri")
        self.assertEqual(niri.video_backend, "unsupported")
        self.assertFalse(niri.supports_video_wallpaper)

    def test_detect_gnome_wayland_and_x11(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            ext_dir = home / ".local" / "share" / "gnome-shell" / "extensions" / GNOME_EXTENSION_UUID
            ext_dir.mkdir(parents=True)
            (ext_dir / "extension.js").write_text("export default class {}", encoding="utf-8")

            runner = mock.Mock(
                return_value=subprocess.CompletedProcess([], 0, "State: ENABLED\n", "")
            )
            gnome_wl = detect_environment(
                environ={"XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "XDG_SESSION_TYPE": "wayland"},
                which=lambda c: f"/usr/bin/{c}" if c in {"gsettings", "gnome-extensions", "mpv"} else None,
                runner=runner,
                home=home,
            )
            self.assertEqual(gnome_wl.desktop, "GNOME")
            self.assertEqual(gnome_wl.video_backend, "gnome_wayland")
            self.assertTrue(gnome_wl.supports_video_wallpaper)
            self.assertFalse(gnome_wl.supports_layer_shell)

        gnome_x11 = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "x11"},
            which=lambda c: f"/usr/bin/{c}" if c in {"mpv", "gsettings"} else None,
        )
        self.assertEqual(gnome_x11.video_backend, "x11_mpv")
        self.assertTrue(gnome_x11.supports_video_wallpaper)

    def test_detect_kde_as_planned_but_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            plugin_dir = home / ".local" / "share" / "plasma" / "wallpapers" / PLASMA_WALLPAPER_PLUGIN_ID
            plugin_dir.mkdir(parents=True)
            (plugin_dir / "metadata.json").write_text("{}", encoding="utf-8")

            kde_plugin = detect_environment(
                environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
                which=lambda c: f"/usr/bin/{c}" if c in {"qdbus6", "kwriteconfig6"} else None,
                home=home,
            )
            self.assertTrue(kde_plugin.plasma_plugin_installed)
            self.assertEqual(kde_plugin.video_backend, "plasma_plugin")
            self.assertTrue(kde_plugin.supports_video_wallpaper)

        with mock.patch("mpvpaper_engine.system_integration.is_plasma_plugin_installed", return_value=False):
            kde_wl_fallback = detect_environment(
                environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
                which=lambda c: f"/usr/bin/{c}" if c == "mpvpaper" else None,
            )
        self.assertEqual(kde_wl_fallback.video_backend, "unsupported")
        self.assertFalse(kde_wl_fallback.supports_video_wallpaper)
        self.assertTrue(kde_wl_fallback.supports_layer_shell)

    def test_install_desktop_integration_installs_engine_extension_with_consent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            def runner(command, **_kwargs):
                state = "State: ENABLED\n" if command[1] == "info" else ""
                return subprocess.CompletedProcess(command, 0, state, "")
            result = install_desktop_integrations(
                MODULE_DIR / "integrations", home=home, runner=runner,
                which=lambda c: "/usr/bin/gnome-extensions" if c == "gnome-extensions" else None,
                enable=True,
            )
            installed = home / ".local/share/gnome-shell/extensions" / GNOME_EXTENSION_UUID
            self.assertTrue((installed / "extension.js").is_file())
            self.assertTrue(result["enabled"])
            self.assertFalse(result["requires_shell_reload"])

    def test_existing_user_extension_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            installed = home / ".local/share/gnome-shell/extensions" / GNOME_EXTENSION_UUID
            installed.mkdir(parents=True)
            (installed / "metadata.json").write_text(json.dumps({"uuid": GNOME_EXTENSION_UUID}))
            (installed / "extension.js").write_text("user-owned")
            result = install_desktop_integrations(MODULE_DIR / "integrations", home=home)
            self.assertTrue(result["installed"])
            self.assertEqual((installed / "extension.js").read_text(), "user-owned")


class MultiDesktopMonitorTests(unittest.TestCase):
    def test_detect_kde_monitors_parses_dict_and_list_modes(self):
        payload = {
            "outputs": [
                {
                    "name": "eDP-1",
                    "connected": True,
                    "enabled": True,
                    "priority": 1,
                    "pos": {"x": 0, "y": 0},
                    "scale": 1.25,
                    "currentModeId": "m1",
                    "modes": {
                        "m1": {"id": "m1", "size": {"width": 1920, "height": 1200}, "refreshRate": 60.0}
                    },
                },
                {
                    "name": "HDMI-A-1",
                    "connected": True,
                    "enabled": True,
                    "pos": {"x": 1920, "y": 0},
                    "currentModeId": "2",
                    "modes": [
                        {"id": "2", "size": {"width": 2560, "height": 1440}, "refreshRate": 144.0}
                    ],
                },
                {"name": "DP-2", "connected": False, "enabled": False},
            ]
        }
        runner = mock.Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(payload), ""))
        monitors = detect_kde_monitors(runner)
        self.assertEqual(len(monitors), 2)
        self.assertEqual(monitors[0].name, "eDP-1")
        self.assertEqual((monitors[0].width, monitors[0].height, monitors[0].scale), (1920, 1200, 1.25))
        self.assertTrue(monitors[0].focused)
        self.assertEqual((monitors[1].name, monitors[1].x, monitors[1].width, monitors[1].refresh_rate), ("HDMI-A-1", 1920, 2560, 144.0))

    def test_detect_sway_niri_wlr_and_xrandr(self):
        sway_json = [{"name": "DP-1", "active": True, "focused": True, "rect": {"x": 0, "y": 0, "width": 1920, "height": 1080}, "current_mode": {"refresh": 60000}, "scale": 1.0}]
        sway = detect_sway_monitors(mock.Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(sway_json), "")))
        self.assertEqual((sway[0].name, sway[0].refresh_rate), ("DP-1", 60.0))

        niri_json = {"DP-2": {"name": "DP-2", "logical": {"x": 0, "y": 0, "width": 2560, "height": 1440, "scale": 1.0}, "modes": [{"refresh_rate": 120000}], "current_mode": 0}}
        niri = detect_niri_monitors(mock.Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(niri_json), "")))
        self.assertEqual((niri[0].name, niri[0].refresh_rate), ("DP-2", 120.0))

        wlr_json = [{"name": "eDP-1", "enabled": True, "position": {"x": 0, "y": 0}, "scale": 1.5, "modes": [{"width": 1920, "height": 1080, "refresh": 60.0, "current": True}]}]
        wlr = detect_wlr_randr_monitors(mock.Mock(return_value=subprocess.CompletedProcess([], 0, json.dumps(wlr_json), "")))
        self.assertEqual((wlr[0].name, wlr[0].width, wlr[0].scale), ("eDP-1", 1920, 1.5))

        xrandr_out = "Screen 0: minimum 8 x 8\nHDMI-1 connected primary 1920x1080+0+0\n   1920x1080     60.00*+  59.94\n"
        xmon = detect_xrandr_monitors(mock.Mock(return_value=subprocess.CompletedProcess([], 0, xrandr_out, "")))
        self.assertEqual((xmon[0].name, xmon[0].width, xmon[0].refresh_rate, xmon[0].focused), ("HDMI-1", 1920, 60.0, True))

    def test_detect_desktop_monitors_requires_active_session_without_probes(self):
        failing_runner = mock.Mock(side_effect=OSError("missing"))
        with self.assertRaises(MonitorError):
            detect_desktop_monitors(failing_runner, environ={})
        fallback = detect_all_monitors(failing_runner, environ={"XDG_CURRENT_DESKTOP": "GNOME", "WAYLAND_DISPLAY": "wayland-0"})
        self.assertEqual([m.name for m in fallback], ["default"])


class PlasmaAndPlayerTests(unittest.TestCase):
    def test_plasma_image_applies_exif_orientation_before_fitting(self):
        qml = (MODULE_DIR / "integrations/plasma/io.github.kebemouhamet08.mpvpaper/contents/ui/main.qml").read_text()
        self.assertIn("autoTransform: true", qml)

    def test_plasma_controller_builds_safe_script(self):
        calls = []

        def fake_runner(cmd, **_kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            video = Path(tmp) / "wall 'test'.mp4"
            video.write_bytes(b"mp4")
            ctrl = PlasmaWallpaperController(runner=fake_runner, which=lambda c: "/usr/bin/qdbus6" if c == "qdbus6" else None)
            res = ctrl.apply("DP-1", video, muted=False, volume=45, speed=1.25, loop=True, fit_mode="contain")
            self.assertTrue(res["ok"])
            script = calls[-1][-1]
            self.assertIn('screenForConnector("DP-1")', script)
            self.assertIn(PLASMA_WALLPAPER_PLUGIN_ID, script)
            self.assertIn("'Volume', 45", script)
            self.assertIn("'Muted', false", script)
            ctrl.update_settings("*", {"Paused": True})
            self.assertIn("desktops()", calls[-1][-1])
            ctrl.stop("DP-1")
            self.assertIn("org.kde.image", calls[-1][-1])

    def test_desktop_player_ipc_shim_and_option_parsing(self):
        self.assertEqual(parse_geometry("1920,0,2560x1440"), (1920, 0, 2560, 1440))
        self.assertIsNone(parse_geometry("bad"))
        opts = parse_mpv_options_string("speed=1.5 aid=auto volume=40 mute=no loop-file=no panscan=0.0 keepaspect=yes brightness=10")
        self.assertEqual(opts["speed"], 1.5)
        self.assertEqual(opts["volume"], 40)
        self.assertFalse(opts["muted"])
        self.assertFalse(opts["loop"])
        self.assertEqual(opts["fit_mode"], "contain")
        self.assertEqual(opts["brightness"], 10)

        muted = parse_mpv_options_string("aid=auto volume=0 mute=yes")
        self.assertTrue(muted["muted"])

        unmuted = parse_mpv_options_string("aid=auto volume=45 mute=no")
        self.assertFalse(unmuted["muted"])

        with tempfile.TemporaryDirectory() as tmp:
            sock = Path(tmp) / "ipc.sock"
            media = Path(tmp) / "clip.mp4"
            media.write_bytes(b"mp4")
            backend = FakeIpcBackend(media)
            server = MpvIpcShimServer(sock, backend)
            server.start()
            try:
                client = MpvClient(sock, timeout=2.0)
                self.assertEqual(client.get_property("path"), str(media))
                client.set_property("pause", True)
                self.assertTrue(client.get_property("pause"))
                client.set_property("volume", 65)
                self.assertEqual(client.get_property("volume"), 65)
                client.seek(4.2, "absolute")
                self.assertEqual(client.get_property("time-pos"), 4.2)
            finally:
                server.stop()

    def test_systemd_starts_desktop_player_for_gnome_and_x11(self):
        calls = []

        def fake_runner(cmd, **_kwargs):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "wall.mp4"
            media.write_bytes(b"mp4")
            sock = Path(tmp) / "eDP-1.sock"
            mgr = SystemdManager(fake_runner)
            mgr.start_output(
                "eDP-1", media, "loop-file=inf",
                backend="gnome_wayland", socket_path=sock, geometry=(0, 0, 1920, 1080),
            )
            cmd = calls[-1]
            self.assertIn("mpvpaper_engine.desktop_player", cmd)
            self.assertIn("gnome-wayland", cmd)
            self.assertIn("0,0,1920x1080", cmd)

            with mock.patch("mpvpaper_engine.systemd.shutil.which", return_value="/usr/bin/mpv"):
                mgr.start_output("HDMI-1", media, "", backend="x11_mpv", socket_path=sock)
            self.assertIn("x11", calls[-1])

    def test_playback_controller_rejects_non_hyprland_desktops(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = EnginePaths.from_environment({
                "HOME": str(root / "home"),
                "XDG_CONFIG_HOME": str(root / "config"),
                "XDG_DATA_HOME": str(root / "data"),
                "XDG_CACHE_HOME": str(root / "cache"),
                "XDG_RUNTIME_DIR": str(root / "runtime"),
            })
            config = normalize_v2_config({"schema_version": 2})
            state = StateStore(paths, EngineState())
            video = root / "clip.mp4"
            video.write_bytes(b"mp4")
            image = root / "still.png"
            image.write_bytes(b"png")

            plasma_env = DesktopEnvironmentInfo(
                desktop="KDE Plasma", session_type="wayland",
                lock_supported=True, screensaver_supported=True,
                detected_lock_tool="kscreenlocker", detected_idle_tool=None,
                details="KDE", compositor="kwin", video_backend="unsupported",
                supports_video_wallpaper=False, plasma_plugin_installed=True,
            )
            systemd = mock.Mock()
            monitor_detector = mock.Mock(return_value=[])
            controller = PlaybackController(
                config, paths, state=state, systemd=systemd,
                provider_manager=mock.Mock(),
                monitor_detector=monitor_detector,
                env_detector=lambda: plasma_env,
            )
            with self.assertRaisesRegex(PlaybackError, "KDE Plasma n'est pas pris en charge"):
                controller.play("DP-1", video)
            monitor_detector.assert_not_called()
            systemd.stop_output.assert_not_called()

            # GNOME remains explicitly unsupported.
            gnome = DesktopEnvironmentInfo(
                desktop="GNOME", session_type="wayland",
                lock_supported=True, screensaver_supported=True,
                detected_lock_tool="gsettings", detected_idle_tool="gsettings",
                details="GNOME", compositor="mutter", video_backend="unsupported",
                supports_video_wallpaper=False,
            )
            gnome_systemd = mock.Mock()
            monitor_detector = mock.Mock(return_value=[])
            gnome_ctrl = PlaybackController(
                config, paths, state=state, systemd=gnome_systemd,
                provider_manager=mock.Mock(),
                monitor_detector=monitor_detector,
                env_detector=lambda: gnome,
            )
            for output, wallpaper in (("DP-1", image), ("*", video)):
                with self.assertRaisesRegex(PlaybackError, "GNOME n'est pas pris en charge"):
                    gnome_ctrl.play(output, wallpaper)
            monitor_detector.assert_not_called()
            gnome_systemd.stop_output.assert_not_called()
            gnome_systemd.start_output.assert_not_called()


if __name__ == "__main__":
    unittest.main()
