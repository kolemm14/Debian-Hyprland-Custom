import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from mpvpaper_engine.runtimes.walpe_runtime import WalpeError, WalpeRuntime


class WalpeRuntimeTests(unittest.TestCase):
    def _reply(self, state, returncode=0, stderr=""):
        return subprocess.CompletedProcess([], returncode, json.dumps({"ok": True, "state": state}), stderr)

    def test_apply_targets_exact_output_and_waits_for_status_confirmation(self):
        with tempfile.TemporaryDirectory() as temporary:
            wallpaper = Path(temporary) / "wall.png"
            wallpaper.write_bytes(b"image")
            state = {"monitors": [{"name": "DP-1", "current": "", "loading": False}]}
            applied = {"monitors": [{"name": "DP-1", "current": str(wallpaper), "loading": False}]}
            calls = []

            def runner(command, **_kwargs):
                calls.append(command)
                if command[0] == "/usr/bin/walpe-ctl" and command[1] == "status":
                    return self._reply(state if len([x for x in calls if x[1] == "open"]) == 0 else applied)
                if command[0] == "/usr/bin/walpe-ctl" and command[1] == "open":
                    return subprocess.CompletedProcess(command, 0, "{\"ok\":true}", "")
                raise AssertionError(command)

            systemd = Mock()
            systemd.unit_status.return_value = "inactive"
            runtime = WalpeRuntime(
                ctl="/usr/bin/walpe-ctl", daemon="/usr/bin/walpe-daemon",
                systemd=systemd, which=lambda _name: None, runner=runner,
                sleep=lambda _seconds: None,
            )
            # Reuse an already running daemon; the adapter does not start or own it.
            result = runtime.apply("DP-1", wallpaper)

        self.assertTrue(result["ok"])
        self.assertFalse(result["daemon_owned"])
        self.assertEqual(result["runtime"], "walpe")
        self.assertIn(["/usr/bin/walpe-ctl", "open", str(wallpaper), "--monitor", "DP-1"], calls)
        systemd._run.assert_not_called()

    def test_rejects_output_not_reported_by_walpe_before_open(self):
        with tempfile.TemporaryDirectory() as temporary:
            wallpaper = Path(temporary) / "clip.mp4"
            wallpaper.write_bytes(b"video")
            status = {"monitors": [{"name": "HDMI-1", "current": ""}]}
            runner = Mock(return_value=self._reply(status))
            runtime = WalpeRuntime(
                ctl="/usr/bin/walpe-ctl", daemon="/usr/bin/walpe-daemon",
                systemd=Mock(unit_status=Mock(return_value="inactive")),
                which=lambda _name: None, runner=runner,
            )
            with self.assertRaisesRegex(WalpeError, "ne connaît pas l’écran DP-1"):
                runtime.apply("DP-1", wallpaper)
        self.assertEqual(runner.call_count, 1)

    def test_load_error_is_not_reported_as_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            wallpaper = Path(temporary) / "scene"
            wallpaper.mkdir()
            state = {"monitors": [{"name": "DP-1", "current": str(wallpaper),
                                   "loading": False, "load_error": "bad project"}]}

            def runner(command, **_kwargs):
                if command[1] == "status":
                    return self._reply(state)
                return subprocess.CompletedProcess(command, 0, "{\"ok\":true}", "")

            runtime = WalpeRuntime(
                ctl="/usr/bin/walpe-ctl", daemon="/usr/bin/walpe-daemon",
                systemd=Mock(unit_status=Mock(return_value="inactive")),
                which=lambda _name: None, runner=runner,
                sleep=lambda _seconds: None,
            )
            with self.assertRaisesRegex(WalpeError, "a refusé le fond"):
                runtime.apply("DP-1", wallpaper)

    def test_only_stops_its_own_systemd_unit(self):
        systemd = Mock()
        systemd.unit_status.return_value = "inactive"
        runtime = WalpeRuntime(ctl="walpe-ctl", daemon="walpe-daemon", systemd=systemd)
        systemd.details.return_value = {'description': WalpeRuntime.UNIT_DESCRIPTION}
        self.assertFalse(runtime.stop_owned_daemon())
        systemd._run.assert_not_called()
        systemd.unit_status.return_value = "active"
        runtime._started_by_adapter = True
        self.assertTrue(runtime.stop_owned_daemon())
        systemd._run.assert_called_once_with(
            ["systemctl", "--user", "stop", "mpvpaper-engine-wallpaper-walpe.service"], check=True
        )


if __name__ == "__main__":
    unittest.main()
