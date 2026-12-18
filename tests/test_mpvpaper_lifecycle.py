"""Isolated MPVpaper Engine lifecycle installer tests.

No real systemd, desktop database, downloader, or host configuration is used.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class MPVpaperLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.config = self.root / "xdg-config"
        self.data = self.root / "xdg-data"
        self.state = self.root / "xdg-state"
        self.cache = self.root / "xdg-cache"
        self.bin = self.root / "fake-bin"
        for directory in (self.home, self.config, self.data, self.state, self.cache, self.bin):
            directory.mkdir(parents=True, exist_ok=True)

        self.systemctl_trace = self.root / "systemctl.trace"
        self.desktop_command_trace = self.root / "desktop-commands.trace"
        systemctl = self.bin / "systemctl"
        systemctl.write_text(
            """#!/bin/sh
printf '%s\n' "$*" >> "$SYSTEMCTL_TRACE"
case "$2" in
  is-active)
    unit="$3"
    case "$unit" in
      mpvpaper-engine.service) echo "${FAKE_MAIN_ACTIVE:-inactive}" ;;
      mpvpaper-engine-prefetch.timer) echo "${FAKE_TIMER_ACTIVE:-inactive}" ;;
      mpvpaper-engine-prefetch.service) echo "${FAKE_PREFETCH_ACTIVE:-inactive}" ;;
    esac
    ;;
  is-enabled)
    unit="$3"
    case "$unit" in
      mpvpaper-engine.service) echo "${FAKE_MAIN_ENABLED:-disabled}" ;;
      mpvpaper-engine-prefetch.timer) echo "${FAKE_TIMER_ENABLED:-disabled}" ;;
      mpvpaper-engine-prefetch.service) echo "${FAKE_PREFETCH_ENABLED:-disabled}" ;;
    esac
    ;;
esac
exit 0
""",
            encoding="utf-8",
        )
        systemctl.chmod(0o755)
        for name in ("gsettings", "gnome-extensions"):
            command = self.bin / name
            command.write_text(
                """#!/bin/sh
