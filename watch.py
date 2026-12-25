"""Job watch: NEW student and junior tech roles in Israel, read from company career sites.

Why: the daily job tick reads only LinkedIn Easy Apply, and that pool ran dry (HANDOFF.md 25.11).
Big companies post student roles on their own career sites, which have public data feeds.

Run:   python3 -I job-watch/watch.py        (prints only roles not seen before)
Test:  python3 job-watch/test_watch.py
Network: www.amazon.jobs, *.myworkdayjobs.com, boards-api.greenhouse.io, api.lever.co, api.ashbyhq.com,
         www.comeet.com, company.plarium.com
Nothing is sent anywhere. Applying stays Eden's own click.
"""
import datetime
import html
import json
import os
import re
import subprocess

# Eden graduates by September 2027 (his answer, 14.11.2026), so at most 2 semesters are left (Claude's reading).
GRADUATION = datetime.date(2027, 9, 30)
SEMESTERS_LEFT = 2
# "at least 1.5 years remaining", "3 full semesters remaining", "one year left", "2 semesters ... before graduation"
STUDY_LEFT = re.compile(r"\b(\d(?:\.5)?|one|two|three|four)\+?\s*(?:full\s+)?(semesters?|years?)\b"
                        r"(?=.{0,60}?(?:remaining|\bleft\b|until graduat|before graduat))", re.I)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
         "nine": 9, "ten": 10}
# "3+ years", "2-4 yrs", "three years". In a range, "low" is the first number: the least the role asks.
NUMBER = r"(?:\d{1,2}(?:\.\d)?|" + "|".join(WORDS) + ")"
YEARS = re.compile(rf"(?<![\w.])(?P<low>{NUMBER})\s*\+?(?:\s*(?:-|–|—|to)\s*{NUMBER}\s*\+?)?\s*(?:years?|yrs?)\b", re.I)
# A company talking about itself ("We have 15 years of experience") asks nothing of Eden.
BOAST = re.compile(r"\b(we have|we[’']ve|we bring|our (team|company|studio) (has|brings))\b[^.]{0,30}$", re.I)

HERE = os.path.dirname(os.path.abspath(__file__))
SEEN = os.path.join(HERE, "..", "tmp", "job-watch-seen.json")
FOUND = os.path.join(HERE, "FOUND.md")

# Workday career sites: (company, server number, site name). All three come from the site's web address.
# Dell is left out: its feed answered HTTP 422 on 25.11.2026.
WORKDAY = [("nvidia", "wd5", "NVIDIAExternalCareerSite"), ("intel", "wd1", "External"),
           ("marvell", "wd1", "MarvellCareers"),
           ("hp", "wd5", "ExternalCareerSite"), ("motorolasolutions", "wd5", "Careers"),
           ("salesforce", "wd12", "External_Career_Site"), ("amat", "wd1", "External"),
           ("kla", "wd1", "Search"), ("broadcom", "wd1", "External_Career")]
# Smaller companies. Each name below returned jobs when probed on 25.11.2026.
GREENHOUSE = ["wizinc", "taboola", "similarweb", "fireblocks", "riskified", "jfrog", "axonius", "catonetworks",
              "forter", "gongio", "appsflyer", "payoneer", "transmitsecurity", "orcasecurity", "pagaya", "via",
              "yotpo", "bigid", "nice", "sentinellabs", "datadog", "mongodb", "elastic", "torq", "island",
              "nanit", "zscaler", "bringg", "augury", "playtikaltd"]  # playtikaltd = games
