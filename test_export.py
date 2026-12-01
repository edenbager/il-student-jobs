"""Offline tests for export_site.py and notify.py. No network: notify.send is never reached."""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

import export_site
import notify

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "sample_roles.json")


def fixture_jobs():
    roles, _, _ = export_site.fixture_roles(FIXTURE)
    return export_site.to_jobs(roles, {}, "2026-12-01")


class Filtering(unittest.TestCase):
    def test_student_and_entry_roles_in_israel_are_kept(self):
        self.assertTrue(export_site.suitable("Software Engineer Student", "Yokneam, Israel"))
        self.assertTrue(export_site.suitable("QA Automation Engineer", "Tel Aviv, Israel"))
        self.assertTrue(export_site.suitable("NOC Engineer", "Tel Aviv-Yafo, Israel"))

    def test_senior_other_field_and_abroad_are_dropped(self):
        self.assertFalse(export_site.suitable("Senior QA Automation Engineer", "Haifa, Israel"))
        self.assertFalse(export_site.suitable("Marketing Intern", "Petah Tikva, Israel"))
        self.assertFalse(export_site.suitable("Junior Backend Developer", "London, UK"))
        self.assertFalse(export_site.suitable("QA E2E Team Leader- System", "Ra'anana, Israel"))
        self.assertFalse(export_site.suitable("Technical Support Engineer III", "Israel"))
        self.assertFalse(export_site.suitable("Technical Support Engineer Tier 3", "Tel Aviv, Israel"))

    def test_fixture_keeps_six_unique_roles(self):
        urls = [j["url"] for j in fixture_jobs()]
        self.assertEqual(sorted(urls), [f"https://example.com/jobs/{n}" for n in (1, 2, 4, 5, 8, 9)])

    def test_non_web_link_is_dropped(self):
        roles = [("x", "Junior Software Developer", "Tel Aviv, Israel", "javascript:alert(1)")]
        self.assertEqual(export_site.to_jobs(roles, {}, "2026-12-01"), [])

    def test_first_seen_is_kept_from_the_last_run(self):
        roles = [("x", "Junior Software Developer", "Tel Aviv, Israel", "https://example.com/a")]
        jobs = export_site.to_jobs(roles, {"https://example.com/a": "2026-11-20"}, "2026-12-01")
        self.assertEqual(jobs[0]["first_seen"], "2026-11-20")


class Tagging(unittest.TestCase):
    def test_categories(self):
        cases = {"QA Automation Engineer": "QA/Automation", "Validation Engineer Student": "QA/Automation",
                 "NOC Engineer": "Support/NOC", "Technical Support Engineer": "Support/NOC",
                 "Data Science Intern": "AI/Data", "Software Engineer Student": "Backend/SW",
                 "Student Position": "Other"}
        for title, expected in cases.items():
            self.assertEqual(export_site.category(title), expected, title)

    def test_city_and_company(self):
        self.assertEqual(export_site.city("Tel Aviv-Yafo, Israel"), "Tel Aviv")
        self.assertEqual(export_site.city("Hod Hasharon, Israel"), "Hod HaSharon")
        self.assertEqual(export_site.city("Israel"), "Israel")
        self.assertEqual(export_site.city_of("Customer Support Technician - Kiryat Gat", "Israel"), "Kiryat Gat")
        self.assertEqual(export_site.city_of("Support Engineer - Netanya", "Tel Aviv, Israel"), "Tel Aviv")
        self.assertEqual(export_site.company_name("altair-semi"), "Sony Semiconductor Israel")
        self.assertEqual(export_site.company_name("cloudinary"), "Cloudinary")


