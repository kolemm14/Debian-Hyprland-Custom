"""Exercise async Steam wait callbacks without opening Steam or real windows."""
import sys
from pathlib import Path
from types import SimpleNamespace, MethodType
import unittest
from unittest import mock
sys.path.insert(0, str(Path(__file__).parents[1]))


class SteamWaitTests(unittest.TestCase):
    def setUp(self):
        try:
            from mpvpaper_engine.gui import EngineWindow, GLib
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        self.glib = GLib
        self.window = SimpleNamespace(
            _steam_wait_token=None, _steam_wait_timer=0,
            steam_cancel_button=mock.Mock(), browser_firefox_retry=mock.Mock(),
            browser_status=mock.Mock(), tasks=mock.Mock(), backend=mock.Mock(),
            reload=mock.Mock(), select=mock.Mock())
        for name in ('_watch_steam_local', '_cancel_steam_wait'):
            setattr(self.window, name, MethodType(getattr(EngineWindow, name), self.window))
        self.addCleanup(lambda: self.window._cancel_steam_wait(silent=True))

    def test_complete_project_is_selected_without_apply(self):
        self.window._watch_steam_local('123')
        operation, success, failure = self.window.tasks.run.call_args.args
        item = SimpleNamespace(title='Scene', media_type=SimpleNamespace(value='scene'))
        self.window.backend.import_steam_local.return_value = item
        success(operation())
        self.window.select.assert_called_once_with(item)
        self.window.reload.assert_called_once_with(scan=False)
        self.assertIsNone(self.window._steam_wait_token)
        self.assertIn('linux-wallpaperengine', self.window.browser_status.set_text.call_args.args[0])

    def test_cancel_ignores_inflight_completion(self):
        self.window._watch_steam_local('123')
        success = self.window.tasks.run.call_args.args[1]
        self.window._cancel_steam_wait()
        success(SimpleNamespace(title='late'))
        self.window.select.assert_not_called()
        self.window.reload.assert_not_called()

    def test_new_request_ignores_old_request(self):
        self.window._watch_steam_local('123')
        success = self.window.tasks.run.call_args.args[1]
        self.window._watch_steam_local('456')
        success(None)
        self.assertEqual(self.window._steam_wait_timer, 0)
        self.window.select.assert_not_called()

    def test_pending_check_schedules_only_one_timer(self):
        self.window._watch_steam_local('123')
        self.window.tasks.run.call_args.args[1](None)
        self.assertGreater(self.window._steam_wait_timer, 0)
        self.window._cancel_steam_wait()
        self.assertEqual(self.window._steam_wait_timer, 0)

    def test_timeout_stops_watching(self):
        with mock.patch.object(self.glib, 'get_monotonic_time', side_effect=[0, 301_000_000]):
            self.window._watch_steam_local('123')
            self.window.tasks.run.call_args.args[1](None)
        self.assertIsNone(self.window._steam_wait_token)
        self.assertEqual(self.window._steam_wait_timer, 0)


