import unittest
from pathlib import Path
import tempfile
from mpvpaper_engine.system_integration import (
    detect_environment,
    HyprlandAdapter,
    GnomeAdapter,
    KdeAdapter,
    UnsupportedAdapter,
    get_adapter,
    UnsupportedEnvironmentError,
)


class TestSystemIntegration(unittest.TestCase):
    def test_detect_hyprland(self):
        info = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "Hyprland", "HYPRLAND_INSTANCE_SIGNATURE": "dummy"},
            which=lambda cmd: "/usr/bin/" + cmd if cmd in {"hyprlock", "hypridle"} else None,
        )
        self.assertEqual(info.desktop, "Hyprland")
        self.assertTrue(info.lock_supported)
        self.assertTrue(info.screensaver_supported)
        self.assertEqual(info.detected_lock_tool, "hyprlock")
        self.assertEqual(info.detected_idle_tool, "hypridle")
        self.assertEqual(info.video_backend, "unsupported")
        self.assertFalse(info.supports_video_wallpaper)

    def test_detect_gnome(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = detect_environment(
                environ={"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"},
                which=lambda cmd: "/usr/bin/" + cmd if cmd == "gsettings" else None,
                home=Path(tmp),
            )
        self.assertEqual(info.desktop, "GNOME")
        self.assertTrue(info.lock_supported)
        self.assertTrue(info.screensaver_supported)
        self.assertEqual(info.video_backend, "unsupported")
        self.assertFalse(info.supports_video_wallpaper)

    def test_detect_kde(self):
        info = detect_environment(
            environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"},
            which=lambda cmd: "/usr/bin/" + cmd if cmd == "kwriteconfig6" else None,
        )
        self.assertEqual(info.desktop, "KDE Plasma")
        self.assertTrue(info.lock_supported)

    def test_kde_lockscreen_sets_plugin_image_and_preview(self):
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            wallpaper = Path(tmp) / "lock.png"
            wallpaper.write_bytes(b"image")
            calls = []

            def runner(command, **_kwargs):
                calls.append(command)
                return subprocess.CompletedProcess(command, 0, "", "")

            adapter = KdeAdapter(runner=runner)
            with patch("mpvpaper_engine.system_integration.shutil.which", side_effect=lambda name: "/usr/bin/kwriteconfig6" if name == "kwriteconfig6" else None):
                result = adapter.apply_lockscreen(str(wallpaper))

            self.assertTrue(result["ok"])
            self.assertEqual(len(calls), 3)
            self.assertIn(["--key", "WallpaperPlugin", "org.kde.image"], [call[-3:] for call in calls])
            self.assertEqual(calls[1][-2:], ["Image", str(wallpaper.resolve())])
            self.assertEqual(calls[2][-2:], ["PreviewImage", str(wallpaper.resolve())])

    def test_kde_screensaver_sets_timeout_autolock_and_wallpaper(self):
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            wallpaper = Path(tmp) / "sleep.jpg"
            wallpaper.write_bytes(b"image")
            calls = []

            def runner(command, **_kwargs):
                calls.append(command)
                return subprocess.CompletedProcess(command, 0, "", "")

            adapter = KdeAdapter(runner=runner)
            with patch("mpvpaper_engine.system_integration.shutil.which", side_effect=lambda name: "/usr/bin/kwriteconfig6" if name == "kwriteconfig6" else None):
                result = adapter.apply_screensaver(str(wallpaper), idle_delay_seconds=240)

            self.assertEqual(result["minutes"], 4)
            self.assertEqual(len(calls), 5)
            self.assertIn(["--group", "Daemon", "--key", "Timeout", "4"], [call[-5:] for call in calls])
            self.assertIn(["--group", "Daemon", "--key", "Autolock", "true"], [call[-5:] for call in calls])
            self.assertEqual(calls[-1][-2:], ["PreviewImage", str(wallpaper.resolve())])

    def test_hyprland_adapter_preview(self):
        adapter = HyprlandAdapter()
        # Use an existing file like this test file
        test_file = str(Path(__file__).resolve())
        preview = adapter.apply_lockscreen(test_file, preview_only=True)
        self.assertTrue(preview["ok"])
        self.assertTrue(preview["preview_only"])
        self.assertIn(str(Path(test_file).resolve()), preview["generated_config"])
        self.assertEqual(preview["adapter"], "Hyprland")

        idle_prev = adapter.apply_screensaver(test_file, idle_delay_seconds=180, preview_only=True)
        self.assertTrue(idle_prev["ok"])
        self.assertIn("timeout = 180", idle_prev["generated_config"])

    def test_gnome_lock_and_screensaver_apply_static_image_and_enable_lock(self):
        import subprocess

        with tempfile.TemporaryDirectory() as tmp:
            wallpaper = Path(tmp) / "lock.jpg"
            wallpaper.write_bytes(b"image")
            calls = []

            def runner(command, **_kwargs):
                calls.append(command)
                return subprocess.CompletedProcess(command, 0, "", "")

            adapter = GnomeAdapter(runner=runner)
            result = adapter.apply_screensaver(str(wallpaper), idle_delay_seconds=240)

            uri = wallpaper.resolve().as_uri()
            self.assertEqual(result["idle_delay"], 240)
            self.assertTrue(result["lock_screen"]["lock_enabled"])
            self.assertIn([
                "gsettings", "set", "org.gnome.desktop.screensaver", "picture-uri", uri,
            ], calls)
            self.assertIn([
                "gsettings", "set", "org.gnome.desktop.screensaver", "lock-enabled", "true",
            ], calls)
            self.assertEqual(calls[-1], [
                "gsettings", "set", "org.gnome.desktop.session", "idle-delay", "240",
            ])

    def test_gnome_lock_preview_does_not_change_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            wallpaper = Path(tmp) / "lock.jpg"
            wallpaper.write_bytes(b"image")
            adapter = GnomeAdapter(runner=lambda *_args, **_kwargs: self.fail("runner called in preview"))

            result = adapter.apply_lockscreen(str(wallpaper), preview_only=True)

            self.assertEqual(len(result["commands"]), 3)
            self.assertIn("lock-enabled", result["commands"][-1])

    def test_unsupported_adapter(self):
        adapter = UnsupportedAdapter("XFCE")
        caps = adapter.get_capabilities()
        self.assertFalse(caps["lockscreen"]["supported"])
        self.assertFalse(caps["screensaver"]["supported"])
        with self.assertRaises(UnsupportedEnvironmentError):
            adapter.apply_lockscreen("/any/path")
        with self.assertRaises(UnsupportedEnvironmentError):
            adapter.apply_screensaver("/any/path")

    def test_hyprland_adapter_updates_live_configs_without_discarding_user_settings(self):
        import tempfile
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            wall = tmp_path / "wall.png"
            wall.write_bytes(b"png")
            config_dir = tmp_path / "hypr"
            config_dir.mkdir()
            (config_dir / "hyprlock.conf").write_text(
                "general {\n    hide_cursor = true\n}\nbackground {\n    path = old.jpg\n    blur_size = 3\n}\n",
                encoding="utf-8",
            )
            (config_dir / "hypridle.conf").write_text(
                "general {\n    lock_cmd = hyprlock\n}\nlistener {\n    timeout = 540\n    on-timeout = notify-send idle\n}\nlistener {\n    timeout = 600\n    on-timeout = loginctl lock-session\n}\n",
                encoding="utf-8",
            )
            calls = []
            def fake_runner(args, **kwargs):
                calls.append(args)
                return subprocess.CompletedProcess(args, 0, "", "")
            adapter = HyprlandAdapter(runner=fake_runner, config_dir=config_dir)

            lock_res = adapter.apply_lockscreen(str(wall))
            self.assertTrue(lock_res["ok"])
            self.assertTrue((config_dir / "hyprlock.conf").is_file())
            lock_config = (config_dir / "hyprlock.conf").read_text(encoding="utf-8")
            self.assertIn(f"path = {wall.resolve()}", lock_config)
            self.assertIn("blur_size = 3", lock_config)
            self.assertIn("hide_cursor = true", lock_config)

            idle_res = adapter.apply_screensaver(str(wall), idle_delay_seconds=240)
            self.assertTrue(idle_res["ok"])
            self.assertTrue((config_dir / "hypridle.conf").is_file())
            idle_config = (config_dir / "hypridle.conf").read_text(encoding="utf-8")
            self.assertIn("timeout = 240", idle_config)
            self.assertIn("on-timeout = notify-send idle", idle_config)
            self.assertIn("lock_cmd = hyprlock", idle_config)
            self.assertIn(["systemctl", "--user", "start", "hypridle.service"], calls)


if __name__ == "__main__":
    unittest.main()
