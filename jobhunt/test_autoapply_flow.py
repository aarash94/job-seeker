"""Run with python3 test_autoapply_flow.py."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import jobs
from applications import drain_queue


with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    posting = jobs.job("greenhouse", "Python Backend Engineer", "Acme", "Berlin, Germany",
                       "https://boards.greenhouse.io/acme/jobs/123", jobs.TODAY,
                       "Visa sponsorship and relocation assistance. Python Django PostgreSQL.")
    with patch.object(jobs, "SOURCES", [lambda: [posting]]), patch.object(jobs, "telegram"):
        jobs.run(queue_applications=True)
    conn = jobs.db()
    assert conn.execute("select count(*) from applications where state='queued'").fetchone()[0] == 1
    assert conn.execute("select count(*) from jobs where shown is not null").fetchone()[0] == 1
    seen = []
    results = drain_queue(conn, lambda row: {"state": "applied", "reason": "confirmed"},
                          lambda row, result: seen.append((row["url"], result["state"])))
    assert results == {"applied": 1} and seen == [(posting["url"], "applied")]
    assert drain_queue(conn, lambda row: (_ for _ in ()).throw(Exception("should not repeat"))) == {}
    conn.close()

with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    conn = jobs.db()
    inserted = []
    jobs.store(conn, [posting], inserted_ids=inserted)
    from applications import enqueue_new
    enqueue_new(conn, jobs.TODAY, inserted)
    results = drain_queue(conn, lambda row: (_ for _ in ()).throw(RuntimeError("browser failed")))
    assert results == {"uncertain": 1}
    assert conn.execute("select state from applications").fetchone()[0] == "uncertain"
    conn.close()

with TemporaryDirectory() as temp, patch.object(jobs, "HERE", Path(temp)):
    linkedin_post = jobs.job("linkedin", "Python Backend Engineer", "Acme", "Berlin, Germany",
                             "https://linkedin.com/jobs/view/999", jobs.TODAY, "")
    employer_post = jobs.job("greenhouse", "Python Backend Engineer", "Acme", "Berlin, Germany",
                             "https://boards.greenhouse.io/acme/jobs/999", jobs.TODAY,
                             "Visa sponsorship and relocation assistance")
    with patch.object(jobs, "SOURCES", [lambda: [linkedin_post], lambda: [employer_post]]), patch.object(jobs, "telegram"):
        jobs.run(queue_applications=True)
    conn = jobs.db()
    queued = conn.execute("select j.url, j.source from applications a join jobs j on j.id=a.job_id").fetchone()
    assert queued["url"] == employer_post["url"] and queued["source"] == "greenhouse", dict(queued)
    conn.close()
print("ok autoapply flow")
