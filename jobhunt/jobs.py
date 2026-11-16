#!/usr/bin/env python3
"""Job discovery engine, phase 1. Python 3.9+ standard library + the system curl (macOS, Linux and Windows 10+ all ship it).

  python jobs.py serve        stay running and do a full run at the times in config.json -> schedule (Tehran time by default)
  python jobs.py run          one run now: fetch every source, score, write inbox/<date>.md + inbox.md, send new jobs to Telegram
  python jobs.py inbox --all  rebuild inbox.md from everything stored, including jobs already shown
  python jobs.py sources      how many jobs each source has contributed so far
  python jobs.py chatid       print the Telegram chat ids that have messaged the bot (fills secrets.json -> telegram.chat_id)
  python jobs.py rescore      re-score everything stored after changing keywords or weights (no Telegram resend)

config.json holds the tunables and is committed; secrets.json (gitignored, see secrets.example.json) holds API keys and
the Telegram token and is merged over it. An empty key just skips that source.
"""
import datetime as dt, email.utils, hashlib, html, json, re, sqlite3, subprocess, sys, time, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from eligibility import hard_exclusion, location_path, IRAN_REMOTE_LOCATION
from applications import DIRECT_SOURCES

HERE = Path(__file__).resolve().parent


def _config():
    cfg = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
    secrets = HERE / "secrets.json"
    if secrets.exists():
        for k, v in json.loads(secrets.read_text(encoding="utf-8")).items():
            cfg[k] = {**cfg.get(k, {}), **v} if isinstance(v, dict) else v
    return cfg


CFG = _config()
for _stream in (sys.stdout, sys.stderr):        # Windows consoles default to cp1252, which cannot print Persian titles
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)


def _tz():
    """Fixed UTC offset from config. Iran has had no daylight saving since 2022, so +03:30 is exact all year."""
    off = CFG.get("schedule", {}).get("utc_offset", "+03:30")
    sign, hh, mm = (-1 if off.startswith("-") else 1), int(off[1:3]), int(off[4:6])
    return dt.timezone(sign * dt.timedelta(hours=hh, minutes=mm))
KW_FA = CFG["keywords"] + CFG.get("keywords_fa", [])
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36"
TODAY = dt.datetime.now(_tz()).date().isoformat()
LOG = []


def log(msg):
    LOG.append(msg)
    print(msg, file=sys.stderr)


# ---------------------------------------------------------------- fetching
# curl instead of urllib because Python 3.9's LibreSSL fails the TLS handshake on several sites (quera.org).
def fetch(url, data=None, headers=(), retries=2, timeout=45):
    cmd = ["curl", "-sSL", "--max-time", str(timeout), "-A", UA, "-o", "-", "-w", "\n__CODE__%{http_code}",
           "-H", "Accept-Language: en-US,en;q=0.9,fa;q=0.8"]
    for h in headers:
        cmd += ["-H", h]
    if data is not None:
        cmd += ["-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@-"]
    code = "000"
    for attempt in range(retries + 1):
        r = subprocess.run(cmd + [url], input=data, capture_output=True, encoding="utf-8", errors="replace")
        body, _, code = r.stdout.rpartition("\n__CODE__")
        code = code.strip() or "000"
        if code == "200":
            return body
        if attempt < retries and code in ("000", "429", "500", "502", "503", "504"):
            time.sleep(5 if code == "000" else 30)
    raise RuntimeError(f"http {code} {url[:90]}")


def fetch_json(url, data=None, headers=("Accept: application/json",), retries=2, timeout=45):
    body = fetch(url, json.dumps(data) if data is not None else None, headers, retries=retries, timeout=timeout)
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        raise RuntimeError(f"non-JSON response from {url[:90]} (first 200 chars: {body[:200]!r})")


def strip(s):
    s = html.unescape(s or "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def parse_date(s):
    s = str(s or "").strip()
    if re.fullmatch(r"\d{9,13}", s):
        return dt.datetime.fromtimestamp(int(s[:10]), dt.timezone.utc).date().isoformat()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    if m:
        return m.group(1)
    try:
        return email.utils.parsedate_to_datetime(s).date().isoformat()
    except Exception:
        return ""


FA_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def date_from_persian_ago(s):
    s = s.translate(FA_DIGITS)
    n = int(re.search(r"\d+", s).group()) if re.search(r"\d+", s) else 0
    days = n * (30 if "ماه" in s else 7 if "هفته" in s else 1 if "روز" in s else 0)
    return (dt.date.today() - dt.timedelta(days=days)).isoformat()


def job(source, title, company, location, url, posted="", descr="", remote=False):
    return dict(source=source, title=strip(title)[:150], company=strip(company)[:80], location=strip(location)[:100],
                url=(url or "").strip(), posted=parse_date(posted), descr=strip(descr)[:3000], remote=bool(remote))


# ---------------------------------------------------------------- scoring (keywords lifted from the September resume)
SKILLS = {  # title hits count double, description hits once
    "python": 4, "odoo": 5, "django": 3, "fastapi": 3, "flask": 3, "golang": 3, "backend": 2, "back-end": 2, "back end": 2,
    "machine learning": 3, "deep learning": 2, "llm": 2, "pytorch": 2, "tensorflow": 1, "nlp": 1, "langchain": 1,
    "quant": 3, "quantitative": 3, "trading": 2, "algorithmic": 2, "backtest": 2, "hft": 2, "hedge fund": 2, "market data": 1,
    "fintech": 3, "forex": 2, "crypto": 1, "exchange": 1, "payment": 1, "banking": 1, "blockchain": 1, "erp": 2,
    "metatrader": 3, "mt5": 3, "postgres": 1, "postgresql": 1, "sql": 1, "redis": 1, "docker": 1, "celery": 1, "rest": 1,
    "api": 1, "linux": 1, "sqlalchemy": 1, "microservice": 1, "grafana": 1, "prometheus": 1, "sentry": 1,
    "پایتون": 4, "جنگو": 3, "بک‌اند": 2, "بک اند": 2, "بکند": 2, "هوش مصنوعی": 3, "یادگیری ماشین": 3}
TITLE_ONLY = {"go": 3, "ai": 2, "ml": 2, "intern": 1, "internship": 1}   # too ambiguous inside descriptions
COUNTRY_SKILLS = {"data engineer": 4, "data engineering": 4, "data scientist": 4, "data science": 4,
                  "research engineer": 4, "mlops": 4}
BONUS = {"relocation": 4, "relocate": 4, "visa": 4, "sponsorship": 3, "work permit": 3, "blue card": 3, "remote": 2,
         "worldwide": 1, "anywhere": 1}
PENALTY = {"senior": 1, "lead": 1, "staff": 2, "principal": 2, "head of": 3, "manager": 2, "director": 3, "10+ years": 2,
           "us citizen": 4, "us only": 4, "usa only": 4, "united states only": 4, "clearance": 4, "w2": 3}
OTHER_STACK = ["java", "c#", ".net", "php", "ruby", "rails", "node", "nodejs", "react", "angular", "vue", "frontend", "front-end",
               "front end", "ios", "android", "flutter", "swift", "kotlin", "wordpress", "salesforce", "sap", "dynamics", "qa",
               "test engineer", "embedded", "c++", "rust", "scala", "elixir", "unity", "game", "designer", "sales", "marketing",
               "recruiter", "devops", "analyst", "auditor", "administrator", "support", "security", "network", "product", "project"]
NON_TECH = ["legal", "compliance", "auditor", "business development", "sales", "marketing", "recruiter", "accountant",
            "trainer", "training data", "data training", "annotation", "labeling", "labelling", "advocate", "growth", "editing",
            "editor", "customer", "hr", "talent", "finance"]      # penalised even when the title carries a core term
CORE = ["python", "odoo", "django", "fastapi", "flask", "golang", "go", "ai", "ml", "machine learning", "quant", "quantitative",
        "fintech", "پایتون", "جنگو", "هوش مصنوعی"]           # a core term in the title switches off the other-stack penalty
ROLE = (r"python|django|fastapi|flask|odoo|golang|backend|back-end|back end|software|developer|engineer|programmer|quant|intern|"
        r"machine learning|scientist|research|\bml\b|\bai\b|\bgo\b|برنامه|توسعه|بک|پایتون|جنگو|نرم|هوش مصنوعی|کارآموز")


def has(word, text):
    if word.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text) is not None
    return word in text


