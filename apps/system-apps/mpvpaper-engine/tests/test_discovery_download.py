import io
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock


MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))
from mpvpaper_engine.discovery_download import DownloadCancelled, DiscoveryDownloader  # noqa: E402


class DiscoveryDownloadTests(unittest.TestCase):
    def test_wallpapercave_wallpaper_page_resolves_og_image_and_preload(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'''<html><head>
                  <meta property="og:image" content="https://wallpapercave.com/wp/wp11941670.jpg">
                  <link rel="preload" as="image" href="/wp/wp11941670.jpg">
                </head><body><img src="/w200/wp7310062.png"></body></html>'''

        downloader = DiscoveryDownloader(Path("/tmp/mpvpaper-discovery-test"))
        with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=Response()):
            media_uri = downloader._page_media("https://wallpapercave.com/w/wp11941670", 1080)
        self.assertEqual(media_uri, "https://wallpapercave.com/wp/wp11941670.jpg")

    def test_page_metadata_reads_creator_and_like_count(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'''<html><head>
                  <meta name="author" content="Wallpaper Artist">
                  <meta property="og:like_count" content="1,234">
                  <meta property="og:image" content="/wp/wallpaper.jpg">
                </head></html>'''

        downloader = DiscoveryDownloader(Path("/tmp/mpvpaper-discovery-test"))
        with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=Response()):
            media_uri, creator, like_count = downloader._resolve_page(
                "https://wall.example/page", 1080
            )

        self.assertEqual(media_uri, "https://wall.example/wp/wallpaper.jpg")
        self.assertEqual(creator, "Wallpaper Artist")
        self.assertEqual(like_count, 1234)

    def test_missing_optional_html_attributes_do_not_break_page_parsing(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'''<html><head>
                  <script type></script>
                  <link rel href>
                  <meta property="og:image" content="/wallpaper.jpg">
                </head></html>'''

        downloader = DiscoveryDownloader(Path("/tmp/mpvpaper-discovery-test"))
        with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=Response()):
            media_uri, creator, like_count = downloader._resolve_page(
                "https://wall.example/page", 1080
            )

        self.assertEqual(media_uri, "https://wall.example/wallpaper.jpg")
        self.assertIsNone(creator)
        self.assertIsNone(like_count)

    def test_jsonld_like_counter_is_read_from_interaction_statistic(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _limit):
                return b'''<script type="application/ld+json">
                  {"@type":"VideoObject","author":{"name":"Video Artist"},
                   "interactionStatistic":{"@type":"InteractionCounter",
                   "interactionType":{"@type":"LikeAction"},
                   "userInteractionCount":27}}
                </script>'''

        downloader = DiscoveryDownloader(Path("/tmp/mpvpaper-discovery-test"))
        with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=Response()):
            _uri, creator, like_count = downloader._resolve_page(
                "https://wall.example/video", 1080
            )

        self.assertEqual(creator, "Video Artist")
        self.assertEqual(like_count, 27)

    def test_direct_download_cancellation_removes_partial_file(self):
        class Response:
            headers = {"Content-Length": "8"}

            def __init__(self):
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.close()

            def read(self, _size):
                return b"payload!"

            def close(self):
                self.closed = True

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            response = Response()
            event = threading.Event()
            cancel_callback = []
            downloader = DiscoveryDownloader(root)
            with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=response):
                with self.assertRaises(DownloadCancelled):
                    downloader._direct(
                        "https://example.test/wallpaper.jpg", "wallpaper", ".jpg",
                        cancel_event=event,
                        progress_callback=lambda _downloaded, _total: event.set(),
                        cancel_callback=cancel_callback.append,
                    )
            self.assertTrue(response.closed)
            self.assertEqual(cancel_callback, [response.close])
            self.assertEqual(list(root.iterdir()), [])

    def test_direct_media_download_resumes_when_server_returns_range(self):
        class Response:
            status = 206
            headers = {"Content-Length": "4", "Content-Range": "bytes 4-7/8"}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self, _size):
                if hasattr(self, "read_once"):
                    return b""
                self.read_once = True
                return b"tail"

            def close(self):
                pass

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            partial = root / ".wallpaper.mp4.part"
            partial.write_bytes(b"head")
            downloader = DiscoveryDownloader(root)
            with mock.patch(
                "mpvpaper_engine.discovery_download.urlopen",
                return_value=Response(),
            ) as open_url:
                result = downloader._direct(
                    "https://creator.example/wallpaper.mp4",
                    "wallpaper", ".mp4", root, resume_download=True,
                )
                downloaded = result.read_bytes()
                range_header = open_url.call_args.args[0].get_header("Range")
                partial_exists = partial.exists()

        self.assertEqual(downloaded, b"headtail")
        self.assertEqual(range_header, "bytes=4-")
        self.assertFalse(partial_exists)

    def test_resume_416_restarts_cleanly_when_partial_is_not_complete(self):
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            partial = root / ".wallpaper.mp4.part"
            partial.write_bytes(b"partial")
            downloader = DiscoveryDownloader(root)
            error = HTTPError(
                "https://creator.example/wallpaper.mp4",
                416,
                "Range Not Satisfiable",
                {"Content-Range": "bytes */4"},
                None,
            )
            with mock.patch(
                "mpvpaper_engine.discovery_download.urlopen",
                side_effect=error,
            ):
                with self.assertRaisesRegex(ValueError, "repartira de zéro"):
                    downloader._direct(
                        "https://creator.example/wallpaper.mp4",
                        "wallpaper", ".mp4", root, resume_download=True,
                    )

            self.assertFalse(partial.exists())

    def test_resume_416_accepts_partial_only_when_server_confirms_full_size(self):
        from urllib.error import HTTPError

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            partial = root / ".wallpaper.mp4.part"
            partial.write_bytes(b"complete")
            downloader = DiscoveryDownloader(root)
            error = HTTPError(
                "https://creator.example/wallpaper.mp4",
                416,
                "Range Not Satisfiable",
                {"Content-Range": "bytes */8"},
                None,
            )
            with mock.patch(
                "mpvpaper_engine.discovery_download.urlopen",
                side_effect=error,
            ):
                result = downloader._direct(
                    "https://creator.example/wallpaper.mp4",
                    "wallpaper", ".mp4", root, resume_download=True,
                )

            self.assertEqual(result.read_bytes(), b"complete")
            self.assertFalse(partial.exists())

    def test_direct_video_download_applies_selected_height(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "wallpaper.mp4"
            video.write_bytes(b"source")
            downloader = DiscoveryDownloader(root)
            with mock.patch.object(downloader, "profile", return_value=object()), \
                    mock.patch.object(downloader, "_direct", return_value=video), \
                    mock.patch("mpvpaper_engine.discovery_download.adapt_video_to_height",
                               return_value=video) as adapt, \
                    mock.patch("mpvpaper_engine.discovery_download.media_dimensions",
                               return_value=(640, 360)):
                result = downloader.download("https://example.test/wallpaper.mp4", "wallpaper", 360)
            adapt.assert_called_once_with(video, 360)
            self.assertEqual(result.path, video)
            self.assertIn("360p", result.message)

    def test_direct_download_returns_available_attribution(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "wallpaper.mp4"
            video.write_bytes(b"video")
            downloader = DiscoveryDownloader(Path(directory))
            with mock.patch.object(downloader, "profile", return_value=object()), \
                    mock.patch("mpvpaper_engine.discovery_download.requested_height",
                               return_value=360), \
                    mock.patch.object(
                        downloader, "_resolve_page",
                        return_value=(
                            "https://cdn.example/wallpaper.mp4", "Video Artist", 27
                        ),
                    ), \
                    mock.patch.object(downloader, "_direct", return_value=video), \
                    mock.patch("mpvpaper_engine.discovery_download.adapt_video_to_height",
                               return_value=video), \
                    mock.patch("mpvpaper_engine.discovery_download.media_dimensions",
                               return_value=(640, 360)):
                outcome = downloader.download(
                    "https://wall.example/page", "wallpaper", 360
                )

        self.assertEqual(outcome.path, video)
        self.assertEqual(outcome.creator, "Video Artist")
        self.assertEqual(outcome.like_count, 27)

    def test_direct_download_fails_instead_of_claiming_unverified_quality(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "wallpaper.mp4"
            video.write_bytes(b"source")
            downloader = DiscoveryDownloader(root)
            with mock.patch.object(downloader, "profile", return_value=object()), \
                    mock.patch.object(downloader, "_direct", return_value=video), \
                    mock.patch("mpvpaper_engine.discovery_download.adapt_video_to_height",
                               return_value=video), \
                    mock.patch("mpvpaper_engine.discovery_download.media_dimensions",
                               return_value=(1920, 1080)):
                result = downloader.download("https://example.test/wallpaper.mp4", "wallpaper", 360)
            self.assertIsNone(result.path)
            self.assertEqual(result.source, "quality")

    def test_ytdlp_output_is_checked_against_requested_height(self):
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "video.mp4"
            video.write_bytes(b"over-height")
            downloader = DiscoveryDownloader(Path(directory))
            with mock.patch("mpvpaper_engine.discovery_download.youtube_download_command",
                            return_value=["yt-dlp"]), \
                    mock.patch(
                        "mpvpaper_engine.discovery_download.subprocess.Popen",
                        return_value=mock.Mock(
                            stdout=io.StringIO(f"{video}\n"),
                            poll=mock.Mock(return_value=0),
                            wait=mock.Mock(return_value=0),
                        ),
                    ), \
                    mock.patch("mpvpaper_engine.discovery_download.media_dimensions",
                               return_value=(1920, 1080)):
                result = downloader._yt_dlp("https://media.example/video", "video", 720)
            self.assertIsNone(result.path)
            self.assertEqual(result.source, "quality")
            self.assertFalse(video.exists())

    def test_page_media_prefers_video_over_og_image_with_higher_resolution_token(self):
        html = (
            '<html><head>'
            '<meta property="og:image" content="https://cdn.example/preview-1080.jpg">'
            '</head><body>'
            '<video><source src="https://cdn.example/live.mp4"></video>'
            '</body></html>'
        ).encode("utf-8")
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = html
        with tempfile.TemporaryDirectory() as directory:
            downloader = DiscoveryDownloader(Path(directory))
            with mock.patch("mpvpaper_engine.discovery_download.urlopen", return_value=response):
                resolved = downloader._page_media("https://site.example/wall/1", 1080)
        self.assertEqual(resolved, "https://cdn.example/live.mp4")


if __name__ == "__main__":
    unittest.main()
