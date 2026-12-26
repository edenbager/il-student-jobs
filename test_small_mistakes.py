"""Offline tests. Small mistakes were put into the code on purpose, one at a time, and the other tests missed these."""
import contextlib
import datetime
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import traceback
import unittest
import urllib.error
from unittest import mock

import export_site
import notify
import watch

HERE = os.path.dirname(os.path.abspath(__file__))


def read_board(reader, *args, feed=None, page=None):
    """Run a reader from watch.py on a made-up answer: [(title, location), ...]."""
    with mock.patch.object(watch, "fetch", side_effect=feed), mock.patch.object(watch, "read", return_value=page):
        return [(title, location) for _, title, location, _, _ in reader(*args)]


class TitleRules(unittest.TestCase):
    def test_every_entry_word_counts(self):
        for title in ("Software Student", "Software Students", "Software Intern", "Software Interns",
                      "Software Internship", "Junior Developer", "Jr Developer", "Graduate Software Engineer",
                      "Entry-level Developer", "Embedded Student", "Firmware Intern", "Programmer Student"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_tier_3_is_senior_however_it_is_written(self):
        for title in ("Support Engineer Tier 3", "Support Engineer Tier-3", "Support Engineer Tier3"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))

    def test_senior_and_other_jobs_stay_out(self):
        for title in ("Principal QA Engineer", "Head of Students IT Programs", "Software Team Lead - Interns Program",
                      "University Recruiter, Interns (Software)", "Junior CNC Programmer", "PLC Programmer Student"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))

    def test_tier_1_is_not_senior(self):
        self.assertTrue(export_site.suitable("NOC Tier-1/Tier-2 Engineer", "Haifa, Israel"))

    def test_tier_2_is_senior_unless_the_role_is_also_tier_1(self):
        for title in ("Support Engineer Tier 2", "Support Engineer Tier-2", "Support Engineer Tier2",
                      "NOC Tier-2/Tier-3 Engineer", "NOC Tier-1/Tier-2/Tier-3 Engineer"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))
        for title in ("NOC Tier 1/Tier 2 Engineer", "NOC Tier-1 / Tier-2 Engineer", "NOC Tier 1/2 Engineer"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_every_senior_word_counts(self):
        for word in ("Senior", "Sr", "Lead", "Leader", "Principal", "Staff", "Manager", "Head", "Director",
                     "Architect", "VP", "II", "III", "IV"):
            with self.subTest(word):
                self.assertFalse(export_site.suitable(f"QA {word}", "Haifa, Israel"))

    def test_running_a_student_program_is_not_a_student_role(self):
        for title in ("Software Team Lead - Internship Program", "Senior Software Engineer (Graduate Programs)",
                      "Student Programs Manager", "Student Programs Manager, Software",
                      "Head of Software, Intern Programme"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))

    def test_a_student_role_with_a_senior_word_stays(self):
        for title in ("Associate Solutions Architect Internship 2027", "Solutions Architect - Graduate Program",
                      "Software Engineer - Graduate Program", "Data Program Manager Intern",
                      "QA & Operations Manager (Entry-level)", "Student Program Lead Intern, Data"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_short_and_split_tech_words_count(self):
        for title in ("ML Engineer Intern", "NLP Research Intern", "SW Engineer Student", "Frontend Engineer Intern",
                      "Front-End Engineer Intern", "Back End Engineer Intern", "Help Desk Student",
                      "Helpdesk Student", "Junior Salesforce Developer",
                      "Hardware Engineer Student", "VLSI Student", "Chip Design Student", "ASIC Design Intern",
                      "FPGA Engineer Student", "Board Design Student"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_the_new_tech_words_let_no_other_field_in(self):
        for title in ("HTML Copywriter Intern", "Basic Accounting Student", "Onboarding Student",
                      "Dashboard Designer Student", "Board of Directors Intern", "Front Desk Student",
                      "Hardware Sales Intern", "Hardware Buyer Student", "Hardware Mechanical Engineer Student",
                      "Presales Software Engineer, Junior", "Salesforce Sales Data Intern",
                      "Salesforce Account Student", "ML Engineer", "Hardware Engineer", "Frontend Engineer",
                      "Senior Chip Designer"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))

    def test_more_student_titles_count(self):
        for title in ("Physical Design Student", "Logic Design Engineer Student", "Analog Design Intern",
                      "Circuit Design Student", "RTL Design Intern", "DFT Student", "DSP Engineer Student", "HW Student",
                      "SOC Analyst Student", "Junior SOC Analyst", "SRE Student", "Site Reliability Engineer Intern",
                      "Junior Network Engineer", "Networking Engineer Student", "BI Analyst Student",
                      "Deep Learning Intern", "Web Development Intern", "Software Engineer, New Grad",
                      "Software Engineer - New College Grad 2027"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_more_titles_stay_out(self):
        for title in ("Experienced QA Engineer", "Procurement Intern - Hardware", "Purchasing Student - Systems",
                      "Talent Acquisition Student, Software", "Financial Analyst Student - Data",
                      "Administrative Support Assistant", "Software Manager, New Grad Program",
                      "Network Engineer", "Physical Design Engineer", "Site Reliability Engineer", "SOC Analyst",
                      "Graphic Design Student", "Social Network Intern", "Bi-lingual Office Student"):
            with self.subTest(title):
                self.assertFalse(export_site.suitable(title, "Haifa, Israel"))
        for title in ("System Administrator Student", "QA Engineer - L2/L3 Networking",
                      "Junior Developer, Financial Systems"):
            with self.subTest(title):
                self.assertTrue(export_site.suitable(title, "Haifa, Israel"))

    def test_every_other_field_stays_out(self):
        for word in ("PhD", "MBA", "Legal", "Mechanical", "Chemical", "Materials", "Industrial", "Practical Engineer",
                     "Marketing", "Sales", "Supply Chain", "Buyer", "Finance", "Accounting", "HR", "Human Resources"):
            with self.subTest(word):
                self.assertFalse(export_site.suitable(f"{word} Data Student", "Haifa, Israel"))

    def test_a_link_that_comes_twice_is_one_role(self):
        roles = [("nice", title, "Haifa, Israel", "https://example.com/1") for title in ("QA Engineer", "QA Student")]
        self.assertEqual([j["title"] for j in export_site.to_jobs(roles, {}, "d")], ["QA Engineer"])

    def test_software_words_without_engineer_are_software(self):
        for title in ("SW Student", "Frontend Intern", "Back End Intern", "SRE Student", "Web Development Intern"):
            with self.subTest(title):
                self.assertEqual(export_site.category(title), "Backend/SW")

    def test_data_comes_before_software(self):
        self.assertEqual(export_site.category("Data Engineer Student"), "AI/Data")

    def test_ramat_alone_is_not_ramat_gan(self):
        self.assertEqual(export_site.city("Ramat Hasharon, Israel"), "Israel")


class Dates(unittest.TestCase):
    def test_newest_role_comes_first(self):
        old, new = ({"first_seen": day, "company": "A", "title": "B"} for day in ("2026-12-01", "2026-12-24"))
        self.assertEqual(export_site.newest_first([old, new]), [new, old])

    def test_seven_days_and_a_half_is_too_long(self):
        now = datetime.datetime(2026, 12, 20, 12, tzinfo=datetime.timezone.utc)
        for hours, kept in ((7 * 24, 1), (7 * 24 + 12, 0)):
            old = {"generated_at": (now - datetime.timedelta(hours=hours)).isoformat(), "jobs": [{"company": "NICE"}]}
            with self.subTest(hours):
                self.assertEqual(len(export_site.keep_unread(old, ["nice: ValueError"], now)[0]), kept)


class Readers(unittest.TestCase):
    def test_workday_reads_every_page(self):
        """Workday says the total on the first page only; later pages say 0."""
        def page(total, count):
            return {"total": total, "jobPostings": [{"title": "QA", "externalPath": "/job/x"}] * count}
        facets = {"facets": [{"facetParameter": "c", "values": [{"descriptor": "Israel", "id": "x"}]}]}
        feed = [facets, page(145, 20)] + [page(0, 20)] * 6 + [page(0, 5)]
        self.assertEqual(len(read_board(watch.workday, "intel", "wd1", "External", feed=feed)), 145)

    def test_amazon_adds_the_country(self):
        feed = [{"jobs": []}, {"jobs": []}, {"jobs": [{"title": "QA", "job_path": "/1", "city": "Or Yehuda"}]}]
        self.assertEqual(read_board(watch.amazon, feed=feed), [("QA", "Or Yehuda, Israel")])  # from the third search

    def test_greenhouse_role_without_a_place_does_not_stop_the_board(self):
        jobs = [{"id": 1, "title": "A", "absolute_url": "u", "location": None},
                {"id": 2, "title": "B", "absolute_url": "u", "location": {"name": "Haifa"}}]
        self.assertEqual(read_board(watch.greenhouse, "x", feed=[{"jobs": jobs}]), [("A", None), ("B", "Haifa")])

    def test_lever(self):
        feed = [[{"text": "QA", "categories": {"location": "Haifa"}, "hostedUrl": "u"}]]
        self.assertEqual(read_board(watch.lever, "x", feed=feed), [("QA", "Haifa")])

    def test_ashby(self):
        feed = [{"jobs": [{"title": "QA", "location": "Haifa", "jobUrl": "u"}]}]
        self.assertEqual(read_board(watch.ashby, "x", feed=feed), [("QA", "Haifa")])

    def test_comeet_adds_the_country_to_an_office_name(self):
        jobs = [{"name": "QA", "location": {"name": "HQ", "country": "IL"}, "url_comeet_hosted_page": "u"}]
        page = f"<script>COMPANY_POSITIONS_DATA = {json.dumps(jobs)};</script>"
        self.assertEqual(read_board(watch.comeet, "x/1", page=page), [("QA", "HQ, Israel")])

    def test_plarium_counts_remote_places(self):
        job = {"slug": "s", "title": "QA", "link": {"as": "/1"}, "location": ["Warsaw"], "remoteLocation": ["Israel"]}
        piece = json.dumps(json.dumps(job, separators=(",", ":")))
        self.assertEqual(read_board(watch.plarium, page=f"self.__next_f.push([1,{piece}])"), [("QA", "Warsaw, Israel")])


    def test_an_empty_description_counts_as_unread(self):
        with self.assertRaises(ValueError):
            watch.described("<p> </p>")


class Telegram(unittest.TestCase):
    def run_with(self, count):
        """One run with roles 0..count-1 on the page. Returns how many messages went out."""
        jobs = [{"title": "t", "company": "c", "city": "x", "category": "y", "url": f"u{i}"} for i in range(count)]
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump({"jobs": jobs}, f)
        with mock.patch.object(notify, "send") as send, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c"}):
            notify.main(["--jobs", self.jobs, "--seen", self.seen])
        return send.call_count

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.jobs, self.seen = (os.path.join(folder.name, name) for name in ("jobs.json", "seen.json"))
        self.run_with(0)  # the first run only fills seen.json

    def test_a_role_that_comes_back_is_not_sent_again(self):
        self.assertEqual([self.run_with(1), self.run_with(0), self.run_with(1)], [1, 0, 0])

    def test_a_renamed_comeet_role_is_not_sent_again(self):
        seen = ["https://www.comeet.com/jobs/drivenets/72.006/qa-e2e-engineer/51.859"]
        renamed, other = ({"url": f"https://www.comeet.com/jobs/drivenets/72.006/qa-e2e-engineer--aco/{number}"}
                          for number in ("51.859", "52.000"))
        self.assertEqual(notify.new_jobs([renamed, other], seen), [other])

    def test_a_refused_message_is_an_error(self):
        with mock.patch.object(notify.urllib.request, "urlopen", return_value=io.StringIO('{"ok": false}')):
            with self.assertRaises(RuntimeError):
                notify.send("t", "c", "text")

    def write_page(self, count):
        """Put the same roles on the page without a run."""
        jobs = [{"title": "t", "company": "c", "city": "x", "category": "y", "url": f"u{i}"} for i in range(count)]
        with open(self.jobs, "w", encoding="utf-8") as f:
            json.dump({"jobs": jobs}, f)

    def test_a_failure_halfway_sends_no_role_twice(self):
        sent = []

        def fails_on_the_third(token, chat_id, text):
            if len(sent) == 2:
                raise RuntimeError("Telegram is down")
            sent.append(text)
        self.write_page(4)
        with mock.patch.object(notify, "send", fails_on_the_third), \
                mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_CHAT_ID": "c"}):
            with self.assertRaises(RuntimeError):
                notify.main(["--jobs", self.jobs, "--seen", self.seen])
        self.assertEqual(self.run_with(4), 2)  # the two that did not go out

    def test_a_missing_token_stops_before_anything_is_marked_sent(self):
        self.write_page(1)
        for token, chat_id in (("", "c"), ("t", ""), ("\n", "c")):
            with self.subTest((token, chat_id)), mock.patch.object(notify, "send") as send, \
                    mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": token, "TELEGRAM_CHAT_ID": chat_id}):
                with self.assertRaises(SystemExit):
                    notify.main(["--jobs", self.jobs, "--seen", self.seen])
                send.assert_not_called()
        self.assertEqual(self.run_with(1), 1)

    def test_a_line_break_after_the_token_is_dropped(self):
        self.write_page(1)
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:SECRET\n", "TELEGRAM_CHAT_ID": "c\n"}), \
                mock.patch.object(notify, "send") as send, contextlib.redirect_stdout(io.StringIO()):
            notify.main(["--jobs", self.jobs, "--seen", self.seen])
        self.assertEqual(send.call_args.args[:2], ("123:SECRET", "c"))

    def test_an_error_never_shows_the_token(self):
        # A line break inside the token: Python's own error shows the whole address.
        broken = "123:" + "ABC" + "\nDEF"  # in pieces: a traceback also shows this file's lines
        try:
            notify.send(broken, "c", "text")
        except Exception:
            self.assertNotIn("123:ABC", traceback.format_exc())
        else:
            self.fail("a broken token must be an error")

    def test_an_error_says_what_telegram_answered(self):
        refused = urllib.error.HTTPError("https://api.telegram.org/botSECRET/", 401, "Unauthorized", {}, io.BytesIO())
        with mock.patch.object(notify.urllib.request, "urlopen", side_effect=refused):
            with self.assertRaisesRegex(RuntimeError, "401 Unauthorized"):
                notify.send("SECRET", "c", "text")

    def test_at_most_twenty_messages_per_run(self):
        self.assertEqual(self.run_with(30), 20)


# Runs the page's own script on a pretend page, then prints what the list shows after each step.
PAGE = """
const make = () => ({ children: [], setAttribute() {}, append(...x) { this.children.push(...x); },
  replaceChildren(...x) { this.children = x; }, addEventListener(name, f) { this[name] = f; } });
const parts = {}, part = id => parts[id] = parts[id] || make();
const page = { getElementById: part, createElement: make };
const [script, jobs] = JSON.parse(require("fs").readFileSync(0, "utf8"));
new Function("document", "fetch", script)(page, async () => ({ ok: true, json: async () => ({ jobs }) }));
setTimeout(() => {
  const titles = () => part("list").children.map(li => li.children[0] ? li.children[0].children[0].textContent : "none");
  const links = part("list").children.map(li => li.children.length > 1);
  const all = titles();
  part("q").input({ target: { value: " QA " } });
  const search = titles();
  part("q").input({ target: { value: "" } });
  part("cities").children.find(b => b.textContent === "Haifa").onclick();
  console.log(JSON.stringify({ all, links, search, haifa: titles() }));
}, 50);
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class Page(unittest.TestCase):
    def test_links_search_and_city_filter(self):
        jobs = [{"title": title, "company": "c", "city": city, "category": "x", "first_seen": "d", "url": url}
                for title, city, url in (("QA Student", "Haifa", "https://example.com"),
                                         ("Developer", "Netanya", "javascript:alert(1)"))]
        with open(os.path.join(HERE, "docs", "index.html"), encoding="utf-8") as f:
            script = re.search(r"<script>(.*)</script>", f.read(), re.S)[1]
        out = subprocess.run(["node", "-e", PAGE], input=json.dumps([script, jobs]), capture_output=True,
                             encoding="utf-8", timeout=30, check=True).stdout
        self.assertEqual(json.loads(out), {"all": ["QA Student", "Developer"], "links": [True, False],
                                           "search": ["QA Student"], "haifa": ["QA Student"]})

    def test_a_click_filters_and_keeps_the_same_buttons(self):
        """A new button in place of the old one loses the keyboard focus."""
        steps = """setTimeout(() => {
          for (const [id, name] of [["cities", "Haifa"], ["cats", "QA"]]) {
            const buttons = [...part(id).children];
            buttons.find(b => b.textContent === name).onclick();
            console.log(buttons.every((b, i) => b === part(id).children[i]), part("list").children.length);
          }
        }, 50);"""
        with open(os.path.join(HERE, "docs", "index.html"), encoding="utf-8") as f:
            script = re.search(r"<script>(.*)</script>", f.read(), re.S)[1]
        jobs = [{"title": "t", "company": "c", "city": city, "category": category, "first_seen": "d", "url": "u"}
                for city, category in (("Haifa", "QA"), ("Haifa", "Data"), ("Netanya", "QA"))]
        out = subprocess.run(["node", "-e", PAGE.split("setTimeout")[0] + steps], input=json.dumps([script, jobs]),
                             capture_output=True, encoding="utf-8", timeout=30, check=True).stdout
        self.assertEqual(out.split(), ["true", "2", "true", "1"])  # Haifa, then QA in Haifa


class Colors(unittest.TestCase):
    def test_text_on_the_accent_color_is_readable(self):
        """WCAG asks for a contrast of at least 4.5 between small text and what is behind it."""
        def light(color):
            parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        with open(os.path.join(HERE, "docs", "index.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertEqual(page.count("background:var(--accent)"), page.count("color:var(--on-accent)"))
        themes = re.findall(r"--accent:(#\w{6}); --on-accent:(#\w{6})", page)
        self.assertEqual(len(themes), 2)  # light and dark
        for accent, text in themes:
            low, high = sorted((light(accent), light(text)))
            with self.subTest(accent):
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)


if __name__ == "__main__":
    unittest.main()
