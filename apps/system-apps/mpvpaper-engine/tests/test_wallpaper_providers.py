from pathlib import Path
import subprocess
import sys
import unittest


MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))
from mpvpaper_engine.wallpaper_providers import WallpaperProviderManager  # noqa: E402


class WallpaperProviderTests(unittest.TestCase):
    def test_stops_known_providers_and_ignores_absent_processes(self):
        calls = []

        def runner(command, **_options):
            calls.append(command)
            return subprocess.CompletedProcess(command, 1, "", "")

        self.assertEqual(WallpaperProviderManager(runner).stop_conflicting(), [])
        self.assertEqual(calls[0], [
            "pkill", "-f", r"(^|/)WallpaperAutoChange[.]sh( |$)"
        ])
        self.assertEqual(calls[1], ["pkill", "-x", "swww-daemon"])

    def test_reports_stopped_providers(self):
        manager = WallpaperProviderManager(
            lambda command, **_options: subprocess.CompletedProcess(command, 0, "", "")
        )
        self.assertEqual(
            manager.stop_conflicting(),
            ["WallpaperAutoChange.sh", "swww-daemon"],
        )

    def test_stops_hyprland_shell_conflicts_and_disables_caelestia_wallpaper(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            config_home = Path(tmp)
            caelestia_dir = config_home / "caelestia"
            caelestia_dir.mkdir(parents=True)
            shell_file = caelestia_dir / "shell.json"
            shell_file.write_text(json.dumps({"background": {"wallpaperEnabled": True}}), encoding="utf-8")
            nova_dir = config_home / "illogical-impulse"
            nova_dir.mkdir(parents=True)
            nova_file = nova_dir / "config.json"
            nova_file.write_text(json.dumps({
                "background": {
                    "centeredWallpaper": True,
                    "wallpaperPath": "/tmp/default.png",
                    "thumbnailPath": "/tmp/thumb.png",
                }
            }), encoding="utf-8")

            manager = WallpaperProviderManager(
                lambda command, **_options: subprocess.CompletedProcess(command, 0, "", ""),
                config_home=config_home,
            )
            stopped = manager.stop_hyprland_shell_conflicts()
            self.assertEqual(stopped, ["hyprpaper", "swaybg", "caelestia-wallpaper", "nova-shell-wallpaper"])
            updated = json.loads(shell_file.read_text(encoding="utf-8"))
            self.assertFalse(updated["background"]["wallpaperEnabled"])
            nova_updated = json.loads(nova_file.read_text(encoding="utf-8"))
            self.assertFalse(nova_updated["background"]["centeredWallpaper"])
            self.assertEqual(nova_updated["background"]["wallpaperPath"], "")
            self.assertEqual(nova_updated["background"]["thumbnailPath"], "")
