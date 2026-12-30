import pathlib
import sys
import tempfile
import unittest

V3_DIR = str(pathlib.Path(__file__).parents[1])
if V3_DIR not in sys.path:
    sys.path.insert(0, V3_DIR)

from backends import battery


class BatteryBackendTests(unittest.TestCase):
    def _write_supply(self, root: pathlib.Path, name: str, files: dict[str, str]) -> None:
        d = root / name
        d.mkdir(parents=True, exist_ok=True)
        for k, v in files.items():
            (d / k).write_text(v, encoding="utf-8")

    def test_distinguishes_laptop_and_peripheral_batteries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self._write_supply(root, "AC", {"type": "Mains"})
            self._write_supply(root, "BAT0", {"type": "Battery", "capacity": "100", "status": "Full"})
            self._write_supply(root, "hidpp_battery_0", {
                "type": "Battery", "scope": "Device", "capacity": "15", "status": "Discharging"
            })
            snap = battery.snapshot(power_supply_root=root, bt_snapshot={"available": False})
            self.assertEqual(len(snap["system"]), 1)
            self.assertEqual(snap["system"][0]["name"], "BAT0")
            self.assertEqual(snap["system"][0]["percentage"], 100)
            self.assertEqual(len(snap["devices"]), 1)
            self.assertEqual(snap["devices"][0]["name"], "hidpp_battery_0")
            self.assertEqual(snap["devices"][0]["status"], "low")
            self.assertEqual(len(snap["low_alerts"]), 1)

    def test_zero_percent_is_critical_and_invalid_is_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            self._write_supply(root, "hidpp_empty", {"type": "Battery", "scope": "Device", "capacity": "0"})
            self._write_supply(root, "hidpp_bad", {"type": "Battery", "scope": "Device", "capacity": "abc"})
            snap = battery.snapshot(power_supply_root=root, bt_snapshot={"available": False})
            self.assertEqual(len(snap["devices"]), 1)
            self.assertEqual(snap["devices"][0]["percentage"], 0)
            self.assertEqual(snap["devices"][0]["status"], "critical")

    def test_bluetooth_battery_extraction_and_unknown_ignored(self):
        bt_snap = {
            "available": True,
            "devices": [
                {"name": "Xbox Pad", "address": "AA:BB:CC:DD:EE:FF", "connected": True, "battery_percent": 72},
                {"name": "Unknown", "address": "11:22:33:44:55:66", "connected": True, "battery_percent": None},
            ],
        }
        items = battery.read_bluetooth_batteries(bt_snap)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "bluez_dbus")
        self.assertEqual(items[0]["measurement_kind"], "measured")
        self.assertEqual(items[0]["percentage"], 72)

    def test_hid_descriptor_scanner_detects_battery_and_ignores_plain_mouse(self):
        # Real captured BT5.4 Mouse descriptor (E8:B5:27:DC:D4:E9)
        bt54 = bytes.fromhex(
            "05010902a10185010901a10005091901290815002501750195088102"
            "05010930093109381581257f750895038106c0c0"
        )
        self.assertEqual(battery.scan_hid_descriptor_battery_fields(bt54), [])

        # Synthetic Battery System (0x85) feature report
        bat_desc = bytes.fromhex("0585096585021500256475089501b102")
        fields = battery.scan_hid_descriptor_battery_fields(bat_desc)
        self.assertEqual(len(fields), 1)
        self.assertEqual(fields[0]["report_type"], "feature")
        self.assertEqual(fields[0]["report_id"], 2)
        self.assertEqual(fields[0]["usage_page"], 0x85)

    def test_battery_cache_throttles_and_supports_force(self):
        cache = battery.BatteryCache(ttl_seconds=15.0)
        calls = 0

        def collect():
            nonlocal calls
            calls += 1
            return {"total": calls}

        self.assertEqual(cache.get(collect, now=1.0), {"total": 1})
        self.assertEqual(cache.get(collect, now=10.0), {"total": 1})
        self.assertEqual(cache.get(collect, force=True, now=11.0), {"total": 2})
        self.assertEqual(cache.get(collect, now=27.0), {"total": 3})

    def test_usage_estimator_is_honestly_labeled_and_tracks_disconnect_hint(self):
        est = battery.BatteryEstimator()
        est.register_device("usb:367b:1919", rated_active_hours=40.0, name="EAGEAT Mouse")
        est.record_activity("usb:367b:1919", 10 * 3600.0)
        est.record_link_event("usb:367b:1919", unexpected_disconnect=True, jitter_ms=14.2)
        est.record_link_event("usb:367b:1919", unexpected_disconnect=True)

        reading = est.estimate("usb:367b:1919")
        self.assertEqual(reading["measurement_kind"], "estimated")
        self.assertEqual(reading["confidence"], "low")
        self.assertEqual(reading["source"], "usage_estimate")
        self.assertEqual(reading["percentage"], 75)
        self.assertEqual(reading["remaining_hours_est"], 30.0)
        # Disconnects raise a link warning without fabricating a lower battery %
        self.assertTrue(reading["link_warning"])
        self.assertEqual(reading["unexpected_disconnects"], 2)

        est.mark_charged("usb:367b:1919")
        reset = est.estimate("usb:367b:1919")
        self.assertEqual(reset["percentage"], 100)
        self.assertFalse(reset["link_warning"])

    def test_usage_estimator_persists_atomically_with_0600_and_refuses_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "periphx" / "battery_estimates.json"
            est = battery.BatteryEstimator()
            est.register_device("usb:2563:0575", rated_active_hours=20.0, name="ShanWan")
            est.record_activity("usb:2563:0575", 5 * 3600.0)
            est.save(target)

            mode = target.stat().st_mode & 0o777
            self.assertEqual(mode, 0o600)

            reloaded = battery.BatteryEstimator.load(target)
            self.assertTrue(reloaded.has_device("usb:2563:0575"))
            self.assertEqual(reloaded.estimate("usb:2563:0575")["percentage"], 75)

            link = pathlib.Path(tmp) / "periphx" / "link.json"
            link.symlink_to(target)
            with self.assertRaises(ValueError):
                reloaded.save(link)


if __name__ == "__main__":
    unittest.main()
