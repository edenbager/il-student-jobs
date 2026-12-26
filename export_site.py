"""Build docs/jobs.json: student and junior tech roles in Israel, for the static job board.

Usage:
    python3 export_site.py --live               # scan the job boards
    python3 export_site.py --fixture FILE.json  # offline: read raw roles from a file

The board readers are in watch.py.
"""
import argparse
import datetime
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # watch.py sits next to this file
import watch  # noqa: E402

OUT = os.path.join(HERE, "docs", "jobs.json")
KEEP_DAYS = 7  # how long the roles of a board that can't be read stay on the page

# A role is kept when its title says it is for students or juniors, or when it is an
# entry-type role (QA, NOC, support, automation) that does not ask for a senior person.
ENTRY = re.compile(r"\b(student|intern|internship|junior|jr|graduate|grad|entry)\b", re.I)
# "Interns" is here and not above: "Head of Students IT Programs" is not a role for a student.
ENTRY_TYPE = re.compile(r"\b(qa|noc|support|automation|students|interns|graduates)\b", re.I)
SENIOR = re.compile(r"\b(senior|sr|experienced|lead|leader|principal|staff|manager|head|director|architect|vp|"
                    r"ii|iii|iv|tier[ -]?3)\b", re.I)  # "Engineer III", "Tier 3": not entry level
TIER_1 = re.compile(r"\btier[ -]?1\b", re.I)
TIER_2 = re.compile(r"\btier[ -]?2\b", re.I)
# "Team Lead - Internship Program" runs the program. An architect does not: "Architect - Graduate Program" is junior.
PROGRAM = re.compile(r"\b(student|intern|internship|graduate|grad)s? program(s|me|mes)?\b", re.I)
RUNS_PROGRAM = re.compile(r"\b(senior|sr|lead|leader|principal|staff|manager|head|director|vp)\b", re.I)

# First match wins, so QA comes before the wider "engineer" words.
CATEGORIES = [
    ("QA/Automation", re.compile(r"\bqa\b|quality|\btest|automation|verification|validation", re.I)),
    ("Support/NOC", re.compile(r"support|\bnoc\b|help ?desk|\bit\b|technician", re.I)),
    ("AI/Data", re.compile(r"\bai\b|\bml\b|machine learning|data|algorithm|computer vision|\bnlp\b", re.I)),
    ("Backend/SW", re.compile(r"software|\bsw\b|developer|back[- ]?end|front[- ]?end|full[- ]?stack|engineer|devops|"
                              r"cloud|programmer|firmware|embedded|\bsre\b|web develop", re.I)),
]

CITIES = [
    ("Tel Aviv", r"tel[ -]?aviv"), ("Herzliya", r"herzl"), ("Petah Tikva", r"petah|petach"),
    ("Ramat Gan", r"ramat[ -]?gan"), ("Ra'anana", r"ra.?anana"), ("Haifa", r"haifa"),
    ("Jerusalem", r"jerusalem"), ("Netanya", r"netanya"), ("Rehovot", r"rehovot"),
    ("Be'er Sheva", r"be.?er.?sheva"), ("Yokneam", r"yokne"), ("Hod HaSharon", r"hod hasharon"),
    ("Kfar Saba", r"kfar saba"), ("Caesarea", r"caesarea"), ("Yavne", r"yavne"),
    ("Ness Ziona", r"ness ziona"), ("Kiryat Gat", r"kiryat gat"), ("Migdal HaEmek", r"migdal|mig.?haemek"),
]

# Board names that do not read well as company names.
COMPANY_NAMES = {"altair-semi": "Sony Semiconductor Israel", "wizinc": "Wiz", "playtikaltd": "Playtika",
                 "catonetworks": "Cato Networks", "gongio": "Gong", "logz": "Logz.io", "amat": "Applied Materials",
                 "hp": "HP", "kla": "KLA", "nice": "NICE", "sentinellabs": "SentinelOne", "bigid": "BigID",
                 "jfrog": "JFrog", "appsflyer": "AppsFlyer", "mongodb": "MongoDB", "nvidia": "NVIDIA",
                 "walkme": "WalkMe", "moonactive": "Moon Active", "superplay": "SuperPlay",
                 "papayagaming": "Papaya Gaming", "vastdata": "VAST Data", "drivenets": "DriveNets",
                 "biocatch": "BioCatch", "thetaray": "ThetaRay", "inmanage": "InManage", "comm-it": "Comm-IT"}


def is_senior(title):
    """A Tier 2 role is senior, unless it is also Tier 1: "NOC Tier-1/Tier-2 Engineer"."""
    return bool(SENIOR.search(title)) or bool(TIER_2.search(title) and not TIER_1.search(title))


