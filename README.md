# 🎯 Hunt: job search + honest outreach

> Finds openings from free public sources, ranks them against your resume, hides roles you can't apply for, drafts a short email or referral message for each one using only facts from the job post and your resume, fills application forms for you to review, and sends **only what you approve**, from your own Gmail.

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/UI-React%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/hosting-Docker-2496ED?logo=docker&logoColor=white)
![Cost](https://img.shields.io/badge/cost-%240-2ea44f)

---

## ✨ How it works

```mermaid
flowchart LR
    S[🔐 Sign up] --> W[🧭 Setup wizard<br/>Gmail · resume · keys · test email]
    W --> B[🔎 Find jobs<br/>all free sources]
    B --> C[🧹 Filter<br/>role · location · mode · eligibility]
    C --> D[📊 Rank vs resume]
    D --> E{🏢 Company}
    E -- startup --> F[✉️ Published contact<br/>+ cold email]
    E -- big --> G[🔗 Apply + LinkedIn recruiters<br/>+ referral message]
    D --> A[🪄 Auto-fill apply<br/>you click Submit]
    F --> H[🛡️ Fact checks]
    H --> I[👀 You approve]
    I --> J[📤 Background sender<br/>warmup · cap · delays]
```

## 🚀 Run it on your computer (5 steps)

1. Install **Python 3.11+** ([python.org](https://www.python.org/downloads/); on Windows tick *Add python.exe to PATH*).
2. Download or clone this folder.
3. Start it:
   - **Windows:** double-click `run.bat`
   - **macOS / Linux:** `./run.sh`

   The first run creates `.venv`, installs the packages and the Playwright browser, and writes a random `APP_SECRET` into `.env`. Then it opens **http://127.0.0.1:8000**.
4. **Create an account** and follow the setup wizard:
   - your name and Gmail address;
   - a Gmail App Password ([how to get one](https://myaccount.google.com/apppasswords); needs 2-Step Verification);
   - your resume (PDF, DOCX, TXT or pasted text);
   - a Groq key, plus any optional keys;
   - **Send test email to myself**. Sending stays locked until this test passes.
5. Pick filters, click **Find jobs**, then use each job card: Shortlist · Contact · Draft · Auto-fill · Mark applied · Hide.

Next time, run `run.bat` or `./run.sh` again; it skips what's already installed. The UI ships pre-built in `frontend/dist`, so Node.js is only needed if you change the UI (`cd frontend && npm install && npm run build`).

## ☁️ Host it for remote use (Docker)

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste the result as APP_SECRET in .env
docker compose up -d --build                                   # serves on port 8000
```

- Put HTTPS in front of it (Caddy, nginx or a cloud load balancer). Session cookies are HTTPS-only in hosted mode.
- Create your account, then set `ALLOW_SIGNUP=false` in `.env` and run `docker compose up -d` to close sign-ups.
- All data lives in the `hunt-data` volume (`/data`): accounts, each user's folder, and the encrypted keys.
- In hosted mode **Auto-fill apply is hidden**, because it needs a browser on the user's own machine. Job cards show **Open apply page** instead.
- Back up the volume **and** `APP_SECRET`. Without the secret, saved keys can't be decrypted and users must re-enter them.

## 🔑 What each key does

Every key belongs to one user. You enter it in the app, it is encrypted with Fernet using `APP_SECRET`, and afterwards the app only shows `••••` with **Replace**, **Test** and **Delete**.

| Key | Needed | What it does | Get it |
|---|:-:|---|---|
| Gmail App Password | ✅ | Sends your approved emails from your Gmail; checks replies and bounces | [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) |
| Groq | ✅ | Reads your resume (degree, grad year, skills), writes every draft, answers form questions in Auto-fill | [console.groq.com/keys](https://console.groq.com/keys) |
| Gemini | – | Second model when Groq is rate-limited; each draft shows which model wrote it | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) |
| Adzuna (App ID + Key) | – | Adds Adzuna job listings (India, US, UK) | [developer.adzuna.com](https://developer.adzuna.com/signup) |
| GitHub token | – | Finds a company's website and its published org email via GitHub | [github.com/settings/tokens](https://github.com/settings/personal-access-tokens/new) |
| Hunter | – | Adds hiring addresses Hunter has seen published on the web, with the source page (guessed addresses ignored) | [hunter.io/api-keys](https://hunter.io/api-keys) |
| Tavily | – | Searches the company's own domain for a published hiring email | [app.tavily.com](https://app.tavily.com/home) |

## 🖥️ The app

| Screen | What you can do |
|---|---|
| **Sidebar** | Upload or paste your resume. Choose **Role**, **Location** and **Mode** (the same multi-select for all three), add keywords, toggle *Hide US/EU-only roles*, then click **Find jobs** (live progress). Quick links search LinkedIn, Naukri, Internshala, Indeed, Wellfound and YC with your filters |
| **Jobs** | Job cards ranked by match. Search, sort and filter by view (Shortlisted, Startups, Big companies, Has email, Not applied, Open to me). Card actions: Shortlist · Contact (find a published email) · Draft / Referral · Auto-fill or Open apply page · Mark applied · Hide. Shortlisted jobs also get bulk Find contacts, Draft (25 at a time) and Mark all applied |
| **Drafts** | Edit To, Subject and Message. Check the quoted job-post and resume lines, issues and sources. Delete · Regenerate · Approve · Send, or **Send all approved**. Referral drafts come with LinkedIn recruiter links and Copy message. **Stop sending** at any time |
| **Applied / Sent** | History with statuses (Sent, Replied, Bounced, Queued, Failed), **Check replies** (reads your Gmail inbox) and Export CSV |
| **Hidden** | Jobs you hid (Unhide), and the jobs your eligibility filters removed, each with its reason |
| **Settings** | Profile, Gmail App Password, API keys (Replace / Test / Delete), Send test email, **Delete my account and all data** |

**Background work:** finding jobs, drafting and sending run in a per-user worker inside the server, so closing the browser tab doesn't stop them. Reopen the tab and the progress bars pick up where they are.

**Auto-fill apply** (local mode; Greenhouse, Lever, Ashby, Workable):
- opens the form in a visible browser;
- fills your name, email, phone, LinkedIn, GitHub, college and graduation year;
- uploads your resume;
- answers free-text questions with Groq, using only your resume and the job post. Answers containing numbers that appear in neither are dropped, and questions the resume can't answer are left empty;
- never fills salary, visa, demographic, consent or similar questions;
- **never clicks Submit.** You check the form and submit it yourself.

## 🛡️ Guardrails

| Rule | How it's enforced |
|---|---|
| Never invent facts | Drafts must quote the job post and your resume. Quotes are fuzzy-matched against the sources, numbers must come from the quoted line, and names must appear in the sources. Groq errors are shown; there is never a template fallback |
| Only published emails | Addresses come from the job post, the company's own site, its GitHub org, a Tavily search of its own domain, or Hunter's *published* addresses, each with its source. Guessed addresses are never used. Accommodation, privacy, legal and anti-fraud addresses are blocked |
| Nothing sends by itself | Only approved drafts are sent, and only after you click Send. Sending is locked until a test email to yourself succeeds |
| Deliverability | Per-user warmup (8/day, +3 a day, max 25), random 90–300 s gaps, stops if Gmail rejects, unsubscribe line, nobody emailed twice |
| No scraping logins | LinkedIn, Indeed, Naukri, Internshala, Wellfound and Glassdoor are deep links only. Auto-fill never submits |
| Accounts | bcrypt password hashes, server-side sessions (HttpOnly, SameSite=Strict cookies), login throttling, CSRF header check |
| Secrets | Fernet-encrypted with `APP_SECRET`; never logged, never sent to the browser after saving |
| Separation | Each user has their own folder and database: resume, jobs, drafts, contacts, sent log, daily cap and warmup |

## ⚙️ Configuration (server only)

All server settings are environment variables. They are documented in [`.env.example`](.env.example).

| Variable | Default | Meaning |
|---|---|---|
| `APP_SECRET` | – (required) | Master key that encrypts users' saved keys |
| `APP_MODE` | `local` | `local` (browser opens, Auto-fill on) or `hosted` |
| `HOST` / `PORT` | `127.0.0.1` / `8000` | `0.0.0.0` in hosted mode |
| `DATA_DIR` | `./data` | Accounts and per-user data |
| `ALLOW_SIGNUP` | `true` | `false` closes registration |
| `COOKIE_SECURE` | `true` when hosted | HTTPS-only session cookie |

`settings.yaml` holds app-wide defaults only: sending limits, model names and filter word lists. It contains no personal data.

## 🗂️ Project layout

```
.
├── server.py          # FastAPI: auth, per-user API, serves the UI
├── accounts.py        # bcrypt, sessions, Fernet-encrypted keys
├── worker.py          # per-user background lanes (work, send)
├── userctx.py         # which user a request or task runs as
├── autofill.py        # Playwright form filling (never submits)
├── keytests.py        # "Test" buttons for keys
├── jobs.py            # sources, filters, scoring, deep links
├── candidate.py       # resume reading + eligibility
├── finder.py          # published-contact discovery, LinkedIn links
├── drafts.py          # drafting + fact checks + queueing
├── groqllm.py         # Groq (+ optional Gemini)
├── hunt/              # mailer (cap, warmup, delays), inbox sync, DB, older CLI pipeline
├── frontend/          # React + TypeScript UI (Vite); dist/ is pre-built
├── legacy/web/        # previous UI, kept for reference
├── run.bat · run.sh   # one-command local start
└── Dockerfile · docker-compose.yml
```

## ⚠️ Honest limits

- Free feeds rarely publish hiring emails, so many cards end in **apply via link**. **Contact** searches further using the company's site and your optional keys.
- A full **Find jobs** run takes a few minutes. Himalayas allows 60 requests a minute, and every page of every source is fetched.
- Auto-fill handles standard fields. Dropdowns, checkboxes and custom widgets are left for you.
