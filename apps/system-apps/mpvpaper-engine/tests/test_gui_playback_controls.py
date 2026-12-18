"""GTK callbacks capture their target/value before queuing background work."""
import sys
from pathlib import Path
from types import SimpleNamespace, MethodType
import unittest
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).parents[1]))

class PlaybackCallbacks(unittest.TestCase):
    def test_queued_command_keeps_original_output_and_speed(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        window=SimpleNamespace(_output=Mock(return_value='DP-1'), _dispatch=Mock(), backend=Mock())
        window._playback_action=MethodType(EngineWindow._playback_action,window)
        dropdown=Mock();dropdown.get_selected.return_value=3
        EngineWindow._speed_changed(window,dropdown,None)
        window._output.return_value='DP-2';dropdown.get_selected.return_value=0
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_once_with('speed','DP-1',1.25)

    def test_fit_selection_applies_to_current_output(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        window = SimpleNamespace(_output=Mock(return_value="DP-1"), _dispatch=Mock(), backend=Mock())
        window._playback_action = MethodType(EngineWindow._playback_action, window)
        dropdown = Mock(get_selected=Mock(return_value=1))

        EngineWindow._fit_mode_changed(window, dropdown, None)
        window._dispatch.call_args.args[0]()

        window.backend.playback.assert_called_once_with("fit", "DP-1", "contain")

    def test_quality_profile_is_selectable_from_playback_controls(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        window = SimpleNamespace(
            _output=Mock(return_value="DP-1"), _dispatch=Mock(), backend=Mock(),
        )
        window._playback_action = MethodType(EngineWindow._playback_action, window)

        EngineWindow._profile_changed(
            window, Mock(get_selected=Mock(return_value=5)), None,
        )
        window._dispatch.call_args.args[0]()

        window.backend.playback.assert_called_once_with("profile", "DP-1", "quality")

    def test_library_pages_use_separate_filter_bar_and_keep_title_controls_area(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        window = SimpleNamespace(
            pages=Mock(), search=Mock(), media_filter=Mock(),
            page_filter_bar=Mock(), inspector_split=Mock(),
            _suspend_browser=Mock(), reload=Mock(),
        )
        row = SimpleNamespace(page_name="images")

        EngineWindow._page_selected(window, None, row)

        window.pages.set_visible_child_name.assert_called_once_with("images")
        window.page_filter_bar.set_visible.assert_called_once_with(True)
        window.search.set_visible.assert_called_once_with(True)
        window.media_filter.set_visible.assert_called_once_with(False)
        window.inspector_split.set_show_sidebar.assert_called_once_with(True)

    def test_right_menu_controls_dispatch_expected_actions(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))

        window = SimpleNamespace(
            _output=Mock(return_value="DP-1"),
            _dispatch=Mock(),
            backend=Mock(),
            select=Mock(),
            selected=SimpleNamespace(id=42),
            status=Mock(),
            target_desktop=Mock(get_active=Mock(return_value=True)),
            target_screensaver=Mock(get_active=Mock(return_value=True)),
            target_lockscreen=Mock(get_active=Mock(return_value=False)),
            theme_mode=Mock(get_selected=Mock(return_value=1)),
            profile=Mock(get_selected=Mock(return_value=0)),
            fit_mode=Mock(get_selected=Mock(return_value=0)),
            volume=Mock(get_value=Mock(return_value=35.0)),
            mute=Mock(get_active=Mock(return_value=False)),
            speed=Mock(get_selected=Mock(return_value=2)),
            loop=Mock(get_active=Mock(return_value=True)),
        )
        window._playback_action = MethodType(EngineWindow._playback_action, window)
        window._selected_apply_targets = MethodType(EngineWindow._selected_apply_targets, window)

        # Apply with selected targets
        EngineWindow.apply_item(window, window.selected)
        window._dispatch.call_args.args[0]()
        window.backend.apply.assert_called_once_with(
            42, "DP-1",
            theme_mode="on_apply",
            performance_profile="auto",
            fit_mode="cover",
            apply_targets=("desktop", "screensaver"),
        )

        # Pause / Resume / Restart / Stop
        for action in ("pause", "resume", "restart", "stop"):
            EngineWindow._action_clicked(window, None, action)
            window._dispatch.call_args.args[0]()
            window.backend.playback.assert_called_with(action, "DP-1", None)

        # Volume clamped to [0, 100]
        EngineWindow._scale_changed(window, None, None, 120.4, "volume")
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_with("volume", "DP-1", 100)

        # Saturation clamped to [-100, 100]
        EngineWindow._color_changed(window, None, None, -150.0)
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_with("color", "DP-1", {"name": "GUI", "saturation": -100})

        # Mute & Loop switches
        switch = Mock(get_active=Mock(return_value=False))
        EngineWindow._switch_changed(window, switch, None, "mute")
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_with("mute", "DP-1", False)

        # Performance profile
        EngineWindow._profile_changed(window, Mock(get_selected=Mock(return_value=3)), None)
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_with("profile", "DP-1", "performance")

        # Favorite button updates label and dispatches
        fav_btn = Mock(get_active=Mock(return_value=True))
        EngineWindow._favorite_changed(window, fav_btn)
        fav_btn.set_label.assert_called_once_with("★ Favori")
        window._dispatch.call_args.args[0]()
        window.backend.set_favorite.assert_called_once_with(42, True)

        # Save playback settings
        EngineWindow._save_playback_settings(window, None)
        window._dispatch.call_args.args[0]()
        window.backend.playback.assert_called_with(
            "save",
            "DP-1",
            {
                "volume": 35,
                "muted": False,
                "speed": 1.0,
                "loop": True,
                "performance_profile": "auto",
            },
        )

    def test_category_pages_query_matching_media_kinds(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))

        window = SimpleNamespace(
            backend=Mock(),
            type_flows={"live": object(), "images": object(), "scenes": object()},
        )
        window.backend.search.return_value = ["item"]
        for page_name, expected_kind in (("live", "video"), ("images", "image"), ("scenes", "scene")):
            page, items = EngineWindow._load_library_data(window, False, "", "all", page_name)
            self.assertEqual(page, page_name)
            self.assertEqual(items, ["item"])
            window.backend.search.assert_called_with("", kind=expected_kind)
