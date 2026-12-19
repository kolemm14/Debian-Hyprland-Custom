import sys
from pathlib import Path
import unittest
from unittest import mock
import json


sys.path.insert(0, str(Path(__file__).parents[1]))
from mpvpaper_engine.youtube_provider import (  # noqa: E402
    YouTubeProvider,
    is_youtube_url,
    youtube_video_id,
)


class YouTubeProviderTests(unittest.TestCase):
    @mock.patch("mpvpaper_engine.youtube_provider._fetch_thumbnail", return_value=(b"thumb", None))
    @mock.patch("mpvpaper_engine.youtube_provider.javascript_runtime", return_value=("deno", "/app/bin/deno"))
    @mock.patch("mpvpaper_engine.youtube_provider._private_package_version", return_value="1.0")
    @mock.patch("mpvpaper_engine.youtube_provider.ytdlp_command_prefix", return_value=["/app/.venv/bin/python", "-m", "yt_dlp"])
    @mock.patch("mpvpaper_engine.youtube_provider.subprocess.run")
    def test_analyzes_youtube_video_with_private_ytdlp_and_single_video_mode(
        self, run, _prefix, _ejs, _runtime, _thumbnail,
    ):
        run.return_value = mock.Mock(
            returncode=0,
            stdout=json.dumps({
                "title": "Wallpaper", "uploader": "Creator", "duration": 65,
                "thumbnail": "https://img.example/thumb.jpg",
                "webpage_url": "https://www.youtube.com/watch?v=jpjmIVt5KI4",
                "extractor_key": "Youtube",
            }),
            stderr="",
        )
        info = YouTubeProvider().fetch("https://youtu.be/jpjmIVt5KI4?list=playlist")
        command = run.call_args.args[0]
        self.assertIn("--no-playlist", command)
        self.assertEqual(command[-1], "https://www.youtube.com/watch?v=jpjmIVt5KI4")
        self.assertEqual(info.channel, "Creator")
        self.assertEqual(info.duration_seconds, 65)
        self.assertEqual(info.thumbnail_data, b"thumb")
        self.assertEqual(info.provider, "Youtube")

    @mock.patch("mpvpaper_engine.youtube_provider._fetch_thumbnail", return_value=(None, None))
    @mock.patch("mpvpaper_engine.youtube_provider.javascript_runtime", return_value=("node", "/usr/bin/node"))
    @mock.patch("mpvpaper_engine.youtube_provider._private_package_version", return_value="1.0")
    @mock.patch("mpvpaper_engine.youtube_provider.ytdlp_command_prefix", return_value=["/app/.venv/bin/python", "-m", "yt_dlp"])
    @mock.patch("mpvpaper_engine.youtube_provider.subprocess.run")
    def test_analyzes_other_yt_dlp_provider(self, run, *_mocks):
        run.return_value = mock.Mock(
            returncode=0,
            stdout=json.dumps({
                "title": "Creator clip", "channel": "Creator", "duration": 90,
                "extractor_key": "TikTok", "webpage_url": "https://www.tiktok.com/video/1",
            }),
            stderr="",
        )
        info = YouTubeProvider().fetch("https://www.tiktok.com/video/1")
        self.assertEqual(info.title, "Creator clip")
        self.assertEqual(info.channel, "Creator")
        self.assertEqual(info.duration_seconds, 90)
        self.assertEqual(info.provider, "TikTok")

    @mock.patch("mpvpaper_engine.youtube_provider.YouTubeProvider._fetch_ytdlp", side_effect=ValueError("metadata missing"))
    def test_direct_https_video_uses_filename_when_metadata_is_unavailable(self, _metadata):
        info = YouTubeProvider().fetch("https://cdn.example/videos/night.mp4")
        self.assertEqual(info.title, "night")
        self.assertEqual(info.provider, "cdn.example")
        self.assertIsNone(info.duration_seconds)

    def test_recognizes_supported_video_url_shapes(self):
        self.assertEqual(
            youtube_video_id("https://www.youtube.com/watch?v=jpjmIVt5KI4&list=PLx"),
            "jpjmIVt5KI4",
        )
        self.assertEqual(
            youtube_video_id("https://youtu.be/jpjmIVt5KI4?t=20"),
            "jpjmIVt5KI4",
        )
        self.assertEqual(
            youtube_video_id("https://youtube.com/shorts/jpjmIVt5KI4"),
            "jpjmIVt5KI4",
        )

    def test_rejects_non_youtube_and_malformed_urls(self):
        self.assertFalse(is_youtube_url("https://youtube.com.example/video"))
        self.assertTrue(is_youtube_url("https://m.youtube.com./watch?v=jpjmIVt5KI4"))
        self.assertIsNone(youtube_video_id("https://example.com/watch?v=jpjmIVt5KI4"))
        self.assertIsNone(youtube_video_id("https://youtube.com/watch?v=short"))

    def test_fetch_uses_official_oembed_and_reports_unavailable_duration(self):
        class Response:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return self.payload

        oembed = Response(
            b'{"title":"Wallpaper","author_name":"Creator",'
            b'"author_url":"https://www.youtube.com/@creator",'
            b'"thumbnail_url":"https://i.ytimg.com/vi/jpjmIVt5KI4/hqdefault.jpg"}'
        )
        thumbnail = Response(b"thumbnail")
        with mock.patch(
            "mpvpaper_engine.youtube_provider.urlopen",
            side_effect=[oembed, thumbnail],
        ) as open_url:
            info = YouTubeProvider().fetch(
                "https://youtu.be/jpjmIVt5KI4"
            )

        self.assertEqual(info.url, "https://www.youtube.com/watch?v=jpjmIVt5KI4")
        self.assertEqual(info.title, "Wallpaper")
        self.assertEqual(info.channel, "Creator")
        self.assertEqual(info.thumbnail_data, b"thumbnail")
        self.assertIsNone(info.duration_seconds)
        self.assertIn("/oembed?", open_url.call_args_list[0].args[0].full_url)

    def test_rejects_untrusted_thumbnail_host_without_fetching_it(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'{"title":"Wallpaper","thumbnail_url":"https://evil.example/x.jpg"}'

        with mock.patch(
            "mpvpaper_engine.youtube_provider.urlopen", return_value=Response()
        ) as open_url:
            info = YouTubeProvider().fetch(
                "https://www.youtube.com/watch?v=jpjmIVt5KI4"
            )

        self.assertIsNone(info.thumbnail_data)
        self.assertIn("refusée", info.thumbnail_error)
        open_url.assert_called_once()


if __name__ == "__main__":
    unittest.main()
