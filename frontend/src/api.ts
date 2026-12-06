export type Profile = {
  name?: string; gmail?: string; phone?: string; linkedin?: string; github?: string; website?: string;
  college?: string; degree?: string; major?: string; grad_year?: string; city?: string; country?: string;
  authorized_countries?: string; resume_url?: string;
};
export type SecretName = "GMAIL_APP_PASSWORD" | "GROQ_API_KEY" | "GEMINI_API_KEY" | "TAVILY_API_KEY" | "SERPAPI_KEY"
  | "HUNTER_API_KEY" | "ZEROBOUNCE_API_KEY" | "GITHUB_TOKEN";
export type Account = {
  email: string; profile: Profile; secrets: Record<SecretName, boolean>; test_ok: boolean; onboarded: boolean;
};
export type Me = {
  user: Account | null; mode: "local" | "hosted" | "demo"; apply: boolean; signup: boolean;
  links: Record<SecretName, string>;
};
export type Task = {
  id: string; kind: string; lane: string; progress: number; message: string; done: boolean; error: string;
  result: unknown;
};
export type CandidateProfile = {
  name?: string; degree?: string; grad_year?: number | null; years_experience?: number; skills?: string[];
};
export type XrayGroup = { label: string; engine: string; results: number; kept: number; error: string; queries?: string[] };
export type SourceStatus = {
  "x-ray"?: { at: string; query: string; groups: Record<string, XrayGroup>; found: number; added: number; duplicate: number; hidden: number };
  boards?: { at: string; companies: number; from_cache?: number; fetched: number; jobs_on_boards: number; matching: number; failed: number;
    not_reached_in_time: number; secs: number; added: number; duplicate: number; hidden: number };
  pasted?: { at: string; added: number; duplicate: number; hidden: number; rejected: { url: string; reason: string }[] };
  alerts?: { at: string; emails_scanned: number; alert_emails: number; links: number; kept: number;
    rejected: Record<string, number>; added: number; duplicate: number; hidden: number };
};
export type Filters = { keywords: string; roles: string[]; locations: string[]; modes: string[]; hide_locked: boolean; watch: boolean };
export type AppState = {
  resume_name: string; profile: CandidateProfile | null; profile_note: string; status: SourceStatus;
  inbox: number; hidden: number; drafts: number; filters: Partial<Filters>; apply_mode: "review" | "auto";
  tasks: Task[]; xray_engine: "tavily" | "serpapi" | "free";
  sent_today: number; cap_today: number; applied_today: number; apply_cap: number; account: Account;
};
export type JobRow = {
  key: string; title: string; company: string; location: string; mode: string; site: string; source: string;
  url: string; score: number; eligibility: string; email: string; snippet: string; posted: string; posted_how: "post" | "search" | "alert" | ""; dating: boolean; found_at: string; ats: string;
  app: { status: string; id: string } | null;
};
export type HiddenRow = Omit<JobRow, "snippet" | "posted" | "posted_how" | "dating" | "found_at" | "ats" | "app"> & { reason: string };
export type RawRow = { group: string; url: string; canonical?: string; title: string; kept: boolean; reason: string; query?: string };
export type RawResults = { at?: number; query: string; raw: RawRow[]; status: Record<string, XrayGroup> };
export type GoogleLink = { group: string; label: string; url: string };
export type Needs = {
  id: string; kind: "captcha" | "login" | "question" | "salary_visa" | "review" | "handover" | "error";
  question: string; options: string[]; detail: string; screenshot: string;
  job: { key: string; title: string; company: string; url: string }; since: number;
};
export type BotStatus = {
  running: boolean; mode: "review" | "auto"; queue: { key: string; title: string; company: string; url: string }[];
  current: { id: string; status: string; ats?: string; apply_url?: string; log?: string[]; filled?: string[]; screenshot?: string } | null;
  needs: Needs | null; message: string; fails: number; today: number; cap: number; next_in: number;
};
export type Application = {
  id: string; job_key: string; company: string; title: string; url: string; apply_url: string; ats: string; mode: string;
  status: string; created_at: string; finished_at: string; screenshot: string; confirm_shot: string; error: string;
  log: string[]; filled: string[]; cover_letter: string; contact_email: string; draft: boolean;
};
export type AnswerItem = { id: string; q: string; a: string; updated: number };
export type Draft = {
  id: string; kind: "email"; job: { key: string; title: string; company: string; url: string; location: string; source: string };
  to?: string; to_source?: string; subject?: string; body?: string; issues?: string[]; error?: string;
  evidence?: [string, string][]; model?: string; queued?: boolean; created?: string;
};
export type SentRow = {
  status: string; sent_at: string | null; created_at: string; email: string; company: string; title: string | null;
  subject: string; replied: number; bounced: number; error: string | null;
};