class BrowserChallengeTests(unittest.TestCase):
    def setUp(self):
        try:
            from mpvpaper_engine.gui import EngineWindow, _load_webkit
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        try:
            self.webkit = _load_webkit()
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))
        import mpvpaper_engine.gui as gui
        gui.WebKit = self.webkit
        self.addCleanup(setattr, gui, "WebKit", None)
        self.window = SimpleNamespace(
            _is_cloudflare_challenge=EngineWindow._is_cloudflare_challenge,
            _is_youtube_uri=EngineWindow._is_youtube_uri,
            browser_import_button=mock.Mock(),
            browser_firefox_retry=mock.Mock(),
            download_button=mock.Mock(),
            browser_status=mock.Mock(),
        )
        self.window._browser_load_changed = MethodType(
            EngineWindow._browser_load_changed, self.window
        )
        self.window._browser_uri_changed = MethodType(
            EngineWindow._browser_uri_changed, self.window
        )

    def test_cloudflare_page_offers_file_import_instead_of_page_download(self):
        webview = SimpleNamespace(
            get_uri=lambda: "https://fr.wallpaper.mob.org/pc/",
            get_title=lambda: "Performing security verification",
        )

        self.window._browser_load_changed(
            webview, self.webkit.LoadEvent.FINISHED
        )

        self.window.browser_import_button.set_visible.assert_called_once_with(True)
        self.window.browser_firefox_retry.set_visible.assert_called_once_with(False)
        self.window.download_button.set_sensitive.assert_called_once_with(False)
        status = self.window.browser_status.set_text.call_args.args[0].casefold()
        self.assertTrue("cookies ne sont pas partagés" in status or "cookies are not shared" in status)

    def test_youtube_download_action_no_longer_requests_rights(self):
        webview = SimpleNamespace(
            get_uri=lambda: "https://www.youtube.com/watch?v=jpjmIVt5KI4",
            get_title=lambda: "Wallpaper video",
        )

        self.window._browser_load_changed(
            webview, self.webkit.LoadEvent.FINISHED
        )

        self.window.download_button.set_sensitive.assert_called_once_with(True)
        self.window.browser_import_button.set_visible.assert_called_once_with(False)
        status = self.window.browser_status.set_text.call_args.args[0]
        self.assertNotIn("droits", status.casefold())
        self.assertNotIn("droits", status.casefold())

    def test_youtube_challenge_does_not_offer_unconfirmed_browser_import(self):
        webview = SimpleNamespace(
            get_uri=lambda: "https://www.youtube.com/watch?v=jpjmIVt5KI4",
            get_title=lambda: "Just a moment",
        )
        self.window._browser_load_changed(webview, self.webkit.LoadEvent.FINISHED)
        self.window.browser_import_button.set_visible.assert_called_once_with(False)

    def test_download_page_accepts_youtube_and_direct_https_urls(self):
        from mpvpaper_engine.gui import EngineWindow
        self.assertTrue(EngineWindow._valid_download_url("https://youtu.be/jpjmIVt5KI4"))
        self.assertTrue(EngineWindow._valid_download_url("https://cdn.example/video.mp4"))
        self.assertFalse(EngineWindow._valid_download_url("file:///tmp/video.mp4"))

    def test_youtube_tooltip_uses_download_by_url_without_rights_confirmation(self):
        self.window.discover_web = SimpleNamespace(
            get_uri=lambda: "https://www.youtube.com/watch?v=jpjmIVt5KI4"
        )
        self.window.discover_address = mock.Mock()
        self.window.discover_source_picker = mock.Mock()
        self.window.discover_source_picker.get_selected.return_value = 0
        self.window.steam_open_button = mock.Mock()
        self.window._syncing_source_picker = False

        self.window._browser_uri_changed(self.window.discover_web, None)

        self.window.download_button.set_sensitive.assert_called_once_with(True)
        self.window.download_button.set_tooltip_text.assert_called_once_with(
            "Télécharger cette vidéo avec yt-dlp"
        )


class BrowserDependencyTests(unittest.TestCase):
    def test_missing_optional_webkit_does_not_prevent_browserless_app_use(self):
        import mpvpaper_engine.gui as gui

        window = SimpleNamespace(
            _browser_initialized=False,
            _browser_placeholder_status=mock.Mock(),
        )
        with mock.patch.object(gui, "WebKit", None), mock.patch.object(
            gui, "_load_webkit", side_effect=ValueError("typelib not found")
        ):
            gui.EngineWindow._initialize_browser(window)

        self.assertFalse(window._browser_initialized)
        self.assertIn(
            "WebKitGTK 6.0",
            window._browser_placeholder_status.set_text.call_args.args[0],
        )


class AttributionDisplayTests(unittest.TestCase):
    def test_missing_attribution_is_displayed_as_unknown_with_source(self):
        from datetime import datetime, timezone
        from mpvpaper_engine.gui import _attribution_details

        item = SimpleNamespace(
            creator=None,
            like_count=None,
            license=None,
            source="discovery",
            source_url="https://wall.example/page",
            date_added=datetime(2026, 12, 8, tzinfo=timezone.utc),
        )

        details = _attribution_details(item)

        self.assertIn("Créateur : Inconnu", details)
        self.assertIn("J’aime à l’import : Inconnu", details)
        self.assertIn("Source : https://wall.example/page", details)

    def test_deleting_selected_item_clears_its_attribution(self):
        import mpvpaper_engine.gui as gui

        window = SimpleNamespace(
            selected=SimpleNamespace(id=4),
            delete_button=mock.Mock(),
            selected_label=mock.Mock(),
            preview=mock.Mock(),
            media_details=mock.Mock(),
            attribution_details=mock.Mock(),
            runtime_details=mock.Mock(),
        )

        gui.EngineWindow._deleted(window, 4)

        window.attribution_details.set_text.assert_called_once_with("")


