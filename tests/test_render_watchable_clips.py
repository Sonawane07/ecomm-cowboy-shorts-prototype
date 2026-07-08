import tempfile
import unittest
from pathlib import Path

from render_watchable_clips import make_even, seconds_to_srt_time, srt_time_to_seconds, write_relative_srt


class RenderWatchableClipsTests(unittest.TestCase):
    def test_srt_time_round_trip(self):
        self.assertEqual(seconds_to_srt_time(srt_time_to_seconds("00:07:48,560")), "00:07:48,560")

    def test_make_even(self):
        self.assertEqual(make_even(533), 532)
        self.assertEqual(make_even(534), 534)

    def test_write_relative_srt_shifts_absolute_episode_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.srt"
            output = Path(tmp) / "relative.srt"
            source.write_text(
                "1\n00:07:48,560 --> 00:07:51,944\nHello there\n\n",
                encoding="utf-8",
            )

            write_relative_srt(source, output, clip_start=468.56)

            self.assertIn("00:00:00,000 --> 00:00:03,384", output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
