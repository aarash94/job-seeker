# Job auto-application design

## Intent

Extend the existing job-discovery bot to submit strong, truthful applications through employer-hosted forms, then report the outcome in Telegram. The applicant wants every eligible non-Iranian job handled as it is discovered, with no daily application cap. LinkedIn Easy Apply is manual; LinkedIn postings that lead to external employer forms should be applied to automatically. The first rollout runs manually on the applicant's Mac; unattended Linux deployment comes after local verification.

## Current system

`jobhunt/jobs.py` fetches 21 sources, scores and deduplicates postings, stores title, company, location, URL, truncated description, score, region, and Telegram delivery date in SQLite, and sends a digest. It has no application profile, full-job verification, application state, or browser automation. Some sources have no description. The score threshold of 5 and age limit of 90 days are discovery settings, not application eligibility rules.

The applicant's one-page CV supplied in this session documents about three years of production Python back-end/Odoo work and trading/fintech projects. It does not document production Go or ML engineering. Contact details and CV must be stored outside Git on the Windows VPS. In applications, the applicant reports no current work authorization outside Iran and requires visa sponsorship for relocation.

## Approaches

1. **Rules and templates only:** simple and cheap, but cannot judge whether specific job requirements match the CV or answer varied form questions well.
2. **Rules, structured AI assessment, and site-specific browser form adapters (chosen):** hard rules enforce exclusions, AI assesses fit and drafts factual short answers, and deterministic browser code fills known employer forms. Unknowns become manual tasks.
3. **Unrestricted browser agent:** broader apparent coverage, but it can misread forms, fabricate answers, repeat submissions, and is difficult to verify.

Direct application APIs are insufficient as a general strategy because employer-issued credentials are required for at least some ATS application endpoints. Employer-hosted application pages are the supported path. LinkedIn Easy Apply remains manual. For LinkedIn discoveries with an external Apply destination, resolve the employer form and apply there; use independently fetched employer listings when available. If login, account registration, email verification, CAPTCHA, or an unavailable destination blocks the form, notify the applicant with the exact next action, then resume once it is completed.

