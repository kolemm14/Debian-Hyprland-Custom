import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mpvpaper_download import (
    adapt_video_to_height,
    parse_ffmpeg_progress_line,
    parse_ytdlp_progress,
)


class DownloadProgressTests(unittest.TestCase):
    def test_parse_ytdlp_progress_handles_exact_estimate_missing_and_legacy(self):
        exact = parse_ytdlp_progress("524288\t1048576\t2097152\t262144.0\t2")
        self.assertEqual(exact, {
            "downloaded": 524288,
            "total": 1048576,
            "speed": 262144.0,
            "eta": 2.0,
        })
        est = parse_ytdlp_progress("100\tNA\t1000\tNA\tNA")
        self.assertEqual(est["total"], 1000)
        self.assertIsNone(est["speed"])
        self.assertIsNone(est["eta"])

        unknown = parse_ytdlp_progress("100\tNA\tNA\tNA\tNA")
        self.assertEqual(unknown["total"], 0)
        self.assertIsNone(unknown["eta"])

        legacy = parse_ytdlp_progress("50\t200")
        self.assertEqual(legacy, {"downloaded": 50, "total": 200, "speed": None, "eta": None})

        self.assertIsNone(parse_ytdlp_progress("NA\t100"))

    def test_parse_ffmpeg_progress_line_computes_real_fraction_and_eta(self):
        state = {}
        self.assertIsNone(parse_ffmpeg_progress_line("out_time_us=10000000\n", state, 40.0))
        self.assertIsNone(parse_ffmpeg_progress_line("speed=2.0x\n", state, 40.0))
        snap = parse_ffmpeg_progress_line("progress=continue\n", state, 40.0)
        self.assertAlmostEqual(snap["fraction"], 0.25)
        self.assertAlmostEqual(snap["speed_factor"], 2.0)
        self.assertAlmostEqual(snap["eta"], 15.0)
        self.assertFalse(snap["done"])

        # Unknown duration must never invent a percentage.
        unknown = parse_ffmpeg_progress_line("out_time=00:00:10.00\n", state, 0.0)
        self.assertIsNone(unknown)
        unknown_snap = parse_ffmpeg_progress_line("progress=continue\n", state, 0.0)
        self.assertIsNone(unknown_snap["fraction"])
        self.assertIsNone(unknown_snap["eta"])

        done = parse_ffmpeg_progress_line("progress=end\n", state, 40.0)
        self.assertEqual(done["fraction"], 1.0)
        self.assertTrue(done["done"])

    def test_adapt_video_to_height_reports_ffmpeg_progress_and_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "clip.mp4"
            source.write_bytes(b"source-video")
            phases = []
            snapshots = []
            fake_proc = mock.Mock()
            fake_proc.pid = 4242
            fake_proc.stdout = io.StringIO(
                "out_time_us=5000000\nspeed=2.0x\nprogress=continue\n"
                "out_time_us=10000000\nspeed=2.0x\nprogress=end\n"
            )
            fake_proc.poll.side_effect = [None, 0]
            fake_proc.wait.return_value = 0

            def fake_dims(path, runner=subprocess.run):
                return (3840, 2160) if Path(path) == source else (1920, 1080)

            with mock.patch("mpvpaper_download.media_dimensions", side_effect=fake_dims), \
                 mock.patch("mpvpaper_download.media_duration", return_value=10.0), \
                 mock.patch("mpvpaper_download.subprocess.Popen", return_value=fake_proc) as popen:
                result = adapt_video_to_height(
                    source, 1080,
                    phase_callback=phases.append,
                    progress_callback=snapshots.append,
                )

            self.assertEqual(result, source)
            cmd = popen.call_args.args[0]
            self.assertIn("-progress", cmd)
            self.assertIn("pipe:1", cmd)
            self.assertEqual(phases, ["Conversion FFmpeg en 1080p…"])
            self.assertEqual(len(snapshots), 2)
            self.assertAlmostEqual(snapshots[0]["fraction"], 0.5)
            self.assertTrue(snapshots[-1]["done"])


if __name__ == "__main__":
    unittest.main()
