import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from mpvpaper_engine import dependency_advisor as advisor


class DependencyAdvisorTests(unittest.TestCase):
    def test_hyprland_reports_session_runtime_and_thumbnail_as_optional(self):
        available = {"systemctl", "systemd-run", "ffmpeg", "ffprobe"}
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text('ID="debian"\n', encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "Hyprland", "XDG_SESSION_TYPE": "wayland"},
                which=lambda command: f"/usr/bin/{command}" if command in available | {"apt-get", "pkexec"} else None,
                os_release=release,
                webkit_probe=lambda: {"available": True, "status": "available", "detail": "ok", "error": None},
            )

        self.assertEqual(result["desktop"], "hyprland")
        self.assertEqual({item["command"] for item in result["missing_required"]}, {"mpvpaper", "hyprctl"})
        self.assertEqual([item["command"] for item in result["missing_optional"]], ["ffmpegthumbnailer"])
        self.assertTrue(result["installable"])

    def test_other_desktops_do_not_claim_hyprland_commands_are_required(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text("ID=fedora\n", encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "x11"},
                which=lambda command: f"/usr/bin/{command}" if command in {"ffmpeg", "ffprobe", "systemctl", "systemd-run", "dnf", "pkexec"} else None,
                os_release=release,
            )
        self.assertEqual(result["desktop"], "plasma")
        self.assertNotIn("mpvpaper", {item["command"] for item in result["missing_required"]})
        self.assertEqual(result["package_manager"], "dnf")

    def test_gnome_wayland_requires_mpv_for_native_video_playback(self):
        available = {"ffmpeg", "ffprobe", "systemctl", "systemd-run"}
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text("ID=debian\n", encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "GNOME", "XDG_SESSION_TYPE": "wayland"},
                which=lambda command: f"/usr/bin/{command}" if command in available else None,
                os_release=release,
            )
        self.assertIn("mpv", {item["command"] for item in result["missing_required"]})

    def test_install_command_is_argv_and_deduplicates_packages(self):
        diagnostics = {
            "installable": True,
            "package_manager": "apt-get",
            "package_manager_path": "/usr/bin/apt-get",
            "missing_required": [{"package": "ffmpeg"}, {"package": "ffmpeg"}],
            "missing_optional": [{"package": "ffmpegthumbnailer"}],
        }
        with unittest.mock.patch.object(advisor.shutil, "which", return_value="/usr/bin/pkexec"):
            command = advisor.install_command(diagnostics, include_optional=True)
        self.assertEqual(command, [
            "/usr/bin/pkexec", "/usr/bin/apt-get", "install", "--no-install-recommends",
            "-y", "--", "ffmpeg", "ffmpegthumbnailer",
        ])
        self.assertFalse(any(isinstance(part, str) and "&&" in part for part in command))

    def test_install_refuses_without_explicit_polkit_path(self):
        diagnostics = {
            "installable": True, "package_manager": "apt-get",
            "package_manager_path": "/usr/bin/apt-get",
            "missing_required": [{"package": "ffmpeg"}], "missing_optional": [],
        }
        with unittest.mock.patch.object(advisor.shutil, "which", return_value=None):
            with self.assertRaisesRegex(ValueError, "pkexec"):
                advisor.install_command(diagnostics)

    def test_runner_failure_is_reported_and_success_is_captured(self):
        success = Mock(returncode=0, stdout="ok", stderr="")
        runner = Mock(return_value=success)
        self.assertEqual(advisor.run_install(["/usr/bin/pkexec", "/usr/bin/apt-get"], runner=runner), "ok")
        runner.assert_called_once()
        failed = Mock(returncode=1, stdout="", stderr="user cancelled")
        with self.assertRaisesRegex(RuntimeError, "user cancelled"):
            advisor.run_install(["/usr/bin/pkexec", "/usr/bin/apt-get"], runner=Mock(return_value=failed))
        with self.assertRaisesRegex(ValueError, "Polkit"):
            advisor.run_install(["/usr/bin/sudo", "apt-get"], runner=Mock())

    def test_fedora_maps_ffmpeg_free_dnf5_and_excludes_copr_from_install_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text('ID=nobara\nID_LIKE="fedora"\nVERSION_ID=41\n', encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "Hyprland", "XDG_SESSION_TYPE": "wayland"},
                which=lambda cmd: f"/usr/bin/{cmd}" if cmd in {"dnf5", "pkexec"} else None,
                os_release=release,
            )
        self.assertEqual(result["distro_family"], "fedora")
        self.assertEqual(result["package_manager"], "dnf5")
        self.assertEqual(result["diagnostic_tools"]["xprop"]["package"], "xprop")
        self.assertFalse(result["diagnostic_tools"]["xprop"]["required"])
        self.assertEqual(result["diagnostic_tools"]["wmctrl"]["package"], "wmctrl")
        by_cmd = {item["command"]: item for item in result["missing_required"]}
        self.assertEqual(by_cmd["ffmpeg"]["package"], "ffmpeg-free")
        self.assertEqual(by_cmd["mpvpaper"]["source"], "copr")
        with unittest.mock.patch.object(advisor.shutil, "which", return_value="/usr/bin/pkexec"):
            cmd = advisor.install_command(result)
        self.assertIn("ffmpeg-free", cmd)
        self.assertNotIn("mpvpaper", cmd)
        self.assertEqual(cmd[1], "/usr/bin/dnf5")

    def test_arch_maps_xorg_xprop_and_excludes_aur_from_install_command(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text("ID=cachyos\nID_LIKE=arch\n", encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "Hyprland", "XDG_SESSION_TYPE": "wayland"},
                which=lambda cmd: f"/usr/bin/{cmd}" if cmd in {"pacman", "pkexec"} else None,
                os_release=release,
            )
        self.assertEqual(result["distro_family"], "arch")
        self.assertEqual(result["diagnostic_tools"]["xprop"]["package"], "xorg-xprop")
        self.assertTrue(any(item["command"] == "mpvpaper" and item["source"] == "aur" for item in result["external_packages"]))
        with unittest.mock.patch.object(advisor.shutil, "which", return_value="/usr/bin/pkexec"):
            cmd = advisor.install_command(result)
        self.assertNotIn("mpvpaper", cmd)
        self.assertIn("ffmpeg", cmd)

    def test_debian_derivative_and_xfce_x11_require_mpv(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text('ID=pop\nID_LIKE="ubuntu debian"\nVERSION_ID="24.04"\n', encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "XFCE", "XDG_SESSION_TYPE": "x11"},
                which=lambda cmd: f"/usr/bin/{cmd}" if cmd in {"ffmpeg", "ffprobe", "systemctl", "systemd-run", "apt-get"} else None,
                os_release=release,
                webkit_probe=lambda: {"available": True, "status": "available", "detail": "ok", "error": None},
            )
        self.assertEqual(result["desktop"], "xfce")
        self.assertEqual(result["distro_family"], "debian")
        self.assertEqual(result["diagnostic_tools"]["xprop"]["package"], "x11-utils")
        self.assertEqual({item["command"] for item in result["missing_required"]}, {"mpv"})

    def test_webkit_package_mapping_and_missing_states(self):
        expected = {
            'ID=debian\n': ("debian", "apt-get", "gir1.2-webkit-6.0"),
            'ID=fedora\nVERSION_ID=41\n': ("fedora", "dnf5", "webkitgtk6.0"),
            'ID=arch\n': ("arch", "pacman", "webkitgtk-6.0"),
        }
        for content, (family, pm, expected_pkg) in expected.items():
            with tempfile.TemporaryDirectory() as temporary:
                release = Path(temporary) / "os-release"
                release.write_text(content, encoding="utf-8")
                result = advisor.inspect_dependencies(
                    environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "x11"},
                    which=lambda cmd, _pm=pm: f"/usr/bin/{cmd}" if cmd in {"ffmpeg", "ffprobe", "systemctl", "systemd-run", "mpv", _pm, "pkexec"} else None,
                    os_release=release,
                    webkit_probe=lambda: {"available": False, "status": "missing", "detail": "WebKitGTK 6.0 absent", "error": "Namespace WebKit not available"},
                )
            self.assertEqual(result["distro_family"], family)
            self.assertEqual(result["webkit"]["status"], "missing")
            self.assertEqual(result["webkit"]["package"], expected_pkg)
            self.assertIn(expected_pkg, [item["package"] for item in result["missing_optional"]])
            with unittest.mock.patch.object(advisor.shutil, "which", return_value="/usr/bin/pkexec"):
                cmd = advisor.install_command(result, include_optional=True)
            self.assertIn(expected_pkg, cmd)

    def test_inspect_webkit_availability_distinguishes_all_states(self):
        import builtins
        import sys
        from types import ModuleType, SimpleNamespace

        fake_gi_missing = SimpleNamespace(require_version=Mock(side_effect=ValueError("Namespace WebKit not available")))
        with unittest.mock.patch.dict(sys.modules, {"gi": fake_gi_missing}):
            res = advisor.inspect_webkit_availability()
        self.assertFalse(res["available"])
        self.assertEqual(res["status"], "missing")

        fake_gi_incompat = SimpleNamespace(require_version=Mock(side_effect=ValueError("Namespace WebKit is already loaded with version 4.1")))
        with unittest.mock.patch.dict(sys.modules, {"gi": fake_gi_incompat}):
            res = advisor.inspect_webkit_availability()
        self.assertFalse(res["available"])
        self.assertEqual(res["status"], "incompatible")

        fake_gi_ok = SimpleNamespace(require_version=Mock())
        real_import = builtins.__import__

        def fail_webkit_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "gi.repository" and "WebKit" in (fromlist or ()):
                raise ImportError("libwebkitgtk-6.0.so.4: cannot open shared object file")
            return real_import(name, globals, locals, fromlist, level)

        with unittest.mock.patch.dict(sys.modules, {"gi": fake_gi_ok}):
            with unittest.mock.patch.object(builtins, "__import__", side_effect=fail_webkit_import):
                res = advisor.inspect_webkit_availability()
        self.assertFalse(res["available"])
        self.assertEqual(res["status"], "load_error")

        fake_repo = ModuleType("gi.repository")
        fake_repo.WebKit = SimpleNamespace(WebView=object())
        with unittest.mock.patch.dict(sys.modules, {"gi": fake_gi_ok, "gi.repository": fake_repo}):
            res = advisor.inspect_webkit_availability()
        self.assertTrue(res["available"])
        self.assertEqual(res["status"], "available")

    def test_unknown_distro_has_no_package_manager(self):
        with tempfile.TemporaryDirectory() as temporary:
            release = Path(temporary) / "os-release"
            release.write_text('ID=solus\nPRETTY_NAME="Solus"\n', encoding="utf-8")
            result = advisor.inspect_dependencies(
                environ={"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "x11"},
                which=lambda cmd: f"/usr/bin/{cmd}" if cmd in {"apt-get", "dnf", "pacman", "pkexec"} else None,
                os_release=release,
                webkit_probe=lambda: {"available": False, "status": "missing", "detail": "missing", "error": "missing"},
            )
        self.assertEqual(result["distro_family"], "")
        self.assertIsNone(result["package_manager"])
        self.assertFalse(result["installable"])


if __name__ == "__main__":
    unittest.main()
