import json
import importlib.util
import io
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

V3_DIR = str(pathlib.Path(__file__).parents[1])
if V3_DIR not in sys.path:
    sys.path.insert(0, V3_DIR)

from backends import bluetooth, diagnostics, displays, ipc, profiles, rgb, sysinfo
from periphx import app as periphx_app

CLI_PATH = pathlib.Path(V3_DIR) / "periphx.py"
CLI_SPEC = importlib.util.spec_from_file_location("periphx_cli_module", CLI_PATH)
periphx_cli = importlib.util.module_from_spec(CLI_SPEC)
assert CLI_SPEC.loader is not None
CLI_SPEC.loader.exec_module(periphx_cli)


class PeriphXV3Tests(unittest.TestCase):
    def test_official_assets_are_present(self):
        assets = pathlib.Path(V3_DIR) / "assets"
        for name in (
            "periphx-logo.png",
            "periphx-banner.png",
            "periphx-mockup.png",
            "periphx-hero-devices.png",
        ):
            p = assets / name
            self.assertTrue(p.is_file(), f"Missing asset {name}")
            self.assertGreater(p.stat().st_size, 10_000)

    def test_sysinfo_returns_valid_structure(self):
        snap = sysinfo.snapshot()
        self.assertIn("memory", snap)
        self.assertIn("cpu_percent", snap)
        self.assertIn("temperature_c", snap)
        mem = snap["memory"]
        if mem["total_gb"] is not None:
            self.assertGreater(mem["total_gb"], 0)

    def test_ipc_socket_path_resolution(self):
        with mock.patch.dict("os.environ", {"PERIPHX_SOCKET": "/tmp/p.sock"}, clear=True):
            self.assertEqual(ipc.socket_path(), "/tmp/p.sock")
        with mock.patch.dict("os.environ", {"XDG_RUNTIME_DIR": "/run/user/1000"}, clear=True):
            self.assertEqual(ipc.socket_path(), "/run/user/1000/periphx/pericored.sock")
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(ipc.socket_path(), "/tmp/periphx-pericored.sock")

    def test_profiles_atomic_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict("os.environ", {"XDG_CONFIG_HOME": tmp}):
                saved = profiles.save_profile({
                    "schema_version": 1,
                    "name": "gaming",
                    "input": {"deadzone": 0.08, "devices": {"usb:1:2:3": {"name": "Pad"}}},
                })
                self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
                loaded = profiles.load_profile("gaming")
                self.assertEqual(profiles.check_missing_devices(loaded, set()), ["usb:1:2:3"])
                self.assertTrue(profiles.delete_profile("gaming"))

    def test_bluetooth_and_ddc_validation(self):
        self.assertFalse(bluetooth.connect("bad-mac")["ok"])
        self.assertFalse(bluetooth.repair_pairing("bad-mac")["ok"])
        self.assertFalse(bluetooth.pair_and_connect("bad-mac")["ok"])
        self.assertTrue(
            bluetooth.needs_pairing_repair({"connected": True, "paired": True, "bonded": False})
        )
        self.assertFalse(
            bluetooth.needs_pairing_repair({"connected": True, "paired": True, "bonded": True})
        )
        self.assertFalse(
            bluetooth.needs_pairing_repair({"connected": True, "paired": True, "bonded": None})
        )
        self.assertTrue(bluetooth.is_gamepad_device({"icon": "input-gaming", "name": "Wireless Controller"}))
        self.assertTrue(bluetooth.is_gamepad_device({"icon": "", "name": "Gamepad"}))
        self.assertFalse(bluetooth.is_gamepad_device({"icon": "input-mouse", "name": "BT5.4 Mouse"}))
        with mock.patch.object(displays, "ddcutil_available", return_value=True):
            self.assertFalse(displays.get_vcp(1, "ZZ")["ok"])

    def test_rgb_offline_server_is_graceful(self):
        res = rgb.list_devices(host="127.0.0.1", port=1, timeout=0.2)
        self.assertFalse(res["server_running"])

    def test_diagnostics_read_only(self):
        rep = diagnostics.collect_report(lambda m: {"method": m})
        self.assertTrue(rep["read_only_check"])
        self.assertTrue(rep["daemon"]["online"])

    def test_deadzone_and_event_formatting(self):
        self.assertEqual(periphx_app.apply_deadzone(0.03, 0.05), 0.0)
        self.assertAlmostEqual(periphx_app.apply_deadzone(0.42, 0.05), 0.42)
        self.assertIn("répété", periphx_app.format_input_event({
            "kind": "key", "control": "keyboard.key.a", "raw_value": 2, "state": "repeated"
        }))

    def test_keyboard_remap_rule_requires_distinct_selected_keys(self):
        rule = periphx_app.build_keyboard_remap_rule(1, 2)
        self.assertEqual(rule["source"], "KEY_CAPSLOCK")
        self.assertEqual(rule["target"], {"type": "key", "code": "KEY_ESC"})
        self.assertIsNone(periphx_app.build_keyboard_remap_rule(0, 2))
        self.assertIsNone(periphx_app.build_keyboard_remap_rule(1, 0))
        self.assertIsNone(periphx_app.build_keyboard_remap_rule(3, 2))

    def test_remap_test_zone_keeps_navigation_keys_and_allows_system_shortcuts(self):
        for keyval, expected in (
            (periphx_app.Gdk.KEY_Escape, "Touche reçue : Échap"),
            (periphx_app.Gdk.KEY_space, "Touche reçue : Espace"),
            (periphx_app.Gdk.KEY_Tab, "Touche reçue : Tab"),
            (periphx_app.Gdk.KEY_Return, "Touche reçue : Entrée"),
            (periphx_app.Gdk.KEY_Up, "Touche reçue : Up"),
        ):
            window = mock.Mock()
            handled = periphx_app.PeriphXWindow._on_keyboard_test_key_pressed(
                window, None, keyval, 0, 0
            )
            self.assertTrue(handled)
            window.keyboard_test_entry.set_text.assert_called_once_with(expected)

        window = mock.Mock()
        handled = periphx_app.PeriphXWindow._on_keyboard_test_key_pressed(
            window,
            None,
            periphx_app.Gdk.KEY_Tab,
            0,
            periphx_app.Gdk.ModifierType.CONTROL_MASK,
        )
        self.assertFalse(handled)
        window.keyboard_test_entry.set_text.assert_called_once_with("Touche reçue : Tab")

    def test_remap_heartbeat_surfaces_worker_failure_and_expiry(self):
        window = mock.Mock()
        window.remap_owned_devices = {"keyboard-1"}
        window.remap_active_devices = set()
        window.remap_status = mock.Mock()
        window._update_remap_controls = mock.Mock()
        result = periphx_app.PeriphXWindow._apply_remapping_heartbeat(
            window,
            {"sessions": [{"device_id": "keyboard-1", "active": False, "state": "failed", "error": "device disconnected"}]},
        )
        self.assertFalse(result)
        window.remap_status.set_text.assert_called_once_with("Échec du remappage : device disconnected")
        window.remap_owned_devices = {"keyboard-1"}
        window.remap_status.set_text.reset_mock()
        periphx_app.PeriphXWindow._apply_remapping_heartbeat(window, {"sessions": []})
        self.assertEqual(window.remap_owned_devices, set())
        window.remap_status.set_text.assert_called_once_with("La session de remappage a été arrêtée ou a expiré.")

    def test_macro_cli_validates_and_starts_a_definition_file(self):
        definition = {
            "schema_version": 1,
            "name": "Copy selection",
            "device_type": "keyboard",
            "trigger": {"type": "key_down", "key": "KEY_F6"},
            "actions": [
                {"type": "key_down", "key": "KEY_LEFTCTRL"},
                {"type": "key_down", "key": "KEY_C"},
                {"type": "key_up", "key": "KEY_C"},
                {"type": "key_up", "key": "KEY_LEFTCTRL"},
            ],
            "repeat": 1,
            "enabled": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "macro.json"
            path.write_text(json.dumps(definition), encoding="utf-8")
            request = {"valid": True}
            with mock.patch.object(periphx_cli.ipc, "request", return_value=request) as send:
                with mock.patch.object(sys, "argv", ["periphx", "macros", "validate", str(path)]):
                    with redirect_stdout(io.StringIO()):
                        self.assertEqual(periphx_cli.main(), 0)
                send.assert_called_once_with("validate_macro", definition)

                send.reset_mock()
                with mock.patch.object(sys, "argv", ["periphx", "macros", "start", "keyboard-1", str(path)]):
                    with redirect_stdout(io.StringIO()):
                        self.assertEqual(periphx_cli.main(), 0)
                send.assert_called_once_with("start_macro", {"device_id": "keyboard-1", "definition": definition})

    def test_macro_cli_manual_run_tracks_completion_and_releases_session(self):
        definition = {
            "schema_version": 1,
            "name": "Manual safe test",
            "device_type": "keyboard",
            "trigger": {"type": "manual"},
            "actions": [
                {"type": "key_down", "key": "KEY_A"},
                {"type": "key_up", "key": "KEY_A"},
            ],
            "repeat": 1,
            "enabled": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "manual.json"
            path.write_text(json.dumps(definition), encoding="utf-8")
            responses = [
                {"name": "Manual safe test", "state": "running"},
                {"renewed": 1},
                {"macros": [{"name": "Manual safe test", "state": "completed", "actions_completed": 2}]},
                {"name": "Manual safe test", "stopped": True},
            ]
            with mock.patch.object(periphx_cli.ipc, "request", side_effect=responses) as send:
                with mock.patch.object(periphx_cli.time, "sleep"):
                    with mock.patch.object(sys, "argv", ["periphx", "macros", "run", str(path)]):
                        output = io.StringIO()
                        with redirect_stdout(output):
                            self.assertEqual(periphx_cli.main(), 0)
            self.assertIn('"state": "completed"', output.getvalue())
            self.assertEqual(
                [call.args[0] for call in send.call_args_list],
                ["run_macro", "heartbeat_macros", "get_macro_status", "stop_macro"],
            )

    def test_keyboard_layout_labels_follow_physical_key_positions(self):
        qwerty = {
            key: label
            for row in periphx_app.keyboard_layout_rows("QWERTY")
            for key, label in row
        }
        azerty = {
            key: label
            for row in periphx_app.keyboard_layout_rows("AZERTY")
            for key, label in row
        }
        self.assertEqual((qwerty["q"], qwerty["a"], qwerty["z"]), ("Q", "A", "Z"))
        self.assertEqual((azerty["q"], azerty["a"], azerty["z"]), ("A", "Q", "W"))
        self.assertEqual((azerty["semicolon"], azerty["m"]), ("M", ","))
        self.assertEqual(periphx_app.keyboard_layout_rows("unknown"), periphx_app.keyboard_layout_rows("QWERTY"))
        self.assertIn("A · pressé", periphx_app.format_input_event({
            "kind": "key", "control": "keyboard.key.q", "raw_value": 1, "state": "pressed"
        }, keyboard_layout="AZERTY"))


if __name__ == "__main__":
    unittest.main()