def score(j):
    t, d = j["title"].lower(), (j["descr"] or "").lower()
    full = t + " " + d
    if hard_exclusion(dict(j, source="", location="")):
        return -99
    if not re.search(ROLE, t):
        return -99                       # title does not look like a software / AI / quant job
    reg = region(j)
    skills = {**SKILLS, **COUNTRY_SKILLS} if reg in COUNTRIES else SKILLS
    s = sum(w * 2 if has(k, t) else w if has(k, d) else 0 for k, w in skills.items())
    s += sum(w * 2 for k, w in TITLE_ONLY.items() if has(k, t))
    # The language is written Go; lower-case "go" in ordinary prose should not earn a bonus.
    if reg in COUNTRIES and re.search(r"\bGo\b", j["descr"] or "") and not has("go", t) and not has("golang", full):
        s += 3
    s = min(s, 20)
    s += sum(w for k, w in BONUS.items() if has(k, full))
    s -= sum(w for k, w in PENALTY.items() if has(k, t))
    if not any(has(k, t) for k in CORE):
        s -= 3 * sum(1 for k in OTHER_STACK if has(k, t))   # someone else's stack in the title
    s -= 4 * sum(1 for k in NON_TECH if has(k, t))          # not an engineering job, whatever the buzzwords
    if j.get("remote"):
        s += 1
    if reg == "Gulf":
        s += 2                           # priority region with a thin market
    if reg == "USA" and not j.get("remote"):
        s -= 3                           # no US work visa
    if any(has(k, j["location"].lower()) for k in ("us only", "usa only", "us citizen", "united states only")):
        s -= 4
    return s


# Explicit country names take precedence over cities and ambiguous codes (NL is also a Canadian province).
COUNTRIES = {
    "Netherlands": ("nl", r"netherlands|nederland", r"amsterdam|rotterdam|utrecht|the hague|den haag|eindhoven|delft|groningen|leiden|haarlem|tilburg|breda|arnhem|nijmegen|almere|amersfoort|enschede|maastricht|zaandam|hilversum|s-hertogenbosch|den bosch|zwolle|leeuwarden|apeldoorn|north holland|south holland"),
    "Germany": ("de", r"germany|deutschland", r"berlin|munich|münchen|hamburg|frankfurt|cologne|köln|düsseldorf|dusseldorf|stuttgart|dortmund|leipzig|dresden|bonn|karlsruhe|heidelberg|nuremberg|nürnberg"),
    "Canada": ("ca", r"canada", r"toronto|vancouver|montreal|montréal|ottawa|calgary|edmonton|waterloo|quebec|québec|winnipeg|halifax|ontario|british columbia"),
    "Belgium": ("be", r"belgium|belgië|belgie|belgique|belgien", r"brussels|bruxelles|brussel|antwerp|antwerpen|ghent|gent|leuven|liege|liège|namur|bruges|brugge|mechelen|louvain"),
    "Australia": ("au", r"australia", r"sydney|melbourne|brisbane|perth|adelaide|canberra|hobart|gold coast|new south wales"),
    "New Zealand": ("nz", r"new zealand|aotearoa", r"auckland|wellington|christchurch|dunedin|tauranga|waikato|warkworth|mahia"),
    "Finland": ("fi", r"finland|suomi", r"helsinki|espoo|tampere|oulu|turku|vantaa|jyväskylä|jyvaskyla"),
    "Sweden": ("se", r"sweden|sverige", r"stockholm|gothenburg|göteborg|goteborg|malmö|malmo|uppsala|lund|linköping|linkoping|västerås|vasteras"),
    "Norway": ("no", r"norway|norge|noreg", r"oslo|bergen|trondheim|stavanger|tromsø|tromso|lysaker|fornebu"),
    "Denmark": ("dk", r"denmark|danmark", r"copenhagen|københavn|kobenhavn|aarhus|århus|odense|aalborg|ålborg|lyngby|frederiksberg"),
    "Singapore": ("sg", r"singapore", r"singapore"),
    "Malaysia": ("my", r"malaysia", r"kuala lumpur|selangor|penang|george town|johor bahru|putrajaya|cyberjaya"),
}
COUNTRIES = {name: (code, re.compile(r"(?<!\w)(?:" + names + r")(?!\w)"),
                    re.compile(r"(?<!\w)(?:" + cities + r")(?!\w)"))
             for name, (code, names, cities) in COUNTRIES.items()}