LEVER = ["walkme", "cloudinary", "logz"]
ASHBY = ["eon", "oligo", "sola", "wonderful", "redis", "snyk", "ramp", "moonactive"]  # moonactive = games
# Companies on Comeet: the end of each board's address, after comeet.com/jobs/.
COMEET = ["overwolf/B1.001", "superplay/28.003", "papayagaming/46.00B", "pazu/67.001",  # games
          "altair-semi/88.003",  # altair-semi = Sony Semiconductor Israel (chips), Eden's dream company
          # other Israeli tech firms
          "team8/61.003", "port/59.004", "vastdata/43.001", "kelatechnologies/2A.007",
          "upwind/49.004", "biocatch/03.00E", "drivenets/72.006", "classiq/F7.008",
          "cognyte/f2.009", "infinidat/D6.003", "comm-it/76.008", "insightec/4A.004",
          "thetaray/72.00F", "inmanage/B7.006"]
# Companies where every role in Israel is reported, whatever its title (Eden, 25.11: any role in gaming,
# to get in; and any job at Sony).
GAMES = {"playtikaltd", "moonactive", "plarium", "superplay", "overwolf", "papayagaming", "pazu"}
DREAM = {"altair-semi"} | GAMES

# Title rules. A role must sound junior AND technical, and must not be another field.
JUNIOR = re.compile(r"\b(student|intern|internship|junior|jr|graduate|entry[- ]level)\b", re.I)
TECH = re.compile(r"software|developer|automation|\bqa\b|quality assurance|test|verification|validation|data|"
                  r"\bai\b|machine learning|devops|\bnoc\b|support|\bit\b|cyber|security|integration|computer|"
                  r"backend|full[- ]?stack|algorithm|cloud|solutions? architect|system", re.I)
OTHER_FIELD = re.compile(r"\bphd\b|\bmba\b|legal|mechanical|chemical|material|industrial|practical engineer|"
                         r"marketing|sales|supply chain|buyer|finance|account|\bhr\b|human resources", re.I)
ISRAEL = re.compile(r"israel|tel[ -]?aviv|herzl|petah|petach|ramat|ra.?anana|haifa|jerusalem|netanya|rehovot|"
                    r"be.?er.?sheva|yokne|hod hasharon|kfar saba|caesarea|kiryat|yavne|ness ziona|migdal",
                    re.I)  # no bare "IL": that is also Illinois


def read(url, *options):
    """Download one web address with curl and return its text."""
    return subprocess.run(["curl", "-sS", "--fail", "-m", "40", *options, url],
                          capture_output=True, encoding="utf-8", check=True).stdout


def fetch(url, body=None):
    """Read a JSON feed. A body turns the request into a POST (Workday needs that)."""
    options = ["-H", "Accept: application/json"]
    if body is not None:
        options += ["-H", "Content-Type: application/json", "-d", json.dumps(body)]
    return json.loads(read(url, *options))


def plain(text):
    """Turn a job description into plain text: one requirement per line, no HTML tags."""
    text = html.unescape(text or "")
    text = re.sub(r"<(br|/p|/li|/div|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t\xa0]+", " ", text)


def described(text):
    """Plain text of a description cut out of a web page. A blank one would pass every rule,
    so it counts as unread."""
    result = plain(text)
    if not result.strip():
        raise ValueError("empty description")
    return result


def wanted(title, location, company=""):
    """True for a junior technical role in Israel. A dream company: any role in Israel."""
    if not ISRAEL.search(location or ""):
        return False
    if company in DREAM:  # Eden wants any job there, so the title rules do not apply
        return True
    return bool(JUNIOR.search(title) and TECH.search(title) and not OTHER_FIELD.search(title))


def too_little_time(number, unit, today):
    """True when a role asks for more study time than Eden has left."""
    need = WORDS.get(number.lower()) or float(number)
    if unit.lower().startswith("semester"):
        return need > SEMESTERS_LEFT
    months_left = (GRADUATION.year - today.year) * 12 + GRADUATION.month - today.month
    return need * 12 > months_left


