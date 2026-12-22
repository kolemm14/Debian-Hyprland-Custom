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

    def test_choose_project_retains_dialog_and_stops_idle_callback(self):
        from unittest.mock import patch
        try:
            from mpvpaper_engine import gui
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))

        callbacks = {}
        fake_dialog = Mock()
        fake_dialog.connect.side_effect = lambda sig, fn: callbacks.setdefault(sig, fn)
        fake_file = Mock(get_path=Mock(return_value="/tmp/my-scene"))
        fake_dialog.get_file.return_value = fake_file

        window = SimpleNamespace(
            tasks=Mock(),
            backend=Mock(import_project=Mock(return_value=SimpleNamespace(id=7, title="My Scene"))),
            search=Mock(get_text=Mock(return_value="old")),
            media_filter=Mock(get_selected=Mock(return_value=2)),
            pages=Mock(get_visible_child_name=Mock(return_value="images")),
            reload=Mock(),
            select=Mock(),
            _busy=Mock(),
            _failed=Mock(),
            _import_local_path=lambda path: EngineWindow._import_local_path(window, path),
        )
        with patch.object(gui.Gtk, "FileChooserNative", return_value=fake_dialog):
            EngineWindow._choose_project(window, None)

        self.assertIs(window._project_chooser, fake_dialog)
        fake_dialog.show.assert_called_once()
        callbacks["response"](fake_dialog, gui.Gtk.ResponseType.ACCEPT)
        self.assertIsNone(window._project_chooser)
        fake_dialog.destroy.assert_called_once()

        work_fn, success_fn, _fail_fn = window.tasks.run.call_args.args
        imported_item = work_fn()
        window.backend.import_project.assert_called_once_with("/tmp/my-scene")
        # Must return False so GLib.idle_add never loops indefinitely.
        self.assertFalse(success_fn(imported_item))
        window.search.set_text.assert_called_once_with("")
        window.media_filter.set_selected.assert_called_once_with(0)
        window.pages.set_visible_child_name.assert_called_once_with("library")
        window.reload.assert_called_once_with(scan=False)
        window.select.assert_called_once_with(imported_item)

    def test_choose_media_retains_dialog_and_imports_image_file(self):
        from unittest.mock import patch
        try:
            from mpvpaper_engine import gui
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))

        callbacks = {}
        fake_dialog = Mock()
        fake_dialog.connect.side_effect = lambda sig, fn: callbacks.setdefault(sig, fn)
        fake_file = Mock(get_path=Mock(return_value="/tmp/wallpaper.png"))
        fake_dialog.get_file.return_value = fake_file

        window = SimpleNamespace(
            tasks=Mock(),
            backend=Mock(import_project=Mock(return_value=SimpleNamespace(id=11, title="wallpaper"))),
            search=Mock(get_text=Mock(return_value="")),
            media_filter=Mock(get_selected=Mock(return_value=0)),
            pages=Mock(get_visible_child_name=Mock(return_value="images")),
            reload=Mock(),
            select=Mock(),
            _busy=Mock(),
            _failed=Mock(),
            _import_local_path=lambda path: EngineWindow._import_local_path(window, path),
        )
        with patch.object(gui.Gtk, "FileChooserNative", return_value=fake_dialog) as chooser_cls:
            EngineWindow._choose_media(window, None)

        self.assertEqual(chooser_cls.call_args.kwargs["action"], gui.Gtk.FileChooserAction.OPEN)
        self.assertEqual(fake_dialog.add_filter.call_count, 2)
        self.assertIs(window._project_chooser, fake_dialog)
        fake_dialog.show.assert_called_once()
        callbacks["response"](fake_dialog, gui.Gtk.ResponseType.ACCEPT)
        self.assertIsNone(window._project_chooser)
        fake_dialog.destroy.assert_called_once()

        work_fn, success_fn, _fail_fn = window.tasks.run.call_args.args
        imported_item = work_fn()
        window.backend.import_project.assert_called_once_with("/tmp/wallpaper.png")
        self.assertFalse(success_fn(imported_item))
        window.pages.set_visible_child_name.assert_called_once_with("library")
        window.reload.assert_called_once_with(scan=False)
        window.select.assert_called_once_with(imported_item)
