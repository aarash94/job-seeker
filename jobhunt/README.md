# jobhunt

Daily job discovery for a Python / Odoo back-end engineer looking at Iran, the Gulf, relocation roles in Europe and
remote work worldwide. Every morning it pulls about twenty sources, scores each posting against a keyword profile,
writes a Markdown inbox and sends the new matches to a Telegram chat. Nothing is applied to automatically.

What it looks for: Python back-end roles (Django, FastAPI, Flask), Odoo development, AI and machine-learning engineering
including internships, quant and fintech roles in Python or Go, and Go internships. Search terms live in `config.json`,
scoring weights at the top of `jobs.py`.

Python 3.9+ standard library only, plus the `curl` that ships with macOS, Linux and Windows 10+. Nothing to install.

## Sources

- LinkedIn public job search (paced, read-only), Jobinja, JobVision, Quera Magnet, Ponisha, Parscoders
- RemoteOK, Remotive, Himalayas, Jobicy, Working Nomads, We Work Remotely, Hacker News "Who is hiring",
  Arbeitnow, Landing.jobs, Relocate.me
- Careers feeds of the companies in `config.json` (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, BambooHR, Personio)
- With free API keys in `secrets.json`: JSearch (reaches Indeed, Bayt, GulfTalent and Naukrigulf through Google Jobs),
  Jooble and Adzuna. Those four sites block scripts directly.

## Setup

1. `git clone git@github.com:aarash94/job-seeker.git` and `cd job-seeker/jobhunt`
2. Copy `secrets.example.json` to `secrets.json` and fill in what you have. Every entry is optional; an empty one skips that source.
3. `python test_jobs.py` (prints `ok` lines), then `python jobs.py run`. The first run takes about three minutes. Open `inbox.md`
   in Notepad or VS Code; in PowerShell use `Get-Content inbox.md -Encoding UTF8` so Persian titles display correctly.

### Telegram

1. In Telegram, message @BotFather, send `/newbot`, and copy the token into `secrets.json` under `telegram.token`.
2. Open your new bot and send it `/start`.
3. `python jobs.py chatid` prints your chat id; put it under `telegram.chat_id`.
4. Every run now sends the new matches grouped by region, the top 10 per region by default (`telegram.max_per_region` in `config.json`).

### Windows VPS, every day at 08:30

Install Python from python.org and tick "Add python.exe to PATH". Then in a command prompt, with the real path:

    schtasks /Create /F /SC DAILY /ST 08:30 /TN JobSeeker /TR "C:\path\to\job-seeker\jobhunt\run.cmd"

`schtasks /Run /TN JobSeeker` runs it right away; output lands in `logs\run.log`. Add `/RU yourwindowsuser /RP yourpassword`
to the create command if the task must also run while you are logged off.

### macOS / Linux

cron: `30 8 * * * /usr/bin/python3 /path/to/job-seeker/jobhunt/jobs.py run >> /path/to/job-seeker/jobhunt/logs/run.log 2>&1`

## Commands

    python jobs.py run          fetch, score, write the inbox, send new jobs to Telegram
    python jobs.py inbox --all  rebuild inbox.md from everything stored
    python jobs.py sources      jobs per source and how many pass the threshold
    python jobs.py chatid       Telegram chat ids that have messaged the bot
    python jobs.py rescore      re-score stored jobs after changing keywords or weights
    python test_jobs.py         self-check of scoring, regions, parsers and Telegram formatting

## Tuning (`config.json`)

- `keywords` and `keywords_fa`: search terms sent to the sources.
- `min_score`: inbox threshold, 5 by default. Lower it to see more, raise it to see less.
- `max_age_days`: postings older than this are ignored, 90 by default.
- `linkedin.locations`, `jsearch.countries`, `jooble.locations`, `adzuna.countries`: where to look.
- `companies`: any employer that uses one of the supported ATS systems, keyed by its board token.
- Scoring weights sit at the top of `jobs.py` (`SKILLS`, `BONUS`, `PENALTY`, `OTHER_STACK`). Delete `jobs.db` to re-score from scratch.
