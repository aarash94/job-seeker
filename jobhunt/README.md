# jobhunt

Daily job discovery for a Python / Odoo back-end engineer looking at Iran, the Gulf, relocation roles in Europe and
remote work worldwide. Every morning it pulls about twenty sources, scores each posting against a keyword profile,
writes a Markdown inbox and sends the new matches to a Telegram chat. Nothing is applied to automatically.

What it looks for: Python back-end roles (Django, FastAPI, Flask), Odoo development, AI and machine-learning engineering
including internships, quant and fintech roles in Python or Go, and Go internships. Search terms live in `config.json`,
scoring weights at the top of `jobs.py`.

The Netherlands also has dedicated searches for data engineering, data science, analytics engineering, quantitative
research, research engineering and MLOps. Relevant Dutch titles qualify even when the source omits a description;
Python and Go mentions rank higher. Existing searches continue, and Dutch jobs have their own 🇳🇱 Netherlands group
in Telegram and the Markdown inbox, separate from Europe.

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

### Keep it running

`python jobs.py serve` stays in the foreground and does a full run at the times in `config.json` under `schedule`,
08:30 and 20:30 Tehran time by default. Change `utc_offset` for another zone. It posts a startup notice to Telegram so
you can see it is alive, and a warning if a run fails.

On a Windows VPS, register `serve.cmd` once so it starts in the background at every boot, then start it right away:

    schtasks /Create /F /SC ONSTART /TN JobSeekerBot /TR "C:\path\to\job-seeker\jobhunt\serve.cmd" /RU yourwindowsuser /RP yourpassword
    schtasks /Run /TN JobSeekerBot

Log: `logs\serve.log`. Stop it with `schtasks /End /TN JobSeekerBot`; after a `git pull`, stop and start it again so the
new code loads.

When upgrading to the Netherlands searches, run `python jobs.py rescore` once before restarting the bot. This moves
stored Dutch jobs into the Netherlands group and applies the new scores while keeping their delivery history.

On macOS or Linux: `nohup python3 jobs.py serve >> logs/serve.log 2>&1 &`

## Commands

    python jobs.py serve        keep running, full run at the scheduled times
    python jobs.py run          one run now: fetch, score, write the inbox, send new jobs to Telegram
    python jobs.py inbox --all  rebuild inbox.md from everything stored
    python jobs.py sources      jobs per source and how many pass the threshold
    python jobs.py chatid       Telegram chat ids that have messaged the bot
    python jobs.py rescore      re-score stored jobs after changing keywords or weights
    python test_jobs.py         self-check of scoring, regions, parsers and Telegram formatting

## Tuning (`config.json`)

- `keywords` and `keywords_fa`: search terms sent to the sources.
- `min_score`: inbox threshold, 5 by default. Lower it to see more, raise it to see less.
- `max_age_days`: postings older than this are ignored, 90 by default.
- `schedule.times` and `schedule.utc_offset`: when `serve` runs, 08:30 and 20:30 at UTC+03:30 by default.
- `linkedin.locations`, `jsearch.countries`, `jooble.locations`, `adzuna.countries`: where to look.
- `netherlands.keywords`: extra terms used only for Dutch locations on LinkedIn and the keyed aggregators. JSearch,
  Jooble and Adzuna still need their optional API keys. Other regional search terms and scores stay the same.
- `companies`: any employer that uses one of the supported ATS systems, keyed by its board token.
- Scoring weights sit at the top of `jobs.py` (`SKILLS`, `NETHERLANDS_SKILLS`, `BONUS`, `PENALTY`, `OTHER_STACK`).
  Run `python jobs.py rescore` after changing them to update stored jobs without losing delivery history.
