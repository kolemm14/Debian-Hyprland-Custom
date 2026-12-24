from pathlib import Path
import random
import sys
import tempfile
import unittest

MODULE_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(MODULE_DIR))

from mpvpaper_engine.history import HistoryManager  # noqa: E402
from mpvpaper_engine.library import Library  # noqa: E402
from mpvpaper_engine.metadata import MediaMetadata  # noqa: E402
from mpvpaper_engine.models import (  # noqa: E402
    MediaType,
    PerformanceMode,
    PlaylistMode,
    RotationScope,
    TransitionType,
    VideoRepeatPolicy,
)
from mpvpaper_engine.paths import EnginePaths  # noqa: E402
from mpvpaper_engine.playlists import PlaylistManager, compute_video_repeats  # noqa: E402
from mpvpaper_engine.rotation import RotationManager  # noqa: E402
from mpvpaper_engine.service import EngineService  # noqa: E402
from mpvpaper_engine.transitions import (  # noqa: E402
    TransitionSpec,
    detect_transition_capabilities,
    resolve_transition,
    run_mpv_brightness_fade,
    swww_transition_args,
)


def _paths(root: Path) -> EnginePaths:
    return EnginePaths.from_environment({
        "HOME": str(root / "home"),
        "XDG_CONFIG_HOME": str(root / "config"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_RUNTIME_DIR": str(root / "runtime"),
    })


class VideoRepeatPolicyTests(unittest.TestCase):
    def test_auto_formula_examples(self):
        self.assertEqual(compute_video_repeats(5, VideoRepeatPolicy.AUTO), 30)
        self.assertEqual(compute_video_repeats(2, VideoRepeatPolicy.AUTO), 30)
        self.assertEqual(compute_video_repeats(10, VideoRepeatPolicy.AUTO), 15)
        self.assertEqual(compute_video_repeats(15, VideoRepeatPolicy.AUTO), 10)
        self.assertEqual(compute_video_repeats(20, VideoRepeatPolicy.AUTO), 8)
        self.assertEqual(compute_video_repeats(25, VideoRepeatPolicy.AUTO), 6)
        self.assertEqual(compute_video_repeats(30, VideoRepeatPolicy.AUTO), 5)
        self.assertEqual(compute_video_repeats(120, VideoRepeatPolicy.AUTO), 5)
        self.assertEqual(compute_video_repeats(None, VideoRepeatPolicy.AUTO), 5)

    def test_explicit_repeat_overrides(self):
        for policy, expected in (
            (VideoRepeatPolicy.ONCE, 1),
            (VideoRepeatPolicy.TWICE, 2),
            (VideoRepeatPolicy.THRICE, 3),
            (VideoRepeatPolicy.FIVE, 5),
        ):
            self.assertEqual(compute_video_repeats(5, policy), expected)


class TransitionTests(unittest.TestCase):
    def test_capabilities_report_honest_fallbacks(self):
        caps_no_swww = detect_transition_capabilities(has_mpv_ipc=True, which=lambda _x: None)
        self.assertTrue(caps_no_swww["transitions"]["fade"]["supported"])
        self.assertFalse(caps_no_swww["transitions"]["crossfade"]["supported"])
        self.assertEqual(caps_no_swww["transitions"]["crossfade"]["fallback"], "fade")

        caps_with_swww = detect_transition_capabilities(has_mpv_ipc=True, which=lambda x: "/usr/bin/swww" if x == "swww" else None)
        self.assertTrue(caps_with_swww["transitions"]["crossfade"]["supported"])
        self.assertTrue(caps_with_swww["transitions"]["slide"]["supported"])

    def test_resolve_transition_eco_and_fallback(self):
        eco = resolve_transition(
            TransitionSpec(TransitionType.FADE, 500, True),
            media_type=MediaType.VIDEO,
            performance_profile=PerformanceMode.ECO,
            has_mpv_ipc=True,
        )
        self.assertEqual(eco.applied, "none")
        self.assertTrue(eco.used_fallback)
        self.assertEqual(eco.reason, "eco_profile")

        cross_video = resolve_transition(
            TransitionSpec(TransitionType.CROSSFADE, 600, True),
            media_type=MediaType.VIDEO,
            has_mpv_ipc=True,
            which=lambda _x: "/usr/bin/swww",
        )
        self.assertEqual(cross_video.applied, "fade")
        self.assertTrue(cross_video.used_fallback)

    def test_mpv_brightness_fade_restores_on_error(self):
        values = []

        class FailingMpv:
            def set_property(self, name, value):
                values.append(value)
                if len(values) == 3:
                    raise RuntimeError("ipc dropped")

        loaded = []
        ok = run_mpv_brightness_fade(
            FailingMpv(), lambda: loaded.append(True), 200, base_brightness=5.0, sleep=lambda _t: None
        )
        self.assertFalse(ok)
        self.assertEqual(loaded, [True])
        self.assertEqual(values[-1], 5.0)

    def test_swww_transition_args(self):
        self.assertEqual(swww_transition_args(TransitionType.SLIDE, 750), ["--transition-type", "left", "--transition-duration", "0.75"])


class RotationEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths = _paths(self.root)
        self.now = 1000.0

        def fake_probe(path: Path) -> MediaMetadata:
            is_img = path.suffix == ".png"
            return MediaMetadata(
                media_type=MediaType.IMAGE if is_img else MediaType.VIDEO,
                duration=None if is_img else 15.0,
                width=1920,
                height=1080,
                fps=None if is_img else 30.0,
                video_codec="png" if is_img else "h264",
                audio_codec=None,
                bitrate=1000,
            )

        self.library = Library(self.paths, probe=fake_probe)
        self.playlists = PlaylistManager(self.library, rng=random.Random(42))
        self.history = HistoryManager(self.library)
        self.applied: list[tuple[str, int, str]] = []

        self.img1 = self._add("a.png")
        self.vid1 = self._add("b.mp4")
        self.img2 = self._add("c.png")

        self.rotation = RotationManager(
            self.playlists,
            self.history,
            apply_wallpaper=lambda out, wp, trans: self.applied.append((out, wp.id, trans.transition_type.value)) or {"applied": trans.transition_type.value},
            monotonic=lambda: self.now,
        )

    def _add(self, name: str):
        p = self.root / name
        p.write_bytes(f"media-{name}".encode())
        return self.library.import_file(p)

    def tearDown(self):
        self.rotation.shutdown()
        self.tmp.cleanup()

    def test_mixed_playlist_image_deadline_and_video_repeats(self):
        pl = self.playlists.create(
            "Mixed",
            mode=PlaylistMode.SEQUENTIAL,
            image_duration_seconds=120,
            video_repeat_policy=VideoRepeatPolicy.AUTO,
            transition_type=TransitionType.FADE,
        )
        self.playlists.add_many(pl.id, [self.img1.id, self.vid1.id, self.img2.id])

        st = self.rotation.start_playlist("DP-1", pl.id, start_worker=False)
        self.assertEqual(st["current_wallpaper_id"], self.img1.id)
        self.assertEqual(st["remaining_seconds"], 120)

        # Pause preserves remaining time.
        self.now += 40
        paused = self.rotation.pause("DP-1")
        self.assertEqual(paused["state"], "paused")
        self.assertAlmostEqual(paused["remaining_seconds"], 80)

        self.now += 500
        self.assertEqual(self.rotation.tick(), [])

        self.rotation.resume("DP-1")
        self.now += 79
        self.assertEqual(self.rotation.tick(), [])
        self.now += 2
        self.assertEqual(self.rotation.tick(), ["DP-1"])

        # Now on vid1 (15s -> 10 auto repeats). Image timer must NOT interrupt it.
        st_vid = self.rotation.status("DP-1")
        self.assertEqual(st_vid["current_wallpaper_id"], self.vid1.id)
        self.assertEqual(st_vid["target_repeats"], 10)
        self.assertIsNone(st_vid["remaining_seconds"])

        for _ in range(9):
            st_mid = self.rotation.on_media_finished("DP-1", reason="eof")
            self.assertEqual(st_mid["current_wallpaper_id"], self.vid1.id)

        st_after = self.rotation.on_media_finished("DP-1", reason="eof")
        self.assertEqual(st_after["current_wallpaper_id"], self.img2.id)

    def test_prev_item_uses_history_stack(self):
        pl = self.playlists.create("Order", mode=PlaylistMode.SEQUENTIAL)
        self.playlists.add_many(pl.id, [self.img1.id, self.vid1.id, self.img2.id])
        self.rotation.start_playlist("DP-1", pl.id, start_worker=False)
        self.rotation.next_item("DP-1")
        self.assertEqual(self.rotation.status("DP-1")["current_wallpaper_id"], self.vid1.id)
        prev = self.rotation.prev_item("DP-1")
        self.assertEqual(prev["current_wallpaper_id"], self.img1.id)

    def test_global_rotation_scopes(self):
        self.library.set_favorite(self.img2.id, True)
        st = self.rotation.start_global(
            "HDMI-A-1", RotationScope.FAVORITES, mode=PlaylistMode.SHUFFLE, start_worker=False
        )
        self.assertEqual(st["current_wallpaper_id"], self.img2.id)

        st_vid = self.rotation.start_global(
            "HDMI-A-1", RotationScope.ALL_VIDEOS, mode=PlaylistMode.SEQUENTIAL, start_worker=False
        )
        self.assertEqual(st_vid["current_wallpaper_id"], self.vid1.id)

    def test_playlist_delete_keeps_original_files(self):
        pl = self.playlists.create("Disposable")
        self.playlists.add(pl.id, self.img1.id)
        self.playlists.delete(pl.id)
        self.assertTrue(self.img1.path.is_file())
        self.assertIsNotNone(self.library.get(self.img1.id))

    def test_custom_image_duration_and_move_item(self):
        pl = self.playlists.create("Custom", image_duration_seconds=45)
        self.assertEqual(pl.image_duration_seconds, 45)
        self.playlists.add_many(pl.id, [self.img1.id, self.vid1.id, self.img2.id])
        new_order = self.playlists.move_item(pl.id, self.img2.id, 0)
        self.assertEqual(new_order, [self.img2.id, self.img1.id, self.vid1.id])

    def test_service_exposes_playlist_rotation_and_transition_methods(self):
        svc = EngineService(paths=self.paths)
        methods = svc._methods()
        for name in (
            "playlists.create", "playlists.update", "playlists.rename",
            "playlists.add_many", "playlists.remove", "playlists.reorder", "playlists.move_item",
            "rotation.start_playlist", "rotation.start_global",
            "rotation.pause", "rotation.resume", "rotation.stop",
            "rotation.next", "rotation.prev", "rotation.status", "rotation.status_all",
            "transitions.capabilities",
            "library.recover", "library.recovery_candidates", "library.apply_recovery",
        ):
            self.assertIn(name, methods)
        caps = svc._transitions_capabilities({})
        self.assertIn("transitions", caps)


if __name__ == "__main__":
    unittest.main()
