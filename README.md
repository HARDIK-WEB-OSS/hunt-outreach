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
    X[🧭 X-ray search<br/>109 job sites + any employer's career site] --> I[📥 Inbox<br/>ranked, ineligible hidden with a reason]
    B[🏢 2,500+ company boards<br/>Greenhouse · Lever · Ashby · Oracle · SmartRecruiters] --> I
    P[🔗 Pasted links] --> I
    E[📧 Job-alert emails] --> I
    I --> A[🤖 Apply bot<br/>fills the form, you review, it submits]
    A --> F[✉️ Follow-up email<br/>you approve, sent from your Gmail]
    T[🏷️ Theme search · pasted list · Inbox companies · employer list] --> C[🔎 Company research<br/>its own website, people, addresses]
    C --> W[✍️ One email per company<br/>quotes checked against their site + your resume]
    W --> S[🛡️ Spam + address checks] --> G[📤 Gmail, warmup cap, follow-up in thread]
```

### ✉️ Cold email (Outreach tab)

1. **Add companies:** a theme ("AI agent startups in Bangalore"), pasted names/websites, the companies in your Inbox, or the 2,500-employer list.
2. **Research + draft:** for each company Hunt reads its website (robots.txt respected), pulls 3-6 exact quotes about what it builds and wants, scores your fit, finds founders/engineering leads/recruiters (its own team page, LinkedIn profiles that appear in search results, GitHub), and finds addresses (published on its site, Hunter, or guessed from a name + the company's pattern, then verified).
3. **One email per company:** Groq writes 90-150 words connecting *their* goal to *your* project. It is rejected and rewritten if a company quote isn't on their pages, a resume quote isn't in your resume, a number or name is made up, or it's more than 72% similar to an email you wrote another company.
4. **Deliverability:** every draft is checked for spam phrases, links, shorteners, capitals, misleading subjects, placeholders, no-reply/role addresses, a missing mail server (MX), past bounces, opt-outs, and a second email to the same company within 30 days. Guessed addresses need your tick unless a verifier confirms them. Sending is plain text from your own Gmail with the warmup cap (8/day, +3/day, max 25) and 90-300 s gaps, and stops by itself if more than 5% of recent emails bounced. **Send test** sends the exact email to any address (e.g. [mail-tester.com](https://www.mail-tester.com)) so you can see where it lands.
5. **Follow-ups:** after 4 days without a reply, one short follow-up is drafted and sent as a reply in the same thread. Replies, bounces and "unsubscribe" answers are picked up by **Check replies & bounces**.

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

**5. Run an X-ray search or a company-boards search,** then click **Apply** on the jobs you want.

> To stop the app, press `Ctrl+C` or close the window. To start it again, run step 2 again.

## 🖱️ Using it

One card fills the screen. **Scroll** (or ↓) for the next one, **swipe right** (or →) to pick it, **swipe left** (or ←) to pass.
Every swipe can be undone from the message that pops up. **Find** (top right) adds more.

| Section | Card | Swipe right | Swipe left |
|---|---|---|---|
| **Companies** | *To research:* what they do · *Ready to send:* the full email, recipient, address status, spam checks | Research + write the email / **Send** | Skip |
| **People** | A founder, engineering lead or recruiter, their address and profile | Make them the recipient of that company's email | Pass |
| **Jobs** | Title, real posting date, location, mode, match | Queue for the apply bot | Hide |
| **Activity** | Emails (send, replies, bounces, follow-ups) · Apply bot (its questions, CAPTCHAs) · Applications | | |
| **Settings** | Profile, keys, answer bank, test email, browser extension, delete account | | |

Searching, applying and sending keep running if you close the tab.

## 🧩 Browser extension and other contact tools (optional)

Hunt finds people and addresses by itself. If you also use other tools, there are two safe ways to bring their results in.

**1. "Save to Hunt" extension (in `extension/`).** On a page **you are already looking at** (a LinkedIn profile, a LinkedIn company
page, a company website or team page), click it, check the details, **Save**. It reads only that tab, only when you click, and never
opens or visits pages by itself. Hunt caps saves at **25, 50 or 100 a day** (Settings → Browser extension), so even heavy use looks
like a person browsing. Hunt then finds and verifies the email address and writes the email.

Install (Chrome, Edge, Brave):
1. Open `chrome://extensions`, turn on **Developer mode** (top right).
2. **Load unpacked** → choose the `extension` folder inside this project.
3. Pin it (puzzle icon → pin **Save to Hunt**).
4. In Hunt: **Settings → Browser extension → Create token**, copy it.
5. Click the extension, paste your Hunt address (e.g. `http://127.0.0.1:8765`) and the token, **Connect**.

**2. Import from other tools.** **Find → Import contacts** takes a CSV/TSV export or pasted rows from **Hunter, Apollo, Snov.io,
Lusha** or a spreadsheet (columns like name, email, company, website, title, email status). Up to **100 rows per import**; addresses
not marked verified are checked with your Hunter/ZeroBounce keys (10 per import). Invalid ones are dropped.

Which third-party extensions are safe? Ones that work from a **company's website or domain** (Hunter's extension, Snov.io's email
finder on company sites) are fine. **Avoid** anything that scrolls LinkedIn search results or opens profiles in bulk for you
(auto-scrapers, "export all" tools, auto-visitors): LinkedIn detects that and restricts accounts, whatever the tool promises.

## 📱 Use it on your phone

Your computer runs Hunt (and the apply bot); your phone is a remote control for it. Searching, research and sending keep running on
the computer while the phone is locked.

**At home, same Wi-Fi**
1. In `.env` (in this folder) set `HOST=0.0.0.0`. Optional but recommended: after your account exists, also set `ALLOW_SIGNUP=false`
   so nobody else on the network can make an account.
