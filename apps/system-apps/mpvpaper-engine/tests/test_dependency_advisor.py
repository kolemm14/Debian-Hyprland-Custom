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


if __name__ == "__main__":
    unittest.main()
