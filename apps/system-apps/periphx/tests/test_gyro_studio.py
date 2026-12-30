import pathlib
import sys
import tempfile
import unittest

ROOT = str(pathlib.Path(__file__).parents[1])
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from backends import gyro_studio as gs


class GyroStudioTests(unittest.TestCase):
    def test_loads_real_cc0_glb_models(self):
        for lod, expected_tris in (("lod2", 3342), ("lod1", 8184), ("lod0", 15704)):
            mesh = gs.load_glb_mesh(gs.lod_path(lod))
            self.assertEqual(mesh.triangle_count, expected_tris)
            self.assertGreater(mesh.vertex_count, 500)

    def test_quaternion_roundtrip_and_recenter_vs_calibration(self):
        q = gs.quat_from_euler_deg(25.0, -15.0, 40.0)
        p, r, y = gs.quat_to_euler_deg(q)
        self.assertAlmostEqual(p, 25.0, delta=0.2)
        self.assertAlmostEqual(r, -15.0, delta=0.2)
        self.assertAlmostEqual(y, 40.0, delta=0.2)

        ahrs = gs.ComplementaryAHRS()
        ahrs.start_calibration()
        for _ in range(25):
            ahrs.update(3.0, -1.5, 2.0, 0.0, 0.0, 8192.0, 0.01)
        res = ahrs.finish_calibration()
        self.assertTrue(res["ok"])
        self.assertAlmostEqual(ahrs.gyro_bias[0], 3.0, delta=0.1)
        self.assertAlmostEqual(ahrs.gyro_bias[1], -1.5, delta=0.1)
        self.assertAlmostEqual(ahrs.gyro_bias[2], 2.0, delta=0.1)

        # Recenter zeros visual orientation without altering gyro bias
        old_bias = list(ahrs.gyro_bias)
        ahrs.recenter()
        dp, dr, dy = gs.quat_to_euler_deg(ahrs.display_quaternion())
        self.assertAlmostEqual(dp, 0.0, delta=0.1)
        self.assertAlmostEqual(dr, 0.0, delta=0.1)
        self.assertAlmostEqual(dy, 0.0, delta=0.1)
        self.assertEqual(ahrs.gyro_bias, old_bias)

    def test_calibration_rejects_unstable_samples_and_persists_0600(self):
        ahrs = gs.ComplementaryAHRS()
        ahrs.start_calibration()
        for i in range(25):
            ahrs.feed_calibration_sample(50.0 if i % 2 else -50.0, 0.0, 0.0)
        self.assertFalse(ahrs.finish_calibration()["ok"])

        with tempfile.TemporaryDirectory() as tmp:
            target = pathlib.Path(tmp) / "periphx" / "gyro_calibration.json"
            ahrs.gyro_bias = [1.2, -0.4, 0.8]
            ahrs.calibrated = True
            ahrs.save_calibration("bt:054c:05c4", path=target)
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)

            reloaded = gs.ComplementaryAHRS()
            self.assertTrue(reloaded.load_calibration("bt:054c:05c4", path=target))
            self.assertAlmostEqual(reloaded.gyro_bias[0], 1.2, places=3)

    def test_vid_pid_resolution_and_library_catalog(self):
        # Never infers brand from "Wireless Controller" alone
        self.assertIsNone(gs.extract_vid_pid({"name": "Wireless Controller"}))
        # Parses Bluetooth UHID path
        self.assertEqual(
            gs.extract_vid_pid({"id": "sys:unknown:unknown:/sys/devices/virtual/misc/uhid/0005:054C:05C4.000C"}),
            ("054c", "05c4"),
        )
        # Matches DualShock 4 V2 (054c:09cc) accurately and falls back cleanly to generic CC0
        res = gs.resolve_model_for_device({"vendor_id": "054c", "product_id": "09cc", "name": "Wireless Controller"})
        self.assertEqual(res["id"], "sony/dualshock-4-v2")
        self.assertEqual(res["origin"], "community")
        self.assertTrue(pathlib.Path(res["model_path"]).is_file())
        models = gs.list_library_models()
        self.assertGreaterEqual(len(models), 7)
        self.assertTrue(all(m.get("model_present") for m in models))


if __name__ == "__main__":
    unittest.main()