export type ColdRow = {
  id: string; company: string; domain: string; source: string; status: string; error: string; added: string; updated: string;
  fit: number | null; what: string; to: string; to_status: string; subject: string; people: number; contacts: number;
  job: string; sent_at: string | null; followup: boolean; blocks: number; warns: number;
};
export type ColdContact = { email: string; name: string; title: string; source: string; url: string; status: string; verify_note?: string };
export type ColdCheck = { level: "block" | "warn" | "ok"; msg: string };
export type ColdLead = {
  id: string; company: string; domain: string; domain_how?: string; source: string; status: string; error: string;
  job: { title: string; url: string } | null; log: string[];
  fit: { score: number; reason: string } | null;
  research: { what_they_do: string; goals: string; recent: string; tech: string[]; hiring: string; angle: string;
    facts: { quote: string; url: string; about: string }[]; pages: { url: string; title: string }[]; model: string } | null;
  people: { name: string; title: string; url: string; source: string }[];
  contacts: ColdContact[];
  draft: { to: string; greeting: string; subject: string; body: string; issues: string[]; evidence: [string, string][];
    model: string; similarity: number; checks: ColdCheck[]; queued?: boolean; sent_at?: string | null; send_error?: string } | null;
  followup: { body: string; subject: string; queued?: boolean; issues: string[] } | null;
};

export type PersonRow = {
  lead_id: string; company: string; domain: string; what: string; fit: number | null; name: string; title: string;
  url: string; source: string; email: string; email_status: string; decision: string; is_recipient: boolean;
};

export type ExtInfo = { has_token: boolean; cap: number; used_today: number; caps: number[] };
export type ImportResult = { rows: number; imported: number; companies: number; skipped: string[]; verified: number;
  invalid: number; over_limit: number; unchecked: number };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export const DEMO = import.meta.env.VITE_DEMO === "1";
export const GITHUB_URL = import.meta.env.VITE_GITHUB_URL || "https://github.com/HARDIK-WEB-OSS/outreach";

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (DEMO) {
    const { demoRequest } = await import("./demo");
    return demoRequest(method, path, body) as Promise<T>;
  }
  const init: RequestInit = { method, credentials: "same-origin", headers: { "X-Hunt": "1" } };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const r = await fetch(path, init);
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {  }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

const enc = encodeURIComponent;
type T = { task: string };

export const shotUrl = (name: string) => (DEMO ? "" : `/api/apply/shot/${enc(name)}`);

