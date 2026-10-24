"""One runnable check: python3 test_jobs.py"""
import jobs
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from pathlib import Path
from tempfile import TemporaryDirectory

LI = '''<li><div class="base-card" data-entity-urn="urn:li:jobPosting:1"><a class="base-card__full-link absolute" href="https://ae.linkedin.com/jobs/view/python-dev-1?position=1&amp;refId=x"><span class="sr-only">Python Developer</span></a>
<div class="base-search-card__info"><h3 class="base-search-card__title"> Python Developer </h3><h4 class="base-search-card__subtitle"><a class="hidden-nested-link" href="https://ae.linkedin.com/company/acme"> Acme </a></h4>
<div class="base-search-card__metadata"><span class="job-search-card__location"> Dubai, United Arab Emirates </span><time class="job-search-card__listdate" datetime="2026-09-18">2 days ago</time></div></div></div></li>'''
JI = '''<li class="o-listView__item c-jobListView__item"><h2><a class="c-jobListView__titleLink" target="_blank" href="https://jobinja.ir/companies/acme/jobs/abc/x?_ref=1"> Python Developer </a><span class="c-jobListView__passedDays"> (۲ روز پیش) </span></h2>
<ul><li class="c-jobListView__metaItem"><i class="c-icon c-icon--construction"></i> <span>آکمه | Acme</span></li><li class="c-jobListView__metaItem"><i class="c-icon c-icon--place"></i> <span> تهران، تهران </span></li></ul></li>'''

good = jobs.job("x", "Senior Python Backend Developer (Django)", "Acme", "Dubai, United Arab Emirates", "https://a/b?x=1", "2026-09-18",
                "We offer relocation and visa sponsorship. PostgreSQL, Docker, Celery.")
assert jobs.score(good) >= 20, jobs.score(good)
assert jobs.region(good) == "Gulf"
assert jobs.score(jobs.job("x", "Senior React Developer", "Acme", "Berlin", "https://a/c", "", "typescript react")) < 0
assert jobs.score(jobs.job("x", "Sales Manager", "Acme", "Berlin", "https://a/d", "", "no code here")) == -99
assert jobs.score(jobs.job("x", "Go Developer", "Acme", "Remote", "https://a/e", "", "golang, we also use python for scripts")) < jobs.score(good)
assert jobs.region(jobs.job("x", "Backend Engineer", "Acme", "Remote - Europe", "https://a/f")) == "Europe"
assert jobs.region(jobs.job("jobvision", "Backend", "Acme", "Tehran, Iran", "https://a/g")) == "Iran"
assert jobs.fingerprint(good) == jobs.fingerprint(dict(good, url="https://other/url"))
assert jobs.parse_date("Fri, 19 Sep 2026 08:00:00 +0000") == "2026-09-19" and jobs.parse_date("1789890297") == "2026-09-20" and jobs.parse_date("2026-09-17T13:22:05") == "2026-09-17"
li = jobs.parse_linkedin(LI)
assert li and li[0]["title"] == "Python Developer" and li[0]["company"] == "Acme" and li[0]["url"] == "https://ae.linkedin.com/jobs/view/python-dev-1" and li[0]["posted"] == "2026-09-18", li
ji = jobs.parse_jobinja(JI)
assert ji and ji[0]["title"] == "Python Developer" and "Acme" in ji[0]["company"] and ji[0]["url"] == "https://jobinja.ir/companies/acme/jobs/abc" and ji[0]["posted"] == (jobs.dt.date.today() - jobs.dt.timedelta(days=2)).isoformat(), ji
print("ok")
assert jobs.region(jobs.job("x", "AI Engineer", "Axmed", "REMOTE (preferred Spain, UK, Poland, Romania)", "https://a/h")) == "Europe"
assert jobs.region(jobs.job("x", "Backend", "Acme", "Muscat, Oman", "https://a/i")) == "Gulf"
assert jobs.score(jobs.job("x", "Senior Data Analyst - Credit", "Tamara", "Riyadh", "https://a/j", "", "python sql tableau")) == -99
assert jobs.score(jobs.job("x", "DevOps Engineer", "Acme", "Remote", "https://a/k", "", "python docker linux")) < jobs.score(jobs.job("x", "Python Developer", "Acme", "Remote", "https://a/l"))
print("ok2")
assert jobs.region(jobs.job("x", "Backend Engineer", "Rain", "New York, NY", "https://a/m")) == "USA"
assert jobs.score(jobs.job("x", "Python Developer", "Acme", "Dubai", "https://a/n")) == jobs.score(jobs.job("x", "Python Developer", "Acme", "Lisbon", "https://a/o")) + 2
assert jobs.score(jobs.job("x", "Senior Software Developer", "FxPro", "Cyprus", "https://a/p")) < 5
print("ok3")
rows = [dict(score=9, region="Gulf", url="https://a/b?x=1&y=2", title="Python <Dev>", company="Acme & Co", location="Dubai", source="linkedin", posted="2026-09-20"),
        dict(score=3, region="Iran", url="https://a/c", title="t", company="", location="", source="jobinja", posted="")]
