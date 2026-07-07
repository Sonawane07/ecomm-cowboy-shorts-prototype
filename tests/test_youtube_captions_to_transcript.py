import unittest

from youtube_captions_to_transcript import clean_caption_text, group_events


class YouTubeCaptionsToTranscriptTests(unittest.TestCase):
    def test_clean_caption_text_compacts_whitespace(self):
        self.assertEqual(clean_caption_text(" hello\n   world "), "hello world")

    def test_clean_caption_text_repairs_common_youtube_joins(self):
        text = clean_caption_text("I don'tthat's right,then you want toyou test customcoded")

        self.assertEqual(text, "I don't that's right, then you want to you test custom-coded")

    def test_clean_caption_text_does_not_split_real_words(self):
        text = clean_caption_text("all tools inside and against")

        self.assertEqual(text, "all tools inside and against")

    def test_group_events_flushes_on_large_gap(self):
        events = [
            {"start": 0.0, "end": 1.0, "text": "first bit"},
            {"start": 1.2, "end": 2.0, "text": "continues"},
            {"start": 6.0, "end": 7.0, "text": "new thought"},
        ]

        grouped = group_events(events, max_seconds=14, max_words=45)

        self.assertEqual(len(grouped), 2)
        self.assertEqual(grouped[0]["text"], "first bit continues")
        self.assertEqual(grouped[1]["start"], 6.0)


if __name__ == "__main__":
    unittest.main()