def suitable(title, location):
    """True for a tech role in Israel that a student or junior can apply to."""
    if not watch.ISRAEL.search(location or ""):
        return False
    if watch.OTHER_FIELD.search(title) or not watch.TECH.search(title):
        return False
    if RUNS_PROGRAM.search(title):
        title = PROGRAM.sub("", title)  # the program's name does not make the role junior
    if ENTRY.search(title):
        return True
    return bool(ENTRY_TYPE.search(title)) and not is_senior(title)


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


def role_id(url):
    """The url, without the title that Comeet writes into it: a renamed role is still the same role."""
    return re.sub(r"(comeet\.com/jobs/[^/]+/[^/]+)/[^/]+/", r"\1/", url)


def to_jobs(roles, previous, today):
    """roles: (company, title, location, url) tuples. previous: {role_id: first_seen} from the last run.
    Returns the kept roles as dicts, newest first, one per url."""
    jobs = {}
    for company, title, location, url in roles:
        if not all(isinstance(text, (str, type(None))) for text in (title, location, url)):
            continue  # one posting with a number or a list as its title must not stop the whole scan
        title = (title or "").strip()
        if not url or url in jobs or not url.startswith(("https://", "http://")) or not suitable(title, location):
            continue
        jobs[url] = {"company": company_name(company), "title": title, "category": category(title),
                     "city": city_of(title, location), "url": url, "first_seen": previous.get(role_id(url), today)}
    return newest_first(jobs.values())


def sources():
    """(name, reader) for every board in watch.py."""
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
            detail = (getattr(error, "stderr", None) or "").strip()  # curl's own words, such as "error: 429"
            failed.append(f"{name}: {type(error).__name__}" + (f" ({detail})" if detail else ""))
    return roles, failed, len(boards)


def keep_unread(old, failed, now):
    """A board that failed this time has not closed its roles. Return its roles from the last file and
    {board: when it was last read}, for boards read in the last KEEP_DAYS days."""
    last_read, companies = {}, set()
    for board in (line.split(":")[0] for line in failed):
        when = old.get("boards_last_read", {}).get(board)
        if when is None:
            was_failed = any(line.split(":")[0] == board for line in old.get("boards_failed", []))
            when = None if was_failed else old.get("generated_at")
        if when and now - datetime.datetime.fromisoformat(when) <= datetime.timedelta(days=KEEP_DAYS):
            last_read[board] = when
            companies.add(company_name(board.split("/")[0]))  # Comeet boards look like "port/59.004"
    return [j for j in old.get("jobs", []) if j["company"] in companies], last_read


def fixture_roles(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return [(r["company"], r["title"], r["location"], r["url"]) for r in data["roles"]], [], 0


def payload(jobs, source, boards_total, failed, now):
    return {"generated_at": now, "source": source, "boards_total": boards_total,
            "boards_failed": failed, "count": len(jobs), "jobs": jobs}


def load_old(path):
    """The last jobs.json, or an empty one on the first run."""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def newest_first(jobs):
    return sorted(jobs, key=lambda j: (j["first_seen"], j["company"], j["title"]), reverse=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="scan the job boards")
    mode.add_argument("--fixture", metavar="PATH", help="read raw roles from a JSON file")
    parser.add_argument("--out", default=OUT, help="where to write jobs.json")
    args = parser.parse_args(argv)

    roles, failed, boards_total = live_roles() if args.live else fixture_roles(args.fixture)
    if args.live and len(failed) == boards_total:
        # Fail, so the run turns red. Otherwise the page would be empty after KEEP_DAYS days and nobody would know.
        raise SystemExit(f"No job board could be read, {args.out} is unchanged. First error: {failed[0]}")
    now = datetime.datetime.now(datetime.timezone.utc)
    old = load_old(args.out)
    first_seen = {role_id(j["url"]): j["first_seen"] for j in old.get("jobs", [])}  # a role keeps its first date
    jobs = to_jobs(roles, first_seen, now.date().isoformat())
    kept, last_read = keep_unread(old, failed, now)
    read = {j["url"] for j in jobs}
    jobs = newest_first(jobs + [j for j in kept if j["url"] not in read])
    data = payload(jobs, "live" if args.live else "fixture", boards_total, failed,
                   now.isoformat(timespec="seconds"))
    if last_read:
        data["boards_last_read"] = last_read
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"{len(roles)} roles read, {len(jobs)} kept, {boards_total - len(failed)} of {boards_total} boards read"
          + (f"; failed: {', '.join(failed)}" if failed else ""))


if __name__ == "__main__":
    main()