m = jobs.telegram_messages(rows)
assert len(m) == 2 and "&lt;Dev&gt;" in m[0] and "Acme &amp; Co" in m[0] and "x=1&amp;y=2" in m[0], m
big = [dict(rows[0], url=f"https://a/{i}") for i in range(200)]
assert len(jobs.telegram_messages(big, per_region=200)) > 1 and all(len(x) <= 4096 for x in jobs.telegram_messages(big, per_region=200))
assert len(jobs.telegram_messages(big)) == 1 and jobs.telegram_messages(big)[0].count("<a href") == 10
print("ok4")
assert jobs.score(jobs.job("x", "Machine Learning Intern", "Acme", "Berlin", "https://a/q", "", "pytorch and python")) >= 5
assert jobs.score(jobs.job("x", "Golang Developer Intern", "Acme", "Remote", "https://a/r")) >= 5
assert jobs.score(jobs.job("x", "Quantitative Developer (Python)", "Fund", "London", "https://a/s", "", "backtesting market data")) >= 15
assert jobs.score(jobs.job("x", "AI Engineer", "Acme", "Dubai", "https://a/u", "", "llm langchain python")) >= 10
assert jobs.score(jobs.job("x", "Marketing Intern", "Acme", "Berlin", "https://a/t")) < 5
assert jobs.score(jobs.job("x", "Senior Java Developer", "FxPro", "Cyprus", "https://a/v")) < 0
print("ok5")
assert jobs.score(jobs.job("x", "Legal & Compliance AI & Data Expert", "Bybit", "Abu Dhabi", "https://a/w", "", "python sql")) < 5
assert jobs.score(jobs.job("x", "Intern - Business Development & Growth", "Gnosis", "Remote", "https://a/x", "", "crypto ai python")) < 5
assert jobs.score(jobs.job("x", "AI Engineer - Generative AI / LLM", "Statera", "Doha, Qatar", "https://a/y", "", "python llm")) >= 10
print("ok6")
tz = jobs._tz()
mk = lambda h, m: jobs.dt.datetime(2026, 9, 20, h, m, tzinfo=tz)
assert tz.utcoffset(None) == jobs.dt.timedelta(hours=3, minutes=30)
assert jobs.next_run(mk(8, 0), ["08:30", "20:30"]) == mk(8, 30)
assert jobs.next_run(mk(12, 0), ["08:30", "20:30"]) == mk(20, 30)
assert jobs.next_run(mk(21, 0), ["08:30", "20:30"]) == mk(8, 30) + jobs.dt.timedelta(days=1)
print("ok7")

# Dutch jobs get their own digest, including feeds that return only a city or country code.
for location in ("Netherlands", "Amsterdam", "Rotterdam", "Utrecht", "Eindhoven", "The Hague", "Delft",
                 "Nederland", "NL", "Remote - Netherlands", "Amsterdam, NL"):
    assert jobs.region(jobs.job("x", "Python Developer", "Acme", location, "https://a/nl")) == "Netherlands", location
assert jobs.region(jobs.job("x", "Python Developer", "Acme", "Berlin, Germany", "https://a/de")) == "Europe"
assert jobs.region(jobs.job("x", "Python Developer", "Acme", "Portland, USA", "https://a/us")) == "USA"
assert jobs.region(jobs.job("x", "Research Engineer - NL Processing", "Acme", "Berlin, Germany", "https://a/de")) == "Europe"
assert jobs.region(jobs.job("x", "Data Scientist", "Acme", "St. John's, NL, Canada", "https://a/ca")) == "Canada"
nl_rows = [dict(rows[0], region="Netherlands", title="Dutch Python Developer", location="Amsterdam"),
           dict(rows[0], region="Europe", title="German Python Developer", location="Berlin")]