printf '%s\\n' "$0 $*" >> "$DESKTOP_COMMAND_TRACE"
exit 0
""",
                encoding="utf-8",
            )
            command.chmod(0o755)

    def environment(self):
        environment = os.environ.copy()
        environment.update({
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_DATA_HOME": str(self.data),
            "XDG_STATE_HOME": str(self.state),
            "XDG_CACHE_HOME": str(self.cache),
            "PATH": str(self.bin) + os.pathsep + environment["PATH"],
            "SYSTEMCTL_TRACE": str(self.systemctl_trace),
            "DESKTOP_COMMAND_TRACE": str(self.desktop_command_trace),
            "MPVPAPER_ENGINE_SKIP_DEPENDENCY_CHECK": "1",
            "MPVPAPER_ENGINE_SKIP_DOWNLOADER_SETUP": "1",
            "RAIN_CLOCK_SKIP_FONT_INSTALL": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        })
        return environment

    def install(self, environment):
        result = subprocess.run(
            ["bash", "./install-mpvpaper-engine.sh", "install"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_gnome_check_reports_supported_backend(self):
        mpv = self.bin / "mpv"
        mpv.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        mpv.chmod(0o755)
        environment = self.environment()
        environment.update({
            "XDG_CURRENT_DESKTOP": "GNOME",
            "XDG_SESSION_DESKTOP": "gnome",
            "XDG_SESSION_TYPE": "wayland",
        })

        result = subprocess.run(
            ["bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        output = result.stdout + result.stderr
        self.assertIn("GNOME détecté : Engine utilise MPV", output)
        self.assertNotIn("NON PRIS EN CHARGE GNOME", output)
        self.assertNotIn("MPVpaper Engine 1.0.0-alpha", output)

    def test_gnome_check_requires_mpv(self):
        for command_name in (
            "bash", "dirname", "date", "ffmpeg", "ffmpegthumbnailer", "ffprobe", "python3",
            "systemctl", "systemd-run",
        ):
            command = self.bin / command_name
            if command_name in {"dirname", "date"}:
                command.symlink_to(f"/usr/bin/{command_name}")
                continue
            command.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            command.chmod(0o755)
        environment = self.environment()
        environment.update({
            "PATH": str(self.bin),
            "XDG_CURRENT_DESKTOP": "GNOME",
            "XDG_SESSION_DESKTOP": "gnome",
            "XDG_SESSION_TYPE": "wayland",
        })

        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("mpv (requis pour les fonds d’écran Engine sous GNOME)", result.stderr)

    def test_initial_install_uses_xdg_paths_and_initial_autostart(self):
        environment = self.environment()
        self.install(environment)

        install_dir = self.home / ".local/lib/mpvpaper-engine"
        self.assertTrue((install_dir / "mpvpaper-engine.py").is_file())
        self.assertTrue((self.config / "systemd/user/mpvpaper-engine.service").is_file())
        self.assertTrue((self.config / "systemd/user/mpvpaper-engine-prefetch.timer").is_file())
        self.assertFalse((self.home / ".config/systemd/user").exists())
        self.assertTrue((self.state / "deblestia/apps/mpvpaper-engine.version").is_file())
        self.assertFalse(
            (
                self.home
                / ".local/share/gnome-shell/extensions/mpvpaper-engine-bg@kebemouhamet08.github.io"
            ).exists()
        )
        self.assertFalse(self.desktop_command_trace.exists())

        update_manifest = json.loads(
            (ROOT / "manifests/update-files.json").read_text(encoding="utf-8")
        )
        self.assertFalse(any(
            any(unsupported in rule.get("destination", "") for unsupported in (
                "gnome-shell/extensions", "plasma/wallpapers",
            ))
            for rule in update_manifest["rules"]
            if rule.get("component") == "mpvpaper-engine"
        ))
        self.assertFalse(
            (self.home / ".local/share/plasma/wallpapers/io.github.kebemouhamet08.mpvpaper").exists()
        )

        trace = self.systemctl_trace.read_text(encoding="utf-8")
        self.assertIn("--user enable --now mpvpaper-engine.service", trace)
        self.assertIn("--user enable --now mpvpaper-engine-prefetch.timer", trace)
        self.assertIn("--user disable mpvpaper-engine-prefetch.service", trace)

    def test_repeated_install_preserves_disabled_services_and_timer(self):
        environment = self.environment()
        environment.update({
            "FAKE_MAIN_ACTIVE": "inactive",
            "FAKE_MAIN_ENABLED": "disabled",
            "FAKE_TIMER_ACTIVE": "inactive",
            "FAKE_TIMER_ENABLED": "disabled",
            "FAKE_PREFETCH_ACTIVE": "inactive",
            "FAKE_PREFETCH_ENABLED": "disabled",
        })
        self.install(environment)
        self.systemctl_trace.unlink(missing_ok=True)
        self.install(environment)

        trace = self.systemctl_trace.read_text(encoding="utf-8")
        self.assertIn("--user daemon-reload", trace)
        self.assertNotIn("--user enable --now mpvpaper-engine.service", trace)
        self.assertNotIn("--user enable --now mpvpaper-engine-prefetch.timer", trace)
        self.assertNotIn("--user restart mpvpaper-engine.service", trace)
        self.assertNotIn("--user start mpvpaper-engine-prefetch.timer", trace)
        backups = list(self.config.glob("mpvpaper-engine-backup-*"))
        self.assertTrue(backups)
        self.assertTrue(any(
            path.name == "mpvpaper-engine.py"
            for backup in backups
            for path in backup.rglob("mpvpaper-engine.py")
        ))

    def test_restore_uninstalls_only_owned_files_and_preserves_user_data(self):
        environment = self.environment()
        self.install(environment)
        custom_config = self.config / "mpvpaper-engine/config.json"
        custom_config.parent.mkdir(parents=True, exist_ok=True)
        custom_config.write_text('{"user":"kept"}\n', encoding="utf-8")
        custom_media = self.home / "Pictures/Wallpapers/Live/user.mp4"
        custom_media.parent.mkdir(parents=True, exist_ok=True)
        custom_media.write_bytes(b"user media")

        result = subprocess.run(
            ["bash", "./install-mpvpaper-engine.sh", "restore"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.home / ".local/lib/mpvpaper-engine/mpvpaper-engine.py").exists())
        self.assertFalse((self.state / "deblestia/apps/mpvpaper-engine.version").exists())
        self.assertEqual(custom_config.read_text(encoding="utf-8"), '{"user":"kept"}\n')
        self.assertEqual(custom_media.read_bytes(), b"user media")
        self.assertFalse(self.desktop_command_trace.exists())

    def test_repeated_install_preserves_active_and_enabled_services(self):
        environment = self.environment()
        environment.update({
            "FAKE_MAIN_ACTIVE": "active",
            "FAKE_MAIN_ENABLED": "enabled",
            "FAKE_TIMER_ACTIVE": "active",
            "FAKE_TIMER_ENABLED": "enabled",
            "FAKE_PREFETCH_ACTIVE": "inactive",
            "FAKE_PREFETCH_ENABLED": "disabled",
        })
        self.install(environment)
        self.systemctl_trace.unlink(missing_ok=True)
        self.install(environment)

        trace = self.systemctl_trace.read_text(encoding="utf-8")
        self.assertIn("--user enable mpvpaper-engine.service", trace)
        self.assertIn("--user restart mpvpaper-engine.service", trace)
        self.assertIn("--user enable mpvpaper-engine-prefetch.timer", trace)
        self.assertIn("--user start mpvpaper-engine-prefetch.timer", trace)
        self.assertNotIn("--user enable --now mpvpaper-engine.service", trace)


if __name__ == "__main__":
    unittest.main()
