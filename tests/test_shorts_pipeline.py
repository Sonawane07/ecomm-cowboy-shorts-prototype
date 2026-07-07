import unittest

from shorts_pipeline import (
    Segment,
    apply_llm_judgment,
    clean_text,
    format_transcript,
    hashtags,
    make_candidate,
    parse_llm_json,
    rank_candidates,
    seconds_to_srt_time,
)


class ShortsPipelineTests(unittest.TestCase):
    def test_srt_time_format(self):
        self.assertEqual(seconds_to_srt_time(65.432), "00:01:05,432")

    def test_clean_text_normalizes_smart_punctuation(self):
        self.assertEqual(clean_text("Shopify\u2019s \u201cRollouts\u201d \u2014 wild\u2026"), "Shopify's \"Rollouts\" - wild...")

    def test_clean_text_repairs_common_llm_joins(self):
        text = clean_text("butthe productis unclear beforegoing live and pushinglive customcoded tools")

        self.assertEqual(text, "but the product is unclear before going live and pushing live custom-coded tools")

    def test_rank_candidates_prefers_specific_takeaway(self):
        segments = [
            Segment(0, 12, "Host", "Welcome back and subscribe for more."),
            Segment(
                12,
                30,
                "Host",
                "What most brands miss is that Prime Day is a research event, not just a discount day.",
            ),
            Segment(
                30,
                48,
                "Guest",
                "Measure the week after with branded search, email capture, repeat sessions, and conversion rate.",
            ),
            Segment(48, 66, "Host", "Thanks for watching and we will see you tomorrow."),
        ]

        candidates = rank_candidates(segments, min_seconds=20, max_seconds=42, top_n=1)

        self.assertEqual(len(candidates), 1)
        self.assertIn("Prime Day", candidates[0].title_options[0])
        self.assertGreater(candidates[0].score, 5)

    def test_hashtags_do_not_match_ai_inside_paid(self):
        tags = hashtags("People come back through paid social after Prime Day.")

        self.assertIn("#PrimeDay", tags)
        self.assertNotIn("#AI", tags)

    def test_format_transcript_groups_consecutive_speaker(self):
        transcript = format_transcript(
            [
                Segment(0, 3, "Episode", "first"),
                Segment(3, 6, "Episode", "second"),
                Segment(6, 9, "Guest", "third"),
            ]
        )

        self.assertEqual(transcript, "Episode: first second Guest: third")

    def test_parse_llm_json_accepts_markdown_fence(self):
        parsed = parse_llm_json('```json\n{"llm_score": 8, "reason": "Strong hook."}\n```')

        self.assertEqual(parsed["llm_score"], 8)

    def test_apply_llm_judgment_updates_candidate_metadata(self):
        candidate = make_candidate(
            [
                Segment(
                    0,
                    30,
                    "Host",
                    "The takeaway is build a weekly loop from support tickets into creative briefs.",
                ),
                Segment(
                    30,
                    46,
                    "Guest",
                    "That gives your ads real customer language instead of generic prompts.",
                ),
            ]
        )

        judged = apply_llm_judgment(
            candidate,
            {
                "llm_score": 9,
                "reason": "Specific and useful for DTC teams.",
                "hook": "Turn support tickets into ads.",
                "title_options": ["Turn support tickets into ads"],
                "description": "A practical loop for DTC creative.",
                "hashtags": ["#DTC", "#Creative"],
                "edit_notes": ["Open on the support ticket line."],
            },
        )

        self.assertEqual(judged.llm_score, 9)
        self.assertEqual(judged.hook, "Turn support tickets into ads.")
        self.assertIn("#Creative", judged.hashtags)
        self.assertGreater(judged.score, candidate.score)


if __name__ == "__main__":
    unittest.main()
