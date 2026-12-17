"""Isolated MPVpaper Engine lifecycle installer tests.

No real systemd, desktop database, downloader, or host configuration is used.
"""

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

    def test_initial_install_uses_xdg_paths_and_initial_autostart(self):
        environment = self.environment()
        self.install(environment)

        install_dir = self.home / ".local/lib/mpvpaper-engine"
        self.assertTrue((install_dir / "mpvpaper-engine.py").is_file())
        self.assertTrue((self.config / "systemd/user/mpvpaper-engine.service").is_file())
        self.assertTrue((self.config / "systemd/user/mpvpaper-engine-prefetch.timer").is_file())
        self.assertFalse((self.home / ".config/systemd/user").exists())
        self.assertTrue((self.state / "deblestia/apps/mpvpaper-engine.version").is_file())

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
