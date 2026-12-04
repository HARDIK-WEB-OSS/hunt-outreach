# 🎯 Hunt

**Find jobs → rank them against your resume → draft honest outreach → send only what you approve.**

> 🧪 **Try the demo first** (sample data, nothing is sent): see [Free demo on Vercel](#-free-demo-on-vercel). Like it? Set it up below.

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/UI-React%20%2B%20TS-61DAFB?logo=react&logoColor=black)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
![Cost](https://img.shields.io/badge/cost-%240-2ea44f)

---

## ✨ What it does

```mermaid
flowchart LR
    R[🧾 Resume] --> F[🔎 Find jobs<br/>free sources]
    F --> M[📊 Rank + hide<br/>ineligible roles]
    M --> S{🏢 Company}
    S -- startup --> E[✉️ Cold email<br/>to a published address]
    S -- big --> L[🔗 Referral message<br/>+ LinkedIn recruiters]
    M --> A[🪄 Auto-fill application<br/>you click Submit]
    E --> Y[👀 You approve]
    Y --> G[📤 Sent from your Gmail<br/>daily cap + delays]
```

## 🚀 Setup (5 minutes)

**You need:** [Python 3.11+](https://www.python.org/downloads/) · a Gmail account with 2-Step Verification · a free [Groq key](https://console.groq.com/keys)

**1. Get the code**

```powershell
# PowerShell (Windows)
git clone https://github.com/HARDIK-WEB-OSS/outreach.git
cd outreach
```
```bash
# bash (macOS / Linux)
git clone https://github.com/HARDIK-WEB-OSS/outreach.git
cd outreach
```

**2. Start it.** The first run installs everything, so it takes a few minutes.

```powershell
# PowerShell
.\run.bat
```
```bash
# bash
chmod +x run.sh && ./run.sh
```

**3. Open** http://127.0.0.1:8765 (it opens automatically) and **create an account**.

**4. Follow the setup wizard:**

```mermaid
flowchart LR
    A[👤 Name + Gmail] --> B[🔑 Gmail App Password]
    B --> C[🧾 Upload resume]
    C --> D[⚡ Groq key<br/>+ optional keys]
    D --> E[📧 Send test email<br/>unlocks sending]
```

**5. Click Find jobs.** Then use the buttons on each job card.

> To stop the app, press `Ctrl+C` or close the window. To start it again, run step 2 again.

## 🖱️ Using it

| Tab | What you do there |
|---|---|
| **Jobs** | Shortlist · find a contact · draft · auto-fill or open the apply page · mark applied · hide |
| **Drafts** | Edit, check the quoted sources, approve, send |
| **Applied / Sent** | History, check replies, export CSV |
| **Hidden** | Jobs you hid, plus jobs you aren't eligible for, with the reason |
| **Referrals** | People you asked for a referral: status, follow-up reminder after 5 days, and their local working hours |
| **Settings** | Profile, keys (Replace / Test / Delete), test email, delete account |

Searching, drafting and sending keep running if you close the tab.

## 🔍 X-ray search

```mermaid
flowchart LR
    F[Filters + keywords] --> J[🧭 Job X-ray<br/>80+ boards in sites.yaml]
    C[Job card] --> P[👥 Find people<br/>recruiters · managers]
    C --> R[🤝 Find referrers<br/>alumni · diaspora · same role/stack/office · builders]
    R --> T[📋 Referrals tab<br/>status + follow-up]
```

- **Free mode** opens each Google query in your browser. It's unlimited and needs no key.
- **Auto mode** runs the searches through Tavily, with SerpApi as a fallback. It shows your remaining quota and caches each query for 6 hours.
  - Job X-ray makes one search per region group.
  - Find people makes 2 searches.
  - Find referrers makes up to 4 searches per company.
- **The app only uses what search results show** (title, snippet and link). It never opens LinkedIn or any other login-walled page.
- **Guessed emails** are marked **UNVERIFIED**. They are never part of "Send all", and sending one asks you to confirm.
- **To change the boards or people sources,** edit `sites.yaml` (grouped by region).

## 🔑 API keys

Each user adds **their own** keys in the app. They are stored encrypted and shown only as `••••`.

| Key | Needed | Adds | Get it |
|---|:-:|---|---|
| Gmail App Password | ✅ | Sending + reply tracking | [link](https://myaccount.google.com/apppasswords) |
| Groq | ✅ | Reads your resume, writes drafts | [link](https://console.groq.com/keys) |
| Gemini | – | Backup model for drafts | [link](https://aistudio.google.com/apikey) |
| Adzuna | – | More job listings | [link](https://developer.adzuna.com/signup) |
| GitHub | – | Company website and email | [link](https://github.com/settings/personal-access-tokens/new) |
| Hunter | – | Published hiring emails | [link](https://hunter.io/api-keys) |
| Tavily | – | X-ray search in Auto mode, and company-site email search | [link](https://app.tavily.com/home) |
| SerpApi | – | Backup engine for X-ray search (Google results) | [link](https://serpapi.com/manage-api-key) |

## ☁️ Host it (Docker)

```powershell
# PowerShell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste the output as APP_SECRET= in .env
docker compose up -d --build
```
```bash
# bash
cp .env.example .env
echo "APP_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" >> .env
docker compose up -d --build
```

Open `http://<server>:8765` and put HTTPS in front of it. After creating your account, set `ALLOW_SIGNUP=false` in `.env` to close sign-ups. In hosted mode, Auto-fill is replaced by **Open apply page**.

## 🧪 Free demo on Vercel

The demo is the same UI with sample data that runs entirely in the browser. It has no backend, so nothing is searched, stored or sent, and a banner links back to this repo.

1. On [vercel.com](https://vercel.com), click **Add New → Project** and import this GitHub repo.
2. Set **Root Directory** to `frontend`. `frontend/vercel.json` already sets the build command (`npm run build:demo`) and the output folder (`dist-demo`).
3. Click **Deploy**.

Build it locally to check:
```powershell
# PowerShell
cd frontend; npm run build:demo; npx vite preview --outDir dist-demo
```
```bash
# bash
cd frontend && npm run build:demo && npx vite preview --outDir dist-demo
```

The real app can't run on Vercel: it needs a server that keeps running, a disk that persists, and Gmail SMTP.

## 🔐 Forgot your password?

- **On the sign-in screen,** click **Forgot password?**. A one-time link, valid for 60 minutes, is emailed to you. It's sent through the server's mail settings (`SMTP_*` in `.env`), or else through your own saved Gmail. When hosted, set `PUBLIC_URL`.
- **When signed in,** use **Settings → Change password**.
- **If you run the server,** you can always reset any account:
  ```powershell
  .venv\Scripts\python.exe server.py reset-password you@example.com
  ```
  ```bash
  .venv/bin/python server.py reset-password you@example.com
  ```

Resetting keeps all saved keys and data, and signs you out on other devices.

## 🛡️ Safety rules

```mermaid
flowchart TD
    D[Draft] --> Q{Quotes match the job post<br/>and your resume?}
    Q -- no --> X[⚠️ Flagged for you]
    Q -- yes --> P{Email address<br/>published somewhere?}
    P -- no --> N[🚫 Not sent: apply by link]
    P -- yes --> AP{You approved?}
    AP -- yes --> T{Test email passed?}
    T -- yes --> SEND[📤 Send within the daily cap]
```

- No invented facts, no guessed email addresses, no auto-submitted applications.
- LinkedIn, Indeed, Naukri and similar sites are links only; they are never scraped.
- Passwords are hashed with bcrypt. Keys are encrypted with `APP_SECRET`. Each user's data is kept separate.

## ⚙️ Server settings (`.env`)

| Variable | Default | Meaning |
|---|---|---|
| `APP_SECRET` | created by `run.bat` / `run.sh` | Encrypts saved keys. **Keep it.** If it changes, users must re-enter their keys |
| `APP_MODE` | `local` | `hosted` for servers |
| `PORT` | `8765` | Port to listen on |
| `ALLOW_SIGNUP` | `true` | `false` closes registration |
| `PUBLIC_URL` | – | Your app's address, used in password-reset links (needed when hosted) |
| `SMTP_HOST` … | – | Optional mail server for password-reset emails |

## 🧑‍💻 Changing the UI

```powershell
# PowerShell
cd frontend; npm install; npm run build; cd ..
```
```bash
# bash
cd frontend && npm install && npm run build && cd ..
```

Needs [Node 20+](https://nodejs.org). The built UI in `frontend/dist` is committed, so regular users never need Node.

## 🗂️ Layout

```
server.py      API + serves the UI        frontend/   React UI (dist/ = built)
accounts.py    logins + encrypted keys    jobs.py     job sources, filters, ranking
worker.py      background tasks           drafts.py   drafting + fact checks
autofill.py    fills forms (no submit)    finder.py   published contacts
hunt/          mailer, inbox sync, DB     run.bat · run.sh · Dockerfile
```