nl_messages = jobs.telegram_messages(nl_rows)
assert len(nl_messages) == 2 and "🇳🇱 <b>Netherlands</b>" in nl_messages[0], nl_messages
assert "German Python Developer" not in nl_messages[0] and "Dutch Python Developer" not in nl_messages[1]
print("ok Netherlands banner")

# Data roles with no description still surface; Python/Go improve their rank.
for title in ("Data Engineer", "Senior Data Engineer", "Data Engineering Intern", "Data Scientist",
              "Senior Data Scientist", "Data Science Intern", "Analytics Engineer", "Research Scientist",
              "Research Engineer", "MLOps Engineer", "Quant Researcher", "Quantitative Researcher"):
    dutch = jobs.job("linkedin", title, "Acme", "Amsterdam", "https://a/data")
    assert jobs.score(dutch) >= 5, (title, jobs.score(dutch))
    if title == "Data Scientist":
        for technology in ("Python", "Golang", "Go"):
            assert jobs.score(dict(dutch, descr=technology)) > jobs.score(dutch), technology
        assert jobs.score(dict(dutch, descr="We go beyond conventional approaches.")) == jobs.score(dutch)
assert jobs.score(jobs.job("x", "Data Scientist", "Acme", "Berlin", "https://a/de")) == 0
assert jobs.score(jobs.job("x", "Data Engineer - Scala", "Acme", "Amsterdam", "https://a/scala")) < 5
assert jobs.score(jobs.job("x", "Marketing Data Science Intern", "Acme", "Amsterdam", "https://a/marketing")) < 5
print("ok Netherlands scoring")

# Added searches must reach Dutch sources without expanding other regions.
search_cfg = {
    "netherlands": {"keywords": ["data engineer", "data scientist", "quant researcher"]},
    "linkedin": {"keywords": ["python", "golang"], "locations": ["Netherlands", "Germany"], "pages": 1, "delay": 0},
    "keys": {"rapidapi": "test", "jooble": "test", "adzuna_app_id": "test", "adzuna_app_key": "test"},
    "jsearch": {"query": "python developer", "countries": ["ae", "nl"]},
    "jooble": {"query": "python developer", "locations": ["Dubai", "Netherlands"]},
    "adzuna": {"query": "python developer", "countries": ["de", "nl"]},
}
with patch.object(jobs, "CFG", search_cfg), patch.object(jobs.time, "sleep"), patch.object(jobs, "fetch", return_value=LI) as requests:
    jobs.linkedin()
    queries = [parse_qs(urlparse(call.args[0]).query) for call in requests.call_args_list]
    emitted = {(q["keywords"][0], q["location"][0], q.get("f_WT", [""])[0]) for q in queries}
    assert emitted == {("python", "Netherlands", ""), ("golang", "Netherlands", ""),
                       ("python", "Germany", ""), ("golang", "Germany", ""),
                       ("python", "Worldwide", "2"), ("golang", "Worldwide", "2"),
                       ("data engineer", "Netherlands", ""), ("data scientist", "Netherlands", ""),
                       ("quant researcher", "Netherlands", "")}, emitted
    assert all(q["f_TPR"] == ["r604800"] for q in queries)

for source, elsewhere in ((jobs.jsearch, "ae"), (jobs.jooble, "Dubai"), (jobs.adzuna, "de")):
    with patch.object(jobs, "CFG", search_cfg), patch.object(jobs, "fetch_json", return_value={"data": [], "jobs": [], "results": []}) as requests:
        source()
        emitted = []
        for call in requests.call_args_list:
            url = urlparse(call.args[0])
            query = parse_qs(url.query)
            if source == jobs.jooble:
                emitted.append((call.args[1]["keywords"], call.args[1]["location"]))
            elif source == jobs.jsearch:
                emitted.append((query["query"][0], query["country"][0]))
            else:
                emitted.append((query["what"][0], url.path.split("/")[4]))
        dutch_location = "Netherlands" if source == jobs.jooble else "nl"
        assert set(emitted) == {("python developer", elsewhere), ("python developer", dutch_location),
                                ("data engineer", dutch_location), ("data scientist", dutch_location),
                                ("quant researcher", dutch_location)}, (source.__name__, emitted)
print("ok Netherlands searches")

