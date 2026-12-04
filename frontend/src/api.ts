
export type Profile = {
  name?: string; gmail?: string; phone?: string; linkedin?: string; github?: string;
  college?: string; grad_year?: string; resume_url?: string;
};
export type SecretName =
  | "GMAIL_APP_PASSWORD" | "GROQ_API_KEY" | "GEMINI_API_KEY" | "ADZUNA_APP_ID" | "ADZUNA_APP_KEY"
  | "GITHUB_TOKEN" | "HUNTER_API_KEY" | "TAVILY_API_KEY" | "SERPAPI_KEY";
export type Account = {
  email: string; profile: Profile; secrets: Record<SecretName, boolean>; test_ok: boolean; onboarded: boolean;
};
export type Me = {
  user: Account | null; mode: "local" | "hosted" | "demo"; autofill: boolean; signup: boolean;
  links: Record<SecretName, string>;
};
export type Task = {
  id: string; kind: string; lane: string; progress: number; message: string; done: boolean; error: string;
  result: unknown;
};
export type CandidateProfile = {
  name?: string; degree?: string; grad_year?: number | null; years_experience?: number; skills?: string[];
};
export type AppState = {
  resume_name: string; profile: CandidateProfile | null; profile_note: string; status: Record<string, string>;
  fetch_secs: number; jobs: number; short: number; drafts: number; hidden: number; referrals: number;
  filters: Partial<SearchReq>; tasks: Task[];
  sent_today: number; cap_today: number; applied_today: number; applied: number; sent: number; account: Account;
};
export type JobRow = {
  key: string; score: number; title: string; company: string; location: string; mode: string; eligibility: string;
  source: string; url: string; posted: string; snippet: string; big: boolean; applied: boolean; shortlisted: boolean;
  email: string; email_src: string; contact_checked: boolean; roles_at_company: number; ats: string; drafted: boolean;
};
export type Draft = {
  id: string; kind: "email" | "referral"; job: { key: string; title: string; company: string; location: string; url: string; source: string; score: number };
  to?: string; to_source?: string; subject?: string; body?: string; issues?: string[]; error?: string;
  evidence?: [string, string][]; model?: string; approve: boolean; queued?: boolean; created?: string;
  links?: Record<string, string>; guessed?: boolean;
};
export type SearchReq = { roles: string[]; locations: string[]; modes: string[]; keywords: string; hide_locked: boolean };
export type SentRow = {
  status: string; sent_at: string | null; created_at: string; email: string; company: string; title: string | null;
  url: string | null; subject: string; replied: number; bounced: number; error: string | null;
};
export type AppliedRow = { company: string; title: string; url: string; applied_at: string; replied: number };
export type Hidden = {
  mine: { key: string; title: string; company: string; url: string; date: string }[];
  filtered: { title: string; company: string; location: string; url: string; reason: string }[];
  filtered_total: number; summary: string;
};

export type XLink = { group?: string; id?: string; label: string; url: string; q?: string };
export type Quota = { tavily: { left: number | null; limit: number | null } | null;
  serpapi: { left: number | null; limit: number | null } | null; auto: boolean; used_this_month: Record<string, number> };
export type Person = { id: string; name: string; title: string; company: string; location: string; platform: string;
  url: string; links: Record<string, string>; snippet: string; source: string; group?: string; tags?: string[];
  score?: number; country?: string; sources?: string[] };
export type PeopleData = { people: Person[]; referrers: Person[]; notes: string[];
  job: { key: string; title: string; company: string; url: string };
  plan: { college: string; country: string; role: string; skills: string[]; city: string };
  people_links: XLink[]; referrer_links: XLink[] };
