"""Run with python3 test_applications.py."""

import sqlite3
from applications import ensure_schema, enqueue_new, claim_next, finish, recover_interrupted, requeue_review, reserve_resolved, requeue_board_review, requeue_linkedin_review


def database():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("create table jobs(id text primary key, source text, title text, company text, location text, url text, "
                 "posted text, descr text, score int, region text, fetched text, remote int)")
    ensure_schema(conn)
    return conn


conn = database()
rows = [
    ("one", "greenhouse", "Python Engineer", "Acme", "Berlin", "https://boards.greenhouse.io/acme/jobs/123?ref=x", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
    ("two", "jsearch", "Python Engineer", "Acme", "Amsterdam", "https://boards.greenhouse.io/acme/jobs/123?utm_source=y", "2026-11-15", "", 12, "Netherlands", "2026-11-15", 0),
    ("old", "greenhouse", "Python Engineer", "Old Co", "Berlin", "https://boards.greenhouse.io/old/jobs/1", "2026-11-14", "", 12, "Europe", "2026-11-14", 0),
    ("iran", "jobinja", "Python Engineer", "Iran Co", "Tehran", "https://jobinja.ir/1", "2026-11-15", "", 12, "Iran", "2026-11-15", 0),
]
conn.executemany("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
assert enqueue_new(conn, "2026-11-15", ["one", "two", "old", "iran"]) == 1
assert conn.execute("select count(*) from applications").fetchone()[0] == 1
conn.execute("update jobs set url='https://boards.greenhouse.io/acme/jobs/123' where id='one'")
conn.commit()
assert enqueue_new(conn, "2026-11-15", ["one"]) == 0
assert conn.execute("select count(*) from applications").fetchone()[0] == 1
conn.executemany("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)", [
    ("query-one", "workable", "Python Engineer", "Beta", "Berlin", "https://apply.example/jobs?id=10&utm_source=x", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
    ("query-two", "workable", "Python Engineer", "Beta", "Berlin", "https://apply.example/jobs?id=11&utm_source=y", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
])
assert enqueue_new(conn, "2026-11-15", ["query-one", "query-two"]) == 2
assert conn.execute("select count(*) from applications").fetchone()[0] == 3
conn.execute("delete from applications where job_id in ('query-one','query-two')")
conn.commit()
claimed = claim_next(conn)
assert claimed["state"] == "checking" and claimed["job_id"] == "one"
assert claim_next(conn) is None
recover_interrupted(conn)
assert conn.execute("select state from applications").fetchone()[0] == "uncertain"
assert enqueue_new(conn, "2026-11-15", ["one", "two"]) == 0
assert claim_next(conn) is None
finish(conn, claimed["id"], "needs_review", "requires registration")
assert conn.execute("select state from applications").fetchone()[0] == "needs_review"
requeue_review(conn, claimed["id"])
assert conn.execute("select state from applications").fetchone()[0] == "queued"
assert claim_next(conn)["id"] == claimed["id"]
finish(conn, claimed["id"], "applied", "confirmed")
try:
    finish(conn, claimed["id"], "needs_review", "later error")
except ValueError:
    pass
else:
    raise AssertionError("an applied result was overwritten")
assert conn.execute("select state from applications").fetchone()[0] == "applied"
try:
    requeue_review(conn, claimed["id"])
except ValueError:
    pass
else:
    raise AssertionError("requeued an applied job")

other = database()
other.executemany("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)", [
    ("lever", "lever", "Python Engineer", "Acme", "Berlin", "https://jobs.lever.co/acme/job-1", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
    ("lever-apply", "jsearch", "Python Engineer", "Acme", "Berlin", "https://jobs.lever.co/acme/job-2", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
    ("indirect", "linkedin", "Python Engineer", "Acme", "Berlin", "https://linkedin.com/jobs/view/888", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
])
assert enqueue_new(other, "2026-11-15", ["lever", "lever-apply", "indirect"]) == 2
first = claim_next(other)
assert reserve_resolved(other, first["id"], "https://jobs.lever.co/acme/job-1/apply") is True
finish(other, first["id"], "applied", "confirmed")
second = claim_next(other)
assert reserve_resolved(other, second["id"], "https://jobs.lever.co/acme/job-1") is False
finish(other, second["id"], "skipped", "duplicate employer form")
assert other.execute("select count(*) from applications where state='applied'").fetchone()[0] == 1

upgraded = database()
upgraded.execute("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)",
                 ("linked", "linkedin", "Python Engineer", "Acme", "Berlin", "https://linkedin.com/jobs/view/100", "2026-11-15", "", 12, "Europe", "2026-11-15", 0))
upgraded.execute("insert into applications(id,job_id,state,reason,created_at,updated_at) values(?,?,?,?,?,?)",
                 ("legacy-linkedin", "linked", "needs_review", "LinkedIn Apply button type unresolved", "now", "now"))
upgraded.commit()
upgraded.execute("update jobs set source='greenhouse',url='https://boards.greenhouse.io/acme/jobs/100' where id='linked'")
upgraded.commit()
assert enqueue_new(upgraded, "2026-11-15", ["linked"]) == 1
assert upgraded.execute("select count(*) from applications").fetchone()[0] == 1
assert upgraded.execute("select state from applications").fetchone()[0] == "queued"

retry = database()
retry.executemany("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)", [
    ("jobtech", "jobtech", "Python Engineer", "A", "Sweden", "https://example.com/a", "2026-11-15", "", 12, "Sweden", "2026-11-15", 0),
    ("linkedin", "linkedin", "Python Engineer", "B", "Canada", "https://example.com/b", "2026-11-15", "", 12, "Canada", "2026-11-15", 0),
    ("login", "jobicy", "Python Engineer", "C", "Germany", "https://example.com/c", "2026-11-15", "", 12, "Germany", "2026-11-15", 0),
    ("done", "arbeitnow", "Python Engineer", "D", "Germany", "https://example.com/d", "2026-11-15", "", 12, "Germany", "2026-11-15", 0),
])
retry.executemany("insert into applications(id,job_id,state,reason,created_at,updated_at) values(?,?,?,?,?,?)", [
    ("a", "jobtech", "needs_review", "one application form could not be identified", "now", "now"),
    ("b", "linkedin", "needs_review", "LinkedIn Apply button type unresolved", "now", "now"),
    ("c", "login", "needs_review", "registration or login required", "now", "now"),
    ("d", "done", "applied", "confirmed", "now", "now"),
])
assert requeue_board_review(retry, "2026-11-15") == 1
assert dict(retry.execute("select job_id,state from applications")) == {"jobtech": "queued", "linkedin": "needs_review", "login": "needs_review", "done": "applied"}
assert requeue_linkedin_review(retry, "2026-11-15") == 1
assert dict(retry.execute("select job_id,state from applications"))["linkedin"] == "queued"
retried = claim_next(retry)
finish(retry, retried["id"], "needs_review", "registration or login required", form_url="https://employer.example/apply")
assert retry.execute("select form_url from applications where id=?", (retried["id"],)).fetchone()[0] == "https://employer.example/apply"
no_linkedin = database()
no_linkedin.executemany("insert into jobs values (?,?,?,?,?,?,?,?,?,?,?,?)", [
    ("li-only", "linkedin", "Python Engineer", "Acme", "Berlin", "https://linkedin.com/jobs/view/123", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
    ("employer", "greenhouse", "Python Engineer", "Acme", "Berlin", "https://boards.greenhouse.io/acme/jobs/123", "2026-11-15", "", 12, "Europe", "2026-11-15", 0),
])
assert enqueue_new(no_linkedin, "2026-11-15", ["li-only", "employer"]) == 1
assert no_linkedin.execute("select job_id from applications").fetchone()[0] == "employer"

print("ok application queue")
