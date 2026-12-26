"""Offline tests: one odd posting must not stop the whole scan or the alerts behind it."""
import unittest

import export_site
import notify

GOOD = ("nice", "QA Engineer", "Haifa, Israel", "https://example.com/good")


class OddText(unittest.TestCase):
    def test_a_posting_with_a_field_that_is_not_text_is_left_out(self):
        for odd in ((5, "Haifa, Israel", "https://example.com/1"), (["QA"], "Haifa, Israel", "https://example.com/1"),
                    ("QA Engineer", 5, "https://example.com/1"), ("QA Engineer", "Haifa, Israel", 7),
                    ("QA Engineer", "Haifa, Israel", ["https://example.com/1"])):
            with self.subTest(odd=odd):
                jobs = export_site.to_jobs([("nice", *odd), GOOD], {}, "2026-12-26")
                self.assertEqual([j["url"] for j in jobs], [GOOD[3]])

    def test_a_missing_title_or_place_is_still_fine(self):
        roles = [("nice", None, "Haifa, Israel", "https://example.com/1"), ("nice", "QA Engineer", None, "https://example.com/2"), GOOD]
        self.assertEqual(len(export_site.to_jobs(roles, {}, "2026-12-26")), 1)

    def test_a_very_long_title_fits_in_one_telegram_message(self):
        job = {"title": "QA " + "A" * 5000, "company": "Nice", "city": "Haifa", "category": "QA/Automation", "url": GOOD[3]}
        text = notify.message(job)
        self.assertLess(len(text), 4096)  # Telegram refuses a longer one, and every alert behind it would wait
        self.assertTrue(text.endswith(GOOD[3]))


if __name__ == "__main__":
    unittest.main()
