from pathlib import Path
import importlib.util
import json
import unittest
from unittest import mock


ROOT = Path(__file__).parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "core" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HARDWARE = load("hardware")
COMPATIBILITY = load("compatibility")


def machine(**changes):
    data = {
        "distribution": "debian", "architecture": "x86_64", "dri": ["card0", "renderD128"],
        "gpu": ["Test GPU"],
        "opengl_renderer": "AMD Radeon", "virtualization": "none", "hyprland": False,
        "ram_bytes": 8 * 1024 ** 3, "threads": 8,
        "disk_free_bytes": 32 * 1024 ** 3,
    }
    data.update(changes)
    return data


class SetupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        catalog = json.loads((ROOT / "manifests/profiles.json").read_text(encoding="utf-8"))
        cls.requirements = {
            profile["id"]: profile["requirements"]
            for profile in catalog["profiles"]
        }

    def test_memory_parser(self):
        with self.subTest("valid"):
            with mock.patch.object(Path, "read_text", return_value="MemTotal:       4096 kB\n"):
                self.assertEqual(HARDWARE.memory_bytes(Path("fixture")), 4096 * 1024)

    def test_cpu_threads_use_the_process_affinity_when_available(self):
        if not hasattr(HARDWARE.os, "sched_getaffinity"):
            self.skipTest("CPU affinity is unavailable on this platform")
        with mock.patch.object(HARDWARE.os, "sched_getaffinity", return_value={0, 2, 4}):
            self.assertEqual(HARDWARE.available_threads(), 3)
        with mock.patch.object(HARDWARE.os, "sched_getaffinity", side_effect=OSError), \
                mock.patch.object(HARDWARE.os, "cpu_count", return_value=8):
            self.assertEqual(HARDWARE.available_threads(), 8)

    def test_missing_dri_is_hard_blocker(self):
        result = COMPATIBILITY.evaluate(machine(dri=[], ram_bytes=32 * 1024 ** 3))
        self.assertEqual(result["compatibility"], "UNSUPPORTED")
        self.assertEqual(result["profile"], "LEGACY")

    def test_virtual_machine_prefers_lite(self):
        result = COMPATIBILITY.evaluate(machine(virtualization="oracle", ram_bytes=16 * 1024 ** 3))
        self.assertEqual(result["compatibility"], "LIMITED")
        self.assertEqual(result["profile"], "LITE")
        self.assertIn("machine virtuelle détectée (profil LITE recommandé)", result["reasons"])

    def test_older_hardware_low_resources_prefers_lite(self):
        lite = self.requirements["LITE"]
        ram_bytes = (lite["min_ram_mb"] - 1) * 1024 ** 2
        # Below Lite's advisory thresholds is still compatible, not blocked.
        result_without_hyprland = COMPATIBILITY.evaluate(machine(ram_bytes=ram_bytes, threads=lite["min_threads"] - 1, hyprland=False))
        self.assertEqual(result_without_hyprland["compatibility"], "COMPATIBLE")
        self.assertEqual(result_without_hyprland["profile"], "LITE")
        self.assertIn("ressources matérielles limitées (profil LITE recommandé)", result_without_hyprland["reasons"])

        result_with_hyprland = COMPATIBILITY.evaluate(machine(ram_bytes=ram_bytes, threads=lite["min_threads"] - 1, hyprland=True))
        self.assertEqual(result_with_hyprland["compatibility"], "RECOMMENDED")
        self.assertEqual(result_with_hyprland["profile"], "LITE")
        self.assertIn("ressources matérielles limitées (profil LITE recommandé)", result_with_hyprland["reasons"])

    def test_debian_13_hardware_detection(self):
        fake_os_release = "PRETTY_NAME=\"Debian GNU/Linux 13 (trixie)\"\nVERSION_ID=\"13\"\nVERSION_CODENAME=trixie\nID=debian\n"
        with mock.patch.object(HARDWARE, "command", return_value=""), \
                mock.patch.object(Path, "read_text", return_value=fake_os_release):
            detected = HARDWARE.detect()
            self.assertEqual(detected["distribution"], "debian")
            self.assertEqual(detected["version"], "13")
            self.assertEqual(detected["codename"], "trixie")

    def test_physical_machine_profiles(self):
        self.assertEqual(COMPATIBILITY.evaluate(machine(ram_bytes=6 * 1024 ** 3, threads=4))["profile"], "BALANCED")
        self.assertEqual(COMPATIBILITY.evaluate(machine(ram_bytes=16 * 1024 ** 3, threads=8))["profile"], "FULL")

    def test_profile_recommendations_use_central_ram_and_thread_boundaries(self):
        lite = self.requirements["LITE"]
        balanced = self.requirements["BALANCED"]
        full = self.requirements["FULL"]
        mib = 1024 ** 2

        cases = (
            (lite["min_ram_mb"] - 1, lite["min_threads"], "LITE", True),
            (lite["min_ram_mb"], lite["min_threads"] - 1, "LITE", True),
            (lite["min_ram_mb"], lite["min_threads"], "LITE", False),
            (lite["min_ram_mb"] + 1, lite["min_threads"] + 1, "LITE", False),
            (balanced["min_ram_mb"] - 1, balanced["min_threads"], "LITE", False),
            (balanced["min_ram_mb"], balanced["min_threads"], "BALANCED", False),
            (balanced["min_ram_mb"] + 1, balanced["min_threads"] + 1, "BALANCED", False),
            (balanced["min_ram_mb"], balanced["min_threads"] - 1, "LITE", False),
            (full["min_ram_mb"] - 1, full["min_threads"], "BALANCED", False),
            (full["min_ram_mb"], full["min_threads"], "FULL", False),
            (full["min_ram_mb"] + 1, full["min_threads"] + 1, "FULL", False),
            (full["min_ram_mb"], full["min_threads"] - 1, "BALANCED", False),
        )
        for ram_mb, threads, expected_profile, low_lite in cases:
            with self.subTest(ram_mb=ram_mb, threads=threads):
                result = COMPATIBILITY.evaluate(
                    machine(ram_bytes=ram_mb * mib, threads=threads)
                )
                self.assertEqual(result["profile"], expected_profile)
                self.assertNotEqual(result["compatibility"], "UNSUPPORTED")
                self.assertEqual(
                    "ressources matérielles limitées (profil LITE recommandé)" in result["reasons"],
                    low_lite,
                )

    def test_storage_threshold_is_informational_and_never_changes_profile(self):
        balanced = self.requirements["BALANCED"]
        mib = 1024 ** 2
        for free_mb, has_advice in (
            (0, True),
            (balanced["min_storage_mb"] - 1, True),
            (balanced["min_storage_mb"], False),
            (balanced["min_storage_mb"] + 1, False),
        ):
            with self.subTest(free_mb=free_mb):
                result = COMPATIBILITY.evaluate(machine(
                    ram_bytes=balanced["min_ram_mb"] * mib,
                    threads=balanced["min_threads"],
                    disk_free_bytes=free_mb * mib,
                ))
                self.assertEqual(result["profile"], "BALANCED")
                self.assertEqual(
                    "espace disque inférieur au repère informatif du profil conseillé"
                    in result["reasons"],
                    has_advice,
                )

    def test_unknown_resource_measurements_are_reported_without_blocking(self):
        for data in (
            machine(ram_bytes=0),
            machine(threads=0),
        ):
            with self.subTest(data=data):
                result = COMPATIBILITY.evaluate(data)
                self.assertEqual(result["profile"], "LITE")
                self.assertNotEqual(result["compatibility"], "UNSUPPORTED")
                self.assertIn(
                    "RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)",
                    result["reasons"],
                )

    def test_unknown_storage_is_reported_as_unavailable(self):
        balanced = self.requirements["BALANCED"]
        result = COMPATIBILITY.evaluate(machine(
            ram_bytes=balanced["min_ram_mb"] * 1024 ** 2,
            threads=balanced["min_threads"],
            disk_free_bytes=None,
        ))
        self.assertEqual(result["profile"], "BALANCED")
        self.assertIn(
            "espace disque libre non détecté (seuil informatif non évalué)",
            result["reasons"],
        )

    def test_disk_measurement_distinguishes_full_disk_from_unavailable(self):
        with mock.patch.object(HARDWARE.shutil, "disk_usage", return_value=mock.Mock(free=0)):
            self.assertEqual(HARDWARE.disk_bytes(), 0)
        with mock.patch.object(HARDWARE.shutil, "disk_usage", side_effect=OSError("unavailable")):
            self.assertIsNone(HARDWARE.disk_bytes())

    def test_human_report_displays_unavailable_disk_measurement(self):
        report = {
            "distribution_name": "Debian",
            "architecture": "x86_64",
            "kernel": "test",
            "virtualization": "none",
            "cpu": "test",
            "threads": 4,
            "ram_bytes": 4 * 1024 ** 3,
            "gpu": ["test"],
            "opengl_renderer": "test",
            "dri": [],
            "session": "wayland",
            "hyprland": True,
            "gnome": False,
            "display_manager": "gdm3",
            "disk_free_bytes": None,
        }
        rendered = HARDWARE.human(report, lang="en")
        disk_line = next(line for line in rendered.splitlines() if line.startswith("Free disk space"))
        self.assertTrue(disk_line.endswith("missing"))

    def test_report_has_no_identity_fields(self):
        with mock.patch.object(HARDWARE, "command", return_value=""):
            report = HARDWARE.detect()
        forbidden = {"username", "hostname", "ip", "mac", "ssid", "serial", "uuid", "home"}
        self.assertFalse(forbidden & set(report))

    def test_display_manager_uses_debian_default_file(self):
        original = Path.read_text
        def read_text(path, *args, **kwargs):
            if str(path) == "/etc/X11/default-display-manager":
                return "/usr/sbin/gdm3\n"
            return original(path, *args, **kwargs)
        with mock.patch.object(HARDWARE, "command", return_value=""), \
                mock.patch.object(Path, "read_text", read_text):
            self.assertEqual(HARDWARE.detect()["display_manager"], "gdm3")


if __name__ == "__main__":
    unittest.main()
