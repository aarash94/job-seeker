"""Durable, single-worker application queue independent of Telegram delivery."""

import datetime as dt
import hashlib
import re
import sqlite3
import urllib.parse

DIRECT_SOURCES = {"greenhouse", "lever", "ashby", "smartrecruiters", "workable", "bamboohr", "personio"}


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute("create table if not exists applications("
                 "id text primary key, job_id text not null, state text not null, reason text not null default '', "
                 "evidence text not null default '', created_at text not null, updated_at text not null)")
    conn.execute("create index if not exists applications_state on applications(state)")
    columns = {row[1] for row in conn.execute("pragma table_info(applications)")}
    if "resolved_key" not in columns:
        conn.execute("alter table applications add column resolved_key text")
    if "form_url" not in columns:
        conn.execute("alter table applications add column form_url text")
    conn.execute("create unique index if not exists applications_resolved on applications(resolved_key)")
    conn.commit()


def _key(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path.rstrip("/").lower()
    if host.endswith("lever.co") or host.endswith("ashbyhq.com"):
        path = re.sub(r"/(?:apply|application)$", "", path)
    # Preserve job IDs in query strings; discard only known tracking parameters.
    query = sorted((name.lower(), value) for name, value in urllib.parse.parse_qsl(parsed.query)
                   if not name.lower().startswith("utm_") and name.lower() not in {"ref", "refid", "source", "trk"})
    return hashlib.sha256((host + path + "?" + urllib.parse.urlencode(query)).encode()).hexdigest()[:24]


def _queue_eligible(item: dict, day: str) -> bool:
    from jobs import CFG, score, target_location
    if not item.get("url") or not target_location(item) or score(item) < CFG.get("min_score", 8):
        return False
    try:
        return not item["posted"] or (dt.date.fromisoformat(day) - dt.date.fromisoformat(item["posted"])).days <= 7
    except ValueError:
        return False


def enqueue_new(conn: sqlite3.Connection, fetched_day: str, job_ids=None) -> int:
    """Queue only IDs inserted by this discovery run, never historical rows."""
    ensure_schema(conn)
    if not job_ids:
        return 0
    placeholders = ",".join("?" for _ in job_ids)
    rows = conn.execute(f"select * from jobs where fetched=? and id in ({placeholders})", (fetched_day, *job_ids)).fetchall()
    count = 0
    for job in rows:
        item = dict(job)
        host = (urllib.parse.urlsplit(item["url"]).hostname or "").lower()
        if host == "linkedin.com" or host.endswith(".linkedin.com"):
            continue  # Keep these in the job inbox for manual Easy Apply; no account login for auto-apply.
        if not _queue_eligible(item, fetched_day):
            continue
        existing = conn.execute("select id,state,reason from applications where job_id=?", (item["id"],)).fetchone()
        if existing:
            if (existing["state"] == "needs_review" and existing["reason"] == "LinkedIn Apply button type unresolved"
                    and item["source"] in DIRECT_SOURCES):
                now = dt.datetime.now(dt.timezone.utc).isoformat()
                cursor = conn.execute("update applications set state='queued',reason='',updated_at=? where id=?",
                                      (now, existing["id"]))
                count += cursor.rowcount
            continue
        now = dt.datetime.now(dt.timezone.utc).isoformat()
        cursor = conn.execute("insert or ignore into applications(id,job_id,state,created_at,updated_at) values(?,?,?,?,?)",
                              (_key(item["url"]), item["id"], "queued", now, now))
        count += cursor.rowcount
    conn.commit()
    return count


def recover_discovery(conn: sqlite3.Connection, fetched_day: str, batch_size: int = 400) -> int:
    """Queue eligible rows saved before an interrupted discovery could finish."""
    total, last_id = 0, ""
    while True:
        ids = [row[0] for row in conn.execute(
            "select id from jobs where fetched=? and id>? order by id limit ?", (fetched_day, last_id, batch_size))]
        if not ids:
            return total
        total += enqueue_new(conn, fetched_day, ids)
        last_id = ids[-1]


def prune_queue(conn: sqlite3.Connection, day: str) -> int:
    """Remove previously queued rows that fail the current location or fit rules."""
    rows = conn.execute("select a.id application_id,j.* from applications a join jobs j on j.id=a.job_id "
                        "where a.state='queued'").fetchall()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    removed = 0
    for row in rows:
        if not _queue_eligible(dict(row), day):
            removed += conn.execute("update applications set state='skipped',reason='outside current job scope',updated_at=? "
                                    "where id=? and state='queued'", (now, row["application_id"])).rowcount
    conn.commit()
    return removed


def reserve_resolved(conn: sqlite3.Connection, application_id: str, form_url: str) -> bool:
    """Claim the final employer requisition before any submit; duplicates cannot claim it."""
    key = _key(form_url)
    row = conn.execute("select resolved_key,state from applications where id=?", (application_id,)).fetchone()
    if not row or row["state"] != "checking":
        return False
    if row["resolved_key"]:
        return row["resolved_key"] == key
    try:
        cursor = conn.execute("update applications set resolved_key=?,form_url=? where id=? and state='checking' and resolved_key is null",
                              (key, form_url, application_id))
        conn.commit()
        return cursor.rowcount == 1
    except sqlite3.IntegrityError:
        conn.rollback()
        return False


def claim_next(conn: sqlite3.Connection):
    conn.execute("begin immediate")
    row = conn.execute("select a.*, j.source, j.title, j.company, j.location, j.url, j.posted, j.descr, "
                       "j.score, j.region, j.remote from applications a join jobs j on j.id=a.job_id "
                       "where a.state='queued' order by a.created_at, a.id limit 1").fetchone()
    if row:
        conn.execute("update applications set state='checking',updated_at=? where id=?",
                     (dt.datetime.now(dt.timezone.utc).isoformat(), row["id"]))
    conn.commit()
    return conn.execute("select a.*, j.source, j.title, j.company, j.location, j.url, j.posted, j.descr, "
                        "j.score, j.region, j.remote from applications a join jobs j on j.id=a.job_id where a.id=?",
                        (row["id"],)).fetchone() if row else None


def finish(conn: sqlite3.Connection, application_id: str, state: str, reason: str = "", evidence: str = "",
           form_url: str = "") -> None:
    if state not in {"applied", "skipped", "needs_review", "uncertain"}:
        raise ValueError("invalid application state")
    cursor = conn.execute("update applications set state=?,reason=?,evidence=?,form_url=coalesce(nullif(?,''),form_url),updated_at=? "
                          "where id=? and state in ('checking','uncertain')",
                          (state, reason[:500], evidence[:500], form_url[:2000], dt.datetime.now(dt.timezone.utc).isoformat(), application_id))
    conn.commit()
    if cursor.rowcount != 1:
        raise ValueError("application cannot be finalized from its current state")


def recover_interrupted(conn: sqlite3.Connection) -> int:
    """A crash after Submit may have succeeded; never retry that row blindly."""
    cursor = conn.execute("update applications set state='uncertain',reason='interrupted during application',updated_at=? "
                          "where state='checking'", (dt.datetime.now(dt.timezone.utc).isoformat(),))
    conn.commit()
    return cursor.rowcount


def requeue_review(conn: sqlite3.Connection, application_id: str) -> None:
    """Resume only a form that was blocked before submission."""
    cursor = conn.execute("update applications set state='queued',reason='',updated_at=? "
                          "where id=? and state='needs_review'",
                          (dt.datetime.now(dt.timezone.utc).isoformat(), application_id))
    conn.commit()
    if cursor.rowcount != 1:
        raise ValueError("only needs-review applications may be resumed")


def requeue_board_review(conn: sqlite3.Connection, day: str) -> int:
    """Retry only board pages that stopped before a form or Submit was reached."""
    rows = conn.execute("select a.id application_id,j.* from applications a join jobs j on j.id=a.job_id "
                        "where a.state='needs_review' and a.reason in "
                        "('one application form could not be identified','unsupported employer application page') "
                        "and j.source!='linkedin'").fetchall()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    count = 0
    for row in rows:
        if _queue_eligible(dict(row), day):
            count += conn.execute("update applications set state='queued',reason='',updated_at=? where id=? and state='needs_review'",
                                  (now, row["application_id"])).rowcount
    conn.commit()
    return count


def requeue_linkedin_review(conn: sqlite3.Connection, day: str) -> int:
    """Retry LinkedIn rows that stopped before an employer destination was known."""
    rows = conn.execute("select a.id application_id,j.* from applications a join jobs j on j.id=a.job_id "
                        "where a.state='needs_review' and j.source='linkedin' and a.reason in "
                        "('LinkedIn Apply button type unresolved','LinkedIn login required to identify Apply button',"
                        "'LinkedIn Apply destination unavailable')").fetchall()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    count = 0
    for row in rows:
        if _queue_eligible(dict(row), day):
            count += conn.execute("update applications set state='queued',reason='',updated_at=? where id=? and state='needs_review'",
                                  (now, row["application_id"])).rowcount
    conn.commit()
    return count


def drain_queue(conn: sqlite3.Connection, process_one, notice=None) -> dict:
    """Process each queued item once with one caller; unexpected failures stay uncertain."""
    ensure_schema(conn)
    recover_interrupted(conn)
    counts = {}
    while (row := claim_next(conn)) is not None:
        try:
            result = process_one(dict(row))
            state = result["state"]
            if state not in {"applied", "skipped", "needs_review", "uncertain"}:
                raise ValueError("invalid worker result")
        except Exception:
            result = {"state": "uncertain", "reason": "application worker failed"}
            state = "uncertain"
        finish(conn, row["id"], state, result.get("reason", ""), result.get("evidence", ""), result.get("url", ""))
        counts[state] = counts.get(state, 0) + 1
        if notice:
            try:
                notice(row, result)
            except Exception:
                pass
    return counts
