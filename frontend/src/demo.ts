// Demo mode (VITE_DEMO=1, the Vercel preview): answers the API from memory with sample data. Nothing is searched,
// stored, applied to or sent. Every URL points at example.com.
import type { Account, AnswerItem, Application, AppState, BotStatus, Draft, HiddenRow, JobRow, RawRow, SecretName, Task } from "./api";

const LINKS: Record<SecretName, string> = {
  GMAIL_APP_PASSWORD: "https://myaccount.google.com/apppasswords", GROQ_API_KEY: "https://console.groq.com/keys",
  GEMINI_API_KEY: "https://aistudio.google.com/apikey", TAVILY_API_KEY: "https://app.tavily.com/home",
  SERPAPI_KEY: "https://serpapi.com/manage-api-key",
  HUNTER_API_KEY: "https://hunter.io/api-keys",
  ZEROBOUNCE_API_KEY: "https://www.zerobounce.net/members/API",
  GITHUB_TOKEN: "https://github.com/settings/tokens?type=beta",
};
const NONE = Object.fromEntries(Object.keys(LINKS).map((k) => [k, false])) as Record<SecretName, boolean>;
const ready = (): Account => ({ email: "you@example.com", onboarded: true, test_ok: true,
  secrets: { ...NONE, GMAIL_APP_PASSWORD: true, GROQ_API_KEY: true },
  profile: { name: "Alex Demo", gmail: "you@example.com", phone: "+1 555 0100", college: "Sample University", grad_year: "2027", country: "India" } });

const J = (company: string, title: string, location: string, site: string, source: string, ats: string, score: number): JobRow => ({
  key: `demo-${company.toLowerCase().replace(/\W+/g, "-")}`, company, title, location, site, source, ats, score,
  mode: /remote/i.test(location) ? "Remote" : "Onsite", eligibility: /india|remote/i.test(location) ? "India" : "Check post",
  url: `https://example.com/jobs/${company.toLowerCase().replace(/\W+/g, "-")}`, email: "", posted: new Date(Date.now() - score * 60000).toISOString(), found_at: new Date().toISOString(), app: null, posted_how: "post", dating: false,
  snippet: `${company} is hiring a ${title}. Sample text for the demo.`,
});
const SAMPLE: JobRow[] = [
  J("Northwind Labs", "Software Engineer Intern", "Bengaluru, India", "job-boards.greenhouse.io", "x-ray", "greenhouse", 91),
  J("Quillstack", "Backend Engineer Intern", "Remote", "jobs.lever.co", "board · lever", "lever", 87),
  J("Bluefin Analytics", "Data Engineering Intern", "Pune, India", "linkedin.com", "x-ray", "", 82),
  J("Orbitly", "ML Engineer Intern", "Hyderabad, India", "jobs.ashbyhq.com", "board · ashby", "ashby", 80),
  J("Pinecraft", "Full-stack Intern", "Remote", "naukri.com", "alert · naukri.com", "", 74),
];
const HIDDEN: HiddenRow[] = [{ ...SAMPLE[0], key: "demo-h1", company: "Globex", title: "Senior Software Engineer", reason: "senior role" },
  { ...SAMPLE[1], key: "demo-h2", company: "Initech", title: "SWE Intern", location: "New York, NY", reason: "location: New York, NY (not open to applicants in India)" }];
const RAW: RawRow[] = [
  { group: "ATS / career pages", url: "https://job-boards.greenhouse.io/northwind/jobs/123", title: "Software Engineer Intern at Northwind Labs", kept: true, reason: "single posting" },
  { group: "Global job boards", url: "https://www.linkedin.com/jobs/software-engineer-intern-jobs", title: "7,000+ Software Engineer Intern jobs", kept: false, reason: "list/search/company page, not a single posting" },
];

type DB = { user: Account | null; jobs: JobRow[]; tasks: Map<string, { t: Task; end: number; fn: () => unknown }>; answers: AnswerItem[]; apps: Application[]; drafts: Draft[] };
const db: DB = { user: null, jobs: [], tasks: new Map(), answers: [{ id: "a1", q: "How did you hear about us?", a: "Job board", updated: 0 }], apps: [], drafts: [] };

function fail(msg: string): never { throw Object.assign(new Error(msg), { status: 400 }); }
function task(kind: string, ms: number, fn: () => unknown) {
  const id = Math.random().toString(36).slice(2, 10);
  db.tasks.set(id, { t: { id, kind, lane: "search", progress: 0, message: "working (demo)", done: false, error: "", result: null }, end: Date.now() + ms, fn });
  return { task: id };
}
function tick(id: string): Task {
  const x = db.tasks.get(id);
  if (!x) fail("No such task");
  const left = x.end - Date.now();
  if (left <= 0 && !x.t.done) { x.t.result = x.fn(); x.t.done = true; x.t.progress = 1; }
  else if (!x.t.done) x.t.progress = Math.min(0.95, 1 - left / 4000);
  return x.t;
}
const state = (): AppState => ({ resume_name: "demo-resume.pdf", profile: { name: "Alex Demo", degree: "B.Tech Computer Science", grad_year: 2027, skills: ["Python", "SQL", "FastAPI"] },
  profile_note: "", status: {}, inbox: db.jobs.length, hidden: HIDDEN.length, drafts: db.drafts.length, filters: {}, apply_mode: "review",
  tasks: [...db.tasks.values()].filter((x) => !x.t.done).map((x) => x.t), xray_engine: "free", sent_today: 0, cap_today: 8,
  applied_today: db.apps.length, apply_cap: 50, account: db.user! });
