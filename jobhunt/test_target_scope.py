"""Run with python3 test_target_scope.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jobs
from applications import enqueue_new, prune_queue
from eligibility import hard_exclusion


allowed = ("Netherlands", "Canada", "USA", "Belgium", "Australia", "New Zealand",
           "Finland", "Norway", "Denmark", "Sweden", "Germany", "United Arab Emirates",
           "Oman", "Qatar", "Saudi Arabia", "Kuwait", "Bahrain", "Singapore", "Malaysia")
assert set(jobs.CFG["linkedin"]["locations"]) == (set(allowed) - {"USA"}) | {"United States"}
assert set(jobs.CFG["jooble"]["locations"]) == set(jobs.CFG["linkedin"]["locations"])
assert set(jobs.CFG["jsearch"]["countries"]) == {"nl", "ca", "us", "be", "au", "nz", "fi", "no", "dk", "se", "de", "ae", "om", "qa", "sa", "kw", "bh", "sg", "my"}
for name in allowed:
    item = jobs.job("linkedin", "Python Backend Engineer", "Acme", name,
                    "https://example.test/" + name.replace(" ", "-"), jobs.TODAY, "Python Django")
    assert jobs.target_location(item), name

for name in ("Iran", "Turkey", "Cyprus", "France", "United Kingdom", "Europe", "GCC", "MENA", "Remote", ""):
    item = jobs.job("linkedin", "Python Backend Engineer", "Acme", name,
                    "https://example.test/" + name.replace(" ", "-"), jobs.TODAY, "Python Django")
    assert not jobs.target_location(item), name

for title in ("Machine Learning Engineering Manager", "AI Solutions Engineer", "QA Test Engineer",
              "AI Sales Specialist", "Marketing AI Manager", "Technical Support Engineer",
              "Business Analyst - ERP & Odoo", "Data Science Expert - AI Content Specialist",
              "GTM Intern - AI Products", "Working Student - Data & AI", "Principal Machine Learning Engineer",
              "VP, Machine Learning Engineer", "Postdoctoral Research Fellow - Data Scientist",
              "Senior Data Architect / Data Engineer"):
    assert hard_exclusion({"source": "linkedin", "title": title, "location": "Germany", "descr": "Python"}), title

assert not jobs.target_location(jobs.job("weworkremotely", "Python Engineer", "Acme", "USA Only",
                                         "https://example.test/us-only", jobs.TODAY, "Python", True))

assert jobs.target_location(jobs.job("remoteok", "Python Backend Engineer", "Acme", "Remote worldwide",
                                     "https://example.test/remote", jobs.TODAY,
                                     "Remote worldwide, applicants from Iran are accepted. Python Django", True)) == "Remote"
assert jobs.target_location(jobs.job("remoteok", "Python Backend Engineer", "Acme", "Remote worldwide including Iran",
                                     "https://example.test/remote-with-iran", jobs.TODAY,
                                     "Python Django", True)) == "Remote"
assert not jobs.target_location(jobs.job("remoteok", "Python Backend Engineer", "Acme", "Remote worldwide",
                                         "https://example.test/remote-unclear", jobs.TODAY, "Python Django", True))

with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    conn = jobs.db()
    included = jobs.job("greenhouse", "Python Backend Engineer", "Acme", "Berlin, Germany",
                        "https://example.test/included", jobs.TODAY, "Python Django")
    excluded = jobs.job("linkedin", "Python Backend Engineer", "Acme", "Paris, France",
                        "https://example.test/excluded", jobs.TODAY, "Python Django")
    unrelated = jobs.job("linkedin", "Software Engineer", "Acme", "Berlin, Germany",
                         "https://example.test/unrelated", jobs.TODAY, "Kubernetes Java")
    stale = jobs.job("linkedin", "Python Backend Engineer", "Old Co", "Berlin, Germany",
                     "https://example.test/stale", (jobs.dt.date.fromisoformat(jobs.TODAY) - jobs.dt.timedelta(days=8)).isoformat(), "Python Django")
    ids = []
    assert jobs.store(conn, [included, excluded, unrelated, stale], ids) == 1
    assert enqueue_new(conn, jobs.TODAY, ids) == 1
    conn.execute("insert into jobs values(?,?,?,?,?,?,?,?,?,?,?,?,NULL,?)",
                 ("legacy", "legacy", "linkedin", excluded["title"], "Legacy", excluded["location"],
                  "https://example.test/legacy", jobs.TODAY, 99, "Europe", excluded["descr"], jobs.TODAY, 0))
    conn.commit()
    rows, _ = jobs.write_inbox(conn, everything=True)
    assert len(rows) == 1 and rows[0]["location"] == "Berlin, Germany", [r["location"] for r in rows]
    assert enqueue_new(conn, jobs.TODAY, ["legacy"]) == 0
    conn.execute("update jobs set location='Paris, France' where location='Berlin, Germany'")
    conn.commit()
    assert prune_queue(conn, jobs.TODAY) == 1
    assert conn.execute("select state from applications").fetchone()[0] == "skipped"
    conn.close()

print("ok target scope")
