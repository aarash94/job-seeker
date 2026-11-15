# Job Auto-Apply Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Submit truthful applications for eligible non-Iranian jobs through employer forms as jobs arrive, and report confirmed results and manual actions in Telegram.

**Architecture:** Keep `jobs.py` as the sequential discovery engine. Add a persistent SQLite application queue and one local manual command that drains it with one worker; rules enforce exclusions, a DeepSeek adapter assesses CV fit and drafts grounded answers, and browser adapters submit supported employer forms. Every uncertain result is recorded and reported without a blind retry.

**Tech Stack:** Python 3.9+, SQLite, existing `curl`, `pypdf` for CV text, Playwright Python with one browser worker, DeepSeek Chat Completions API.

**Spec:** `docs/superpowers/specs/2026-11-15-job-auto-apply-design.md`

## Global Constraints

- Use the user's current PDF for uploads; keep PDF, profile, browser state, and API credentials outside Git.
- No Iran roles; no research scientist, analytics engineer, DevOps, Lead, Staff, or stated minimum over five years.
- Relocation requires explicit visa sponsorship and relocation support; remote requires evidence the employer accepts an applicant working from Iran.
- LinkedIn Easy Apply is manual; LinkedIn external Apply goes to the employer form when its destination can be reliably found.
- No daily application cap; queue each newly discovered candidate and process every queued item during a manual local run with one application worker. Do not backfill history on enablement. Between manual runs, newly posted jobs wait.
- Unknown required form answers, login/registration, CAPTCHA, or uncertain submission results require a manual action notice.
- Never claim unlisted skills or invent CV facts; write clear, natural answers without claiming detector evasion.
- Development heavy builds and browser tests on this Mac use `/Users/apple/.local/bin/dev-heavy`; one worker and bounded timeouts.

## Review Focus

- `5+ years` is allowed while `6+ years` is excluded; ambiguous experience wording is never auto-submitted (Task 1).
- `remote worldwide` with an Iran exclusion is rejected; a vague remote label is insufficient (Task 1).
- Two sources or regions for the same employer requisition yield one application (Task 2).
- A timeout after clicking Submit remains uncertain and is never automatically retried (Task 5).
- Login, CAPTCHA, or an unknown mandatory question creates a manual action with the original job link (Tasks 4-5).

---

### Task 1: Narrow discovery and define hard eligibility

**Files:** Modify `jobhunt/config.json`, `jobhunt/jobs.py`, `jobhunt/test_jobs.py`; create `jobhunt/eligibility.py`, `jobhunt/test_eligibility.py`.

**Interfaces:** `hard_exclusion(job: dict, full_text: str = "") -> str | None` (use `Optional[str]` in Python 3.9); `location_path(job: dict, full_text: str) -> str | None` returns `relocation`, `remote_iran`, or `None`.

- [ ] Write failing tests for excluded titles, Iran source/location, 5 versus 6 years, ambiguous requirements, explicit relocation support, remote Iran acceptance, and remote Iran exclusion.
- [ ] Run `python3 jobhunt/test_eligibility.py` and confirm those assertions fail for the missing implementation.
- [ ] Implement `hard_exclusion` and `location_path`; remove `research scientist` and `analytics engineer` query terms and DevOps-only feeds. In `score`, suppress excluded titles and known over-five-year descriptions from digests without changing other scoring.
- [ ] Update the old tests that intentionally expected unwanted roles and run `python3 jobhunt/test_eligibility.py` plus `python3 jobhunt/test_jobs.py`; both must pass.
- [ ] Commit only this task's files.

### Task 2: Add a persistent application queue and idempotent state

**Files:** Create `jobhunt/applications.py`, `jobhunt/test_applications.py`; modify `jobhunt/jobs.py`.

**Interfaces:** `ensure_schema(conn: sqlite3.Connection) -> None`; `enqueue_new(conn: sqlite3.Connection, fetched_day: str) -> int`; `claim_next(conn: sqlite3.Connection) -> sqlite3.Row | None`; `finish(conn, application_id: str, state: str, reason: str = "", evidence: str = "") -> None`. States: `queued`, `checking`, `applied`, `skipped`, `needs_review`, `uncertain`.

- [ ] Write failing tests for one queue row per canonical employer requisition across sources/regions, no historical backfill, crash-safe claiming, and no requeue of applied/uncertain rows.
- [ ] Run `python3 jobhunt/test_applications.py` and confirm failures.
- [ ] Add the application table and transitions; enqueue after each source batch is stored without changing the digest's `shown` field. Use a separate SQLite connection for the one worker.
- [ ] Run `python3 jobhunt/test_applications.py` and `python3 jobhunt/test_jobs.py`; both must pass.
- [ ] Commit only this task's files.

### Task 3: Load the private profile and current CV

**Files:** Create `jobhunt/applicant.py`, `jobhunt/test_applicant.py`, `jobhunt/profile.example.json`, `jobhunt/requirements-autoapply.txt`; modify `.gitignore`, `jobhunt/README.md`.

