#!/usr/bin/env python3
"""Manually discover and process eligible new jobs on this computer.

Default is a dry run. Add --submit only after reviewing a real form preview.
"""

import argparse
import datetime as dt
import fcntl
import getpass
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import jobs
from ai_fit import SURPLUS_CONFIG, assess, deepseek_json, draft_answer, provider_settings
from applicant import cv_facts, load_applicant
from applications import drain_queue, requeue_review, requeue_board_review, requeue_linkedin_review, reserve_resolved, recover_interrupted, recover_discovery, prune_queue
from eligibility import hard_exclusion, location_path


WRITABLE_QUESTIONS = re.compile(r"\b(?:describe|tell us|experience)\b", re.I)
PERSONAL_QUESTIONS = re.compile(r"\b(?:salary|compensation|notice period|start date|disability|ethnicity|gender|veteran|citizenship|nationality|why|motivation|cover letter)\b", re.I)


def acquire_lock(path: Path):
    handle = path.open("a")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError("another local application run is already active") from exc
    return handle


def _iran_available(page, text: str) -> bool:
    selects = page.locator("form select")
    for index in range(selects.count()):
        select = selects.nth(index)
        label = select.evaluate("el => (Array.from(el.labels || []).map(x => x.innerText).join(' ') || el.name || '').toLowerCase()")
        if "country" in label:
            options = select.locator("option").all_text_contents()
            return any(option.strip().lower() == "iran" for option in options)
    if page.get_by_role("combobox", name=re.compile(r"country", re.I)).count():
        return True  # _fill verifies that Iran is an actual selectable option.
    return bool(re.search(r"\b(?:including|includes|accepts applicants from)\s+iran\b", text, re.I))


def process_one(job: dict, applicant: dict, facts: str, page, request_json=deepseek_json, dry_run=True, reserve=None) -> dict:
    exclusion = hard_exclusion(job)
    if exclusion:
        return {"state": "skipped", "reason": exclusion, "url": job["url"]}
    try:
        if job.get("posted") and (dt.date.today() - dt.date.fromisoformat(job["posted"])).days > 7:
            return {"state": "skipped", "reason": "posting is older than seven days", "url": job["url"]}
    except ValueError:
        return {"state": "needs_review", "reason": "posting date is invalid", "url": job["url"]}
    from form_apply import resolve_form, submit_form
    form = resolve_form(job, page)
    if form["state"] != "ready":
        return form
    text = "\n".join(filter(None, (job.get("descr") or "", form["text"])))
    exclusion = hard_exclusion(job, text)
    if exclusion:
        return {"state": "skipped", "reason": exclusion, "url": form["url"]}
    path = location_path(job, text)
    if path is None:
        return {"state": "needs_review", "reason": "visa, relocation, or Iran remote eligibility is unverified", "url": form["url"]}
    if path == "remote_iran" and not _iran_available(page, text):
        return {"state": "needs_review", "reason": "form does not confirm applicants based in Iran", "url": form["url"]}
    try:
        fit = assess(text, facts, request_json)
    except ValueError:
        return {"state": "needs_review", "reason": "AI fit check unavailable or invalid", "url": form["url"]}
    if not fit["eligible"]:
        return {"state": "skipped", "reason": fit["reason"], "url": form["url"]}
    if not dry_run:
        if reserve is None:
            return {"state": "needs_review", "reason": "employer application identity was not reserved", "url": form["url"]}
        if not reserve(form["url"]):
            return {"state": "skipped", "reason": "duplicate employer requisition", "url": form["url"]}
    answers = dict(fit["short_answers"])
    for _ in range(4):
        result = submit_form(form, applicant, answers, page, dry_run=dry_run)
        question = result.get("reason", "").removeprefix("unknown required field: ")
        if result["state"] != "needs_review" or question == result.get("reason"):
            return result
        if PERSONAL_QUESTIONS.search(question) or not WRITABLE_QUESTIONS.search(question):
            return result
        try:
            answers[question] = draft_answer(question, text, facts, request_json)
        except ValueError:
            return {"state": "needs_review", "reason": "required question needs a verified answer: " + question, "url": form["url"]}
    return {"state": "needs_review", "reason": "too many required questions to answer safely", "url": form["url"]}


