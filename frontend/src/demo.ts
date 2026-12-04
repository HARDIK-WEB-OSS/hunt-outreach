// Demo mode (Vercel): a fake backend that runs in the browser. Sample companies are fictional, example.com URLs,
// nothing is fetched, stored on a server, or sent. Only built into the demo bundle (npm run build:demo).
import type { Account, AppState, Draft, JobRow, SearchReq, SecretName, SentRow, Task } from "./api";

const LINKS: Record<SecretName, string> = {
  GMAIL_APP_PASSWORD: "https://myaccount.google.com/apppasswords", GROQ_API_KEY: "https://console.groq.com/keys",
  GEMINI_API_KEY: "https://aistudio.google.com/apikey", ADZUNA_APP_ID: "https://developer.adzuna.com/signup",
  ADZUNA_APP_KEY: "https://developer.adzuna.com/signup", GITHUB_TOKEN: "https://github.com/settings/personal-access-tokens/new",
  HUNTER_API_KEY: "https://hunter.io/api-keys", TAVILY_API_KEY: "https://app.tavily.com/home",
};
const NONE = Object.fromEntries(Object.keys(LINKS).map((k) => [k, false])) as Record<SecretName, boolean>;
const ALL = { ...NONE, GMAIL_APP_PASSWORD: true, GROQ_API_KEY: true };

const ready = (): Account => ({ email: "you@example.com", onboarded: true, test_ok: true, secrets: { ...ALL },
  profile: { name: "Alex Demo", gmail: "you@example.com", college: "Sample University", grad_year: "2027" } });

const RESUME_LINE = "Built a Python FastAPI service that cut report generation time by 40%";

type SJob = Omit<JobRow, "key" | "shortlisted" | "applied" | "drafted" | "email" | "email_src" | "contact_checked"> & { published?: string; phrase: string };
const J = (company: string, title: string, location: string, mode: string, score: number, big: boolean, eligibility: string,
  posted: string, phrase: string, published?: string): SJob => ({
  company, title, location, mode, score, big, eligibility, posted, phrase, published, source: big ? "company-boards" : "yc-boards",
  url: `https://example.com/jobs/${company.toLowerCase().replace(/\W+/g, "-")}`, roles_at_company: big ? 48 : 3, ats: "",
  snippet: `${company} is hiring a ${title}. The team is building ${phrase}. You'll work with Python, APIs and data pipelines alongside a small team.`,
});
const SAMPLE: SJob[] = [
  J("Northwind Labs", "Machine Learning Intern", "Remote · Worldwide", "Remote", 92, false, "Worldwide", "2026-12-02", "search ranking models for small online shops", "careers@northwind.example"),
  J("Quillstack", "Backend Engineer Intern", "Bengaluru, India", "Hybrid", 88, false, "India", "2026-12-01", "a document API used by legal teams", "jobs@quillstack.example"),
  J("Bluefin Analytics", "Data Science Intern", "Remote · Worldwide", "Remote", 84, false, "Worldwide", "2026-11-29", "forecasting tools for regional retailers"),
  J("Orbitly", "AI Engineer, New Grad", "Pune, India", "Onsite", 81, false, "India", "2026-11-28", "LLM agents that answer support tickets", "hiring@orbitly.example"),
  J("Globex Systems", "Software Engineer Intern", "Hyderabad, India", "Hybrid", 79, true, "India", "2026-11-30", "internal developer platforms at large scale"),
  J("Pinecraft", "Full-stack Intern", "Remote · Worldwide", "Remote", 76, false, "Worldwide", "2026-11-27", "a no-code tool for building dashboards"),
  J("Initech Cloud", "Data Engineer Intern", "Bengaluru, India", "Onsite", 73, true, "India", "2026-11-26", "streaming pipelines for billing data"),
  J("Lumen Health", "NLP Research Intern", "Remote · Worldwide", "Remote", 71, false, "Worldwide", "2026-11-25", "clinical note summarisation", "team@lumenhealth.example"),
  J("Tidewater AI", "Applied Scientist Intern", "Remote · Worldwide", "Remote", 67, false, "Worldwide", "2026-11-24", "computer vision for crop monitoring"),
  J("Vertex Freight", "Python Developer Intern", "Delhi, India", "Onsite", 64, false, "India", "2026-11-22", "route planning for delivery fleets"),
  J("Umbra Security", "Security Engineer Intern", "Remote · Worldwide", "Remote", 61, false, "Worldwide", "2026-11-21", "anomaly detection on login events"),
  J("Hooli Commerce", "Software Engineer, New Grad", "Bengaluru, India", "Hybrid", 58, true, "India", "2026-11-20", "checkout services for millions of orders"),
];
const FILTERED = [
  { title: "Senior ML Engineer", company: "Northwind Labs", location: "Remote", url: "https://example.com/jobs/a", reason: "senior role" },
  { title: "Data Scientist (3+ years)", company: "Bluefin Analytics", location: "Remote", url: "https://example.com/jobs/b", reason: "needs 2+ years" },
  { title: "ML Intern (US only)", company: "Pinecraft", location: "New York, US", url: "https://example.com/jobs/c", reason: "US/EU-only" },
];

