from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mpvpaper_engine.gui import sort_wallpapers
from mpvpaper_engine.task_manager import optimized_display_title, optimized_output_filename


class LibrarySortAndOptimizeTests(unittest.TestCase):
    def test_sort_recent_uses_date_added_with_mtime_fallback(self):
        items = [
            SimpleNamespace(title="Old", path=Path("/a/old.mp4"), date_added=datetime(2025, 1, 1, tzinfo=timezone.utc), mtime_ns=0, file_size=10),
            SimpleNamespace(title="New", path=Path("/a/new.mp4"), date_added=datetime(2026, 6, 1, tzinfo=timezone.utc), mtime_ns=0, file_size=10),
            SimpleNamespace(title="Fallback", path=Path("/a/fb.mp4"), date_added=None, mtime_ns=int(datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp() * 1e9), file_size=10),
        ]
        ordered = [item.title for item in sort_wallpapers(items, "recent")]
        self.assertEqual(ordered, ["New", "Fallback", "Old"])

    def test_sort_name_is_case_and_accent_insensitive(self):
        items = [
            SimpleNamespace(title="Zebra", path=Path("/a/z.mp4")),
            SimpleNamespace(title="Éclair", path=Path("/a/e1.mp4")),
            SimpleNamespace(title="apple", path=Path("/a/a.mp4")),
            SimpleNamespace(title="ebony", path=Path("/a/e2.mp4")),
        ]
        ordered = [item.title for item in sort_wallpapers(items, "name")]
        self.assertEqual(ordered, ["apple", "ebony", "Éclair", "Zebra"])

    def test_sort_size_orders_largest_first_and_missing_last(self):
        items = [
            SimpleNamespace(title="Unknown", path=Path("/a/u.mp4"), file_size=0),
            SimpleNamespace(title="Small", path=Path("/a/s.mp4"), file_size=500),
            SimpleNamespace(title="Huge", path=Path("/a/h.mp4"), file_size=9000),
            SimpleNamespace(title="NoneSize", path=Path("/a/n.mp4"), file_size=None),
        ]
        ordered = [item.title for item in sort_wallpapers(items, "size")]
        self.assertEqual(ordered[:2], ["Huge", "Small"])
        self.assertEqual(set(ordered[2:]), {"Unknown", "NoneSize"})

    def test_optimized_filename_and_title_derive_from_original(self):
        source = Path("/videos/Autumn Clouds: 4K!.mkv")
        filename = optimized_output_filename(source, "1080p", "h264", "abcdef1234567890", "mp4")
        self.assertTrue(filename.startswith("Autumn Clouds_ 4K"))
        self.assertIn("-1080p-H264-abcdef12.mp4", filename)
        self.assertEqual(
            optimized_display_title(source, "1080p", "h264"),
            "Autumn Clouds: 4K! (1080p H264)",
        )


if __name__ == "__main__":
    unittest.main()