def _queued(conn):
    return conn.execute("select a.*, j.source, j.title, j.company, j.location, j.url, j.posted, j.descr, "
                        "j.score, j.region, j.remote from applications a join jobs j on j.id=a.job_id "
                        "where a.state='queued' order by a.created_at, a.id").fetchall()


def _write_report(conn):
    rows = conn.execute("select a.*, j.company, j.title, j.url from applications a join jobs j on j.id=a.job_id "
                        "order by a.updated_at desc").fetchall()
    lines = ["# Application status", "", "An `applied` entry requires a visible submission confirmation. "
             "`uncertain` entries must be checked manually before any retry.", ""]
    for row in rows:
        detail = (f" · [form]({row['form_url']})" if row["form_url"] else "")
        detail += (f" · confirmation: {row['evidence']}" if row["evidence"] else "")
        lines.append(f"- **{row['state']}** · {row['company']} · {row['title']} · [posting]({row['url']}){detail} · "
                     f"ID `{row['id']}` · {row['reason']} · {row['updated_at']}")
    path = jobs.HERE / "applications.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _telegram_results(results):
    if not results:
        return
    counts = {}
    for _, result in results:
        counts[result["state"]] = counts.get(result["state"], 0) + 1
    header = "📨 Application run: " + ", ".join(f"{key} {value}" for key, value in sorted(counts.items()))
    chunks = [header]
    current = ""
    for row, result in results:
        if result["state"] == "skipped":
            continue
        line = (f"\n{html.escape(result['state'])}: <a href=\"{html.escape(result.get('url') or row['url'], quote=True)}\">"
                f"{html.escape(row['company'] or '?')} — {html.escape(row['title'])}</a> · "
                f"{html.escape(result.get('reason', ''))[:250]}")
        if len(current) + len(line) > 3800:
            chunks.append(current)
            current = ""
        current += line
    if current:
        chunks.append(current)
    for chunk in chunks:
        try:
            jobs.tg_send(chunk)
        except Exception as exc:
            jobs.log(f"application Telegram notice failed: {type(exc).__name__}")
            break
        time.sleep(1)


def report_progress(kind, index, total, row, result):
    detail = f": {result['reason']}" if result.get("reason") else ""
    print(f"{kind} {index}/{total}: {row['company']} — {row['title']} → {result['state']}{detail}", flush=True)


