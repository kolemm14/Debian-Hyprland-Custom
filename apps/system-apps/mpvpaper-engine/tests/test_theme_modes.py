from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mpvpaper_engine.gui import (
    EngineWindow,
    THEME_PALETTES,
    build_theme_css,
    contrast_ratio,
    resolve_color_scheme,
    safe_accent_for_mode,
)


class ThemeContrastTests(unittest.TestCase):
    def test_wcag_aa_contrast_in_dark_and_light_palettes(self):
        for mode, p in THEME_PALETTES.items():
            with self.subTest(mode=mode):
                # Primary text >= 4.5:1 on window, surface, sidebar, header, input, section.
                for surface in ("window_bg", "surface_bg", "sidebar_bg", "header_bg", "input_bg", "section_bg"):
                    ratio = contrast_ratio(p["fg"], p[surface])
                    self.assertGreaterEqual(ratio, 4.5, f"{mode} fg on {surface}: {ratio:.2f}")
                # Secondary text >= 4.5:1 on main surfaces.
                for surface in ("window_bg", "surface_bg", "sidebar_bg", "header_bg"):
                    ratio = contrast_ratio(p["fg_dim"], p[surface])
                    self.assertGreaterEqual(ratio, 4.5, f"{mode} fg_dim on {surface}: {ratio:.2f}")
                # Badges and buttons >= 4.5:1.
                self.assertGreaterEqual(contrast_ratio(p["accent_soft_fg"], p["accent_soft"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(p["success_fg"], p["success_bg"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(p["accent_fg"], p["accent"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(p["popover_fg"], p["popover_bg"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(p["dialog_fg"], p["dialog_bg"]), 4.5)

    def test_resolve_color_scheme_modes(self):
        self.assertEqual(resolve_color_scheme("auto", True), "dark")
        self.assertEqual(resolve_color_scheme("auto", False), "light")
        self.assertEqual(resolve_color_scheme("light", True), "light")
        self.assertEqual(resolve_color_scheme("dark", False), "dark")

    def test_dynamic_accent_fallback_protects_legibility(self):
        self.assertEqual(safe_accent_for_mode("#f8f8f8", "light"), THEME_PALETTES["light"]["accent"])
        self.assertEqual(safe_accent_for_mode("#050505", "dark"), THEME_PALETTES["dark"]["accent"])
        self.assertEqual(safe_accent_for_mode("invalid", "light"), THEME_PALETTES["light"]["accent"])
        self.assertEqual(safe_accent_for_mode("#2563eb", "light"), "#2563eb")
        self.assertEqual(safe_accent_for_mode("#ff5277", "dark"), "#ff5277")

    def test_generated_css_uses_semantic_tokens_and_avoids_global_label_override(self):
        for mode in ("light", "dark"):
            css = build_theme_css(mode)
            self.assertIn("@define-color window_bg_color", css)
            self.assertIn("@define-color window_fg_color", css)
            self.assertIn("@define-color popover_bg_color", css)
            self.assertIn("@define-color dialog_bg_color", css)
            self.assertNotIn("window.engine-window label {", css)

    def test_download_notification_is_sent_only_once_per_token(self):
        app = mock.Mock()
        window = mock.Mock(
            _download_token=3,
            _download_notified_token=None,
            get_application=mock.Mock(return_value=app),
        )
        self.assertTrue(EngineWindow._send_download_notification(window, "Terminé", "video.mp4"))
        self.assertFalse(EngineWindow._send_download_notification(window, "Terminé", "video.mp4"))
        self.assertEqual(app.send_notification.call_count, 1)


if __name__ == "__main__":
    unittest.main()
