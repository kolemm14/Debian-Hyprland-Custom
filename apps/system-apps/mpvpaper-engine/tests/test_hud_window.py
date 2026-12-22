from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[1]))
from mpvpaper_engine.hud_window import (
    configure_x11_hud_window,
    gdk_monitors,
    is_hyprland_session,
    missing_hud_dependency_hint,
)
from mpvpaper_engine.monitors import MonitorInfo


class HudWindowTests(unittest.TestCase):
    def test_gdk_fallback_uses_saved_output_name(self):
        rectangle = mock.Mock(x=0, y=0, width=1920, height=1080)
        monitor = mock.Mock()
        monitor.get_geometry.return_value = rectangle
        monitor.get_model.return_value = "Built-in display"
        display = mock.Mock()
        display.get_n_monitors.return_value = 1
        display.get_monitor.return_value = monitor

        result = gdk_monitors(display, {"outputs": {"eDP-1": {"enabled": True}}})

        self.assertEqual(result[0].name, "eDP-1")
        self.assertEqual((result[0].width, result[0].height), (1920, 1080))

    def test_x11_hud_window_requests_sticky_below_all_desktops(self):
        window = mock.Mock()
        monitor = MonitorInfo(name="HDMI-1", width=1920, height=1080, x=100, y=0)
        fake_gdk = mock.Mock()
        fake_gdk.WindowTypeHint.NORMAL = "NORMAL"
        with mock.patch.dict(sys.modules, {"gi.repository": mock.Mock(Gdk=fake_gdk)}):
            configure_x11_hud_window(window, monitor)

        window.set_type_hint.assert_called_once_with("NORMAL")
        window.set_keep_below.assert_called_once_with(True)
        window.set_skip_taskbar_hint.assert_called_once_with(True)
        window.set_skip_pager_hint.assert_called_once_with(True)
        window.set_accept_focus.assert_called_once_with(False)
        window.set_focus_on_map.assert_called_once_with(False)
        window.stick.assert_called_once_with()
        window.set_default_size.assert_called_once_with(1920, 1080)
        window.resize.assert_called_once_with(1920, 1080)
        window.move.assert_called_once_with(100, 0)

    def test_is_hyprland_session_excludes_other_desktops(self):
        self.assertTrue(is_hyprland_session({"HYPRLAND_INSTANCE_SIGNATURE": "abc"}))
        self.assertTrue(is_hyprland_session({"XDG_CURRENT_DESKTOP": "Hyprland"}))
        self.assertFalse(is_hyprland_session({"XDG_CURRENT_DESKTOP": "KDE"}))
        self.assertFalse(is_hyprland_session({"XDG_CURRENT_DESKTOP": "GNOME"}))
        self.assertFalse(is_hyprland_session({"XDG_CURRENT_DESKTOP": "XFCE"}))

    def test_missing_hud_dependency_hint_matches_distro(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            os_rel = Path(tmp) / "os-release"
            os_rel.write_text("ID=fedora\nVERSION_ID=41\n", encoding="utf-8")
            self.assertIn("gtk-layer-shell", missing_hud_dependency_hint(os_rel))
            self.assertNotIn("gir1.2-gtklayershell", missing_hud_dependency_hint(os_rel))
            os_rel.write_text("ID=debian\nVERSION_ID=13\n", encoding="utf-8")
            self.assertIn("gir1.2-gtklayershell-0.1", missing_hud_dependency_hint(os_rel))
            os_rel.write_text("ID=arch\n", encoding="utf-8")
            self.assertIn("python-gobject", missing_hud_dependency_hint(os_rel))


if __name__ == "__main__":
    unittest.main()
