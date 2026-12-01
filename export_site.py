"""Build docs/jobs.json: student and junior tech roles in Israel, for the static job board.

Usage:
    python3 export_site.py --live               # scan the job boards that job-watch reads
    python3 export_site.py --fixture FILE.json  # offline: read raw roles from a file

The board readers come from job-watch/watch.py, so a fix there fixes this site too.
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
# watch.py sits next to this file in the published repo, and in ../job-watch in Eden's workspace.
sys.path[:0] = [HERE, os.path.join(HERE, "..", "job-watch")]
import watch  # noqa: E402

OUT = os.path.join(HERE, "docs", "jobs.json")

# A role is kept when its title says it is for students or juniors, or when it is an
# entry-type role (QA, NOC, support, automation) that does not ask for a senior person.
ENTRY = re.compile(r"\b(student|intern|internship|junior|jr|graduate|entry[- ]level|entry)\b", re.I)
ENTRY_TYPE = re.compile(r"\b(qa|noc|support|automation)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr|lead|leader|principal|staff|manager|head|director|architect|vp|"
                    r"ii|iii|iv|tier ?[23])\b", re.I)  # "Engineer III", "Tier 3": not entry level

# First match wins, so QA comes before the wider "engineer" words.
CATEGORIES = [
    ("QA/Automation", re.compile(r"\bqa\b|quality|\btest|automation|verification|validation", re.I)),
    ("Support/NOC", re.compile(r"support|\bnoc\b|help ?desk|\bit\b|technician", re.I)),
    ("AI/Data", re.compile(r"\bai\b|\bml\b|machine learning|data|algorithm|computer vision|\bnlp\b", re.I)),
    ("Backend/SW", re.compile(r"software|developer|backend|back-end|full[- ]?stack|engineer|devops|cloud|"
                              r"programmer|firmware|embedded", re.I)),
]

CITIES = [
    ("Tel Aviv", r"tel[ -]?aviv"), ("Herzliya", r"herzl"), ("Petah Tikva", r"petah|petach"),
    ("Ramat Gan", r"ramat[ -]?gan"), ("Ra'anana", r"ra.?anana"), ("Haifa", r"haifa"),
    ("Jerusalem", r"jerusalem"), ("Netanya", r"netanya"), ("Rehovot", r"rehovot"),
    ("Be'er Sheva", r"be.?er.?sheva"), ("Yokneam", r"yokne"), ("Hod HaSharon", r"hod hasharon"),
    ("Kfar Saba", r"kfar saba"), ("Caesarea", r"caesarea"), ("Yavne", r"yavne"),
    ("Ness Ziona", r"ness ziona"), ("Kiryat Gat", r"kiryat gat"), ("Migdal HaEmek", r"migdal"),
]

# Board names that do not read well as company names.
COMPANY_NAMES = {"altair-semi": "Sony Semiconductor Israel", "wizinc": "Wiz", "playtikaltd": "Playtika",
                 "catonetworks": "Cato Networks", "gongio": "Gong", "logz": "Logz.io", "amat": "Applied Materials",
                 "hp": "HP", "kla": "KLA", "nice": "NICE", "sentinellabs": "SentinelOne", "bigid": "BigID",
                 "jfrog": "JFrog", "appsflyer": "AppsFlyer", "mongodb": "MongoDB", "nvidia": "NVIDIA",
                 "walkme": "WalkMe", "moonactive": "Moon Active", "superplay": "SuperPlay",
                 "papayagaming": "Papaya Gaming", "vastdata": "VAST Data", "drivenets": "DriveNets",
                 "biocatch": "BioCatch", "thetaray": "ThetaRay", "inmanage": "InManage", "comm-it": "Comm-IT"}


def suitable(title, location):
    """True for a tech role in Israel that a student or junior can apply to."""
    if not watch.ISRAEL.search(location or ""):
        return False
    if watch.OTHER_FIELD.search(title) or not watch.TECH.search(title):
        return False
    if ENTRY.search(title):
        return True
    return bool(ENTRY_TYPE.search(title)) and not SENIOR.search(title)


def category(title):
    for name, pattern in CATEGORIES:
        if pattern.search(title):
            return name
    return "Other"


def city(location):
    for name, pattern in CITIES:
        if re.search(pattern, location or "", re.I):
            return name
    return "Israel"


def city_of(title, location):
    """Workday often says only "Israel"; the city is then sometimes in the title."""
    found = city(location)
    return city(title) if found == "Israel" else found


def company_name(board):
    return COMPANY_NAMES.get(board, board.replace("-", " ").title())


def to_jobs(roles, previous, today):
    """roles: (company, title, location, url) tuples. previous: {url: first_seen} from the last run.
    Returns the kept roles as dicts, newest first, one per url."""
    jobs = {}
    for company, title, location, url in roles:
        title = (title or "").strip()
        if url in jobs or not url.startswith(("https://", "http://")) or not suitable(title, location):
            continue
        jobs[url] = {"company": company_name(company), "title": title, "category": category(title),
                     "city": city_of(title, location), "url": url, "first_seen": previous.get(url, today)}
    return sorted(jobs.values(), key=lambda j: (j["first_seen"], j["company"], j["title"]), reverse=True)


def sources():
    """The same list of boards job-watch reads (watch.main builds it the same way)."""
    result = [("amazon", watch.amazon), ("plarium", watch.plarium)]
    result += [(c, lambda c=c, s=s, n=n: watch.workday(c, s, n)) for c, s, n in watch.WORKDAY]
    for boards, reader in ((watch.GREENHOUSE, watch.greenhouse), (watch.LEVER, watch.lever),
                           (watch.ASHBY, watch.ashby), (watch.COMEET, watch.comeet)):
        result += [(b, lambda b=b, r=reader: r(b)) for b in boards]
    return result


def live_roles():
    """Read every board. A dead board is listed in `failed` and the scan goes on."""
    roles, failed, boards = [], [], sources()
    for name, source in boards:
        try:
            # Keep the roles of a board only when the whole board was read.
            roles += [(c, t, loc, link) for c, t, loc, link, _ in source()]
        except watch.FEED_ERRORS as error:
            failed.append(f"{name}: {type(error).__name__}")
    return roles, failed, len(boards)


def fixture_roles(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return [(r["company"], r["title"], r["location"], r["url"]) for r in data["roles"]], [], 0


def payload(jobs, source, boards_total, failed, now):
    return {"generated_at": now, "source": source, "boards_total": boards_total,
            "boards_failed": failed, "count": len(jobs), "jobs": jobs}


def load_previous(path):
    """{url: first_seen} from the last jobs.json, so a role keeps its first date."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {j["url"]: j["first_seen"] for j in json.load(f).get("jobs", [])}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="scan the job boards")
    mode.add_argument("--fixture", metavar="PATH", help="read raw roles from a JSON file")
    parser.add_argument("--out", default=OUT, help="where to write jobs.json")
    args = parser.parse_args(argv)

    roles, failed, boards_total = live_roles() if args.live else fixture_roles(args.fixture)
    now = datetime.datetime.now(datetime.timezone.utc)
    jobs = to_jobs(roles, load_previous(args.out), now.date().isoformat())
    data = payload(jobs, "live" if args.live else "fixture", boards_total, failed,
                   now.isoformat(timespec="seconds"))
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"{len(roles)} roles read, {len(jobs)} kept, {boards_total - len(failed)} of {boards_total} boards read"
          + (f"; failed: {', '.join(failed)}" if failed else ""))


if __name__ == "__main__":
    main()