class JsonOutput(unittest.TestCase):
    def test_fixture_run_writes_the_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "docs", "jobs.json")
            with contextlib.redirect_stdout(io.StringIO()):
                export_site.main(["--fixture", FIXTURE, "--out", out])
            with open(out, encoding="utf-8") as f:
                data = json.load(f)
        self.assertEqual(set(data), {"generated_at", "source", "boards_total", "boards_failed", "count", "jobs"})
        self.assertEqual(data["source"], "fixture")
        self.assertEqual(data["count"], len(data["jobs"]))
        for job in data["jobs"]:
            self.assertEqual(set(job), {"company", "title", "category", "city", "url", "first_seen"})
            self.assertRegex(job["first_seen"], r"^\d{4}-\d{2}-\d{2}$")

    def test_a_dead_board_is_reported_and_the_scan_goes_on(self):
        def dead():
            raise ValueError("feed changed")
            yield  # makes this a generator, like the real readers

        def alive():
            yield ("cloudinary", "Junior Software Engineer", "Petah Tikva, Israel", "https://example.com/z", None)

        with mock.patch.object(export_site, "sources", return_value=[("dead", dead), ("alive", alive)]):
            roles, failed, total = export_site.live_roles()
        self.assertEqual(failed, ["dead: ValueError"])
        self.assertEqual(total, 2)
        self.assertEqual(len(roles), 1)


class Html(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(HERE, "docs", "index.html"), encoding="utf-8") as f:
            self.page = f.read()

    def test_page_loads_jobs_json_with_no_outside_code(self):
        self.assertIn('fetch("jobs.json"', self.page)
        self.assertIn('name="viewport"', self.page)
        self.assertIsNone(re.search(r'<(script|link)[^>]+(src|href)="https?://', self.page))

    def test_pro_banner_constants_are_at_the_top_of_the_script(self):
        script = self.page.split("<script>", 1)[1]
        self.assertTrue(script.lstrip().startswith("// Set these"))
        self.assertIn('const PAYMENT_URL = "', script[:300])
        self.assertIn('const TELEGRAM_URL = "', script[:300])
        self.assertIn("Instant Telegram Alerts (Pro)", self.page)

    def test_feed_text_is_never_written_as_html(self):
        self.assertNotIn("innerHTML", self.page.split("<script>", 1)[1].replace("never innerHTML", ""))


class Notify(unittest.TestCase):
    def test_only_unseen_roles_are_new(self):
        jobs = fixture_jobs()
        fresh = notify.new_jobs(jobs, [jobs[0]["url"]])
        self.assertEqual(len(fresh), len(jobs) - 1)
        self.assertNotIn(jobs[0], fresh)

    def test_message_format(self):
        job = {"title": "QA Automation Engineer", "company": "Wiz", "city": "Tel Aviv",
               "category": "QA/Automation", "url": "https://example.com/jobs/2"}
        self.assertEqual(notify.message(job), "New: QA Automation Engineer\nWiz | Tel Aviv | QA/Automation\n"
                                               "Apply: https://example.com/jobs/2")

    def run_notify(self, args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(notify, "send") as send:
            notify.main(args)
        return out.getvalue(), send

    def test_dry_run_prints_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs_path, seen_path = os.path.join(tmp, "jobs.json"), os.path.join(tmp, "seen.json")
            with open(jobs_path, "w") as f:
                json.dump({"jobs": fixture_jobs()}, f)
            with open(seen_path, "w") as f:
                json.dump(["https://example.com/jobs/1"], f)
            text, send = self.run_notify(["--dry-run", "--jobs", jobs_path, "--seen", seen_path])
            with open(seen_path) as f:
                self.assertEqual(json.load(f), ["https://example.com/jobs/1"])
        send.assert_not_called()
        self.assertTrue(text.startswith("5 new roles"))
        self.assertEqual(text.count("---\nNew: "), 5)

    def test_first_live_run_only_fills_seen(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs_path, seen_path = os.path.join(tmp, "jobs.json"), os.path.join(tmp, "state", "seen.json")
            with open(jobs_path, "w") as f:
                json.dump({"jobs": fixture_jobs()}, f)
            _, send = self.run_notify(["--jobs", jobs_path, "--seen", seen_path])
            with open(seen_path) as f:
                self.assertEqual(len(json.load(f)), 6)
        send.assert_not_called()

    def test_later_run_sends_each_new_role_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            jobs_path, seen_path = os.path.join(tmp, "jobs.json"), os.path.join(tmp, "seen.json")
            with open(jobs_path, "w") as f:
                json.dump({"jobs": fixture_jobs()}, f)
            with open(seen_path, "w") as f:
                json.dump([], f)
            with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c"}):
                _, send = self.run_notify(["--jobs", jobs_path, "--seen", seen_path])
                self.assertEqual(send.call_count, 6)
                _, send = self.run_notify(["--jobs", jobs_path, "--seen", seen_path])
                send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