# A failed extra request must retain base jobs and allow subsequent queries to finish.
responses = [
    (jobs.jsearch, {"data": [{"job_title": "Python Developer", "employer_name": "Acme", "job_publisher": "Example",
                             "job_city": "Amsterdam", "job_country": "NL", "job_apply_link": "https://a/jsearch",
                             "job_google_link": "", "job_posted_at_datetime_utc": jobs.TODAY,
                             "job_description": "Python", "job_is_remote": False}]}),
    (jobs.jooble, {"jobs": [{"title": "Python Developer", "company": "Acme", "location": "Amsterdam",
                            "link": "https://a/jooble", "updated": jobs.TODAY, "snippet": "Python", "type": "Full-time"}]}),
    (jobs.adzuna, {"results": [{"title": "Python Developer", "company": {"display_name": "Acme"},
                               "location": {"display_name": "Amsterdam"}, "redirect_url": "https://a/adzuna",
                               "created": jobs.TODAY, "description": "Python"}]}),
]
for source, response in responses:
    with patch.object(jobs, "CFG", search_cfg), patch.object(jobs, "log"), patch.object(
            jobs, "fetch_json", side_effect=[response, response, RuntimeError("query failed"), response, response]):
        fetched = jobs._safe(source)
        assert len(fetched) == 4 and all(j["title"] == "Python Developer" for j in fetched), (source.__name__, fetched)
print("ok Netherlands query failures")

# Re-scoring old Europe rows preserves delivery history and puts them in the Dutch inbox section.
with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    connection = jobs.db()
    jobs.store(connection, [jobs.job("linkedin", "Data Scientist", "Dutch Co", "Amsterdam", "https://a/dutch"),
                            jobs.job("linkedin", "Python Developer", "German Co", "Berlin", "https://a/german")])
    connection.execute("update jobs set region='Europe', score=0, shown='2026-09-20' where company='Dutch Co'")
    connection.commit()
    jobs.rescore(connection)
    saved = connection.execute("select * from jobs where company='Dutch Co'").fetchone()
    assert saved["region"] == "Netherlands" and saved["score"] >= 5
    assert saved["shown"] == "2026-09-20" and saved["url"] == "https://a/dutch"
    inbox_rows, fresh = jobs.write_inbox(connection, everything=True)
    inbox_text = (Path(temp) / "inbox.md").read_text(encoding="utf-8-sig")
    assert "## Netherlands (1)" in inbox_text and "## Europe (1)" in inbox_text, inbox_text
    assert len(inbox_rows) == 2 and [row["company"] for row in fresh] == ["German Co"]
    connection.close()
print("ok Netherlands stored jobs")

# Country groups must work for country names, city-only feeds and ISO codes.
countries = {
    "Canada": ("ca", "Toronto", "Vancouver", "Montréal", "Ottawa", "London, Ontario, Canada", "St. John's, NL, Canada"),
    "Belgium": ("be", "Brussels", "Bruxelles", "Antwerp", "Gent", "Leuven", "België", "Belgique"),
    "Australia": ("au", "Sydney", "Melbourne", "Brisbane", "Perth", "Canberra"),
    "New Zealand": ("nz", "Auckland", "Wellington", "Christchurch", "Hamilton, New Zealand"),
    "Finland": ("fi", "Helsinki", "Espoo", "Tampere", "Oulu", "Suomi"),
    "Sweden": ("se", "Stockholm", "Gothenburg", "Göteborg", "Malmö", "Sverige"),
    "Norway": ("no", "Oslo", "Bergen", "Trondheim", "Stavanger", "Norge"),
    "Denmark": ("dk", "Copenhagen", "København", "Aarhus", "Odense", "Danmark"),
}
for country, locations in countries.items():
    coded_city = ("Toronto" if country == "Canada" else "Example City") + ", " + locations[0].upper()
    for location in (country, "Remote - " + country, *locations, coded_city):
        example = jobs.job("x", "Data Scientist", "Acme", location, "https://a/country")
        assert jobs.region(example) == country, (location, jobs.region(example))
        assert jobs.score(example) >= 5, (country, jobs.score(example))
    for title in ("Data Engineer", "Data Engineering Intern", "Data Scientist", "Data Science Intern",
                  "Analytics Engineer", "Research Scientist", "Research Engineer", "MLOps Engineer", "Quant Researcher"):
        example = jobs.job("x", title, "Acme", country, "https://a/data")
        assert jobs.score(example) >= 5, (country, title, jobs.score(example))
        assert jobs.score(dict(example, descr="Python and Go")) > jobs.score(example)
    assert jobs.score(jobs.job("x", "Marketing Data Science Intern", "Acme", country, "https://a/marketing")) < 5
    assert jobs.score(jobs.job("x", "Data Engineer - Scala", "Acme", country, "https://a/scala")) < 5

