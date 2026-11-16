# jobhunt

Daily job discovery for a Python / Odoo back-end engineer looking at the Netherlands, Canada, USA, Belgium,
Australia, New Zealand, Finland, Norway, Denmark, Sweden, Germany, the six Gulf countries, Singapore and Malaysia.
Worldwide remote work is included only when the listing explicitly accepts applicants working from Iran. At the scheduled times it pulls international sources, scores each posting against a keyword profile,
writes a Markdown inbox and sends the new matches to a Telegram chat. A separate local command can preview or submit eligible employer-form applications when you start it manually.

What it looks for: Python back-end roles (Django, FastAPI, Flask), Odoo development, AI and machine-learning engineering
including internships, quant and fintech roles in Python or Go, and Go internships. Search terms live in `config.json`,
scoring weights at the top of `jobs.py`.

The Netherlands, Canada, Belgium, Australia, New Zealand, Finland, Sweden, Norway, Denmark, Germany, Singapore and Malaysia each have their own
flagged group in Telegram and their own section in the Markdown inbox. Each country searches the full role profile
plus data engineering, data science, quantitative research, research engineering and MLOps.
Relevant titles qualify even when the source omits a description; Python and Go mentions rank higher. Country names,
common cities and country codes identify the groups; remote jobs restricted to a country stay in that country's group.
The same employer/title can appear in different country groups, while duplicate listings within a group are suppressed.

Discovery uses Python 3.9+ standard library and the `curl` that ships with macOS, Linux and Windows 10+. Local applications also need `pypdf` and Playwright (see below).

## Sources

- LinkedIn public job search (paced, read-only)
- RemoteOK, Remotive, Himalayas, Jobicy, Working Nomads, We Work Remotely, Hacker News "Who is hiring",
  Arbeitnow, Landing.jobs, Relocate.me
