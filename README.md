# 🎯 Job Outreach

> A local, job-search assistant. It finds openings from free public sources, ranks them against your resume, drafts a short cold email for each one using only facts from the source, and sends **only what you approve**.

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Cost](https://img.shields.io/badge/cost-%240-2ea44f)
![Local](https://img.shields.io/badge/runs-100%25%20local-6f42c1)
![LLM](https://img.shields.io/badge/LLM-Groq%20%E2%86%92%20Ollama%20%E2%86%92%20template-orange)

---

## ✨ How it works

```mermaid
flowchart LR
    A[🧾 Resume PDF<br/>+ filters] --> B[🔎 Find jobs<br/>all sources in parallel]
    B --> C[🧹 Dedupe + filter<br/>role · location · mode · keywords]
    C --> D[📊 Score vs resume<br/>+ eligibility from India]
    D --> E{📮 Published<br/>email?}
    E -- yes --> F[✍️ Draft email<br/>Groq → Ollama → template]
    E -- no --> G[🔗 Apply via link<br/>or sidebar boards]
    F --> H[🛡️ Fact check<br/>quotes · numbers · names]
    H --> I[👀 You edit + approve]
    I --> J[📤 Mailer<br/>warmup · cap · delays]
    J --> K[📥 Sync<br/>replies · bounces · unsubscribes]
```

## 🚀 Quick start

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env                     # every key is optional
.venv\Scripts\python.exe jobs.py build-yc  # one-time: map YC companies to their job boards
.venv\Scripts\python.exe -m streamlit run app.py
```

Then open **http://localhost:8501**, pick your filters, and click **Find jobs**.

## 🖥️ The dashboard

| Step | What you do | What happens |
|---|---|---|
| 1️⃣ **Filters** | Click Role · Location · Mode, type keywords | `intern` or `remote` typed in keywords also set the filters |
| 2️⃣ **Resume** | Upload a PDF (defaults to `resume.pdf`) | Text read with PyMuPDF, top resume terms used for scoring |
| 3️⃣ **Find jobs** | Click once | Every source, every page, in parallel, with a progress bar and a per-source count |
| 4️⃣ **Review table** | Tick rows | Score, eligibility, source, published email, link |
| 5️⃣ **Draft emails** | Click (ticked rows only) | Each draft shows the exact job-post and resume lines it used |
| 6️⃣ **Send approved** | Tick *Approve*, click Send | Dry run is **on** by default; real sends go through the mailer's limits |

**Sidebar:** pre-filled searches on LinkedIn, Naukri, Internshala, Indeed, Wellfound and YC Work at a Startup (opened in your browser, never scraped), a **Hide US/EU-only** toggle that shows how many jobs it hid, and **Rebuild YC list** for a weekly refresh.

## 🌐 Job sources

| Source | Type | Key needed | Notes |
|---|---|:-:|---|
| Himalayas | Remote jobs API | – | Searches your keyword **and** "*keyword* intern" |
| Remotive | Remote jobs API | – | Asks for ~4 calls/day and a link back to the source |
| Jobicy | Remote jobs API | – | Tag search |
| Arbeitnow | Europe jobs API | – | All pages |
| HN "Who is hiring?" | Algolia HN API | – | Full monthly thread; best source of real hiring emails |
| YC company boards | Greenhouse · Lever · Ashby · Workable | – | Built from the open yc-oss dataset |
| Your company list | `companies.yaml` boards | – | Add any company's ATS slug |
| Adzuna | Aggregator API | `ADZUNA_APP_ID/KEY` | Optional: India, US, UK |

## 🛡️ Guardrails

| Rule | How it's enforced |
|---|---|
| Never invent facts | The LLM must quote the job post and the resume. Quotes are fuzzy-matched against the source, numbers must come from the quoted line, and unknown names are rejected. On failure it falls back to a template made only of exact quotes |
| Only published emails | Emails come from the posting text only. Accommodation, privacy, legal and anti-fraud addresses are blocked |
| No auto-sending | Nothing leaves without **Approve** + **Send**. Dry run is the default |
| Deliverability | Warmup (8/day, +3 a day, max 25), random 90–300 s gaps, stops on Gmail rejection, unsubscribe line, nobody emailed twice |
| No scraping logins | LinkedIn, Indeed, Naukri, Internshala, Wellfound and Glassdoor are deep links only |
| Secrets | Only in `.env` (git-ignored) |

## ⚙️ Configuration

| File | Purpose |
|---|---|
| `.env` | `GMAIL_APP_PASSWORD` (sending), `GROQ_API_KEY` (better drafts), `ADZUNA_APP_ID/KEY`: all optional |
| `settings.yaml` | Your name and links (email footer), sending limits, LLM model names (`llm:` block) |
| `companies.yaml` | Extra companies: `{name, ats: greenhouse\|lever\|ashby\|workable, slug}` |
| `templates/initial.txt` | Fallback email template |

No Groq key? Drafts use local **Ollama** (`ollama pull qwen2.5:3b`), and then the template.

## 🧰 Command line

```powershell
python mailer.py run --dry-run     # preview the approved queue
python mailer.py run               # send approved emails (cap + delays apply)
python mailer.py sync              # mark replies, bounces, unsubscribes from Gmail
python jobs.py build-yc            # rebuild the YC board list
python hunt.py --help              # the older pipeline + /hunt skill for Claude Code
```

## 🗂️ Project layout

```
outreach/
├── app.py              # Streamlit dashboard
├── jobs.py             # sources, filters, scoring, deep links, YC board map
├── drafts.py           # email drafting + fact checks + queueing
├── mailer.py           # CLI wrapper around hunt/mailer.py
├── hunt/               # mailer, inbox sync, DB, older /hunt pipeline
├── templates/          # fallback email template
├── companies.yaml      # company job boards to poll
├── settings.yaml       # profile, limits, model names
└── data/               # local DB + caches (git-ignored)
```

## ⚠️ Honest limits

- Free feeds rarely publish hiring emails (mostly HN posts), so most rows are **apply via link**.
- Remote internships open to India are scarce. The eligibility column shows which roles you can actually take.
- The local 3B model paraphrases loosely. Read each draft and its quoted sources before approving, or add a Groq key.