for location, expected in (("San Francisco, CA", "USA"), ("Los Angeles, CA, US", "USA"),
                           ("Long Beach, CA", "USA"), ("Pasadena, CA", "USA"),
                           ("Vancouver, Washington, United States", "USA"), ("Waterloo, Iowa, USA", "USA"),
                           ("Melbourne, Florida, USA", "USA"), ("Perth, UK", "Europe"),
                           ("Bergen, Germany", "Europe"),
                           ("Portland, USA", "USA"), ("Vienna, Austria", "Europe"),
                           ("Remote - Europe", "Europe"), ("London, UK", "Europe"),
                           ("No office, worldwide", "Remote"), ("Seattle, WA, USA", "USA")):
    assert jobs.region(jobs.job("x", "Python Developer - Canada team", "Acme", location, "https://a/edge")) == expected, location
print("ok country grouping and scoring")

# The live configuration must actually search each country for the whole role profile.
for country, locations in countries.items():
    assert country in jobs.CFG["linkedin"]["locations"] and country in jobs.CFG["jooble"]["locations"]
    assert locations[0] in jobs.CFG["jsearch"]["countries"]
    assert {"python", "odoo", "golang", "machine learning", "data engineer", "data scientist", "mlops engineer"} <= set(
        jobs.search_keywords(["python developer"], locations[0]))
assert {"ca", "be", "au", "nz"} <= set(jobs.CFG["adzuna"]["countries"])
assert not {"fi", "se", "no", "dk"} & set(jobs.CFG["adzuna"]["countries"])
assert jobs.search_keywords(["python developer"], "Germany") == ["python developer"]

expanded_cfg = dict(search_cfg, country_search={"keywords": ["data scientist"]}, keywords=["python", "odoo"])
expanded_cfg.update(
    linkedin={"keywords": ["python"], "locations": list(countries), "pages": 1, "delay": 0},
    jsearch={"query": "python developer", "countries": [v[0] for v in countries.values()]},
    jooble={"query": "python developer", "locations": list(countries)},
    adzuna={"query": "python developer", "countries": ["ca", "be", "au", "nz"]})
for source in (jobs.linkedin, jobs.jsearch, jobs.jooble, jobs.adzuna):
    with patch.object(jobs, "CFG", expanded_cfg), patch.object(jobs.time, "sleep"), patch.object(
            jobs, "fetch", return_value=LI) as html_requests, patch.object(
            jobs, "fetch_json", return_value={"data": [], "jobs": [], "results": []}) as json_requests:
        source()
        emitted = []
        for call in (html_requests if source == jobs.linkedin else json_requests).call_args_list:
            url, query = urlparse(call.args[0]), parse_qs(urlparse(call.args[0]).query)
            if source == jobs.linkedin:
                emitted.append((query["keywords"][0], query["location"][0]))
            elif source == jobs.jooble:
                emitted.append((call.args[1]["keywords"], call.args[1]["location"]))
            elif source == jobs.jsearch:
                emitted.append((query["query"][0], query["country"][0]))
            else:
                emitted.append((query["what"][0], url.path.split("/")[4]))
        locations = expanded_cfg[source.__name__]["locations" if source in (jobs.linkedin, jobs.jooble) else "countries"]
        for location in locations:
            assert ("odoo", location) in emitted and ("data scientist", location) in emitted, (source.__name__, emitted)
print("ok country search dispatch")

# Aggregators sometimes return ambiguous cities without a country; keep the query context.
for source, response in (
    (jobs.jsearch, {"data": [{"job_title": "Data Scientist", "job_city": "London", "job_apply_link": "https://a/ca"}]}),
    (jobs.jooble, {"jobs": [{"title": "Data Scientist", "location": "London", "link": "https://a/ca"}]}),
    (jobs.adzuna, {"results": [{"title": "Data Scientist", "location": {"display_name": "London, Ontario"}, "redirect_url": "https://a/ca"}]}),
):
    cfg = dict(search_cfg)
    cfg[source.__name__] = {"query": "python", "locations" if source == jobs.jooble else "countries":
                            ["Canada" if source == jobs.jooble else "ca"]}
    with patch.object(jobs, "CFG", cfg), patch.object(jobs, "fetch_json", return_value=response):
        fetched = source()
        assert fetched and all(jobs.region(j) == "Canada" for j in fetched), (source.__name__, fetched)