type T = Task & { start: number; dur: number; finish: () => unknown };
const db = {
  user: ready() as Account | null,
  resume_name: "sample-resume.pdf",
  jobs: [] as (JobRow & { phrase: string; published?: string })[],
  hidden: [] as { key: string; title: string; company: string; url: string; date: string }[],
  drafts: [] as Draft[],
  sent: [] as SentRow[],
  applied: [] as { company: string; title: string; url: string; applied_at: string; replied: number }[],
  tasks: new Map<string, T>(),
  searched: false,
  status: {} as Record<string, string>,
};

const now = () => new Date().toISOString().slice(0, 19);
const today = () => new Date().toISOString().slice(0, 10);
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function task(kind: string, dur: number, finish: () => unknown, lane = "work") {
  const id = Math.random().toString(36).slice(2, 12);
  db.tasks.set(id, { id, kind, lane, progress: 0, message: "starting…", done: false, error: "", result: null, start: Date.now(), dur, finish });
  return { task: id };
}

function tick(t: T): Task {
  const f = Math.min(1, (Date.now() - t.start) / t.dur);
  if (f >= 1 && !t.done) { t.result = t.finish(); t.done = true; }
  const msgs: Record<string, string[]> = {
    search: ["himalayas: 528 jobs", "remotive: 16 jobs", "hn: 49 jobs", "yc-boards: 8411 jobs", "company-boards: 9031 jobs", "ranking against your resume"],
    drafts: ["reading the job post", "quoting your resume", "checking facts"],
    contacts: ["checking the company website", "looking for a published address"],
    send: ["Demo: nothing is actually sent", "waiting 90-300 s between emails (shortened in the demo)"],
  };
  const m = msgs[t.kind] ?? ["working"];
  const { start: _s, dur: _d, finish: _f, ...pub } = { ...t, progress: f, message: t.done ? "done" : m[Math.min(m.length - 1, Math.floor(f * m.length))]! };
  return pub;
}

const row = (j: SJob): JobRow & { phrase: string; published?: string } => ({
  ...j, key: "demo-" + j.company.replace(/\W/g, ""), shortlisted: false, applied: false, drafted: false, email: "",
  email_src: "", contact_checked: false,
});

