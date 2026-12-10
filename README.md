# ✈ JobPilot

JobPilot is a local, private job-application assistant. It finds jobs on public ATS job boards
(Greenhouse, Lever, Ashby, SmartRecruiters, Workday) and fills in applications using **only**
your saved profile and Q&A bank. It runs **24/7 by default** (or within a schedule window you set) and
**never** applies to companies on your block list.

* Everything runs on your machine (`127.0.0.1`). It sends no analytics, and your data stays in `backend/data/`.
* It does not invent answers. If a required question can't be answered from your profile or Q&A
  bank, the job goes to **Needs Review** with a screenshot and is not submitted.
* It does not bypass CAPTCHAs, logins or anti-bot checks. Those jobs are marked
  **Manual Action Needed**, and JobPilot moves on to the next one.
* **Dry Run is ON by default**: it fills every form and takes a screenshot, but never clicks Submit.

---

## 1. Install

Requirements: **Python 3.11+** ([python.org](https://www.python.org/downloads/); on Windows tick
*"Add python.exe to PATH"*) and **Node.js 18+**.

### Quick start (one command)

```bash
# macOS / Linux
./run.sh
```
```bat
:: Windows
run.bat
```

On the first run the script will:
1. create `.venv` and install `requirements.txt`
2. install the Playwright Chromium browser (`python -m playwright install chromium`)
3. copy `.env.example` to `.env`
4. build the dashboard (`frontend/` to `frontend/dist`)
5. start the app at **http://127.0.0.1:8000**

### Manual setup (same steps, by hand)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env               # Windows: copy .env.example .env
cd frontend && npm install && npm run build && cd ..
cd backend && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Frontend development (hot reload):** run the backend as above, then `cd frontend && npm run dev`
and open http://127.0.0.1:5173. Vite proxies `/api` to port 8000.

> Linux servers may also need `python -m playwright install-deps chromium`.

---

## 2. Fill in your profile

Open **Profile & Q&A** in the dashboard:

| Section | Notes |
|---|---|
| Contact, links | Name, email, phone, address, LinkedIn, GitHub, portfolio |
| Documents | Upload your **resume PDF**. A cover letter PDF is optional. The cover-letter *template* fills cover-letter text boxes; `{company}` and `{job_title}` are replaced automatically. |
| Work authorization | Yes / No / **Not set**. "Not set" is never answered for you. Questions like "authorized to work *without* sponsorship?" are answered only when both answers agree. |
| Experience, education, salary, start date, notice period | Free text |
| EEO | Defaults to **"I prefer not to answer"**. JobPilot picks the form's matching "decline" option. If a form has no such option, the job goes to Needs Review. |
| **Q&A bank** | Question pattern → your answer. `contains` (the phrase appears in the question), `exact`, or `regex`. Seeded with *"how did you hear about" → "Company website"*. |

Tip: add consent boxes you're happy to accept, for example `privacy policy` → `Yes`. Required
checkboxes are only ticked when your Q&A bank says so.

### How fields are matched
Every visible input, textarea, select, radio group, checkbox, date field, file upload and custom
dropdown is read with its **label, name, id, placeholder and aria-label**. These are compared with
fuzzy synonyms and patterns for each profile field, plus your Q&A bank (your answers win ties).
A question about someone else ("emergency contact name", "manager's phone") is excluded, and so
is a technology-specific question ("years of Python experience"). For a dropdown, JobPilot picks
an option only when the match is unambiguous (yes/no, state abbreviations, country aliases,
experience ranges like "3-5 years").

---

## 3. Choose what to search

Open **Search & Queue**.

* **Sources & company boards.** ATS boards are per company, so list the companies to watch:
  * Greenhouse: board token from `boards.greenhouse.io/<token>` (e.g. `gitlab`)
  * Lever: slug from `jobs.lever.co/<slug>`
  * Ashby: name from `jobs.ashbyhq.com/<name>`
  * SmartRecruiters: identifier from `jobs.smartrecruiters.com/<Identifier>`
  * Workday: `<tenant>.wd5.myworkdayjobs.com/<Site>`. This source is **off by default**:
    Workday nearly always requires an account login, so these jobs end as *Manual Action Needed*.
* **Filters:** titles, keywords, locations (add `remote` to accept remote jobs anywhere),
  remote/hybrid/onsite, experience level (inferred from the title), posted within X days, and
  title words to exclude.
* **Paste job URLs** to queue specific jobs. Filters are skipped for these, but the block list is
  still applied.

Discovery uses only the boards' public JSON APIs. It runs every *N* minutes while the worker is
running and inside the window. You can also click **Discover now**.

---

## 4. Dry run (default)

1. Fill in your profile and upload your resume.
2. Add a few boards and click **Save & discover now**.
3. On the **Dashboard**, click **▶ Start**. Applications start right away (24/7 by default) unless you set a schedule window in Settings.
4. Open a job to see each field filled, where the answer came from (`profile:<field>` or
   `qa:<id>`), its screenshots (`before_submit`, `needs_review`, `captcha`…), and the full log.
5. Answer the questions in **Needs Review**. They're saved to your Q&A bank and the job is
   re-queued. If the window is open, it is re-run immediately.

Tip: in **Settings**, tick *Show the browser window* to watch it work (headed mode).

## 5. Switch to live mode

When the dry runs look right: **Settings → untick "Dry run" → confirm → Save settings.**
The dashboard banner turns red (**LIVE**). From then on JobPilot clicks Submit, waits for a
confirmation page, and saves an `after_submit` / `confirmation` screenshot.
Tick *Dry run* again at any time to go back.

---

## How the safety rules are enforced

| Rule | Where |
|---|---|
| **Block list** (NVIDIA, Amazon, Google, Facebook/Meta, Microsoft, CVS Health and their brands) | Checked (1) when a job is found, (2) before the browser opens it, and (3) right before Submit. Check 3 also uses the company name shown on the page and the final URL after redirects. Editing the list re-checks queued jobs. Every skip is logged as **"Blocked company"**. `backend/app/services/blocklist.py` |
| Name normalization | lowercase, strip accents/punctuation/`.com`, strip Inc, LLC, Corp, Ltd, Corporation, Co, PLC… |
| Matching | **exact**: company equals the name or an alias. **word** (default for the seeded list): also blocks names containing the primary name as whole words ("Google Cloud"), never partial words ("Amazonas Consulting" is allowed). Aliases are always exact-only because several are ordinary words (Ring, Meta…). Domains match the domain and its subdomains. ATS board slugs (`boards.greenhouse.io/twitch`) are matched too. |
| Schedule window (24/7 by default; equal start and end = always open; `JOBPILOT_WINDOW_START`/`_END` env vars override Settings on every start) | Before starting *each* application. An application in progress when the window closes finishes cleanly, and no new one starts. `services/schedule.py`, `services/worker.py` |
| Daily cap (25) + random 2–6 min delay | `can_start_application()` in `services/schedule.py`. Applied and dry-run applications both count toward the cap. |
| Never apply twice | Dedupe by canonical URL (tracking params and `/apply` removed), or by the same normalized company + title. `services/dedupe.py` |
| Retry at most once | Failures *before* Submit are retried once. If Submit was clicked but no confirmation was recognised, the job goes to Manual Action and is **never** retried automatically (to avoid applying twice). |
| CAPTCHA / login | A visible CAPTCHA challenge or a sign-in wall leads to *Manual Action Needed* with a screenshot. Invisible score-based badges are not treated as challenges, and JobPilot doesn't interact with them. |
| robots.txt | Checked before opening each application page (can be toggled in Settings). Each source can be switched on or off. |
| Logging | Every action goes to `backend/data/logs/jobpilot.log` and to the `action_logs` table (the **Activity Log** page). |

---

## Tests

```bash
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pytest
```

| File | Covers |
|---|---|
| `tests/test_blocklist.py` | Normalization; **every** blocked company and alias in both match modes; legal-suffix variants; URL/domain/ATS-slug blocking; similar-but-different names (*Amazonas Consulting, Meta Financial Group, RingCentral, Audible Magic…*) are **not** blocked; word vs exact mode; DB logging of "Blocked company" |
| `tests/test_schedule.py` | 09:00 inclusive / 21:00 exclusive, DST, other timezones, overnight windows, next window start, local-day bounds, delay bounds, cap/pause/delay gating |
| `tests/test_field_matching.py` | Label/name/id/placeholder/aria matching, refusing to guess, sponsorship vs authorization, EEO decline options, state/country aliases, experience ranges, dates, cover-letter template, file uploads, Q&A bank priority |
| `tests/test_dedupe.py` | URL canonicalization, dedupe keys, DB-level duplicate detection |

---

## Project structure

```
backend/app/
  main.py              FastAPI app (serves the built dashboard too)
  config.py  db.py     .env settings, SQLAlchemy engine (SQLite by default)
  models.py            Profile, QAEntry, BlockedCompany, Job, ActionLog, AppSettings
  routers/             REST API (profile & Q&A, block list, jobs/stats/logs, settings/worker)
  services/            blocklist, schedule, dedupe, field_matcher, discovery, worker, robots, seed
  automation/          Playwright: field extraction, filling, CAPTCHA/login detection, applier
  adapters/            base.py (common interface) + greenhouse, lever, ashby, smartrecruiters, workday
frontend/              React + Vite + Tailwind dashboard
tests/                 pytest suite
```

### Adding a job source
Subclass `JobAdapter` (`backend/app/adapters/base.py`). Implement `matches_url()` and
`discover()`. Optionally override `fetch_posting()`, `application_url()`, `submit_selectors`,
`confirmation_texts` and `company_from_page()`. Then register the adapter in `adapters/__init__.py`.
It will appear in the UI automatically.

### Switching to Postgres
`pip install "psycopg[binary]"`, then set
`JOBPILOT_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/jobpilot` in `.env`.
Tables are created on startup.

## Known limitations
* Custom widgets vary a lot between employers. Anything JobPilot can't fill confidently goes to
  Needs Review rather than being guessed, so expect a few reviews per new company at first. Your
  Q&A bank grows quickly, so this tapers off.
* Lever and some Greenhouse boards show an hCaptcha/reCAPTCHA challenge on Submit. Those jobs
  become *Manual Action Needed*, and you finish them in your own browser.
* Workday and many SmartRecruiters flows need an account, so they end as *Manual Action Needed*.
* You are responsible for following each site's terms of service. Keep the delays human-paced
  and the daily cap reasonable.
