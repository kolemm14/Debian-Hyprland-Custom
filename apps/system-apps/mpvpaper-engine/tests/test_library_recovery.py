from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))

from mpvpaper_engine.history import HistoryManager  # noqa: E402
from mpvpaper_engine.library import Library, LibraryError  # noqa: E402
from mpvpaper_engine.metadata import MediaMetadata  # noqa: E402
from mpvpaper_engine.models import MediaType  # noqa: E402
from mpvpaper_engine.paths import EnginePaths  # noqa: E402
from mpvpaper_engine.playlists import PlaylistManager  # noqa: E402


def _paths(root: Path) -> EnginePaths:
    return EnginePaths.from_environment({
        "HOME": str(root / "home"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_RUNTIME_DIR": str(root / "runtime"),
    })


class LibraryRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths = _paths(self.root)
        self.lib_a = self.root / "lib_a"
        self.lib_b = self.root / "lib_b"
        self.lib_a.mkdir()
        self.lib_b.mkdir()
        self.trashed: list[str] = []

        def fake_probe(path: Path) -> MediaMetadata:
            is_img = path.suffix.casefold() in {".png", ".jpg", ".jpeg", ".webp"}
            return MediaMetadata(
                media_type=MediaType.IMAGE if is_img else MediaType.VIDEO,
                duration=None if is_img else 12.0,
                width=1920,
                height=1080,
                fps=None if is_img else 30.0,
                video_codec="png" if is_img else "h264",
                audio_codec=None,
                bitrate=1000,
            )

        def fake_trash(cmd, **kwargs):
            self.trashed.append(cmd[-1])
            Path(cmd[-1]).unlink()
            return subprocess.CompletedProcess(cmd, 0, "", "")

        self.library = Library(self.paths, probe=fake_probe, trash_runner=fake_trash)
        self.playlists = PlaylistManager(self.library)
        self.history = HistoryManager(self.library)

    def tearDown(self):
        self.tmp.cleanup()

    def test_renamed_file_in_same_dir_preserves_id_and_relations(self):
        original = self.lib_a / "sunset.mp4"
        original.write_bytes(b"unique-video-content-001")
        wp = self.library.import_file(original, source="discovery", creator="Alice", title="Sunset")
        self.library.set_favorite(wp.id, True)
        pl = self.playlists.create("Chill")
        self.playlists.add(pl.id, wp.id, weight=2.5)
        self.history.start(wp.id, "DP-1", "manual")

        renamed = self.lib_a / "sunset_renamed.mp4"
        original.rename(renamed)

        report = self.library.scan((self.lib_a,), auto_recover=True)
        self.assertEqual(report["recovered"], 1)

        after = self.library.get(wp.id)
        self.assertIsNotNone(after)
        self.assertEqual(after.id, wp.id)
        self.assertEqual(after.path, renamed.resolve())
        self.assertFalse(after.missing)
        self.assertTrue(after.favorite)
        self.assertEqual(after.creator, "Alice")
        self.assertEqual(after.title, "Sunset")
        self.assertGreaterEqual(after.usage_count, 1)
        self.assertEqual([i.id for i in self.playlists.items(pl.id)], [wp.id])
        self.assertEqual(len(self.history.list()), 1)

    def test_moved_and_renamed_across_library_roots(self):
        original = self.lib_a / "forest.png"
        original.write_bytes(b"forest-image-bytes-xyz-123")
        wp = self.library.import_file(original)
        self.library.set_favorite(wp.id, True)

        dest = self.lib_b / "nature" / "green_forest.png"
        dest.parent.mkdir(parents=True)
        shutil.move(str(original), str(dest))

        self.library.mark_missing(wp.id, True)
        result = self.library.recover_missing((self.lib_a, self.lib_b))
        self.assertEqual(len(result["recovered"]), 1)
        updated = self.library.get(wp.id)
        self.assertEqual(updated.path, dest.resolve())
        self.assertFalse(updated.missing)
        self.assertTrue(updated.favorite)

    def test_multiple_identical_candidates_are_ambiguous(self):
        original = self.lib_a / "dup.mp4"
        payload = b"identical-payload-for-ambiguity-test"
        original.write_bytes(payload)
        wp = self.library.import_file(original)
        original.unlink()
        self.library.mark_missing(wp.id, True)

        cand1 = self.lib_a / "copy_one.mp4"
        cand2 = self.lib_b / "copy_two.mp4"
        cand1.write_bytes(payload)
        cand2.write_bytes(payload)

        result = self.library.find_recovery_candidates(wp.id, (self.lib_a, self.lib_b))
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(len(result["candidates"]), 2)
        # Never auto-picked:
        self.assertTrue(self.library.get(wp.id).missing)

    def test_same_name_different_content_is_rejected(self):
        original = self.lib_a / "clip.mp4"
        original.write_bytes(b"original-content-111")
        wp = self.library.import_file(original)
        original.unlink()
        self.library.mark_missing(wp.id, True)

        replacement = self.lib_b / "clip.mp4"
        replacement.write_bytes(b"different-content-222-longer")

        result = self.library.find_recovery_candidates(wp.id, (self.lib_a, self.lib_b))
        self.assertEqual(result["status"], "not_found")
        self.assertEqual(result["candidates"], [])

    def test_unmounted_root_never_marks_entries_missing(self):
        original = self.lib_b / "external.mp4"
        original.write_bytes(b"external-drive-media")
        wp = self.library.import_file(original)

        unmounted = self.root / "disconnected_usb"
        # Rename lib_b away temporarily to simulate unmount.
        shutil.rmtree(self.lib_b)
        result = self.library.scan((self.lib_a, self.lib_b))
        self.assertIn(str(self.lib_b.resolve()), result["unavailable_roots"])
        self.assertFalse(self.library.get(wp.id).missing)
        self.assertEqual(self.library.classify_path_status(wp.id, (self.lib_b, unmounted)), "root_unavailable")

    def test_delete_to_trash_uses_recovered_canonical_path(self):
        original = self.lib_a / "old_name.mp4"
        original.write_bytes(b"trash-after-recovery-bytes")
        wp = self.library.import_file(original)
        new_path = self.lib_b / "new_name.mp4"
        shutil.move(str(original), str(new_path))

        self.library.mark_missing(wp.id, True)
        self.library.apply_recovery(wp.id, new_path)

        self.library.delete_to_trash(wp.id, library_roots=(self.lib_a, self.lib_b))
        self.assertEqual(self.trashed, [str(new_path.resolve())])
        self.assertTrue(self.library.get(wp.id).missing)
        self.assertFalse(new_path.exists())

    def test_delete_missing_unrecoverable_hides_from_library(self):
        original = self.lib_a / "ghost.mp4"
        original.write_bytes(b"already-gone")
        wp = self.library.import_file(original)
        original.unlink()

        self.library.delete_to_trash(wp.id, library_roots=(self.lib_a, self.lib_b))
        self.assertTrue(self.library.get(wp.id).missing)
        self.assertEqual([w.id for w in self.library.list()], [])
        self.assertEqual(self.trashed, [])

    def test_delete_moved_file_recovers_then_trashes(self):
        original = self.lib_a / "moved_before_delete.mp4"
        original.write_bytes(b"moved-then-deleted")
        wp = self.library.import_file(original)
        moved = self.lib_b / "moved_before_delete_renamed.mp4"
        shutil.move(str(original), str(moved))

        self.library.delete_to_trash(wp.id, library_roots=(self.lib_a, self.lib_b))
        self.assertEqual(self.trashed, [str(moved.resolve())])
        self.assertFalse(moved.exists())
        self.assertTrue(self.library.get(wp.id).missing)

    def test_delete_rejects_external_path_and_escaping_symlink(self):
        outside = self.root / "outside.mp4"
        outside.write_bytes(b"do-not-delete")
        link = self.lib_a / "escape.mp4"
        link.symlink_to(outside)
        wp = self.library.import_file(outside)
        with self.assertRaises(LibraryError):
            self.library.delete_to_trash(wp.id, library_roots=(self.lib_a,))
        self.assertTrue(outside.exists())

        # Symlink pointing outside managed root:
        with self.library._connection() as conn:
            conn.execute("UPDATE wallpapers SET path = ? WHERE id = ?", (str(link), wp.id))
        with self.assertRaises(LibraryError):
            self.library.delete_to_trash(wp.id, library_roots=(self.lib_a,))
        self.assertTrue(outside.exists())

    def test_apply_recovery_conflict_rolls_back_cleanly(self):
        p1 = self.lib_a / "one.mp4"
        p2 = self.lib_a / "two.mp4"
        p1.write_bytes(b"same-bytes-xyz")
        p2.write_bytes(b"same-bytes-xyz")
        w1 = self.library.import_file(p1)
        w2 = self.library.import_file(p2)
        p1.unlink()
        self.library.mark_missing(w1.id, True)

        with self.assertRaises(LibraryError):
            self.library.apply_recovery(w1.id, p2)
        # Original rows remain intact:
        self.assertEqual(self.library.get(w1.id).path, p1.resolve())
        self.assertEqual(self.library.get(w2.id).path, p2.resolve())

    def test_rename_wallpaper_updates_disk_and_preserves_relations(self):
        original = self.lib_a / "old_title.mp4"
        original.write_bytes(b"rename-me-video-bytes")
        wp = self.library.import_file(original)
        self.library.set_favorite(wp.id, True)
        pl = self.playlists.create("Favs")
        self.playlists.add(pl.id, wp.id)

        updated = self.library.rename_wallpaper(
            wp.id,
            "Mon Super Fond",
            rename_file=True,
            library_roots=(self.lib_a, self.lib_b),
        )
        self.assertEqual(updated.id, wp.id)
        self.assertEqual(updated.title, "Mon Super Fond")
        self.assertEqual(updated.path.name, "Mon Super Fond.mp4")
        self.assertTrue(updated.path.is_file())
        self.assertFalse(original.exists())
        self.assertTrue(updated.favorite)
        self.assertEqual([i.id for i in self.playlists.items(pl.id)], [wp.id])

        # Reject path separators or empty names
        with self.assertRaises(ValueError):
            self.library.rename_wallpaper(wp.id, "bad/name")
        with self.assertRaises(ValueError):
            self.library.rename_wallpaper(wp.id, "   ")


if __name__ == "__main__":
    unittest.main()