def experience_asked(lines):
    """The words around the first ask for 2 or more years of work experience, or None."""
    for line in lines:
        for m in YEARS.finditer(line):
            low = m["low"].lower()
            if not 2 <= float(WORDS.get(low, low)) < 20:
                continue
            before = line[:m.start()]
            if BOAST.search(before) or re.match(r"\W*(of )?experience, we\b", line[m.end():], re.I):
                continue
            # "experience" can follow the years or lead them ("Experience: 3+ years"). A bullet that
            # starts with "6+ years" is a requirement even without the word.
            if ("experience" in line[m.end():m.end() + 70].lower()
                    or re.search(r"experience\s*(:|-|–|—|of)\s*(at least\s*|minimum\s*)?$", before, re.I)
                    or ("+" in m[0] and re.fullmatch(r"[\W_]*", before))):
                return line[max(0, m.start() - 80):m.end() + 80]
    return None


def verdict(title, text, today=None):
    """Sort one description by Eden's rules. Returns (label, the words that decided it)."""
    today = today or datetime.date.today()
    lines = [line.strip() for line in text.split("\n") if line.strip()]

    def first(pattern):
        """The words around the first match, so Eden can see why."""
        for line in lines:
            m = re.search(pattern, line, re.I)
            if m:
                return line[max(0, m.start() - 80):m.end() + 80]
        return None

    # \b keeps "transcript" from matching "transcription apps" (a false skip seen on Marvell, 25.11).
    hit = first(r"grade[ -]?sheet|grades? transcript|\btranscripts?\b|\bgpa\b|grade average|גיליון ציונים|ממוצע ציונים")
    if hit:
        return "SKIP grades", hit
    hit = experience_asked(lines)
    if hit:
        return "SKIP experience", hit
    for line in lines:
        for m in STUDY_LEFT.finditer(line):
            words = line[max(0, m.start() - 80):m.end() + 80]
            if too_little_time(m.group(1), m.group(2), today):
                return "SKIP graduates too soon", words
            return "CHECK graduation date", words
    # A line that opens with a master's and says "(required)" shuts out a first-degree student.
    hit = first(r"^\W*(m\.?sc\.?|master.?s)( degree)? in\b.{0,200}\(required\)")
    if hit:
        return "SKIP finished degree", hit
    # A non-student role that asks for a degree, and never mentions students, wants a graduate.
    if not re.search(r"student|intern", title, re.I) and not re.search(r"student|enrolled|pursuing|candidate for", text, re.I):
        # The bracket part covers "BSc (or higher) in" (a false open seen on Altair, 25.11).
        hit = first(r"(bachelor.?s?|b\.?sc\.?|ba/bs)(\s*/\s*(master.?s|m\.?sc\.?))?( degree)?( \([^)]*\))? in\b")
        if hit:
            return "SKIP finished degree", hit
    hit = first(r"graduat\w+ (date|in 20\d\d|by 20\d\d|between)")
    if hit:
        return "CHECK graduation date", hit
    return "OPEN", ""


# Each source yields the same shape: (company, title, location, link, function that returns the description).
# The description is a function so it is downloaded only for a role that is new and wanted.

def amazon():
    seen_links = set()
    for query in ("student", "intern", "junior"):
        data = fetch("https://www.amazon.jobs/en/search.json?normalized_country_code%5B%5D=ISR"
                     f"&base_query={query}&result_limit=100")
        for j in data["jobs"]:
            link = "https://www.amazon.jobs" + j["job_path"]
            if link in seen_links:
                continue
            seen_links.add(link)
            text = "\n".join(j.get(k) or "" for k in ("description", "basic_qualifications", "preferred_qualifications"))
            yield "amazon", j["title"], f"{j.get('city')}, Israel", link, lambda t=text: plain(t)


def israel_filter(facets):
    """Workday answers with its filter list. Find the filter whose label is exactly 'Israel'."""
    for facet in facets:
        for value in facet.get("values", []):
            if value.get("descriptor") == "Israel" and "id" in value:
                return {facet["facetParameter"]: [value["id"]]}
            found = israel_filter([value]) if "values" in value else None
            if found:
                return found
    return None