COUNTRY_NAMES = {code: name for name, (code, _, _) in COUNTRIES.items()}
COUNTRY_NAMES.update({"us": "USA", "ae": "United Arab Emirates", "om": "Oman", "qa": "Qatar",
                      "sa": "Saudi Arabia", "kw": "Kuwait", "bh": "Bahrain"})

REGIONS = [
    ("Iran", r"iran|ایران", r"tehran|تهران|isfahan|shiraz|mashhad|tabriz|karaj"),
    ("Gulf", r"uae|united arab emirates|emirates|oman|kuwait|qatar|saudi|saudi arabia|bahrain",
     r"dubai|abu dhabi|sharjah|muscat|doha|riyadh|jeddah|dammam|manama|gcc|middle east|mena"),
    ("Turkey", r"turkey|türkiye", r"istanbul|ankara|izmir"),
    ("Europe", r"germany|portugal|spain|poland|austria|switzerland|france|belgium|ireland|uk|united kingdom|sweden|denmark|norway|finland|estonia|czech|hungary|luxembourg|malta|cyprus|italy|lithuania|romania|bulgaria|croatia|serbia|greece",
     r"berlin|munich|hamburg|lisbon|barcelona|madrid|warsaw|krakow|vienna|zurich|paris|brussels|dublin|london|stockholm|copenhagen|oslo|helsinki|tallinn|prague|budapest|limassol|milan|vilnius|athens|europe|eu|emea"),
    ("Remote", r"remote|anywhere|worldwide|global|distributed", ""),
    ("USA", r"united states|usa|us|california|texas|washington|florida",
     r"new york|san francisco|seattle|boston|chicago|austin|denver|los angeles|miami|atlanta|nyc|bay area|on-site"),
]
REGIONS = [(name, re.compile(r"(?<!\w)(?:" + countries + r")(?!\w)"),
            re.compile(r"(?<!\w)(?:" + countries + ("|" + cities if cities else "") + r")(?!\w)"))
           for name, countries, cities in REGIONS]
IRAN_SOURCES = ("jobinja", "jobvision", "quera", "ponisha", "parscoders")


def region(j):
    if j["source"] in IRAN_SOURCES:
        return "Iran"
    raw_location = j["location"].strip()
    location = raw_location.lower()
    for name, (_, names, _) in COUNTRIES.items():
        if names.search(location):
            return name
    if IRAN_REMOTE_LOCATION.search(location):
        return "Remote"
    for name, country_names, _ in REGIONS:
        if name != "Remote" and country_names.search(location):
            return name
    for name, (code, _, _) in COUNTRIES.items():
        # CA is California in US addresses; other codes need a country-sized field, not a word in prose.
        if code == "ca" and location != code and not COUNTRIES["Canada"][2].search(location):
            continue
        if location == code or re.search(r"[,/(-]\s*" + code + r"\s*\)?$", location):
            return name
    for name, (_, _, cities) in COUNTRIES.items():
        if cities.search(location):
            return name
    if re.search(r",\s*CA$", raw_location):
        return "USA"
    text = location + " " + j["title"].lower()
    for name, _, rx in REGIONS:
        if rx.search(text):
            return name
    return "Remote" if j.get("remote") else "Other"


GULF_LOCATION = re.compile(r"\b(?:uae|united arab emirates|oman|kuwait|qatar|saudi(?: arabia)?|bahrain|"
                           r"dubai|abu dhabi|sharjah|muscat|doha|riyadh|jeddah|dammam|manama)\b", re.I)
USA_LOCATION = re.compile(r"\b(?:united states|usa|u\.s\.|us|new york|san francisco|seattle|boston|chicago|"
                          r"austin|denver|los angeles|miami|atlanta|nyc|california|texas|washington|florida)\b", re.I)
IRAN_REMOTE_EVIDENCE = re.compile(r"\b(?:including|includes|accepts?\s+(?:applicants|workers|candidates)\s+from|"
                                  r"eligible\s+in|available\s+in)\s+iran\b|"
                                  r"\b(?:applicants|workers|candidates)\s+from\s+iran\s+(?:are\s+)?accepted\b", re.I)


def target_location(j):
    """Only requested destinations, or explicitly Iran-compatible worldwide remote work."""
    if hard_exclusion(j):
        return None
    reg = region(j)
    location = j.get("location", "")
    if (j.get("remote") or "remote" in location.lower()) and re.search(
            r"\b(?:us|usa|united states|canada|eu|europe|uk)\s+only\b", location, re.I):
        return None
    if reg in COUNTRIES and (COUNTRIES[reg][1].search(location.lower()) or COUNTRIES[reg][2].search(location.lower())
                             or location.lower() == COUNTRIES[reg][0]
                             or re.search(r"[,/(-]\s*" + COUNTRIES[reg][0] + r"\s*\)?$", location.lower())):
        return reg
    if reg == "Gulf" and GULF_LOCATION.search(location):
        return reg
    if reg == "USA" and USA_LOCATION.search(location):
        return reg
    text = location + ". " + (j.get("descr") or "")
    if reg == "Remote" and IRAN_REMOTE_EVIDENCE.search(text) and location_path(j, text) == "remote_iran":
        return reg
    return None


def search_keywords(keywords, location):
    """Use the whole profile plus data/quant searches in the dedicated country groups."""
    if region(dict(source="", title="", location=country_name(location))) not in (*COUNTRIES, "Gulf", "USA"):
        return list(dict.fromkeys(keywords))
    extra = CFG.get("country_search", CFG.get("netherlands", {})).get("keywords", [])
    return list(dict.fromkeys(keywords + CFG.get("keywords", []) + extra))


def country_name(country):
    """Expand structured country codes before they become ambiguous address text (CA/California)."""
    country = country or ""
    return COUNTRY_NAMES.get(country.lower(), country)