**Interfaces:** `load_applicant(profile_path: Path) -> dict` validates name, email, phone, CV path, work authorization `false`, sponsorship `true`, links, and current PDF existence; `cv_facts(pdf_path: Path) -> str` extracts text and removes contact lines before AI use.

- [ ] Write failing tests with a synthetic PDF/profile for missing fields, wrong answers, absent CV, and redaction; never use the real CV in tests.
- [ ] Run `python3 jobhunt/test_applicant.py` and confirm failures.
- [ ] Implement profile validation and `pypdf` extraction; document the private Windows CV path and keep all personal data and browser state ignored by Git.
- [ ] Run `python3 jobhunt/test_applicant.py` and confirm pass.
- [ ] Commit only this task's files.

### Task 4: AI fit assessment and grounded answer generation

**Files:** Create `jobhunt/ai_fit.py`, `jobhunt/test_ai_fit.py`; modify `jobhunt/applications.py`, `jobhunt/README.md`.

**Interfaces:** `assess(job_text: str, cv_facts: str, request_json: Callable) -> dict` returns `eligible`, `must_have_evidence`, `missing_requirements`, `short_answers`, and `reason`. `request_json` is an injectable transport for a configured authorized OpenAI-compatible endpoint.

- [ ] Write failing tests for a strong Python/Odoo match, absent production Go/ML evidence, fabricated CV claims, malformed model JSON, and unknown mandatory form answers.
- [ ] Run `python3 jobhunt/test_ai_fit.py` and confirm failures.
- [ ] Implement strict response validation and grounding checks; on invalid, unavailable, or unconfigured AI, record `needs_review` and make no submission. Do not put contact details in AI prompts or logs.
- [ ] Run `python3 jobhunt/test_ai_fit.py` and confirm pass with a fake transport; verify no live API call occurs in tests.
- [ ] Commit only this task's files.

### Task 5: Apply through employer forms and verify confirmation

**Files:** Create `jobhunt/form_apply.py`, `jobhunt/test_form_apply.py`, and local HTML form fixtures under `jobhunt/fixtures/`; modify `jobhunt/applications.py`, `jobhunt/requirements-autoapply.txt`.

**Interfaces:** `resolve_form(job: dict, page) -> dict` records final employer URL, full description, form fields, and LinkedIn button type when observable; `submit_form(form: dict, applicant: dict, answers: dict, page, dry_run: bool) -> dict` returns `applied`, `needs_review`, or `uncertain` with redacted evidence.

- [ ] Write failing local-browser tests for CV upload, contact fields, sponsorship answers, registration/CAPTCHA blocking, Easy Apply manual routing, external Apply routing, unknown mandatory field, success confirmation, and timeout after submit.
- [ ] Run those focused browser tests through `dev-heavy` and confirm expected failures; if lock exit is 75, defer without retry loops.
- [ ] Implement one generic labeled-field adapter plus adapters for the first verified employer form families. Keep one browser context/worker and no CAPTCHA or login bypass; stop on any required field that cannot be answered from the profile/CV.
- [ ] Run focused browser tests through `dev-heavy` and confirm pass; dry-run at least one real employer form without clicking Submit.
- [ ] Commit only this task's files.

### Task 6: Wire manual local processing, Telegram status, and deployment steps

**Files:** Modify `jobhunt/jobs.py`, `jobhunt/applications.py`, `jobhunt/serve.cmd`, `jobhunt/README.md`; create `jobhunt/test_autoapply_flow.py`.

**Interfaces:** `application_worker(stop_event) -> None` processes one queued job at a time; `application_digest(conn) -> str` reports applied, skipped, needs-review, and uncertain counts with links and reasons.

- [ ] Write failing tests showing a new job is queued during discovery, one worker consumes it, the digest still runs, and a worker failure leaves the scheduler alive.
- [ ] Run `python3 jobhunt/test_autoapply_flow.py` and confirm failures.
- [ ] Wire a manual local command that runs discovery and drains the application queue with one worker, bounded per-job timeouts, Telegram result notices, and startup reconciliation of `checking` rows to `uncertain`. Keep the Windows `serve` task focused on discovery for now. Document local dependency install, private profile/CV placement, DeepSeek setup, dry run, later Linux deployment, and `ExecutionTimeLimit=PT0S`.
- [ ] Run all lightweight tests, then browser tests through `dev-heavy`; inspect output before claiming completion. Confirm `git diff --check` is clean.
- [ ] Commit only this task's files.

## Live readiness

Before local live submission, verify DeepSeek is reachable, the current PDF is on the Mac, at least one real form dry-run reaches the final submission step, and the first live application produces an actual confirmation. Before later unattended Linux deployment, repeat these checks on the Linux server. Forms that cannot meet these checks stay in `needs_review` with a Telegram notice.