def discovery_needed(queued_count, *, queued, discover):
    return discover or (not queued and queued_count == 0)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Discover and process eligible jobs locally; dry run by default")
    discovery = parser.add_mutually_exclusive_group()
    discovery.add_argument("--queued", action="store_true", help="process only previously queued jobs; skip discovery")
    discovery.add_argument("--discover", action="store_true", help="fetch fresh postings even when jobs are already queued")
    parser.add_argument("--submit", action="store_true", help="actually click Submit on supported employer forms")
    parser.add_argument("--resume", metavar="ID", help="requeue one needs-review application after manual action")
    parser.add_argument("--retry-board", action="store_true", help="retry saved board listings blocked before reaching an employer form")
    parser.add_argument("--retry-linkedin", action="store_true", help="retry LinkedIn Apply links after signing in with --login")
    parser.add_argument("--login", metavar="URL", help="open an employer site for manual registration or login, saving browser cookies")
    parser.add_argument("--profile", type=Path, default=jobs.HERE / "profile.json")
    args = parser.parse_args(argv)
    run_lock = acquire_lock(jobs.HERE / ".autoapply.lock")
    if args.login:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as playwright:
            channel = os.environ.get("AUTOAPPLY_BROWSER_CHANNEL", "chrome")
            options = {"user_data_dir": str(jobs.HERE / "browser-state"), "headless": False}
            if channel != "chromium":
                options["channel"] = channel
            context = playwright.chromium.launch_persistent_context(**options)
            context.new_page().goto(args.login, wait_until="domcontentloaded", timeout=30000)
            input("Finish registration/login in the browser, then press Enter here to save the session. ")
            context.close()
        run_lock.close()
        return 0
    saved = jobs.db()
    recover_discovery(saved, jobs.TODAY)
    prune_queue(saved, jobs.TODAY)
    if args.retry_board:
        print(f"Retrying {requeue_board_review(saved, jobs.TODAY)} previously blocked board listings.", flush=True)
    if args.retry_linkedin:
        print(f"Retrying {requeue_linkedin_review(saved, jobs.TODAY)} LinkedIn listings.", flush=True)
    queued_count = saved.execute("select count(*) from applications where state='queued'").fetchone()[0]
    saved.close()
    if discovery_needed(queued_count, queued=args.queued, discover=args.discover):
        jobs.run(queue_applications=True, send_digest=False,
                 sources=[source for source in jobs.SOURCES if source is not jobs.linkedin])
    else:
        print(f"Using {queued_count} queued jobs; skipping discovery. Use --discover to fetch again.", flush=True)
    conn = jobs.db()
    recovered = recover_discovery(conn, jobs.TODAY)
    if recovered:
        print(f"Recovered {recovered} eligible jobs from the interrupted {jobs.TODAY} discovery.", flush=True)
    interrupted = conn.execute("select a.id, j.company, j.title, j.url from applications a join jobs j on j.id=a.job_id "
                               "where a.state='checking'").fetchall()
    recover_interrupted(conn)
    if interrupted:
        _write_report(conn)
        _telegram_results([(dict(row), {"state": "uncertain", "reason": "interrupted during application", "url": row["url"]})
                           for row in interrupted])
    if args.resume:
        requeue_review(conn, args.resume)
    removed = prune_queue(conn, jobs.TODAY)
    if removed:
        print(f"Removed {removed} queued jobs outside the current scope.", flush=True)
    rows = _queued(conn)
    if not rows:
        print("No queued applications. Status:", _write_report(conn))
        conn.close()
        run_lock.close()
        return 0
    applicant = load_applicant(args.profile)
    facts = cv_facts(Path(applicant["cv_path"]))
    if not SURPLUS_CONFIG.exists() and not os.environ.get("DEEPSEEK_API_KEY") and sys.stdin.isatty():
        key = getpass.getpass("DeepSeek API key (hidden): ").strip()
        if key:
            os.environ["DEEPSEEK_API_KEY"] = key
    try:
        endpoint, _, model = provider_settings()
    except ValueError as exc:
        conn.close()
        run_lock.close()
        raise SystemExit(str(exc)) from None
    print(f"AI provider: {'Surplus' if 'surplusintelligence.ai' in endpoint else 'DeepSeek'} · model {model}", flush=True)
    from playwright.sync_api import sync_playwright
    results = []
    with sync_playwright() as playwright:
        channel = os.environ.get("AUTOAPPLY_BROWSER_CHANNEL", "chrome")
        options = {"headless": True}
        if channel != "chromium":
            options["channel"] = channel
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(jobs.HERE / "browser-state"), **options)

        def handle(row):
            page = context.new_page()
            try:
                return process_one(row, applicant, facts, page, dry_run=not args.submit,
                                   reserve=(lambda url: reserve_resolved(conn, row["id"], url)) if args.submit else None)
            finally:
                page.close()

        if args.submit:
            def notice(row, result):
                results.append((dict(row), result))
                report_progress("application", len(results), len(rows), row, result)

            counts = drain_queue(conn, handle, notice)
            print("Submitted run:", counts)
            report = _write_report(conn)
            print("Status:", report)
            _telegram_results(results)
        else:
            for index, row in enumerate(rows, 1):
                try:
                    result = handle(dict(row))
                except Exception:
                    result = {"state": "needs_review", "reason": "preview failed", "url": row["url"]}
                results.append((dict(row), result))
                report_progress("preview", index, len(rows), row, result)
            preview = jobs.HERE / "application-preview.json"
            preview.write_text(json.dumps([{"id": row["id"], "company": row["company"], "title": row["title"],
                                           "url": result.get("url", row["url"]), "state": result["state"],
                                           "reason": result.get("reason", "")} for row, result in results], indent=2), encoding="utf-8")
            counts = {}
            for _, result in results:
                counts[result["state"]] = counts.get(result["state"], 0) + 1
            print("Dry-run preview:", counts, "->", preview)
        context.close()
    conn.close()
    run_lock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