2. Restart `run.bat` / `run.sh`. It prints **`On your phone (same Wi-Fi): http://192.168.x.x:8765`**.
3. Windows asks to allow Python through the firewall: allow it on **Private networks** only. (If you missed the prompt: Windows
   Security → Firewall → Allow an app → Python → tick Private.) Your Wi-Fi must be set as a *Private* network.
4. On the phone open that address and sign in.
5. Add it to the home screen for an app icon and full screen: **Android Chrome:** ⋮ → *Add to Home screen* (or *Install app*).
   **iPhone Safari:** Share → *Add to Home Screen*.
6. Keep the computer awake and on (Hunt keeps it awake while a task runs; set sleep to *Never* while plugged in if you leave it).

The computer's address can change after a restart of the router: give it a fixed IP in your router, or just read the new address
that `run.bat` prints.

**Away from home: Tailscale (free, private)**
1. Install [Tailscale](https://tailscale.com/download) on the computer and the phone, sign in with the same account on both.
2. Keep `HOST=0.0.0.0` in `.env` and restart Hunt.
3. On the phone open `http://<computer's Tailscale IP>:8765` (shown in the Tailscale app, starts with `100.`).
   Only your own devices can reach it; nothing is opened to the internet.

Don't forward the port on your router or put Hunt on the public internet from your PC. To host it for real, use Docker with HTTPS
(below) and `COOKIE_SECURE=true`.

## 🔍 Where jobs come from

- **X-ray search** searches the sites in `sites.yaml`, grouped by the Location filter:
  - **Startup ATS boards:** Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Teamtailor, BambooHR, Rippling, Keka, Darwinbox and more.
  - **Big-company career portals** (banks, consulting firms, agencies): Workday, Oracle, Taleo, SuccessFactors, iCIMS, Eightfold, Avature, ADP, UKG and more.
  - **Any employer's own career site:** searches the whole web minus job boards, and keeps a page only if it carries schema.org `JobPosting` data. That is the markup career sites add for Google for Jobs, so articles and list pages never get in.
  - **Job boards:** global (LinkedIn, Indeed, Glassdoor…), remote, India (Naukri, Internshala, foundit, Instahyre, Apna…), US/Canada, UK/Europe, Middle East, APAC, LatAm/Africa.
  - Only single-posting URLs are kept. Every dropped URL is listed in **Raw results** with its reason.
  - **Engines:** Tavily → SerpApi → a free engine (no key, slower). The first available one wins, and each query is cached for 6 hours. A full Global search uses about 30 Tavily credits.
- **Company boards** read 2,500+ employers' public job APIs directly: Greenhouse, Lever, Ashby, Oracle Recruiting, SmartRecruiters and Recruitee.
  - Results are cached for 6 hours, so a search takes seconds once the cache is warm.
  - Any employer the app sees on one of these systems is added automatically.
  - Rebuild the list with `python sources.py build-companies`.
- **Paste job links,** one per line, from any site.
- **Job-alert emails (IMAP):** only links matching a single-posting pattern are kept. Newsletters and digests are skipped.

## 🔑 API keys

Each user adds **their own** keys in the app. They are stored encrypted and shown only as `••••`.

| Key | Needed | Adds | Get it |
|---|:-:|---|---|
| Gmail App Password | ✅ | Sending + reply tracking | [link](https://myaccount.google.com/apppasswords) |
| Groq | ✅ | Reads your resume, writes cover letters, open answers and follow-ups | [link](https://console.groq.com/keys) |
| Gemini | – | Backup model for drafts | [link](https://aistudio.google.com/apikey) |
| Tavily | – | Fast X-ray search (free tier: 1,000 credits/month) | [link](https://app.tavily.com/home) |
| SerpApi | – | Backup X-ray engine (Google results) | [link](https://serpapi.com/manage-api-key) |
| Hunter.io | – | Cold email: people's work addresses, the company's email pattern, address verification (free: 25 searches + 50 verifications/month) | [link](https://hunter.io/api-keys) |
| ZeroBounce | – | Cold email: second address verifier (100 free checks/month) | [link](https://www.zerobounce.net/members/API) |
| GitHub token | – | Cold email: company's GitHub org, public email and engineers | [link](https://github.com/settings/tokens?type=beta) |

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

Open `http://<server>:8765` and put HTTPS in front of it. After creating your account, set `ALLOW_SIGNUP=false` in `.env` to close sign-ups. The apply bot drives a browser on your own computer, so it runs only in local mode.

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

- No invented facts: cover letters and answers come from your resume and the job post, and any number not found in either is rejected.
- **Review before submit** is the default. Auto-submit has a daily cap of 50, 20–60 s gaps between applications, and stops after 3 failures in a row.
- The bot pauses for CAPTCHAs, login walls, salary and visa questions, and questions it can't answer.
- LinkedIn Easy Apply isn't automated (ban risk). For LinkedIn, Indeed and Naukri jobs, the bot follows "Apply on company site" when it leads to a supported form; otherwise it hands the page to you.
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
server.py      API + serves the UI          frontend/    React UI (dist/ = built)
xray.py        X-ray search engines         sites.yaml   X-ray sites + single-posting patterns
sources.py     company boards, links, IMAP  companies.yaml  verified company boards
applybot.py    Playwright apply bot         answers.py   answer bank
drafts.py      follow-up drafts             jobs.py      eligibility + ranking
accounts.py    logins + encrypted keys      hunt/        mailer, inbox sync, DB
cold.py        company research, people, addresses, cold emails, spam checks, imports
extension/     "Save to Hunt" browser extension (load unpacked)
```