References: [Lever Postings API](https://github.com/lever/postings-api), [Playwright Python form actions](https://playwright.dev/python/docs/input), [LinkedIn prohibited software](https://www.linkedin.com/help/linkedin/answer/a1341387/prohibited-software-and-extensions). The AI integration must use a provider authorized and accessible to the applicant; [OpenAI's published API country list](https://developers.openai.com/api/docs/supported-countries) does not list Iran, so the design does not assume OpenAI API access.

## Eligibility

All remaining target fields are eligible for consideration: Python back-end, Odoo/ERP, Go, AI/ML, quant/fintech, data engineering, data science, and research engineering. A field label alone never triggers an application. The posting must be fresh (published within seven days, or verified currently open when the date is absent), and its essential requirements must be supported by the CV. The AI returns a structured decision with cited job/CV evidence; hard rules make the final decision. Production Go and ML are not claimed from the current CV. Unknown essential requirements cause a skip with a reason.

Hard exclusions, enforced before AI assessment and again before submission:

- Iranian positions or Iran-only employers; Iranian listings remain in discovery alerts.
- Research scientist, analytics engineer, DevOps, Lead, or Staff roles, including common title variants.
- Roles explicitly requiring more than five years of experience. Senior roles are assessed against the stated years; the word `senior` alone is not an exclusion.
- Jobs with explicit work-authorization requirements the applicant cannot meet, or explicit refusal to sponsor when relocation is needed.
- Closed jobs, duplicate openings already applied to, and unsupported application surfaces.

Two location paths qualify:

- **Relocation:** employer explicitly offers visa sponsorship and relocation assistance/package for the role and destination.
- **Remote from Iran:** employer explicitly permits worldwide applicants without excluding Iran, and the application form accepts Iran as the applicant's location. A vague `remote` label does not suffice.

When the page lacks enough evidence for location/visa eligibility, the bot marks the posting `needs_review` and sends its link and reason instead of submitting.

## Application profile and answers

Use the exact CV file supplied by the applicant and a separate, gitignored private profile containing contact details, portfolio links, and declared work authorization. Do not copy contact details into repository code, docs, prompts, logs, or tests. The profile answers `No` to current destination-country work authorization and `Yes` to sponsorship where applicable. Do not infer citizenship, visa status, salary expectations, degree completion, disability/demographic answers, or other facts the applicant has not provided.

DeepSeek selects exact resume passages for verified experience questions. Motivation, cover-letter, salary and other personal questions move to `needs_review` unless the applicant has supplied an answer. Do not promise that text will evade AI detectors; the standard is truthful, human-readable writing. Required questions with no grounded answer move the application to `needs_review`; optional unknown questions stay blank. Do not invent skills, employment dates, degrees, sponsorship status, or relocation benefits. Upload the applicant's current original PDF. A newly written CV is optional only when a particular form requires another format; if needed, it must remain accurate and be written in natural language.

## Workflow

1. Keep discovery and Telegram digest behavior. Remove the unwanted explicit search terms for research scientist and analytics engineer; prevent excluded roles from entering the application queue even if a broad source still fetches them.
2. Create an application queue as newly fetched jobs are stored; use a separate application threshold and state, independent of `shown` in the digest. Do not backfill historical jobs when the feature is enabled. A single application worker processes eligible jobs promptly while discovery continues. There is no daily submission cap. Recheck freshness before submission and mark expired jobs as skipped.
3. Resolve the direct employer posting, capture full title, description, location restrictions, sponsorship/relocation evidence, and form URL. Match LinkedIn discoveries to independently fetched employer postings when possible. For LinkedIn listings, distinguish Easy Apply from external Apply when the page provides reliable evidence. Easy Apply goes to the applicant; external Apply goes to the employer form. If the current guest feed does not expose the button type or destination, do not invent it: classify as unresolved and report the link and reason until a supported resolution path exists.
4. Apply hard exclusions. Ask the AI for a structured fit assessment grounded in CV and posting evidence; reject unsupported must-have skills and uncertain eligibility.
5. For supported employer-hosted forms, inspect required fields, fill from the private profile/CV, and submit once. Do not bypass CAPTCHA, login, or verification challenges; mark them `needs_review`.
6. Mark `applied` only after a confirmation page or explicit success response. Save timestamp, employer, posting URL, form URL, confirmation evidence, and redacted error details. Never retry an uncertain submission automatically; reconcile it manually to avoid duplicates.
7. Send a Telegram summary: applied with confirmation, skipped with reason, and manual actions (especially LinkedIn Easy Apply).

The first supported form adapters should be chosen from the bot's existing direct employer feeds (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, BambooHR, Personio) using actual accessible examples. New adapters may be added without changing the eligibility rules. An unsupported form is a reported manual task, never a claimed application. A local command runs discovery and drains every eligible queued item, without a numeric cap. Jobs posted between manual launches wait until the next launch.

## Operations and verification

Keep browser/application concurrency at one and add bounded per-job timeouts. Store the DeepSeek API key, application profile, browser session data, and CV outside Git; redact secrets and personal data from logs. The feature starts with a dry run that produces eligibility and filled-form previews without submitting. Test the exclusion rules, work-authorization answers, application state/idempotency, and success/uncertain-failure handling. Use a local form replica for submission and failure tests, then dry-run at least one real employer form up to its final submission step. The first live submission is checked against its actual confirmation and application record before unattended runs are enabled.

The Windows discovery task may continue on its existing 08:30 and 20:30 Tehran schedule, but local application runs have their own SQLite database unless the data is copied. `ExecutionTimeLimit=PT0S` on the Windows VPS remains necessary; Python cannot recover from Task Scheduler terminating the whole task. Linux deployment can later consolidate discovery and application processing.

## Decisions still needed before live submission

- A DeepSeek API key and acceptable usage budget on the local Mac. Until configured, the worker must not submit applications that need AI fit assessment or generated answers.
- Answers to mandatory salary, notice-period, and demographic questions if encountered; until provided, such forms go to `needs_review`.
- A CV file path on the Windows VPS and confirmation that the file there is the intended current version.