print("ok aggregator country context")

# Same employer/title in two countries survives; another source for the same country does not.
# Rescoring legacy rows keeps shown history and allows later cross-country postings.
with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    connection = jobs.db()
    postings = [jobs.job("linkedin", "Data Scientist", "Global Co", country, "https://a/" + country.replace(" ", ""))
                for country in ("Netherlands", *countries)]
    assert jobs.store(connection, postings) == 9
    assert jobs.store(connection, [dict(j, source="adzuna", url=j["url"] + "/copy") for j in postings]) == 0
    connection.execute("update jobs set region='Europe', score=0, shown='2026-09-20'")
    connection.commit()
    jobs.rescore(connection)
    saved = connection.execute("select * from jobs").fetchall()
    assert len(saved) == 9 and all(r["shown"] == "2026-09-20" and r["score"] >= 5 for r in saved)
    messages = jobs.telegram_messages(saved)
    assert len(messages) == 9
    for country in ("Netherlands", *countries):
        assert sum("<b>" + country + "</b>" in message for message in messages) == 1, (country, messages)
    inbox_rows, fresh = jobs.write_inbox(connection, everything=True)
    inbox_text = (Path(temp) / "inbox.md").read_text(encoding="utf-8-sig")
    assert len(inbox_rows) == 9 and not fresh
    assert all("## " + country + " (1)" in inbox_text for country in ("Netherlands", *countries))
    assert jobs.store(connection, [dict(postings[1], location="Sydney", url="https://a/australian-copy")]) == 0
    connection.close()
print("ok country storage and digests")

# JobTech normalizes Swedish government listings and retains good results after a query fails.
swedish = {"hits": [{"headline": "Data Scientist", "webpage_url": "https://arbetsformedlingen.se/platsbanken/annonser/123",
                     "publication_date": jobs.TODAY + "T10:00:00", "employer": {"name": "Example AB"},
                     "description": {"text": "Python and machine learning"},
                     "workplace_address": {"city": "GÄVLE", "country": "Sverige", "country_concept_id": "i46j_HmG_v64"}}]}
with patch.object(jobs, "CFG", {"keywords": ["python"], "country_search": {"keywords": ["data scientist", "research engineer"]}}), patch.object(
        jobs, "fetch_json", side_effect=[swedish, RuntimeError("unavailable"), swedish]) as requests, patch.object(jobs, "log"):
    fetched = jobs.jobtech()
    assert len(fetched) == 2 and all(jobs.region(j) == "Sweden" and jobs.score(j) >= 5 for j in fetched)
    assert fetched[0]["company"] == "Example AB" and fetched[0]["posted"] == jobs.TODAY
    assert fetched[0]["url"] == "https://arbetsformedlingen.se/platsbanken/annonser/123"
    queries = [parse_qs(urlparse(call.args[0]).query) for call in requests.call_args_list]
    assert {q["q"][0] for q in queries} == {"python", "data scientist", "research engineer"}
    assert all(q["country"] == ["i46j_HmG_v64"] and int(q["limit"][0]) <= 100 for q in queries)
print("ok JobTech source")

# SmartRecruiters supplies lowercase ISO codes, including cities outside the alias list.
ats_jobs = {"content": [{"id": str(i), "name": "Data Scientist", "releasedDate": jobs.TODAY,
                         "location": {"city": city, "country": code}}
                        for i, (city, code) in enumerate((("Hoofddorp", "nl"), ("Hamilton", "nz"), ("Pori", "fi"), ("Kitchener", "ca")))]}
with patch.object(jobs, "CFG", {"keywords": ["python"], "companies": {"smartrecruiters": {"example": "Example"}}}), patch.object(
        jobs, "fetch_json", return_value=ats_jobs):
    fetched = jobs.ats()
    assert [jobs.region(j) for j in fetched] == ["Netherlands", "New Zealand", "Finland", "Canada"], fetched
with patch.object(jobs, "CFG", {"companies": {"workable": {"example": "Example"}}}), patch.object(
        jobs, "fetch_json", return_value={"jobs": [{"title": "Data Scientist", "city": "Kitchener", "country": "CA", "url": "https://a/canadian"}]}):
    fetched = jobs.ats()
    assert len(fetched) == 1 and jobs.region(fetched[0]) == "Canada" and jobs.score(fetched[0]) >= 5, fetched
print("ok ATS country codes")