# ---------------------------------------------------------------- sources: Swedish public employment service
def jobtech():
    out = []
    for kw in search_keywords(CFG.get("keywords", []), "Sweden"):
        try:
            data = fetch_json("https://jobsearch.api.jobtechdev.se/search?" + urllib.parse.urlencode(
                {"q": kw, "limit": 100, "country": "i46j_HmG_v64"}))
            for j in data.get("hits", []):
                address = j.get("workplace_address") or {}
                out.append(job("jobtech", j.get("headline"), (j.get("employer") or {}).get("name"),
                               ", ".join(x for x in (address.get("city") or address.get("municipality"), "Sweden") if x),
                               j.get("webpage_url"), j.get("publication_date"), (j.get("description") or {}).get("text")))
        except Exception as e:
            log(f"jobtech {kw}: {type(e).__name__}")
    return out


# ---------------------------------------------------------------- sources: remote boards with JSON APIs
def remoteok():
    return [job("remoteok", j.get("position"), j.get("company"), j.get("location") or "Remote", j.get("url"), j.get("date"),
                (j.get("description") or "")[:2000] + " " + " ".join(j.get("tags") or []), True)
            for j in fetch_json("https://remoteok.com/api")[1:]]


def remotive():   # the search parameter is ignored by the API, the category filter works
    out = []
    for cat in ("software-dev", "data"):
        try:
            d = fetch_json(f"https://remotive.com/api/remote-jobs?category={cat}&limit=100")
        except Exception as e:
            log(f"remotive {cat}: {e}")
            continue
        out += [job("remotive", j["title"], j["company_name"], j.get("candidate_required_location") or "Remote", j["url"],
                    j.get("publication_date"), j.get("description", ""), True) for j in d["jobs"]]
    return out


def himalayas():
    out, cursor = [], ""
    for _ in range(4):
        d = fetch_json("https://himalayas.app/jobs/api?limit=50" + (f"&cursor={urllib.parse.quote(str(cursor))}" if cursor else ""))
        out += [job("himalayas", j["title"], j["companyName"], ", ".join(j.get("locationRestrictions") or ["Worldwide"]),
                    j.get("applicationLink") or j.get("guid"), j.get("pubDate"),
                    (j.get("excerpt") or "") + " " + " ".join(j.get("categories") or []), True) for j in d["jobs"]]
        cursor = d.get("nextCursor")
        if not cursor:
            break
    return out


def jobicy():
    out = []
    for tag in CFG.get("jobicy_tags", ["python", "backend"]):
        try:
            d = fetch_json(f"https://jobicy.com/api/v2/remote-jobs?count=50&tag={urllib.parse.quote(tag)}")
        except Exception as e:
            log(f"jobicy {tag}: {e}")
            continue
        out += [job("jobicy", j["jobTitle"], j["companyName"], j.get("jobGeo") or "Anywhere", j["url"], j.get("pubDate"),
                    j.get("jobExcerpt", ""), True) for j in d.get("jobs", [])]
    return out


def workingnomads():
    return [job("workingnomads", j["title"], j["company_name"], j.get("location") or "Remote", j["url"], j.get("pub_date"),
                (j.get("description") or "")[:2000] + " " + (j.get("tags") or ""), True)
            for j in fetch_json("https://www.workingnomads.com/api/exposed_jobs/")]


def arbeitnow():
    out = []
    for p in (1, 2):
        out += [job("arbeitnow", j["title"], j["company_name"], j.get("location") or "Germany", j["url"], j.get("created_at"),
                    (j.get("description") or "")[:2000] + " " + " ".join(j.get("tags") or []), j.get("remote"))
                for j in fetch_json(f"https://www.arbeitnow.com/api/job-board-api?page={p}")["data"]]
    return out


def weworkremotely():
    out = []
    for cat in ("remote-back-end-programming-jobs", "remote-full-stack-programming-jobs", "remote-devops-sysadmin-jobs"):
        root = ET.fromstring(fetch(f"https://weworkremotely.com/categories/{cat}.rss").encode())
        for it in root.iter("item"):
            t = it.findtext("title") or ""
            company, _, title = t.partition(":") if ":" in t else ("", "", t)
            out.append(job("weworkremotely", title, company, it.findtext("region") or "Remote", it.findtext("link"),
                           it.findtext("pubDate"), it.findtext("description") or "", True))
    return out


def hn_hiring():
    hits = fetch_json("https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring&query=%22who%20is%20hiring%22&hitsPerPage=5")["hits"]
    story = next(h for h in hits if h["title"].lower().startswith("ask hn: who is hiring"))
    out = []
    for c in fetch_json(f"https://hn.algolia.com/api/v1/items/{story['objectID']}")["children"]:
        text = strip(c.get("text") or "")
        if not text:
            continue
        parts = [p.strip() for p in text.split("|")]
        rest = [p for p in parts[1:] if not re.match(r"(https?://|www\.)\S+$", p)]
        out.append(job("hn-hiring", rest[0] if rest else text[:80], parts[0][:60], rest[1] if len(rest) > 1 else "", f"https://news.ycombinator.com/item?id={c['id']}",
                       c.get("created_at"), text, "remote" in text.lower()))
    return out


def landingjobs():
    out = []
    for kw in CFG["keywords"]:
        for j in fetch_json(f"https://landing.jobs/api/v1/jobs?q={urllib.parse.quote(kw)}"):
            comp = re.search(r"/at/([^/]+)/", j.get("url", ""))
            locs = j.get("locations") or []
            loc = ", ".join(l if isinstance(l, str) else str(l.get("city") or l.get("name") or "") for l in locs) if isinstance(locs, list) else str(locs)
            out.append(job("landing.jobs", j["title"], comp.group(1).replace("-", " ").title() if comp else "", loc or "Europe",
                           j["url"], j.get("published_at"),
                           strip(j.get("role_description", ""))[:1500] + (" relocation paid" if j.get("relocation_paid") else "")
                           + " " + " ".join(map(str, j.get("tags") or [])), j.get("remote")))
    return out


# ---------------------------------------------------------------- sources: HTML pages
def parse_linkedin(page, remote=False):
    out = []
    for c in re.findall(r"<li>(.*?)</li>", page, re.S):
        g = lambda p: (re.search(p, c, re.S) or [None, ""])[1]
        href, title = g(r'<a class="base-card__full-link[^"]*"\s+href="([^"]+)"'), g(r'<h3 class="base-search-card__title">(.*?)</h3>')
        if href and title:
            loc = g(r'<span class="job-search-card__location">(.*?)</span>')
            out.append(job("linkedin", title, g(r'<h4 class="base-search-card__subtitle">(.*?)</h4>'), loc,
                           html.unescape(href).split("?")[0], g(r'<time[^>]*datetime="([^"]+)"'), "", remote or "remote" in loc.lower()))
    return out


