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

    def _make_fake_pm(self, name, trace_path):
        tool = self.bin / name
        tool.write_text(
            f"""#!/bin/sh
printf '%s %s\\n' "{name}" "$*" >> "{trace_path}"
exit 0
""",
            encoding="utf-8",
        )
        tool.chmod(0o755)

    def _make_fake_python(self, *, fail_gi=False):
        py = self.bin / "python3"
        code = "raise SystemExit(1)" if fail_gi else "raise SystemExit(0)"
        py.write_text(
            f"""#!/bin/sh
{code.replace("raise SystemExit(", "exit ").replace(")", "")}
""",
            encoding="utf-8",
        )
        py.chmod(0o755)

    def test_fedora_uses_dnf_or_dnf5_and_never_runs_apt(self):
        os_rel = self.root / "fedora-os-release"
        os_rel.write_text('ID=nobara\nID_LIKE="fedora"\nVERSION_ID=41\nPRETTY_NAME="Nobara 41"\n', encoding="utf-8")
        trace = self.root / "pm.trace"
        self._make_fake_pm("dnf5", trace)
        self._make_fake_pm("apt-get", trace)
        self._make_fake_pm("apt", trace)

        env = self.environment()
        env.update({
            "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
            "XDG_CURRENT_DESKTOP": "KDE",
            "XDG_SESSION_TYPE": "x11",
            "PATH": str(self.bin),
        })
        for name in ("bash", "dirname", "date", "id"):
            target = self.bin / name
            if not target.exists():
                target.symlink_to(f"/usr/bin/{name}")
        self._make_fake_python(fail_gi=True)

        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
        )
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("dnf5 install -y --", out)
        self.assertIn("ffmpeg-free", out)
        self.assertIn("python3-gobject", out)
        self.assertIn("xprop", out)
        self.assertNotIn("apt-get", out)
        self.assertNotIn("apt install", out)
        self.assertNotIn("gir1.2-", out)
        self.assertFalse(trace.exists())

    def test_arch_uses_pacman_and_marks_mpvpaper_aur(self):
        os_rel = self.root / "arch-os-release"
        os_rel.write_text('ID=cachyos\nID_LIKE=arch\nPRETTY_NAME="CachyOS"\n', encoding="utf-8")
        trace = self.root / "pm.trace"
        self._make_fake_pm("pacman", trace)
        self._make_fake_pm("apt-get", trace)

        env = self.environment()
        env.update({
            "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
            "XDG_CURRENT_DESKTOP": "Hyprland",
            "XDG_SESSION_TYPE": "wayland",
            "PATH": str(self.bin),
        })
        for name in ("bash", "dirname", "date", "id"):
            target = self.bin / name
            if not target.exists():
                target.symlink_to(f"/usr/bin/{name}")
        self._make_fake_python(fail_gi=True)

        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
        )
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("pacman -S --needed --", out)
        self.assertIn("mpvpaper (AUR)", out)
        self.assertIn("xorg-xprop", out)
        self.assertNotIn("apt-get", out)
        self.assertNotIn("gir1.2-", out)

    def test_debian_derivative_uses_apt_and_xfce_x11_requires_mpv(self):
        os_rel = self.root / "pop-os-release"
        os_rel.write_text('ID=pop\nID_LIKE="ubuntu debian"\nVERSION_ID="24.04"\nPRETTY_NAME="Pop!_OS 24.04"\n', encoding="utf-8")
        trace = self.root / "pm.trace"
        self._make_fake_pm("apt-get", trace)

        env = self.environment()
        env.update({
            "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
            "XDG_CURRENT_DESKTOP": "XFCE",
            "XDG_SESSION_DESKTOP": "xfce",
            "DESKTOP_SESSION": "xfce",
            "XDG_SESSION_TYPE": "x11",
            "LANGUAGE": "fr",
            "PATH": str(self.bin),
        })
        for name in ("bash", "dirname", "date"):
            target = self.bin / name
            if not target.exists():
                target.symlink_to(f"/usr/bin/{name}")
        self._make_fake_python(fail_gi=True)

        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
        )
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("apt-get install --no-install-recommends -y --", out)
        self.assertIn("mpv (requis pour les fonds d’écran Engine sous xfce X11)", out)
        self.assertIn("x11-utils", out)

    def test_unknown_distro_never_runs_apt_even_if_present(self):
        os_rel = self.root / "unknown-os-release"
        os_rel.write_text('ID=customos\nPRETTY_NAME="CustomOS"\n', encoding="utf-8")
        trace = self.root / "pm.trace"
        self._make_fake_pm("apt-get", trace)

        env = self.environment()
        env.update({
            "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
            "XDG_CURRENT_DESKTOP": "GNOME",
            "XDG_SESSION_DESKTOP": "gnome",
            "DESKTOP_SESSION": "gnome",
            "XDG_SESSION_TYPE": "wayland",
            "LANGUAGE": "fr",
            "PATH": str(self.bin),
        })
        for name in ("bash", "dirname", "date"):
            target = self.bin / name
            if not target.exists():
                target.symlink_to(f"/usr/bin/{name}")
        self._make_fake_python(fail_gi=True)

        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
        )
        out = result.stdout + result.stderr
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non détecté", out)
        self.assertNotIn("apt-get install", out)
        self.assertIn("Mutter", out)
        self.assertFalse(trace.exists())

    def test_fedora_install_executes_dnf5_and_never_apt(self):
        os_rel = self.root / "fedora-install-os-release"
        os_rel.write_text('ID=fedora\nVERSION_ID=41\nPRETTY_NAME="Fedora Linux 41"\n', encoding="utf-8")
        trace = self.root / "pm.trace"
        self._make_fake_pm("dnf5", trace)
        self._make_fake_pm("apt-get", trace)
        self._make_fake_pm("apt", trace)
        self._make_fake_python(fail_gi=True)
        for name in ("bash", "dirname", "date"):
            target = self.bin / name
            if not target.exists():
                target.symlink_to(f"/usr/bin/{name}")

        env = self.environment()
        env.update({
            "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
            "MPVPAPER_ENGINE_SKIP_DEPENDENCY_CHECK": "0",
            "MPVPAPER_ENGINE_PROMPT_DEPS": "1",
            "XDG_CURRENT_DESKTOP": "KDE",
            "XDG_SESSION_TYPE": "x11",
            "LANGUAGE": "fr",
            "PATH": str(self.bin),
        })
        result = subprocess.run(
            ["/bin/bash", "./install-mpvpaper-engine.sh", "install"],
            cwd=ROOT, env=env, input="1\n", capture_output=True, text=True, timeout=15, check=False,
        )
        # Required packages remain absent under the fake pm, so installer must fail honestly.
        self.assertNotEqual(result.returncode, 0)
        pm_calls = trace.read_text(encoding="utf-8")
        self.assertIn("dnf5 install -y --", pm_calls)
        self.assertIn("ffmpeg-free", pm_calls)
        self.assertIn("webkitgtk6.0", pm_calls)
        self.assertNotIn("apt-get", pm_calls)
        self.assertNotIn("apt ", pm_calls)
        self.assertIn("restent absentes", result.stderr)

    def test_normal_install_requires_webkit_and_minimal_keeps_it_optional(self):
        for distro_id, pm, expected_pkg in (
            ("debian", "apt-get", "gir1.2-webkit-6.0"),
            ("fedora", "dnf", "webkitgtk6.0"),
            ("arch", "pacman", "webkitgtk-6.0"),
        ):
            os_rel = self.root / f"{distro_id}-webkit-os-release"
            os_rel.write_text(f'ID={distro_id}\nPRETTY_NAME="{distro_id}"\n', encoding="utf-8")
            trace = self.root / f"{distro_id}-pm.trace"
            self._make_fake_pm(pm, trace)
            self._make_fake_python(fail_gi=True)
            for name in ("bash", "dirname", "date"):
                target = self.bin / name
                if not target.exists():
                    target.symlink_to(f"/usr/bin/{name}")

            env = self.environment()
            env.update({
                "MPVPAPER_ENGINE_OS_RELEASE": str(os_rel),
                "XDG_CURRENT_DESKTOP": "KDE",
                "XDG_SESSION_TYPE": "x11",
                "LANGUAGE": "fr",
                "PATH": str(self.bin),
            })
            normal = subprocess.run(
                ["/bin/bash", "./install-mpvpaper-engine.sh", "check"],
                cwd=ROOT, env=env, capture_output=True, text=True, timeout=15, check=False,
            )
            self.assertNotEqual(normal.returncode, 0)
            self.assertIn(f"MANQUANT WebKitGTK 6.0 ({expected_pkg}", normal.stdout)

            minimal_env = dict(env, MPVPAPER_ENGINE_MINIMAL="1")
            minimal = subprocess.run(
                ["/bin/bash", "./install-mpvpaper-engine.sh", "check", "--minimal"],
                cwd=ROOT, env=minimal_env, capture_output=True, text=True, timeout=15, check=False,
            )
            self.assertIn("OPTIONNEL WebKitGTK 6.0 absent", minimal.stdout)
            self.assertNotIn(f"MANQUANT WebKitGTK 6.0 ({expected_pkg}", minimal.stdout)


if __name__ == "__main__":
    unittest.main()