export const api = {
  me: () => req<Me>("GET", "/api/me"),
  signup: (email: string, password: string) => req<{ user: Account }>("POST", "/api/signup", { email, password }),
  login: (email: string, password: string) => req<{ user: Account }>("POST", "/api/login", { email, password }),
  logout: () => req("POST", "/api/logout"),
  deleteAccount: (password: string) => req("POST", "/api/account/delete", { password }),
  changePassword: (current: string, next: string) => req("POST", "/api/password/change", { current, new: next }),
  forgotPassword: (email: string) => req<{ message: string }>("POST", "/api/password/forgot", { email }),
  resetPassword: (token: string, password: string) => req<{ user: Account }>("POST", "/api/password/reset", { token, password }),

  putProfile: (p: Profile) => req<Account>("PUT", "/api/profile", p),
  putSecret: (n: SecretName, value: string) => req<Account>("PUT", `/api/secrets/${n}`, { value }),
  delSecret: (n: SecretName) => req<Account>("DELETE", `/api/secrets/${n}`),
  testSecret: (n: SecretName, value: string) => req<{ ok: boolean; message: string }>("POST", `/api/secrets/${n}/test`, { value }),
  testEmail: () => req<Account>("POST", "/api/test-email"),
  onboarded: () => req<Account>("POST", "/api/onboarded"),

  state: () => req<AppState>("GET", "/api/state"),
  uploadResume: (file: File) => { const f = new FormData(); f.append("file", file); return req<AppState>("POST", "/api/resume", f); },
  pasteResume: (text: string) => { const f = new FormData(); f.append("text", text); return req<AppState>("POST", "/api/resume", f); },
  task: (id: string) => req<Task>("GET", `/api/tasks/${id}`),

  xray: (f: Filters) => req<T>("POST", "/api/xray", f),
  xrayRaw: () => req<RawResults>("GET", "/api/xray/raw"),
  xrayLocations: () => req<string[]>("GET", "/api/xray/locations"),
  googleLinks: (f: Filters) => req<GoogleLink[]>("GET",
    `/api/xray/google?keywords=${enc(f.keywords)}&roles=${enc(f.roles.join(","))}&locations=${enc(f.locations.join(","))}`),
  boards: (keywords: string, roles: string[], modes: string[], watch: boolean) => req<T>("POST", "/api/boards", { keywords, roles, modes, watch }),
  pasteLinks: (text: string) => req<T>("POST", "/api/links", { text }),
  alerts: (days: number) => req<T>("POST", "/api/alerts", { days }),

  jobs: () => req<JobRow[]>("GET", "/api/jobs"),
  hidden: () => req<HiddenRow[]>("GET", "/api/jobs/hidden"),
  hide: (keys: string[]) => req("POST", "/api/jobs/hide", { keys }),
  unhide: (keys: string[]) => req("POST", "/api/jobs/unhide", { keys }),
  clearInbox: () => req("POST", "/api/jobs/clear"),
  setJobEmail: (key: string, email: string) => req("PUT", `/api/jobs/${enc(key)}/email`, { email }),

  apply: (keys: string[], mode?: string) => req<{ queued: number; mode: string }>("POST", "/api/apply", { keys, mode: mode ?? "" }),
  botStatus: () => req<BotStatus>("GET", "/api/apply/status"),
  respond: (action: string, answer = "", save = true) => req("POST", "/api/apply/respond", { action, answer, save }),
  stopBot: () => req("POST", "/api/apply/stop"),
  unqueue: (keys: string[]) => req("POST", "/api/apply/remove", { keys }),
  setMode: (mode: "review" | "auto") => req<{ mode: string }>("PUT", "/api/apply/mode", { mode }),
  applications: () => req<Application[]>("GET", "/api/applications"),

  answers: () => req<AnswerItem[]>("GET", "/api/answers"),
  addAnswer: (q: string, a: string) => req<AnswerItem>("POST", "/api/answers", { q, a }),
  editAnswer: (id: string, q: string, a: string) => req<AnswerItem>("PUT", `/api/answers/${enc(id)}`, { q, a }),
  delAnswer: (id: string) => req("DELETE", `/api/answers/${enc(id)}`),

  followup: (appId: string, email = "") => req<T>("POST", `/api/followup/${enc(appId)}`, { email }),
  drafts: () => req<Draft[]>("GET", "/api/drafts"),
  editDraft: (id: string, e: Partial<Pick<Draft, "to" | "subject" | "body">>) => req<Draft>("PUT", `/api/drafts/${enc(id)}`, e),
  deleteDraft: (id: string) => req("DELETE", `/api/drafts/${enc(id)}`),
  send: (ids: string[]) => req<{ queued: number; skipped: string[]; task: string }>("POST", "/api/send", { ids }),
  stopSend: () => req("POST", "/api/send/stop"),
  sendlog: () => req<{ log: string; errors: string[] }>("GET", "/api/sendlog"),
  sync: () => req<T>("POST", "/api/sync"),
  sent: () => req<SentRow[]>("GET", "/api/sent"),

  cold: () => req<ColdRow[]>("GET", "/api/cold"),
  coldLead: (id: string) => req<ColdLead>("GET", `/api/cold/${enc(id)}`),
  coldAdd: (source: string, text = "", limit = 40) => req<T>("POST", "/api/cold/add", { source, text, limit }),
  coldProcess: (ids: string[], redo = false) => req<T>("POST", "/api/cold/process", { ids, redo }),
  coldStop: () => req("POST", "/api/cold/stop"),
  coldEdit: (id: string, e: { to?: string; subject?: string; body?: string; greeting?: string; status?: string; followup_body?: string }) =>
    req<ColdLead>("PUT", `/api/cold/${enc(id)}`, e),
  coldDelete: (id: string) => req("DELETE", `/api/cold/${enc(id)}`),
  coldRewrite: (id: string, to = "", note = "") => req<T>("POST", `/api/cold/${enc(id)}/rewrite`, { to, note }),
  coldTest: (id: string, to: string) => req("POST", `/api/cold/${enc(id)}/test`, { to }),
  coldSend: (ids: string[], confirm_unverified: boolean) =>
    req<{ queued: number; skipped: string[]; task: string }>("POST", "/api/cold/send", { ids, confirm_unverified }),
  coldImport: (text: string) => req<T>("POST", "/api/cold/import", { text }),
  extInfo: () => req<ExtInfo>("GET", "/api/ext"),
  extToken: () => req<{ token: string }>("POST", "/api/ext/token"),
  extRevoke: () => req("DELETE", "/api/ext/token"),
  extCap: (cap: number) => req<ExtInfo>("PUT", "/api/ext/cap", { cap }),
  coldPeople: () => req<PersonRow[]>("GET", "/api/cold-people"),
  coldPerson: (id: string, name: string, decision: string) =>
    req<{ ok: boolean; email: string; recipient: boolean }>("POST", `/api/cold/${enc(id)}/person`, { name, decision }),
  coldFollowups: () => req<T>("POST", "/api/cold/followups"),
  coldFollowupSend: (id: string) => req<T>("POST", `/api/cold/${enc(id)}/followup/send`),
};

export async function waitTask(id: string, onProgress?: (t: Task) => void): Promise<Task> {
  for (;;) {
    const t = await api.task(id);
    onProgress?.(t);
    if (t.done) {
      if (t.error) throw new Error(t.error);
      return t;
    }
    await new Promise((r) => setTimeout(r, 900));
  }
}

export const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));
