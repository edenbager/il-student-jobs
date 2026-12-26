"""Readers for the job boards: each one yields (company, title, location, link, description function).

The boards have public data feeds, or a web page with the job list inside its script.
Network: www.amazon.jobs, *.myworkdayjobs.com, boards-api.greenhouse.io, api.lever.co, api.ashbyhq.com,
         www.comeet.com, company.plarium.com
"""
import html
import json
import re
import subprocess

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
          "altair-semi/88.003",  # Sony Semiconductor Israel
          # other Israeli tech firms
          "team8/61.003", "port/59.004", "vastdata/43.001", "kelatechnologies/2A.007",
          "upwind/49.004", "biocatch/03.00E", "drivenets/72.006", "classiq/F7.008",
          "cognyte/f2.009", "infinidat/D6.003", "comm-it/76.008", "insightec/4A.004",
          "thetaray/72.00F", "inmanage/B7.006"]

# Title words. export_site.suitable() uses TECH and OTHER_FIELD: a role must be technical and not of another field.
JUNIOR = re.compile(r"\b(student|intern|internship|junior|jr|graduate|entry[- ]level)\b", re.I)  # for comeet() below
TECH = re.compile(
    # software
    r"software|\bsw\b|developer|programmer|web develop|back[- ]?end|front[- ]?end|full[- ]?stack|embedded|firmware|"
    # testing
    r"automation|\bqa\b|quality assurance|test|verification|validation|"
    # data and AI
    r"data|algorithm|\bai\b|\bml\b|\bnlp\b|machine learning|deep learning|\bbi analyst|"
    # support, systems, cloud and security
    r"support|help ?desk|\bnoc\b|\bsoc\b|\bit\b|computer|system|integration|\bnetwork(ing)? engineer|"
    r"cloud|devops|\bsre\b|site reliability|solutions? architect|cyber|security|"
    # hardware and chips
    r"hardware|\bhw\b|\bchip\b|\bvlsi\b|\basic\b|\bfpga\b|\brtl\b|\bdft\b|\bdsp\b|"
    r"\b(board|physical|logic|analog|circuit) design", re.I)
OTHER_FIELD = re.compile(
    # degrees and kinds of engineering
    r"\bphd\b|\bmba\b|mechanical|chemical|material|industrial|practical engineer|\bcnc\b|\bplc\b|"
    # office work
    r"legal|marketing|sales(?!force)|supply chain|buyer|procurement|purchasing|finance|financial analyst|account|"
    r"\bhr\b|human resources|recruiter|talent acquisition|\badministrative\b", re.I)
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


# Each source yields the same shape: (company, title, location, link, function that returns the description).
# The description is a function, so nothing is downloaded for it until it is called. This site never calls it:
# it filters by title only.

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
                path = j.get("externalPath") or ""
                where = j.get("locationsText") or ""
                if country:  # already filtered to Israel. The city can be only in the address: /job/IL---Petah-Tikva/...
                    where += " " + "/".join(path.split("/")[:3]).replace("-", " ") + ", Israel"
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
