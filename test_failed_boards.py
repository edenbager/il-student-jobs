"""Offline tests: what the page shows when a job board can't be read, or says little."""
import contextlib
import datetime
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import export_site

URL = "https://example.com/1"
OTHER = "https://example.com/2"


def works():
    yield "nice", "QA Engineer", "Haifa, Israel", URL, None


def dead():
    raise ValueError("feed changed")
    yield


def other():
    yield "logz", "NOC Engineer", "Tel Aviv, Israel", OTHER, None


class FailedBoards(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = os.path.join(folder.name, "jobs.json")

    def scan(self, day, nice):
        """One live run on that December day. `nice` is how the board NICE behaves."""
        clock = mock.Mock(wraps=datetime.datetime)
        clock.now.return_value = datetime.datetime(2026, 12, day, tzinfo=datetime.timezone.utc)
        with mock.patch.object(export_site.datetime, "datetime", clock), \
                mock.patch.object(export_site, "sources", return_value=[("nice", nice), ("logz", other)]), \
                contextlib.redirect_stdout(io.StringIO()):
            export_site.main(["--live", "--out", self.out])
        with open(self.out, encoding="utf-8") as f:
            data = json.load(f)
        return {j["url"]: j["first_seen"] for j in data["jobs"]}

    def test_roles_stay_with_their_date_while_the_board_fails(self):
        self.scan(1, works)
        self.assertEqual(self.scan(2, dead).get(URL), "2026-12-01")
        self.assertEqual(self.scan(3, dead).get(URL), "2026-12-01")
        self.assertEqual(self.scan(4, works).get(URL), "2026-12-01")

    def test_roles_go_after_seven_days_without_a_read(self):
        self.scan(1, works)
        for day in range(2, 9):
            self.assertIn(URL, self.scan(day, dead))
        self.assertNotIn(URL, self.scan(9, dead))

    def test_a_scan_that_reads_no_board_is_an_error_and_keeps_the_page(self):
        self.scan(1, works)
        with open(self.out, encoding="utf-8") as f:
            before = f.read()
        with mock.patch(f"{__name__}.other", dead), self.assertRaises(SystemExit):
            self.scan(20, dead)
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_a_renamed_comeet_role_keeps_its_date(self):
        """Comeet writes the title into the address. This happened on 3 and 22 December 2026."""
        def date(day, address):
            url = "https://www.comeet.com/jobs/drivenets/72.006/" + address
            role = ("drivenets", "QA E2E Engineer", "Ra'anana, Israel", url, None)
            return self.scan(day, lambda: iter([role]))[url]
        date(1, "qa-e2e-engineer/51.859")
        self.assertEqual(date(3, "qa-e2e-engineer--aco/51.859"), "2026-12-01")
        self.assertEqual(date(4, "qa-e2e-engineer--aco/52.000"), "2026-12-04")  # another role with the same name

    def test_a_role_the_board_really_closed_goes_at_once(self):
        def empty():
            return iter(())
        self.scan(1, works)
        self.assertEqual(set(self.scan(2, empty)), {OTHER})

    def test_a_feed_with_a_missing_field_does_not_stop_the_scan(self):
        def no_location():
            yield "nice", "QA Engineer", None.get("location"), URL, None

        def no_link():
            yield "nice", "QA Engineer", "Haifa, Israel", None, None
        for broken in (no_location, no_link):
            with self.subTest(broken.__name__):
                self.assertEqual(set(self.scan(1, broken)), {OTHER})

    def test_a_comeet_board_name_finds_its_company(self):
        now = datetime.datetime(2026, 12, 2, tzinfo=datetime.timezone.utc)
        old = {"generated_at": "2026-12-01T00:00:00+00:00", "jobs": [{"company": "VAST Data", "url": URL}]}
        kept, _ = export_site.keep_unread(old, ["vastdata/43.001: ValueError"], now)
        self.assertEqual(len(kept), 1)

    def test_workday_city_comes_from_the_address(self):
        feed = [{"facets": [{"facetParameter": "c", "values": [{"descriptor": "Israel", "id": "x"}]}]},
                {"total": 1, "jobPostings": [{"title": "Haifa QA Intern", "locationsText": "2 Locations",
                                              "externalPath": "/job/IL---Petah-Tikva/Haifa-QA-Intern_1"}]}]
        with mock.patch.object(export_site.watch, "fetch", side_effect=feed):
            location = next(export_site.watch.workday("marvell", "wd1", "Careers"))[2]
        self.assertEqual(export_site.city(location), "Petah Tikva")
        self.assertEqual(export_site.city("/job/Mig HaemekISR, Israel"), "Migdal HaEmek")  # a real address

    def test_the_reason_curl_gives_is_kept(self):
        def refused():
            raise subprocess.CalledProcessError(22, "curl", stderr="curl: (22) error: 429\n")
            yield
        with mock.patch.object(export_site, "sources", return_value=[("nice", refused)]):
            _, failed, _ = export_site.live_roles()
        self.assertEqual(failed, ["nice: CalledProcessError (curl: (22) error: 429)"])


if __name__ == "__main__":
    unittest.main()