def linkedin():
    cfg = CFG["linkedin"]
    queries = [(kw, loc, "") for loc in cfg["locations"] for kw in search_keywords(cfg["keywords"], loc)] + [(kw, "Worldwide", "&f_WT=2") for kw in cfg["keywords"]]
    out = []
    failures = 0
    for index, (kw, loc, extra) in enumerate(queries, 1):
        for start in range(0, cfg.get("pages", 2) * 10, 10):
            url = (f"https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={urllib.parse.quote(kw)}"
                   f"&location={urllib.parse.quote(loc)}&f_TPR=r604800&sortBy=DD{extra}&start={start}")
            try:
                found = parse_linkedin(fetch(url, retries=0, timeout=15), remote=bool(extra))
                failures = 0
            except Exception as e:
                log(f"linkedin {kw}/{loc}/{start}: {e}")
                failures += 1
                if failures >= 5:
                    log("linkedin: stopped after five consecutive request failures")
                    return out
                break
            out += found
            time.sleep(cfg.get("delay", 4))
            if len(found) < 10:
                break
        if index == 1 or index % 5 == 0 or index == len(queries):
            print(f"linkedin: {index}/{len(queries)} query groups ({loc})", file=sys.stderr, flush=True)
    return out


def parse_jobinja(page):
    out = []
    for item in page.split('<li class="o-listView__item')[1:]:
        g = lambda p: (re.search(p, item, re.S) or [None, ""])[1]
        href, title = g(r'<a class="c-jobListView__titleLink"[^>]*href="([^"]+)"'), g(r'<a class="c-jobListView__titleLink"[^>]*>(.*?)</a>')
        if href and title:
            out.append(job("jobinja", title, g(r'c-icon--construction"></i>\s*<span>(.*?)</span>'),
                           g(r'c-icon--place"></i>\s*<span>(.*?)</span>') + ", Iran", re.sub(r"(/jobs/[^/?]+).*$", r"\1", html.unescape(href)),
                           date_from_persian_ago(g(r'c-jobListView__passedDays">\s*\((.*?)\)')), "",
                           "دورکاری" in item))
    return out


def jobinja():
    out = []
    for kw in KW_FA:
        out += parse_jobinja(fetch(f"https://jobinja.ir/jobs?filters%5Bkeywords%5D%5B%5D={urllib.parse.quote(kw)}&sort_by=published_at_desc"))
    return out


def jobvision():
    out = []
    for kw in KW_FA:
        d = fetch_json("https://candidateapi.jobvision.ir/api/v1/JobPost/List", {"pageSize": 30, "requestedPage": 1, "keyword": kw, "sortBy": 0})
        for j in d["data"]["jobPosts"]:
            c, loc, props = j.get("company") or {}, j.get("location") or {}, j.get("properties") or {}
            city = (loc.get("city") or {}).get("titleEn") or (loc.get("province") or {}).get("titleEn") or ""
            out.append(job("jobvision", j["title"], c.get("nameEn") or c.get("nameFa") or "", (city + ", " if city else "") + "Iran",
                           f"https://jobvision.ir/jobs/{j['id']}", (j.get("activationTime") or {}).get("date"),
                           " ".join((x.get("titleEn") or "") for x in (j.get("jobCategories") or [])), props.get("isRemote")))
    return out


def next_data(page):
    return json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', page, re.S).group(1))


def quera():   # the page ignores the keyword server-side and always carries the latest postings
    out = []
    for url in ("https://quera.org/magnet/jobs",):
        d = next_data(fetch(url))
        for e in d["props"]["pageProps"]["jobs"]["edges"]:
            n = e["node"]
            techs = " ".join((t.get("technology") or {}).get("name") or (t.get("technology") or {}).get("code") or "" for t in n.get("jobtechnology_set") or [])
            out.append(job("quera", n.get("title"), (n.get("company") or {}).get("name"), ((n.get("city") or {}).get("name") or "") + ", Iran",
                           f"https://quera.org/magnet/jobs/{n['pk']}", n.get("publish_time"),
                           f"{techs} {n.get('level') or ''} {n.get('collaboration_type') or ''}", n.get("offers_remote")))
    return out


def ponisha():
    out = []
    for kw in KW_FA:
        d = next_data(fetch(f"https://ponisha.ir/search/projects?query={urllib.parse.quote(kw)}"))
        for q in d["props"]["pageProps"]["dehydratedState"]["queries"]:
            if (q.get("queryKey") or [""])[0] != "search":
                continue
            for pr in q["state"]["data"]["data"]:
                skills = " ".join(s.get("title", "") for s in pr.get("skills") or [])
                out.append(job("ponisha", pr["title"], "Ponisha project", "Iran, freelance",
                               f"https://ponisha.ir/project/{pr['id']}/{urllib.parse.quote(pr.get('slug') or '')}", "",
                               f"{pr.get('description') or ''} {skills} budget {pr.get('amount_min')}-{pr.get('amount_max')} toman", True))
    return out


def parscoders():
    out = []
    for kw in KW_FA:
        page = fetch(f"https://parscoders.com/project/list?keyword={urllib.parse.quote(kw)}")
        for pid, slug, title, descr in re.findall(r'<a href="/project/(\d+)/([^"]*)"[^>]*project--link[^>]*>\s*(.*?)\s*</a>.*?project-text[^>]*>(.*?)</div>', page, re.S):
            out.append(job("parscoders", title, "Parscoders project", "Iran, freelance", f"https://parscoders.com/project/{pid}/{slug}", "", descr, True))
    return out


