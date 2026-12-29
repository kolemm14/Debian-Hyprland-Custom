import pathlib
import sys
import tempfile
import unittest

ROOT = str(pathlib.Path(__file__).parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backends import controller_mapping as cm


class ControllerMappingTests(unittest.TestCase):
    def test_device_identity_uses_vid_pid_not_only_event_node(self):
        ident = cm.device_identity_from_info({
            "vendor_id": "2563",
            "product_id": "0575",
            "connection": "usb",
            "name": "Nintendo Co., Ltd. USB Gamepad",
            "serial": "000000000001",
            "nodes": ["/dev/input/event20"],
        })
        self.assertEqual(ident["vid"], "2563")
        self.assertEqual(ident["pid"], "0575")
        self.assertNotIn("event20", ident["guid"])

    def test_capture_button_ignores_release_and_repeat(self):
        cap = cm.CaptureStateMachine()
        cap.start("south")
        self.assertIsNone(cap.feed_event({"control": "gamepad.button.east", "state": "released"}))
        self.assertIsNone(cap.feed_event({"control": "gamepad.button.east", "state": "repeated"}))
        res = cap.feed_event({"control": "gamepad.button.east", "state": "pressed"})
        self.assertEqual(res, ("south", "BTN_EAST"))
        self.assertFalse(cap.active)

    def test_capture_axis_calibrates_neutral_and_rejects_shanwan_drift(self):
        cap = cm.CaptureStateMachine(axis_threshold=0.55)
        cap.start("right_stick_x")
        # First sample establishes neutral baseline (like ShanWan RX=0xD2 -> ~+0.65)
        self.assertIsNone(cap.feed_event({"control": "gamepad.stick.right.x", "normalized": 0.64}))
        # Small resting jitter around baseline must NOT trigger
        self.assertIsNone(cap.feed_event({"control": "gamepad.stick.right.x", "normalized": 0.68}))
        # Strong intentional deflection triggers capture
        res = cap.feed_event({"control": "gamepad.stick.right.x", "normalized": -0.30})
        self.assertEqual(res, ("right_stick_x", "ABS_RX"))

    def test_capture_dpad_and_trigger(self):
        cap = cm.CaptureStateMachine()
        cap.start("dpad_left")
        self.assertIsNone(cap.feed_event({"control": "gamepad.dpad.x", "normalized": 0.0}))
        self.assertEqual(
            cap.feed_event({"control": "gamepad.dpad.x", "normalized": -1.0}),
            ("dpad_left", "ABS_HAT0X:-1"),
        )
        cap.start("lt")
        self.assertIsNone(cap.feed_event({"control": "gamepad.trigger.left", "normalized": 0.2}))
        self.assertEqual(
            cap.feed_event({"control": "gamepad.trigger.left", "normalized": 0.9}),
            ("lt", "ABS_Z"),
        )

    def test_profile_save_load_duplicate_delete_and_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp) / "controller_mappings"
            profile = cm.new_profile("Custom Profile", preset="Custom", layout="playstation")
            profile["mappings"]["south"] = "BTN_EAST"
            path = cm.save_profile(profile, directory=root)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

            loaded = cm.load_profile("Custom Profile", directory=root)
            self.assertEqual(loaded["mappings"]["south"], "BTN_EAST")
            self.assertEqual(loaded["layout"], "playstation")
            self.assertEqual(cm.label_for("south", loaded["layout"]), "✕ (Croix)")

            rules = cm.to_remap_rules(loaded)
            self.assertIn(
                {"source": "BTN_EAST", "target": {"type": "button", "code": "BTN_SOUTH"}, "enabled": True},
                rules,
            )

            dup = cm.duplicate_profile(loaded, "Backup")
            cm.save_profile(dup, directory=root)
            self.assertEqual(len(cm.list_profiles(directory=root)), 2)
            self.assertTrue(cm.delete_profile("Backup", directory=root))
            self.assertEqual(len(cm.list_profiles(directory=root)), 1)

            link = root / "Evil.json"
            link.symlink_to(path)
            with self.assertRaises(ValueError):
                cm.save_profile(cm.new_profile("Evil"), directory=root)


if __name__ == "__main__":
    unittest.main()