def workday(company, server, site):
    base = f"https://{company}.{server}.myworkdayjobs.com"
    api = f"{base}/wday/cxs/{company}/{site}"
    first = fetch(api + "/jobs", {"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    country = israel_filter(first.get("facets", []))
    # With a country filter, read every Israel job. Without one, search for the words instead.
    searches = [(country, "")] if country else [({}, "student israel"), ({}, "intern israel"), ({}, "junior israel")]
    for facets, words in searches:
        offset, total = 0, 1
        while offset < min(total, 600):
            page = fetch(api + "/jobs", {"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": words})
            # Workday sends the real total on the first page only; later pages say 0.
            if offset == 0:
                total = page.get("total", 0)
            for j in page.get("jobPostings", []):
                path = j.get("externalPath", "")
                where = "Israel" if country else j.get("locationsText", "")
                if not ISRAEL.search(where):  # "2 Locations": the place is only in the web address
                    where = path
                yield (company, j.get("title", ""), where, f"{base}/{site}{path}",
                       lambda p=path: plain(fetch(api + p)["jobPostingInfo"]["jobDescription"]))
            offset += 20


def greenhouse(board):
    api = f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs"
    for j in fetch(api)["jobs"]:
        yield (board, j["title"], (j.get("location") or {}).get("name"), j["absolute_url"],
               lambda i=j["id"]: plain(html.unescape(fetch(f"{api}/{i}")["content"])))


def lever(board):
    for p in fetch(f"https://api.lever.co/v0/postings/{board}?mode=json"):
        parts = [p.get("descriptionPlain", "")] + [x.get("content", "") for x in p.get("lists", [])]
        parts.append(p.get("additionalPlain", ""))
        yield (board, p["text"], p["categories"].get("location"), p["hostedUrl"],
               lambda t="\n".join(parts): plain(t))


def ashby(board):
    for j in fetch(f"https://api.ashbyhq.com/posting-api/job-board/{board}")["jobs"]:
        yield (board, j["title"], j.get("location"), j["jobUrl"],
               lambda t=j.get("descriptionPlain", ""): plain(t))


def comeet(board):
    """A Comeet job board is a web page with the whole job list written inside its script."""
    page = read(f"https://www.comeet.com/jobs/{board}")
    start = re.search(r"COMPANY_POSITIONS_DATA\s*=\s*", page)
    if not start:  # a closed board redirects elsewhere: report it, do not call it "no jobs"
        raise ValueError("no job list in the page")
    # raw_decode reads one JSON value from that point and ignores the script after it.
    for p in json.JSONDecoder().raw_decode(page, start.end())[0]:
        title = p["name"]
        # Comeet has its own level field. Writing it into the title lets the title rules see it.
        if p.get("experience_level") == "Entry-level" and not JUNIOR.search(title):
            title += " (Entry-level)"
        place = p.get("location") or {}
        where = place.get("name") or ""
        # The name can be only "Tel-Aviv" or an office nickname, so the country code adds the word.
        if place.get("country") == "IL" and "israel" not in where.lower():
            where += ", Israel"
        details = (p.get("custom_fields") or {}).get("details") or []
        text = "\n".join(d.get("value") or "" for d in details)
        yield (board.split("/")[0], title, where, p["url_comeet_hosted_page"],
               lambda t=text: described(t))


def next_data(page):
    """Plarium's site (built with Next.js) sends its data as pieces of a JavaScript string.
    Join the pieces back into one text."""
    pieces = re.findall(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)', page)
    return "".join(json.loads(piece) for piece in pieces)


def objects(data, opening):
    """Every JSON object in the data that begins with `opening`."""
    return [json.JSONDecoder().raw_decode(data, m.start())[0] for m in re.finditer(re.escape(opening), data)]


def long_text(data, value):
    """A long text is sent apart: the section holds only a pointer such as "$12", and elsewhere
    the data holds "12:T<size>,<text>". The size counts bytes, written in base 16, not letters."""
    pointer = re.fullmatch(r"\$([0-9a-f]+)", value or "")
    if not pointer:
        return value or ""
    start = re.search(rf"(?<![0-9a-f]){pointer[1]}:T([0-9a-f]+),", data)
    if not start:  # judging a job without its requirements would call it open
        raise ValueError("long text not in the page")
    return data[start.end():].encode()[:int(start[1], 16)].decode()


def plarium_description(url):
    data = next_data(read(url))
    return described("\n".join(f"{s.get('header') or ''}\n{long_text(data, s.get('text'))}"
                               for s in objects(data, '{"header":')))


def plarium():
    base = "https://company.plarium.com/en"
    jobs = objects(next_data(read(base + "/career/")), '{"slug":')
    if not jobs:
        raise ValueError("no vacancies in the page")
    for j in jobs:
        link = base + j["link"]["as"]
        places = j["location"] + (j.get("remoteLocation") or [])
        yield ("plarium", j["title"], ", ".join(places), link, lambda u=link: plarium_description(u))


# What a dead site or a changed feed raises.
FEED_ERRORS = (subprocess.CalledProcessError, ValueError, KeyError, TypeError, AttributeError)


def collect(sources, seen):
    """Run every source. Return (new roles, failed sites, unread postings).
    One dead site or posting must not hide the others."""
    new, failed, unread = [], [], []
    for name, source in sources:
        try:
            for company, title, location, link, describe in source():
                if link in seen or not wanted(title, location, company):
                    continue
                try:
                    label, why = verdict(title, describe())
                except FEED_ERRORS as error:
                    unread.append(f"{link} ({type(error).__name__})")
                    continue
                seen.add(link)  # only after the description was read, so a failed read is tried again
                new.append((label, company, title, location, link, why))
        except FEED_ERRORS as error:
            failed.append(f"{name}: {type(error).__name__}")
    return new, failed, unread


def report(new):
    """One block per label, best first."""
    order = ["OPEN", "CHECK graduation date", "SKIP graduates too soon", "SKIP grades", "SKIP experience",
             "SKIP finished degree"]
    out = []
    for label in order:
        rows = [r for r in new if r[0] == label]
        if rows:
            out.append(f"\n### {label} ({len(rows)})")
        for _, company, title, location, link, why in sorted(rows, key=lambda r: (r[1], r[2])):
            out.append(f"- {company}: {title.strip()} | {location} | {link}")
            if why:
                out.append(f"  - line: {why[:200]}")
    return "\n".join(out)


def main():
    sources = [("amazon", amazon), ("plarium", plarium)]
    sources += [(c, lambda c=c, s=s, n=n: workday(c, s, n)) for c, s, n in WORKDAY]
    for boards, reader in ((GREENHOUSE, greenhouse), (LEVER, lever), (ASHBY, ashby), (COMEET, comeet)):
        sources += [(b, lambda b=b, r=reader: r(b)) for b in boards]

    seen = set(json.load(open(SEEN))) if os.path.exists(SEEN) else set()
    new, failed, unread = collect(sources, seen)
    stamp = datetime.datetime.now().strftime("%d.%m.%Y %H:%M")
    summary = f"job watch {stamp}: {len(new)} new roles, {len(sources) - len(failed)} of {len(sources)} sites read"
    if failed:
        summary += "; failed: " + ", ".join(failed)
    if unread:
        summary += "; unread postings (tried again next run): " + ", ".join(unread)
    print(summary + report(new))
    if new:
        with open(FOUND, "a") as f:
            f.write(f"\n## {summary}\n{report(new)}\n")
    os.makedirs(os.path.dirname(SEEN), exist_ok=True)
    with open(SEEN, "w") as f:
        json.dump(sorted(seen), f)


if __name__ == "__main__":
    main()
