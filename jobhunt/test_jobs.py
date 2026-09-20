"""One runnable check: python3 test_jobs.py"""
import jobs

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
