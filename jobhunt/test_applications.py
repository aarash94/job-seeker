"""Run with python3 test_applications.py."""

import sqlite3
from applications import ensure_schema, enqueue_new, claim_next, finish, recover_interrupted, requeue_review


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
print("ok application queue")