function state(): AppState {
  return {
    resume_name: db.resume_name, profile: db.resume_name ? { name: "Alex Demo", degree: "B.Tech Computer Science", grad_year: 2027, skills: ["Python", "FastAPI", "SQL", "PyTorch"] } : null,
    profile_note: "", status: db.status, fetch_secs: db.searched ? 214 : 0, jobs: db.jobs.length,
    short: db.jobs.filter((j) => j.shortlisted).length, drafts: db.drafts.length, hidden: db.hidden.length + FILTERED.length,
    filters: {}, tasks: [...db.tasks.values()].filter((t) => !t.done).map(tick),
    sent_today: db.sent.filter((s) => s.status === "sent").length, cap_today: 8, applied_today: db.applied.length,
    applied: db.applied.length, sent: db.sent.length, account: db.user!,
  };
}

function draftFor(j: JobRow & { phrase: string }, id = "job:" + j.key): Draft {
  const job = { key: j.key, title: j.title, company: j.company, location: j.location, url: j.url, source: j.source, score: j.score };
  if (j.big) {
    const q = (s: string) => "https://www.linkedin.com/search/results/people/?keywords=" + encodeURIComponent(s);
    return { id, kind: "referral", job, approve: false, created: now(), model: "demo sample", issues: [],
      body: `Hi {first_name},\n\nI'm applying for the ${j.title} role at ${j.company}. The post mentions ${j.phrase}; I ${RESUME_LINE.charAt(0).toLowerCase() + RESUME_LINE.slice(1)}.\n\nWould you be open to referring me, or pointing me to the right recruiter?\n\nThanks!`,
      evidence: [["Job post", `The team is building ${j.phrase}`], ["Resume", RESUME_LINE]],
      links: { Recruiters: q(`${j.company} recruiter`), "University / campus recruiters": q(`${j.company} university recruiter`) } };
  }
  return { id, kind: "email", job, approve: false, created: now(), model: "demo sample", issues: [],
    to: j.email, to_source: j.email_src, subject: `${j.title} at ${j.company}`,
    body: `Hi ${j.company} team,\n\nYour post says the team is building ${j.phrase}.\n\nIn my last project I ${RESUME_LINE.charAt(0).toLowerCase() + RESUME_LINE.slice(1)}, which is close to what the role needs.\n\nWould you be open to a 15-minute chat, or could you point me to the right person?\n\nThanks,`,
    evidence: [["Job post", `The team is building ${j.phrase}`], ["Resume", RESUME_LINE]] };
}

const byKey = (k: string) => db.jobs.find((j) => j.key === k);