def relocateme():   # the q parameter is ignored, the page lists every current opening
    out = []
    for url in ("https://relocate.me/international-jobs",):
        page = fetch(url)
        for blk in page.split('class="jobs-list__job')[1:]:
            ps = [strip(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", blk, re.S)]
            m = re.search(r'<div class="job__title">\s*<a href="([^"]+)">\s*<b>(.*?)</b>(.*?)</a>', blk, re.S)
            if not m:
                continue
            country, company = (ps + ["", ""])[:2]
            city = re.sub(r"^in\s+", "", strip(m.group(3)))
            out.append(job("relocate.me", m.group(2), company, ", ".join(x for x in (city, country) if x), "https://relocate.me" + m.group(1),
                           "", (ps[2] if len(ps) > 2 else "") + " relocation", country.lower() == "remote"))
    return out


# ---------------------------------------------------------------- sources: company ATS feeds (config.json -> companies)
def ats():
    out, C = [], CFG.get("companies", {})
    feeds = []
    for tok, name in C.get("greenhouse", {}).items():
        feeds.append((name, lambda tok=tok, name=name: [job("greenhouse", j["title"], name, (j.get("location") or {}).get("name", ""), j["absolute_url"], j.get("updated_at"), j.get("content", "")[:3000])
                                                        for j in fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{tok}/jobs?content=true", retries=0, timeout=20)["jobs"]]))
    for tok, name in C.get("lever", {}).items():
        feeds.append((name, lambda tok=tok, name=name: [job("lever", j["text"], name, (j.get("categories") or {}).get("location", ""), j["hostedUrl"], str(j.get("createdAt", ""))[:10], j.get("descriptionPlain", ""), j.get("workplaceType") == "remote")
                                                        for j in fetch_json(f"https://api.lever.co/v0/postings/{tok}?mode=json", retries=0, timeout=20)]))
    for tok, name in C.get("ashby", {}).items():
        feeds.append((name, lambda tok=tok, name=name: [job("ashby", j["title"], name, j.get("location", ""), j["jobUrl"], j.get("publishedAt"), j.get("descriptionPlain", ""), j.get("isRemote"))
                                                        for j in fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{tok}", retries=0, timeout=20)["jobs"]]))
    for tok, name in C.get("smartrecruiters", {}).items():
        def smartrecruiters(tok=tok, name=name):
            found = []
            for kw in CFG["keywords"]:
                print(f"ats {name}: searching {kw}", flush=True)
                for j in fetch_json(f"https://api.smartrecruiters.com/v1/companies/{tok}/postings?q={urllib.parse.quote(kw)}&limit=100", retries=0, timeout=20)["content"]:
                    found.append(job("smartrecruiters", j["name"], name, ", ".join(x for x in ((j.get("location") or {}).get("city"), country_name((j.get("location") or {}).get("country"))) if x), f"https://jobs.smartrecruiters.com/{tok}/{j['id']}", j.get("releasedDate"), "", (j.get("location") or {}).get("remote")))
            return found
        feeds.append((name, smartrecruiters))
    for tok, name in C.get("workable", {}).items():
        feeds.append((name, lambda tok=tok, name=name: [job("workable", j["title"], name, ", ".join(x for x in (j.get("city"), country_name(j.get("country"))) if x), j["url"], j.get("published_on"), j.get("description", ""), j.get("telecommuting"))
                                                        for j in fetch_json(f"https://apply.workable.com/api/v1/widget/accounts/{tok}?details=true", retries=0, timeout=20)["jobs"]]))
    for tok, name in C.get("bamboohr", {}).items():
        feeds.append((name, lambda tok=tok, name=name: [job("bamboohr", j["jobOpeningName"], name, ", ".join(str(x) for x in ((j.get("location") or {}).get("city"), (j.get("location") or {}).get("state")) if x), f"https://{tok}.bamboohr.com/careers/{j['id']}", "", j.get("departmentLabel", ""), j.get("isRemote"))
                                                        for j in fetch_json(f"https://{tok}.bamboohr.com/careers/list", retries=0, timeout=20)["result"]]))
    for host, name in C.get("personio", {}).items():
        def personio(host=host, name=name):
            root = ET.fromstring(fetch(f"https://{host}/xml", retries=0, timeout=20).encode())
            return [job("personio", p.findtext("name"), name, ", ".join(o.text for o in p.iter("office") if o.text), f"https://{host}/job/{p.findtext('id')}",
                        p.findtext("createdAt"), " ".join(v.text or "" for v in p.iter("value"))[:3000], "remote" in (p.findtext("office") or "").lower())
                    for p in root.iter("position")]
        feeds.append((name, personio))
    for index, (name, fn) in enumerate(feeds, 1):
        print(f"ats: {index}/{len(feeds)} {name}: fetching", flush=True)
        try:
            found = fn()
            out += found
            print(f"ats: {index}/{len(feeds)} {name}: {len(found)} fetched", flush=True)
        except Exception as e:
            log(f"ats {name}: {e}")
    return out


# ---------------------------------------------------------------- sources: keyed aggregators (skipped while the key is empty)
def jsearch():   # Google Jobs aggregator: the only working route to Indeed, Bayt, GulfTalent and Naukrigulf, which block scripts
    key = CFG["keys"].get("rapidapi")
    if not key:
        return []
    out = []
    queries = [(kw, cc) for cc in CFG["jsearch"]["countries"] for kw in search_keywords([CFG["jsearch"]["query"]], cc)]
    for kw, cc in queries:
        try:
            d = fetch_json(f"https://jsearch.p.rapidapi.com/search?query={urllib.parse.quote(kw)}&country={cc}&date_posted=week&num_pages=1",
                           headers=[f"x-rapidapi-key: {key}", "x-rapidapi-host: jsearch.p.rapidapi.com"])
            out += [job("jsearch/" + (j.get("job_publisher") or "web").lower(), j["job_title"], j.get("employer_name"),
                        ", ".join(x for x in (j.get("job_city"), country_name(j.get("job_country") or cc.upper())) if x),
                        j.get("job_apply_link") or j.get("job_google_link"),
                        j.get("job_posted_at_datetime_utc"), j.get("job_description"), j.get("job_is_remote")) for j in d.get("data", [])]
        except Exception as e:
            log(f"jsearch {kw}/{cc}: {type(e).__name__}")  # URLs in fetch errors may contain API keys.
    return out


def jooble():
    key = CFG["keys"].get("jooble")
    if not key:
        return []
    out = []
    queries = [(kw, loc) for loc in CFG["jooble"]["locations"] for kw in search_keywords([CFG["jooble"]["query"]], loc)]
    for kw, loc in queries:
        try:
            d = fetch_json(f"https://jooble.org/api/{key}", {"keywords": kw, "location": loc, "page": 1})
            out += [job("jooble", j["title"], j.get("company"), ", ".join(x for x in (j.get("location"), loc) if x), j["link"], j.get("updated"), j.get("snippet"),
                        "remote" in (str(j.get("type")) + j["title"]).lower()) for j in d.get("jobs", [])]
        except Exception as e:
            log(f"jooble {kw}/{loc}: {type(e).__name__}")
    return out


def adzuna():
    k = CFG["keys"]
    if not k.get("adzuna_app_id"):
        return []
    out = []
    queries = [(kw, cc) for cc in CFG["adzuna"]["countries"] for kw in search_keywords([CFG["adzuna"]["query"]], cc)]
    for kw, cc in queries:
        try:
            d = fetch_json(f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1?app_id={k['adzuna_app_id']}&app_key={k['adzuna_app_key']}"
                           f"&what={urllib.parse.quote(kw)}&max_days_old=7&results_per_page=50&content-type=application/json")
            out += [job("adzuna", j["title"], (j.get("company") or {}).get("display_name"),
                        ", ".join(x for x in ((j.get("location") or {}).get("display_name"), country_name(cc.upper())) if x),
                        j["redirect_url"], j.get("created"), j.get("description")) for j in d.get("results", [])]
        except Exception as e:
            log(f"adzuna {kw}/{cc}: {type(e).__name__}")
    return out


SOURCES = [remoteok, remotive, himalayas, jobicy, workingnomads, arbeitnow, weworkremotely, hn_hiring, landingjobs, jobtech, linkedin,
           relocateme, ats, jsearch, jooble, adzuna]


# ---------------------------------------------------------------- storage + inbox
def db():
    c = sqlite3.connect(HERE / "jobs.db")
    c.row_factory = sqlite3.Row
    c.execute("create table if not exists jobs(id text primary key, fp text, source text, title text, company text, location text, "
              "url text, posted text, score int, region text, descr text, fetched text, shown text, remote int)")
    c.execute("create index if not exists fp on jobs(fp)")
    from applications import ensure_schema
    ensure_schema(c)
    return c


def fingerprint(j):
    norm = lambda s: re.sub(r"[^a-z0-9؀-ۿ]+", "", s.lower())
    return norm(j["company"])[:30] + "|" + norm(j["title"])[:60]


def store(c, jobs, inserted_ids=None):
    new, cutoff = 0, (dt.date.fromisoformat(TODAY) - dt.timedelta(days=CFG.get("max_age_days", 7))).isoformat()
    for j in jobs:
        if (not j["url"] or not j["title"] or not target_location(j) or score(j) < CFG.get("min_score", 8)
                or (j["posted"] and j["posted"] < cutoff)):
            continue
        jid, fp = hashlib.sha1(j["url"].encode()).hexdigest()[:16], fingerprint(j)
        if c.execute("select 1 from jobs where id=?", (jid,)).fetchone():
            continue
        old = c.execute("select * from jobs where fp=? and region=? and company!='' limit 1", (fp, region(j))).fetchone()
        if old:
            if j["source"] in DIRECT_SOURCES and old["source"] not in DIRECT_SOURCES:
                c.execute("update jobs set source=?,url=?,posted=?,descr=?,score=?,remote=? where id=?",
                          (j["source"], j["url"], j["posted"], j["descr"][:1500], score(j), int(j["remote"]), old["id"]))
                if inserted_ids is not None and old["fetched"] == TODAY and old["id"] not in inserted_ids:
                    inserted_ids.append(old["id"])
                continue
            if j["source"] not in DIRECT_SOURCES or old["source"] not in DIRECT_SOURCES:
                continue
            # Two distinct employer requisition URLs may share a title and location.
        c.execute("insert into jobs values(?,?,?,?,?,?,?,?,?,?,?,?,NULL,?)",
                  (jid, fp, j["source"], j["title"], j["company"], j["location"], j["url"], j["posted"], score(j), region(j), j["descr"][:1500], TODAY, int(j["remote"])))
        if inserted_ids is not None:
            inserted_ids.append(jid)
        new += 1
    c.commit()
    return new


ORDER = ["Gulf", "Remote", *COUNTRIES, "USA"]


def write_inbox(c, counts=None, everything=False):
    m = CFG.get("min_score", 8)
    cutoff = (dt.date.fromisoformat(TODAY) - dt.timedelta(days=CFG.get("max_age_days", 7))).isoformat()
    where, args = ("", (m, cutoff)) if everything else ("and (shown is null or shown=?)", (m, cutoff, TODAY))
    rows = []
    for row in c.execute(f"select * from jobs where score>=? and (posted is null or posted='' or posted>=?) {where} order by score desc, posted desc", args):
        item = dict(row)
        if target_location(item):
            item["region"] = region(item)
            rows.append(item)
    lines = [f"# Job inbox, {TODAY}", "",
             f"{len(rows)} recent jobs in the requested locations at score >= {m}. "
             f"`python3 jobs.py inbox --all` rebuilds from all eligible stored jobs.", ""]
    if counts:
        lines += ["Fetched today: " + ", ".join(f"{k} {tot} ({new} new)" for k, (tot, new) in sorted(counts.items(), key=lambda x: -x[1][0])), ""]
    for reg in ORDER:
        rs = [r for r in rows if r["region"] == reg]
        if not rs:
            continue
        lines += [f"## {reg} ({len(rs)})", ""]
        lines += [f"- **{r['score']}** · {r['title']} · {r['company'] or '?'} · {r['location'] or '?'} · {r['source']} · {r['posted'] or '?'} · [open]({r['url']})" for r in rs]
        lines.append("")
    if LOG:
        lines += ["## Source errors", ""] + [f"- {l}" for l in LOG] + [""]
    text = "\n".join(lines)
    (HERE / "inbox").mkdir(exist_ok=True)
    (HERE / "inbox.md").write_text(text, encoding="utf-8-sig")          # BOM: Windows tools then read it as UTF-8
    (HERE / "inbox" / f"{TODAY}.md").write_text(text, encoding="utf-8-sig")
    fresh = [r for r in rows if r["shown"] is None]
    c.executemany("update jobs set shown=? where id=? and shown is null", [(TODAY, r["id"]) for r in rows])
    c.commit()
    return rows, fresh


# ---------------------------------------------------------------- telegram
FLAG = {"Gulf": "🇦🇪", "Remote": "🌍", "Netherlands": "🇳🇱", "Canada": "🇨🇦", "Belgium": "🇧🇪",
        "Australia": "🇦🇺", "New Zealand": "🇳🇿", "Finland": "🇫🇮", "Sweden": "🇸🇪", "Norway": "🇳🇴", "Denmark": "🇩🇰",
        "Germany": "🇩🇪", "Singapore": "🇸🇬", "Malaysia": "🇲🇾", "USA": "🇺🇸"}


def telegram_messages(rows, per_region=10):
    """Top rows per region as Telegram HTML messages, each under the 4096-character limit."""
    esc, msgs = html.escape, []
    for reg in ORDER:
        rs = sorted((r for r in rows if r["region"] == reg), key=lambda r: -r["score"])[:per_region]
        if not rs:
            continue
        cur = f"{FLAG.get(reg, '')} <b>{reg}</b> ({len(rs)})\n"
        for r in rs:
            line = (f"\n<b>{r['score']}</b> · <a href=\"{esc(r['url'], quote=True)}\">{esc(r['title'])}</a>\n"
                    f"{esc(r['company'] or '?')} · {esc(r['location'] or '?')} · {r['source']} · {r['posted'] or '?'}\n")
            if len(cur) + len(line) > 4000:
                msgs.append(cur)
                cur = f"{FLAG.get(reg, '')} <b>{reg}</b> (continued)\n"
            cur += line
        msgs.append(cur)
    return msgs


def tg_send(text):
    tg = CFG.get("telegram", {})
    if tg.get("token") and tg.get("chat_id"):
        fetch_json(f"https://api.telegram.org/bot{tg['token']}/sendMessage",
                   {"chat_id": tg["chat_id"], "text": text, "parse_mode": "HTML", "disable_web_page_preview": True})


def telegram(fresh):
    tg = CFG.get("telegram", {})
    if not tg.get("token") or not tg.get("chat_id"):
        return
    per = tg.get("max_per_region", 10)
    head = f"📬 <b>Job inbox {TODAY}</b>: {len(fresh)} new jobs at score ≥ {CFG.get('min_score', 8)}, top {per} per region below, everything is in inbox.md."
    for text in [head] + telegram_messages(fresh, per):
        try:
            tg_send(text)
        except Exception as e:
            log(f"telegram: {e}")
            return
        time.sleep(1)


def chatid():
    d = fetch_json(f"https://api.telegram.org/bot{CFG['telegram']['token']}/getUpdates")
    chats = {(u.get("message") or u.get("channel_post") or {}).get("chat", {}).get("id") for u in d.get("result", [])} - {None}
    print("chat ids that have messaged the bot:", sorted(chats) if chats else "none yet, send /start to the bot first")


def rescore(c):
    rows = c.execute("select * from jobs").fetchall()
    for r in rows:
        j = dict(r)
        j["remote"] = bool(r["remote"])
        c.execute("update jobs set score=?, region=? where id=?", (score(j), region(j), r["id"]))
    c.commit()
    print(len(rows), "stored jobs re-scored with the current weights")


def run(queue_applications=False, send_digest=True, sources=None):
    global TODAY
    TODAY, c, counts = dt.datetime.now(_tz()).date().isoformat(), db(), {}   # per run, not per process start
    LOG.clear()
    sources = SOURCES if sources is None else sources
    for index, source in enumerate(sources, 1):
        name = source.__name__
        print(f"source {index}/{len(sources)} {name}: fetching", flush=True)
        found = _safe(source)
        batch_ids = []
        new = store(c, found, batch_ids if queue_applications else None)
        queued = 0
        if queue_applications:
            from applications import enqueue_new
            queued = enqueue_new(c, TODAY, batch_ids)
        counts[name] = (len(found), new)
        print(f"source {index}/{len(sources)} {name}: {len(found)} fetched, {new} new, {queued} queued", flush=True)
    rows, fresh = write_inbox(c, counts)
    if send_digest:
        telegram(fresh)
    print(f"{TODAY}: {sum(t for t, _ in counts.values())} fetched, {sum(nw for _, nw in counts.values())} new, {len(rows)} in inbox -> {HERE / 'inbox.md'}")
    c.close()


def next_run(now, times):
    """Next occurrence of any HH:MM in `times`, on the same calendar day as `now` or the day after."""
    cands = [now.replace(hour=int(t[:2]), minute=int(t[3:5]), second=0, microsecond=0) for t in times]
    future = [c for c in cands if c > now]
    return min(future) if future else min(cands) + dt.timedelta(days=1)


def serve():
    sch = CFG.get("schedule", {})
    times, off, tz = sch.get("times", ["08:30", "20:30"]), sch.get("utc_offset", "+03:30"), _tz()
    nxt = next_run(dt.datetime.now(tz), times)
    print(f"serving: runs at {', '.join(times)} UTC{off}; next {nxt:%Y-%m-%d %H:%M}")
    try:
        tg_send(f"🤖 jobhunt is running. Digests at {', '.join(times)} (UTC{off}); next one {nxt:%Y-%m-%d %H:%M}.")
    except Exception as e:
        log(f"telegram: {e}")
    while True:
        nxt = next_run(dt.datetime.now(tz), times)
        while (wait := (nxt - dt.datetime.now(tz)).total_seconds()) > 0:
            time.sleep(min(wait, 60))
        try:
            run()
        except Exception as e:
            log(f"run failed: {e}")
            try:
                tg_send(f"⚠️ jobhunt run failed: {html.escape(str(e))[:300]}")
            except Exception:
                pass


def _safe(fn):
    try:
        return fn()
    except Exception as e:
        log(f"{fn.__name__}: {e}")
        return []


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        run()
    elif cmd == "serve":
        serve()
    elif cmd == "inbox":
        print(len(write_inbox(db(), everything="--all" in sys.argv)[0]), "jobs written to inbox.md")
    elif cmd == "chatid":
        chatid()
    elif cmd == "rescore":
        rescore(db())
    elif cmd == "sources":
        for r in db().execute("select source, count(*) n, sum(score>=?) good, max(fetched) last from jobs group by source order by n desc", (CFG.get("min_score", 8),)):
            print(f"{r['source']:18s} {r['n']:5d} stored  {r['good']:4d} above threshold  last {r['last']}")
    else:
        print(__doc__)
