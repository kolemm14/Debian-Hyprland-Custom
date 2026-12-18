from pathlib import Path
import subprocess
import sys
import unittest
from unittest import mock


MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))
from mpvpaper_engine.models import AnimatedPreview, PerformanceMode  # noqa: E402
from mpvpaper_engine.profiles import (  # noqa: E402
    HardwareContext,
    detect_hwdec,
    effective_settings,
    mpv_option_fragments,
    recommended_gui_workers,
    select_auto,
)


class ProfileTests(unittest.TestCase):
    def context(self, **changes):
        values = {
            "cpu_count": 4, "ram_gib": 8, "total_output_pixels": 2_073_600,
            "gpu_class": "integrated", "available_hwdec": ("vaapi",),
        }
        values.update(changes)
        return HardwareContext(**values)

    def test_eco_profile(self):
        profile = effective_settings("eco")
        self.assertEqual(profile.fps_limit, 24)
        self.assertEqual(profile.render_height, 720)
        self.assertEqual(profile.animated_preview, AnimatedPreview.OFF)
        self.assertTrue(profile.pause_on_fullscreen)
        self.assertFalse(profile.pause_on_lock)
        self.assertFalse(profile.pause_on_dpms)

    def test_balanced_profile(self):
        profile = effective_settings("balanced")
        self.assertEqual(profile.fps_limit, 30)
        self.assertEqual(profile.render_height, 720)
        self.assertEqual(profile.theme_analysis_frames, 4)

    def test_performance_and_ultra_profiles(self):
        performance = effective_settings("performance")
        self.assertEqual((performance.fps_limit, performance.render_height), (60, 1440))
        ultra = effective_settings("ultra")
        self.assertIsNone(ultra.fps_limit)
        self.assertIsNone(ultra.render_height)
        self.assertEqual(ultra.hwdec, "auto-safe")

    def test_quality_profile(self):
        profile = effective_settings("quality")
        self.assertIsNone(profile.fps_limit)
        self.assertIsNone(profile.render_height)
        self.assertFalse(profile.pause_on_fullscreen)
        self.assertFalse(profile.pause_on_lock)
        self.assertFalse(profile.pause_on_dpms)

    def test_auto_uses_eco_on_battery(self):
        selected, reason = select_auto(self.context(on_battery=True))
        self.assertEqual(selected, PerformanceMode.ECO)
        self.assertIn("battery", reason)

    def test_auto_uses_eco_for_low_end(self):
        selected, _ = select_auto(self.context(cpu_count=2, ram_gib=3))
        self.assertEqual(selected, PerformanceMode.ECO)

    def test_auto_uses_eco_for_vm(self):
        selected, reason = select_auto(self.context(is_vm=True))
        self.assertEqual(selected, PerformanceMode.ECO)
        self.assertIn("virtual machine", reason)

    def test_auto_uses_eco_for_software_renderer(self):
        selected, reason = select_auto(self.context(is_software_renderer=True))
        self.assertEqual(selected, PerformanceMode.ECO)
        self.assertIn("software rendering", reason)

    def test_auto_uses_eco_for_lite_system_profile(self):
        selected, reason = select_auto(self.context(system_profile="LITE"))
        self.assertEqual(selected, PerformanceMode.ECO)
        self.assertIn("LITE profile", reason)

    def test_auto_uses_eco_for_integrated_multi_4k(self):
        selected, _ = select_auto(self.context(total_output_pixels=16_000_000))
        self.assertEqual(selected, PerformanceMode.BALANCED)

    def test_auto_stays_bounded_for_discrete_machine(self):
        selected, _ = select_auto(self.context(
            cpu_count=8, ram_gib=16, gpu_class="discrete",
        ))
        self.assertEqual(selected, PerformanceMode.PERFORMANCE)

    def test_auto_does_not_treat_hwdec_help_as_media_compatibility(self):
        selected, reason = select_auto(self.context(
            cpu_count=8, ram_gib=16, gpu_class="discrete",
            available_hwdec=("vaapi", "nvdec"),
        ))
        self.assertEqual(selected, PerformanceMode.PERFORMANCE)
        self.assertIn("media-dependent", reason)

    def test_auto_uses_eco_when_cgroup_available_memory_is_low(self):
        selected, _ = select_auto(self.context(available_ram_gib=1.5))
        self.assertEqual(selected, PerformanceMode.ECO)

    def test_gui_worker_limit_tracks_effective_machine_capacity(self):
        gib = 1024 ** 3
        with mock.patch("mpvpaper_engine.profiles._cpu_count", return_value=2), \
             mock.patch("mpvpaper_engine.profiles._memory_values", return_value=(16 * gib, 8 * gib, None)):
            self.assertEqual(recommended_gui_workers(), 1)
        with mock.patch("mpvpaper_engine.profiles._cpu_count", return_value=4), \
             mock.patch("mpvpaper_engine.profiles._memory_values", return_value=(16 * gib, 8 * gib, None)):
            self.assertEqual(recommended_gui_workers(), 2)
        with mock.patch("mpvpaper_engine.profiles._cpu_count", return_value=8), \
             mock.patch("mpvpaper_engine.profiles._memory_values", return_value=(16 * gib, 8 * gib, None)):
            self.assertEqual(recommended_gui_workers(), 3)

    def test_auto_uses_performance_for_8_to_16_gib(self):
        selected, _ = select_auto(self.context(ram_gib=12))
        self.assertEqual(selected, PerformanceMode.PERFORMANCE)

    def test_auto_stays_conservative_when_display_metrics_are_unavailable(self):
        selected, reason = select_auto(self.context(
            cpu_count=8, ram_gib=16, gpu_class="discrete",
            display_info_known=False,
        ))
        self.assertEqual(selected, PerformanceMode.BALANCED)
        self.assertIn("display workload unknown", reason)

    def test_auto_does_not_choose_ultra_without_hardware_decode(self):
        selected, _ = select_auto(self.context(
            cpu_count=8, ram_gib=16, gpu_class="discrete", available_hwdec=(),
        ))
        self.assertEqual(selected, PerformanceMode.PERFORMANCE)

    def test_auto_defaults_to_balanced(self):
        selected, _ = select_auto(self.context())
        self.assertEqual(selected, PerformanceMode.BALANCED)

    def test_auto_never_upscales_or_exceeds_source_fps(self):
        profile = effective_settings("auto", self.context(
            media_height=720, media_fps=25,
        ))
        self.assertEqual(profile.effective, PerformanceMode.BALANCED)
        self.assertEqual(profile.render_height, 720)
        self.assertEqual(profile.fps_limit, 25)

    def test_hwdec_help_is_parsed_without_forcing_backend(self):
        runner = lambda command, **options: subprocess.CompletedProcess(
            command, 0, "vaapi-copy\nnvdec\n", "",
        )
        self.assertEqual(detect_hwdec(runner), ("vaapi", "nvdec"))
        self.assertEqual(effective_settings("quality").hwdec, "auto-safe")

    def test_failed_hwdec_probe_returns_empty(self):
        runner = lambda command, **options: subprocess.CompletedProcess(command, 1, "", "bad")
        self.assertEqual(detect_hwdec(runner), ())

    def test_mpv_fragments_expose_effective_limits(self):
        options = mpv_option_fragments(effective_settings("eco"))
        self.assertIn("hwdec=auto-safe", options)
        self.assertIn("vf-add=fps=fps=24", options)
        self.assertTrue(any("scale=-2:720" in option for option in options))

    def test_invalid_profile_is_rejected(self):
        with self.assertRaises(ValueError):
            effective_settings("turbo")


if __name__ == "__main__":
    unittest.main()