export async function demoRequest(method: string, url: string, body?: unknown): Promise<unknown> {
  await sleep(120);
  const path = url.split("?")[0]!;
  const qs = new URLSearchParams(url.split("?")[1] ?? "");
  const b = (body ?? {}) as Record<string, unknown>;
  const keys = (b.keys as string[]) ?? [];
  const fail = (msg: string) => { throw Object.assign(new Error(msg), { status: 400 }); };
  const r = `${method} ${path}`;

  if (r === "GET /api/me") return { user: db.user, mode: "demo", autofill: false, signup: true, links: LINKS };
  if (r === "POST /api/login") { db.user = ready(); return { user: db.user }; }
  if (r === "POST /api/signup") {
    db.user = { email: String(b.email || "you@example.com"), onboarded: false, test_ok: false, secrets: { ...NONE }, profile: {} };
    db.resume_name = "";
    return { user: db.user };
  }
  if (r === "POST /api/logout" || r === "POST /api/account/delete") { db.user = null; return { ok: true }; }
  if (r === "POST /api/password/forgot") return { message: "Demo: in the real app a reset link is emailed to you (valid 60 minutes)." };
  if (r === "POST /api/password/change") return { ok: true };
  if (r === "POST /api/password/reset") { db.user = ready(); return { user: db.user }; }

  const u = db.user;
  if (!u) fail("Sign in first");
  if (r === "PUT /api/profile") { u!.profile = { ...u!.profile, ...(b as object) }; return u; }
  const sec = path.match(/^\/api\/secrets\/(\w+)(\/test)?$/);
  if (sec) {
    const n = sec[1] as SecretName;
    if (sec[2]) return { ok: true, message: "Works (demo: keys aren't checked or stored)" };
    u!.secrets[n] = method === "PUT";
    if (n === "GMAIL_APP_PASSWORD") u!.test_ok = false;
    return u;
  }
  if (r === "POST /api/test-email") { u!.test_ok = true; return u; }
  if (r === "POST /api/onboarded") {
    if (!u!.profile.name || !u!.secrets.GROQ_API_KEY || !db.resume_name) fail("Still needed: your name, a Groq key, your resume");
    u!.onboarded = true; return u;
  }
  if (r === "GET /api/state") return state();
  if (r === "POST /api/resume") {
    const f = body instanceof FormData ? body.get("file") : null;
    db.resume_name = f instanceof File ? f.name : "pasted text";
    return state();
  }
  const tm = path.match(/^\/api\/tasks\/(\w+)$/);
  if (tm) { const t = db.tasks.get(tm[1]!); if (!t) fail("No such task"); return tick(t!); }

  if (r === "POST /api/search") {
    const q = b as unknown as SearchReq;
    return task("search", 6000, () => {
      let js = SAMPLE.map(row);
      if (q.modes?.length) js = js.filter((j) => q.modes.includes(j.mode));
      if (q.locations?.length && !q.locations.includes("Global")) {
        js = js.filter((j) => q.locations.some((l) => (l === "India" ? j.eligibility === "India" : j.location.includes(l))) || j.eligibility === "Worldwide");
      }
      const hidden = new Set(db.hidden.map((h) => h.key));
      db.jobs = js.filter((j) => !hidden.has(j.key));
      db.searched = true;
      db.status = { total: `18470 fetched, ${db.jobs.length} shown`, hidden: "8085 role, 4400 US/EU-only, 1456 not eligible: needs 2+ years, 3586 duplicate" };
      return db.jobs.length;
    });
  }
  if (r === "GET /api/jobs") return db.jobs.map(({ phrase: _p, published: _x, ...j }) => j);
  if (r === "POST /api/shortlist/add" || r === "POST /api/shortlist/remove") { keys.forEach((k) => { const j = byKey(k); if (j) j.shortlisted = path.endsWith("add"); }); return { ok: true }; }
  if (r === "POST /api/applied") {
    keys.forEach((k) => { const j = byKey(k); if (j && !j.applied) { j.applied = true; db.applied.unshift({ company: j.company, title: j.title, url: j.url, applied_at: now(), replied: 0 }); } });
    return { marked: keys.length };
  }
  if (r === "POST /api/hide") {
    keys.forEach((k) => { const j = byKey(k); if (j) db.hidden.unshift({ key: j.key, title: j.title, company: j.company, url: j.url, date: today() }); });
    db.jobs = db.jobs.filter((j) => !keys.includes(j.key)); return { ok: true };
  }
  if (r === "POST /api/unhide") {
    db.hidden = db.hidden.filter((h) => !keys.includes(h.key));
    db.jobs = SAMPLE.map(row).filter((j) => keys.includes(j.key) || db.jobs.some((x) => x.key === j.key)).map((j) => db.jobs.find((x) => x.key === j.key) ?? j);
    return { ok: true };
  }
  if (r === "GET /api/hidden") return { mine: db.hidden, filtered: FILTERED, filtered_total: FILTERED.length, summary: db.status.hidden ?? "" };
  if (r === "GET /api/links") {
    const kw = (qs.get("keywords") || "software engineer").split(",")[0]!.trim();
    const e = encodeURIComponent;
    return { "LinkedIn Jobs": `https://www.linkedin.com/jobs/search/?keywords=${e(kw)}`, Naukri: `https://www.naukri.com/${kw.replace(/\s+/g, "-")}-jobs`,
      Internshala: "https://internshala.com/internships/", Indeed: `https://in.indeed.com/jobs?q=${e(kw)}`,
      Wellfound: "https://wellfound.com/jobs", "YC Work at a Startup": `https://www.workatastartup.com/jobs?query=${e(kw)}` };
  }
  if (r === "POST /api/contacts/find") {
    const cos = (b.companies as string[]) ?? [];
    return task("contacts", 2500, () => {
      let found = 0; const reasons: Record<string, string> = {};
      for (const j of db.jobs.filter((x) => cos.includes(x.company))) {
        j.contact_checked = true;
        if (j.published) { j.email = j.published; j.email_src = `https://${j.published.split("@")[1]}/careers`; found++; }
        else reasons[j.company] = `no published email on ${j.company.toLowerCase().replace(/\W/g, "")}.example`;
      }
      return { found, checked: cos.length, reasons };
    });
  }
  if (r === "POST /api/drafts/jobs") {
    const js = keys.map(byKey).filter(Boolean) as (JobRow & { phrase: string; published?: string })[];
    return task("drafts", 3000, () => {
      let failed = 0;
      for (const j of js) {
        if (!j.big && !j.email && j.published) { j.email = j.published; j.email_src = `https://${j.published.split("@")[1]}/careers`; j.contact_checked = true; }
        const d: Draft = !j.big && !j.email
          ? { id: "job:" + j.key, kind: "email", job: { key: j.key, title: j.title, company: j.company, location: j.location, url: j.url, source: j.source, score: j.score }, approve: false, created: now(), error: "No published contact: no published email on the company site. Apply via the link instead." }
          : draftFor(j);
        if (d.error) failed++;
        db.drafts = [d, ...db.drafts.filter((x) => x.id !== d.id)];
        j.drafted = true;
      }
      return { drafted: js.length - failed, failed };
    });
  }
  if (r === "GET /api/drafts") return db.drafts;
  const dm = path.match(/^\/api\/drafts\/(.+?)(\/regenerate)?$/);
  if (dm) {
    const id = decodeURIComponent(dm[1]!);
    const d = db.drafts.find((x) => x.id === id);
    if (!d) fail("No such draft");
    if (dm[2]) return task("drafts", 2000, () => { const j = byKey(d!.job.key); if (j) Object.assign(d!, draftFor(j, id)); return { drafted: 1, failed: 0 }; });
    if (method === "DELETE") { db.drafts = db.drafts.filter((x) => x.id !== id); return { ok: true }; }
    Object.assign(d!, b);
    if (b.to !== undefined) d!.to_source = "entered by you";
    return d;
  }
  if (r === "POST /api/send") {
    if (!u!.test_ok) fail("Send a test email to yourself first (Settings → Sending)");
    const ids = (b.ids as string[]) ?? [];
    const chosen = db.drafts.filter((d) => d.kind === "email" && !d.error && !d.queued && (ids.length ? ids.includes(d.id) : d.approve));
    if (!chosen.length) fail("No approved emails to send");
    chosen.forEach((d) => { d.queued = true; d.approve = true; db.sent.unshift({ status: "approved", sent_at: null, created_at: now(), email: d.to ?? "", company: d.job.company, title: d.job.title, url: d.job.url, subject: d.subject ?? "", replied: 0, bounced: 0, error: null }); });
    const t = task("send", 5000, () => { db.sent.forEach((s) => { if (s.status === "approved") { s.status = "sent"; s.sent_at = now(); } }); return { queued: chosen.length }; }, "send");
    return { queued: chosen.length, skipped: [], ...t };
  }
  if (r === "POST /api/send/stop") return { ok: true };
  if (r === "GET /api/sendlog") return { log: "", errors: [] };
  if (r === "POST /api/sync") return task("sync", 2000, () => { const s = db.sent.find((x) => x.status === "sent" && !x.replied); if (s) s.replied = 1; return { ok: true }; });
  if (r === "GET /api/history") return { sent: db.sent, applied: db.applied };
  if (r.startsWith("POST /api/autofill")) fail("Auto-fill runs only in the local app");
  fail(`Demo: ${r} isn't available`);
  return null;
}