const BOT: BotStatus = { running: false, mode: "review", queue: [], current: null, needs: null,
  message: "Demo: the apply bot drives a browser on your own computer, so it doesn't run here.", fails: 0, today: 0, cap: 50, next_in: 0 };
const add = (n: number) => { const have = new Set(db.jobs.map((j) => j.key)); const extra = SAMPLE.filter((j) => !have.has(j.key)).slice(0, n); db.jobs.push(...extra); return { added: extra.length, hidden: HIDDEN.length, duplicate: 0 }; };

export async function demoRequest(method: string, url: string, body?: unknown): Promise<unknown> {
  await new Promise((r) => setTimeout(r, 120));
  const path = url.split("?")[0]!;
  const r = `${method} ${path}`;
  const b = (body ?? {}) as Record<string, unknown>;
  if (r === "GET /api/me") return { user: db.user, mode: "demo", apply: false, signup: true, links: LINKS };
  if (r === "POST /api/login" || r === "POST /api/signup" || r === "POST /api/password/reset") { db.user = ready(); return { user: db.user }; }
  if (r === "POST /api/logout" || r === "POST /api/account/delete") { db.user = null; return { ok: true }; }
  if (r === "POST /api/password/forgot") return { message: "Demo: in the real app a reset link is emailed to you." };
  if (r === "POST /api/password/change") return { ok: true };
  const u = db.user;
  if (!u) fail("Sign in first");
  if (r === "PUT /api/profile") { u.profile = { ...u.profile, ...(b as object) }; return u; }
  const sec = path.match(/^\/api\/secrets\/(\w+)(\/test)?$/);
  if (sec) {
    if (sec[2]) return { ok: true, message: "Works (demo: keys aren't checked or stored)" };
    u.secrets[sec[1] as SecretName] = method === "PUT";
    return u;
  }
  if (r === "POST /api/test-email") { u.test_ok = true; return u; }
  if (r === "POST /api/onboarded") { u.onboarded = true; return u; }
  if (r === "GET /api/state" || r === "POST /api/resume") return state();
  const tm = path.match(/^\/api\/tasks\/(\w+)$/);
  if (tm) return tick(tm[1]!);
  if (r === "GET /api/xray/locations") return ["Global", "Remote", "India", "US/Canada", "UK/Europe", "Middle East", "APAC", "LatAm/Africa"];
  if (r === "GET /api/xray/google") return [{ group: "ats", label: "ATS / career pages", url: "https://www.google.com/search?q=software+engineer+intern+site%3Aboards.greenhouse.io" }];
  if (r === "POST /api/xray") return task("xray", 3000, () => add(3));
  if (r === "POST /api/boards") return task("boards", 2500, () => add(5));
  if (r === "POST /api/links" || r === "POST /api/alerts") return task(path.slice(5), 1500, () => ({ added: 0, hidden: 0, duplicate: 0 }));
  if (r === "GET /api/xray/raw") return { query: "software engineer intern", raw: RAW, status: { ats: { label: "ATS / career pages", engine: "free", results: 2, kept: 1, error: "" } } };
  if (r === "GET /api/jobs") return db.jobs;
  if (r === "GET /api/jobs/hidden") return HIDDEN;
  if (r === "POST /api/jobs/hide") { const k = b.keys as string[]; db.jobs = db.jobs.filter((j) => !k.includes(j.key)); return { hidden: k.length }; }
  if (r === "POST /api/jobs/unhide") return { restored: 0 };
  if (r === "POST /api/jobs/clear") { db.jobs = []; return { ok: true }; }
  if (r === "POST /api/apply") fail("Demo: the apply bot runs only in the local app");
  if (r === "GET /api/apply/status") return BOT;
  if (r === "PUT /api/apply/mode") return { mode: b.mode };
  if (r === "GET /api/applications") return db.apps;
  if (r === "GET /api/answers") return db.answers;
  if (r === "POST /api/answers") { const it = { id: `a${Date.now()}`, q: String(b.q), a: String(b.a), updated: Date.now() }; db.answers.unshift(it); return it; }
  const am = path.match(/^\/api\/answers\/(\w+)$/);
  if (am) {
    if (method === "DELETE") { db.answers = db.answers.filter((x) => x.id !== am[1]); return { ok: true }; }
    const it = db.answers.find((x) => x.id === am[1]); if (!it) fail("Not found"); Object.assign(it, b); return it;
  }
  if (r === "GET /api/drafts") return db.drafts;
  if (r === "GET /api/sent") return [];
  if (r === "GET /api/cold") return [];
  if (r === "GET /api/cold-people") return [];
  if (r === "GET /api/ext") return { has_token: false, cap: 50, used_today: 0, caps: [25, 50, 100] };
  if (r === "GET /api/sendlog") return { log: "", errors: [] };
  if (r === "POST /api/sync") return task("sync", 1000, () => ({ ok: true }));
  fail(`Demo: ${r} isn't available in the demo`);
}
