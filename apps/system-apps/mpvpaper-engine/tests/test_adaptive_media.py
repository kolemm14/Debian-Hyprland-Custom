import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]))
from mpvpaper_engine.adaptive_media import Compatibility, assess_media  # noqa: E402
from mpvpaper_engine.metadata import MediaMetadata  # noqa: E402
from mpvpaper_engine.models import MediaType, PerformanceMode  # noqa: E402
from mpvpaper_engine.profiles import HardwareContext  # noqa: E402


class AdaptiveMediaTests(unittest.TestCase):
    def setUp(self):
        self.modest = HardwareContext(2, 4, 1920 * 1080, gpu_class="unknown",
                                     display_info_known=False)

    def media(self, **values):
        defaults = dict(media_type=MediaType.VIDEO, duration=10, width=1280,
                        height=720, fps=30, video_codec="h264", audio_codec=None,
                        bitrate=1000000, stream_count=1, video_stream_present=True)
        defaults.update(values)
        return MediaMetadata(**defaults)

    def test_known_720p_h264_is_not_mislabeled_incompatible(self):
        plan = assess_media(self.media(), self.modest, "mpv", PerformanceMode.AUTO)
        self.assertEqual(plan.compatibility, Compatibility.COMPATIBLE)
        self.assertEqual(plan.effective_profile, PerformanceMode.ECO)

    def test_unknown_codec_is_uncertain_not_incompatible(self):
        plan = assess_media(self.media(video_codec=None), self.modest, "mpv", "auto")
        self.assertEqual(plan.compatibility, Compatibility.UNCERTAIN)
        self.assertTrue(plan.recommend_optimization)

    def test_manual_profile_is_preserved_for_demanding_media(self):
        plan = assess_media(self.media(width=3840, height=2160, video_codec="hevc"),
                            self.modest, "mpv", PerformanceMode.PERFORMANCE)
        self.assertEqual(plan.effective_profile, PerformanceMode.PERFORMANCE)
        self.assertEqual(plan.compatibility, Compatibility.DEMANDING)

    def test_absent_video_stream_is_invalid(self):
        plan = assess_media(self.media(video_stream_present=False), self.modest, "mpv", "auto")
        self.assertEqual(plan.compatibility, Compatibility.INVALID)


if __name__ == "__main__":
    unittest.main()