export type Guess = { domain: string; mx: boolean; guesses: string[]; note: string };
export type NoteDraft = { note?: string; followup?: string; message?: string; kind?: string; issues?: string[]; error?: string; model?: string };
export type RefItem = { id: string; name: string; title: string; company: string; job: string; job_url: string;
  platform: string; profile: string; country: string; contacted: string; follow_up: string;
  status: "Requested" | "Accepted" | "Referred" | "No reply" };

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

  search: (q: SearchReq) => req<{ task: string }>("POST", "/api/search", q),
  jobs: () => req<JobRow[]>("GET", "/api/jobs"),
  shortlist: (keys: string[], on: boolean) => req("POST", `/api/shortlist/${on ? "add" : "remove"}`, { keys }),
  hide: (keys: string[]) => req("POST", "/api/hide", { keys }),
  unhide: (keys: string[]) => req("POST", "/api/unhide", { keys }),
  hidden: () => req<Hidden>("GET", "/api/hidden"),
  applied: (keys: string[]) => req<{ marked: number }>("POST", "/api/applied", { keys }),
  links: (q: SearchReq) => req<Record<string, string>>("GET",
    `/api/links?roles=${enc(q.roles.join(","))}&locations=${enc(q.locations.join(","))}&modes=${enc(q.modes.join(","))}&keywords=${enc(q.keywords)}`),

  findContacts: (companies: string[]) => req<{ task: string }>("POST", "/api/contacts/find", { companies }),
  setContact: (company: string, email: string) => req("PUT", "/api/contacts", { company, email }),

  draftJobs: (keys: string[]) => req<{ task: string }>("POST", "/api/drafts/jobs", { keys }),
  drafts: () => req<Draft[]>("GET", "/api/drafts"),
  editDraft: (id: string, e: Partial<Pick<Draft, "to" | "subject" | "body" | "approve">>) => req<Draft>("PUT", `/api/drafts/${enc(id)}`, e),
  deleteDraft: (id: string) => req("DELETE", `/api/drafts/${enc(id)}`),
  regenerate: (id: string) => req<{ task: string }>("POST", `/api/drafts/${enc(id)}/regenerate`),

  send: (ids: string[] = [], confirm_guessed = false) => req<{ queued: number; skipped: string[]; task: string }>("POST", "/api/send", { ids, confirm_guessed }),
  stopSend: () => req("POST", "/api/send/stop"),
  sendlog: () => req<{ log: string; errors: string[] }>("GET", "/api/sendlog"),
  sync: () => req<{ task: string }>("POST", "/api/sync"),
  history: () => req<{ sent: SentRow[]; applied: AppliedRow[] }>("GET", "/api/history"),

  xrayQuota: () => req<Quota>("GET", "/api/xray/quota"),
  xrayJobLinks: (q: SearchReq) => req<XLink[]>("GET",
    `/api/xray/jobs/links?roles=${enc(q.roles.join(","))}&locations=${enc(q.locations.join(","))}&keywords=${enc(q.keywords)}`),
  xrayJobs: (q: SearchReq) => req<{ task: string }>("POST", "/api/xray/jobs", q),
  people: (key: string) => req<PeopleData>("GET", `/api/xray/people/${enc(key)}`),
  findPeople: (key: string) => req<{ task: string }>("POST", `/api/xray/people/${enc(key)}`),
  findReferrers: (key: string) => req<{ task: string }>("POST", `/api/xray/referrers/${enc(key)}`),
  linkedinNote: (key: string, person_id: string) => req<NoteDraft>("POST", "/api/xray/note", { key, person_id }),
  referralDraft: (key: string, person_id: string) => req<NoteDraft>("POST", "/api/xray/referral-draft", { key, person_id }),
  guessEmail: (key: string, person_id: string) => req<Guess>("POST", "/api/xray/guess", { key, person_id }),
  draftGuess: (key: string, person_id: string, email: string) => req<{ task: string }>("POST", "/api/xray/guess/draft", { key, person_id, email }),
  referrals: () => req<RefItem[]>("GET", "/api/referrals"),
  addReferral: (key: string, person_id: string, platform = "") => req<RefItem>("POST", "/api/referrals", { key, person_id, platform }),
  setReferral: (id: string, status: RefItem["status"]) => req<RefItem>("PUT", `/api/referrals/${enc(id)}`, { status }),
  deleteReferral: (id: string) => req("DELETE", `/api/referrals/${enc(id)}`),
  autofill: (key: string) => req<{ task: string }>("POST", `/api/autofill/${enc(key)}`),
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