- Careers feeds of the companies in `config.json` (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, BambooHR, Personio)
- [JobTech / Platsbanken](https://gitlab.com/arbetsformedlingen/job-ads/jobsearch-apis/-/blob/main/docs/GettingStartedJobSearchEN.md),
  Sweden's public employment service: no key needed, up to 100 Swedish listings per search term.
- Additional verified employer feeds: Spotify, Culture Amp, Rocket Lab, Collibra and Trustpilot. These add listings
  in Sweden, Denmark, Belgium, Canada, Australia and New Zealand, alongside their other offices.
- With free API keys in `secrets.json`: JSearch (reaches Indeed, Bayt, GulfTalent and Naukrigulf through Google Jobs),
  Jooble and Adzuna. Those four sites block scripts directly.

LinkedIn, JSearch and Jooble are configured for the requested countries. Adzuna searches only its configured supported markets.
Additional sources do not guarantee matches in every country on every run. The keyed aggregators remain optional;
the expanded country/keyword combinations use more of their API quotas.

## Setup

1. `git clone git@github.com:aarash94/job-seeker.git` and `cd job-seeker/jobhunt`
2. Copy `secrets.example.json` to `secrets.json` and fill in what you have. Every entry is optional; an empty one skips that source.
3. `python test_jobs.py` (prints `ok` lines), then `python jobs.py run`. LinkedIn
   requests are paced and sources run sequentially with one worker. Each source prints a progress line. Open `inbox.md`
   in Notepad or VS Code.

### Telegram

1. In Telegram, message @BotFather, send `/newbot`, and copy the token into `secrets.json` under `telegram.token`.
2. Open your new bot and send it `/start`.
3. `python jobs.py chatid` prints your chat id; put it under `telegram.chat_id`.
4. Every run now sends the new matches grouped by region, the top 10 per region by default (`telegram.max_per_region` in `config.json`).

### Keep it running

`python jobs.py serve` stays in the foreground and does a full run at the times in `config.json` under `schedule`,
08:30 and 20:30 Tehran time by default. Change `utc_offset` for another zone. It posts a startup notice to Telegram so
you can see it is alive, and a warning if a run fails.

On a Windows VPS, register `serve.cmd` once so it starts in the background at every boot, then start it right away:

    schtasks /Create /F /SC ONSTART /TN JobSeekerBot /TR "C:\path\to\job-seeker\jobhunt\serve.cmd" /RU yourwindowsuser /RP yourpassword
    schtasks /Run /TN JobSeekerBot

In Task Scheduler, open **JobSeekerBot → Properties → Settings** and uncheck **Stop the task if it runs longer than: 3 days**. Windows applies that 72-hour limit by default; otherwise this long-running bot stops after three days and the `ONSTART` trigger will not start it again until the next boot. In PowerShell, check the current limit with
`(Get-ScheduledTask -TaskName 'JobSeekerBot').Settings.ExecutionTimeLimit`. A zero limit means it can run indefinitely.

Log: `logs\serve.log`. Stop it with `schtasks /End /TN JobSeekerBot`; after a `git pull`, stop and start it again so the
new code loads.

When upgrading the country and score rules, stop the bot, update the checkout, then run `python jobs.py rescore`
once from `jobhunt` before restarting it. This moves stored jobs into the country groups and applies the new scores
while keeping their delivery history. The next scheduled run rebuilds the inbox and sends new matches as usual.

On macOS or Linux: `nohup python3 jobs.py serve >> logs/serve.log 2>&1 &`

## Local application run

The Windows scheduled task still handles discovery only. Start applications manually on your Mac while checking the first real submissions. The same command can move to Linux later. A manual run uses the existing queue first, discovering new postings only when that queue is empty or you pass `--discover`. It works through its queue with one browser worker. There is **no daily application limit**. New postings wait until the next time you start the command; this phase is not unattended.

1. Create a local environment and install the application dependencies: `python3 -m venv .venv` then `.venv/bin/python -m pip install -r requirements-autoapply.txt`. On this Mac the installed Chrome browser is used. On Linux, install Playwright Chromium and set `AUTOAPPLY_BROWSER_CHANNEL=chromium`.
2. Copy `profile.example.json` to `profile.json`. Fill in your contact information and the absolute path to your **current original PDF resume**. The profile, browser state, previews and status report are ignored by Git. The profile must accurately say `work_authorized_abroad: false` and `needs_sponsorship: true`.
3. Run `.venv/bin/python autoapply.py` for a dry run of the saved queue. It never clicks Submit. Use `--discover` when you want a fresh crawl; `--queued` guarantees no crawl even if the queue is empty. On this Mac, the command reads the token and model from `~/.claude/surplus.json` and uses Surplus's OpenAI-compatible `/v1/chat/completions` endpoint. The file's `/anthropic` URL is for Claude Code and does not need to be changed. If the file is absent, `DEEPSEEK_API_KEY` or a hidden prompt remains available as a fallback. Review `application-preview.json`. Source, ATS board and per-job progress prints as it works.
4. Check `application-preview.json` before submitting. If every entry says `needs_review`, stop: `--submit` would repeat the same blockers. When the preview contains `ready` employer forms, run `.venv/bin/python autoapply.py --submit` to process the queue. Add `--discover` to search again first. Confirm outcomes in `applications.md` and Telegram. An `applied` result means a confirmation was visible; an `uncertain` result must be checked manually before any retry.

The bot excludes positions outside the requested destinations, Iran based jobs and boards, Research Scientist, Analytics Engineer, DevOps, Lead, Staff, Principal, VP, architect, manager, sales, support, QA and unrelated titles, and roles requiring more than five years. The discovery score threshold is 8; this is a preliminary relevance filter, not proof of CV fit. On-site or hybrid jobs need explicit visa sponsorship **and** relocation support; worldwide remote jobs must accept applicants based in Iran. Required questions without a verified answer stop before submission. For experience questions, DeepSeek selects exact passages from the original CV; motivation, cover-letter, salary and other personal questions require your answer. The resume language is kept intact, but no AI detector result can be guaranteed.

LinkedIn listings remain in the job inbox from `jobs.py run` or `jobs.py serve` for manual review. Local `autoapply.py --discover` skips LinkedIn, and LinkedIn listings are not added to the automatic application queue. This avoids the need to sign in to LinkedIn. The public search result does not reliably identify Easy Apply, so open a LinkedIn listing yourself to check its button. To retry board listings blocked before reaching an employer form, use `--queued --retry-board` for a preview after a site or bot change; do not run it with `--submit` when the preview has no `ready` results. Jobicy and other sites that need an account or CAPTCHA appear in `needs_review`, with their link and application ID in `applications.md`. For manual account setup on other sites, use `--login 'EMPLOYER_URL'`, then `--queued --resume APPLICATION_ID --submit`. The saved browser session stays in the ignored `browser-state/` directory.

The selected DeepSeek model receives job text and resume facts with contact lines removed. The API key is not stored in Git. Unsupported forms and uncertain submissions are never marked applied. The first live employer form and its confirmation should be checked before moving this workflow to unattended Linux execution.

## Commands

    python jobs.py serve        keep running, full run at the scheduled times
    python jobs.py run          one run now: fetch, score, write the inbox, send new jobs to Telegram
    python jobs.py inbox --all  rebuild inbox.md from everything stored
    python jobs.py sources      jobs per source and how many pass the threshold
    python jobs.py chatid       Telegram chat ids that have messaged the bot
    python jobs.py rescore      re-score stored jobs after changing keywords or weights
    python test_jobs.py         self-check of scoring, regions, parsers and Telegram formatting
    .venv/bin/python autoapply.py             preview saved applications, discovering only if queue is empty
    .venv/bin/python autoapply.py --discover  fetch fresh jobs before previewing
    .venv/bin/python autoapply.py --submit    submit queued supported applications locally
    .venv/bin/python autoapply.py --queued --retry-board     retry board listings stopped before the employer form
    .venv/bin/python autoapply.py --queued --retry-linkedin  retry LinkedIn listings after manual sign-in

## Tuning (`config.json`)

- `keywords` and `keywords_fa`: search terms sent to the sources.
- `min_score`: inbox and application queue threshold, 8 by default. Lower it to see more, raise it to see less.
- `max_age_days`: postings older than this are ignored, 7 by default.
- `schedule.times` and `schedule.utc_offset`: when `serve` runs, 08:30 and 20:30 at UTC+03:30 by default.
- `linkedin.locations`, `jsearch.countries`, `jooble.locations`, `adzuna.countries`: where to look.
- `country_search.keywords`: extra terms shared by the requested countries on LinkedIn, JobTech and the keyed
  aggregators, alongside the base `keywords`. The legacy `netherlands.keywords` is accepted when `country_search` is absent.
  JSearch, Jooble and Adzuna still need their optional API keys. Other regional search terms and scores stay the same.
- `companies`: any employer that uses one of the supported ATS systems, keyed by its board token.
- Scoring weights sit at the top of `jobs.py` (`SKILLS`, `COUNTRY_SKILLS`, `BONUS`, `PENALTY`, `OTHER_STACK`).
  Run `python jobs.py rescore` after changing them to update stored jobs without losing delivery history.