class WallpaperFlowBatchTests(unittest.TestCase):
    def test_outdated_library_results_are_ignored(self):
        import mpvpaper_engine.gui as gui

        window = SimpleNamespace(
            _library_generation=2,
            pages=mock.Mock(),
            _fill_flow=mock.Mock(),
            library_flow=mock.Mock(),
            favorite_flow=mock.Mock(),
            type_flows={},
            library_count=mock.Mock(),
            _busy=mock.Mock(),
            _failed=mock.Mock(),
        )
        window.pages.get_visible_child_name.return_value = "library"

        self.assertFalse(
            gui.EngineWindow._library_loaded(window, 1, ("library", []))
        )
        self.assertFalse(
            gui.EngineWindow._library_failed(window, 1, RuntimeError("stale"))
        )
        window._fill_flow.assert_not_called()
        window._failed.assert_not_called()

    def test_large_flow_is_rendered_in_batches_and_old_batches_are_cancelled(self):
        import mpvpaper_engine.gui as gui

        class Flow:
            def __init__(self):
                self.children = []

            def get_first_child(self):
                return self.children[0] if self.children else None

            def remove(self, child):
                self.children.remove(child)

            def append(self, child):
                self.children.append(child)

        callbacks = []
        window = SimpleNamespace(
            _wallpaper_render_generation=0,
            select=mock.Mock(),
            apply_item=mock.Mock(),
            _context_menu=mock.Mock(),
        )
        flow = Flow()

        with mock.patch.object(
            gui, "WallpaperCard",
            side_effect=lambda item, *_args: SimpleNamespace(item=item),
        ), mock.patch.object(gui.GLib, "idle_add", side_effect=callbacks.append):
            gui.EngineWindow._fill_flow(window, flow, list(range(60)))
            full_render = callbacks[-1]
            self.assertTrue(full_render())
            self.assertEqual(len(flow.children), 24)
            self.assertTrue(full_render())
            self.assertEqual(len(flow.children), 48)
            self.assertFalse(full_render())
            self.assertEqual(len(flow.children), 60)

            gui.EngineWindow._fill_flow(window, flow, list(range(30)))
            old_batch = callbacks[-1]
            self.assertTrue(old_batch())
            self.assertEqual(len(flow.children), 24)

            gui.EngineWindow._fill_flow(window, flow, ["latest"])
            new_batch = callbacks[-1]
            self.assertFalse(old_batch())
            self.assertFalse(new_batch())

        self.assertEqual([child.item for child in flow.children], ["latest"])


class YouTubePageStateTests(unittest.TestCase):
    def test_changing_url_clears_previous_metadata_without_license_prompts(self):
        try:
            from mpvpaper_engine.gui import EngineWindow
        except (ImportError, ValueError) as error:
            self.skipTest(str(error))

        window = SimpleNamespace(
            _youtube_lookup_generation=4,
            youtube_info=SimpleNamespace(title="Old video"),
            youtube_url=mock.Mock(),
            youtube_title=mock.Mock(),
            youtube_channel=mock.Mock(),
            youtube_duration=mock.Mock(),
            youtube_thumbnail=mock.Mock(),
            youtube_add_button=mock.Mock(),
            download_in_progress=False,
        )
        window.youtube_url.get_text.return_value = ""
        window._valid_download_url = EngineWindow._valid_download_url
        window._youtube_update_actions = MethodType(
            EngineWindow._youtube_update_actions, window
        )

        EngineWindow._youtube_url_changed(window, mock.Mock())

        self.assertEqual(window._youtube_lookup_generation, 5)
        self.assertIsNone(window.youtube_info)
        window.youtube_thumbnail.set_paintable.assert_called_once_with(None)
        window.youtube_add_button.set_sensitive.assert_called_once_with(False)


if __name__ == '__main__':
    unittest.main()
