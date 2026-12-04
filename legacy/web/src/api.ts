export type Profile = {
  name?: string;
  degree?: string;
  degree_level?: string;
  grad_year?: number | null;
  years_experience?: number;
  skills?: string[];
};

export type AppState = {
  resume_name: string;
  profile: Profile | null;
  profile_note: string;
  status: Record<string, string>;
  fetch_secs: number;
  jobs: number;
  short: number;
  drafts: number;
  applied: number;
  companies: number;
  gmail_ready: boolean;
  groq_ready: boolean;
};

export type Job = {
  key: string;
  score: number;
  title: string;
  company: string;
  location: string;
  mode: string;
  eligibility: string;
  email: string;
  posted_at: string;
  source: string;
  url: string;
  big: boolean;
  applied: boolean;
  shortlisted: boolean;
};

export type Company = {
  company: string;
  roles: number;
  big: boolean;
  best_title: string;
  best_score: number;
  email: string;
  src: string;
};

export type Draft = {
  id: string;
  kind: "email" | "referral";
  job: { key: string; title: string; company: string; location: string; url: string; source: string };
  subject?: string;
  body?: string;
  to?: string;
  to_source?: string;
  issues?: string[];
  evidence?: [string, string][];
  error?: string;
  approve: boolean;
  queued?: boolean;
  links?: Record<string, string>;
};

export type Task = { progress: number; message: string; done: boolean; error: string; result: unknown };

async function req<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) {
    init.body = JSON.stringify(body);
    init.headers = { "Content-Type": "application/json" };
  }
  const r = await fetch(url, init);
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const j = await r.json();
      if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* not json */
    }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

export const api = {
  state: () => req<AppState>("GET", "/api/state"),
  uploadResume: (f: File) => {
    const fd = new FormData();
    fd.append("file", f);
    return req<AppState>("POST", "/api/resume", fd);
  },
  pasteResume: (text: string) => {
    const fd = new FormData();
    fd.append("text", text);
    return req<AppState>("POST", "/api/resume", fd);
  },
  search: (q: { roles: string[]; locations: string[]; modes: string[]; keywords: string; hide_locked: boolean }) =>
    req<{ task: string }>("POST", "/api/search", q),
  task: (id: string) => req<Task>("GET", `/api/tasks/${id}`),
  jobs: () => req<Job[]>("GET", "/api/jobs"),
  job: (key: string) => req<{ title: string; company: string; url: string; description: string }>("GET", `/api/jobs/${key}`),
  shortAdd: (keys: string[]) => req("POST", "/api/shortlist/add", { keys }),
  shortRemove: (keys: string[]) => req("POST", "/api/shortlist/remove", { keys }),
  applied: (keys: string[]) => req("POST", "/api/applied", { keys }),
  open: (keys: string[]) => req<{ opened: number }>("POST", "/api/open", { keys }),
  links: (p: { roles: string[]; locations: string[]; modes: string[]; keywords: string }) =>
    req<Record<string, string>>(
      "GET",
      `/api/links?roles=${encodeURIComponent(p.roles.join(","))}&locations=${encodeURIComponent(
        p.locations.join(","),
      )}&modes=${encodeURIComponent(p.modes.join(","))}&keywords=${encodeURIComponent(p.keywords)}`,
    ),
  companies: () => req<Company[]>("GET", "/api/companies"),
  setContact: (company: string, email: string) => req("PUT", "/api/contacts", { company, email }),
  findContacts: (companies: string[]) => req<{ task: string }>("POST", "/api/contacts/find", { companies }),
  draftJobs: (keys: string[]) => req<{ task: string }>("POST", "/api/drafts/jobs", { keys }),
  draftCompanies: (companies: string[]) => req<{ task: string }>("POST", "/api/drafts/companies", { companies }),
  drafts: () => req<Draft[]>("GET", "/api/drafts"),
  editDraft: (id: string, e: { subject?: string; body?: string; approve?: boolean }) =>
    req<Draft>("PUT", `/api/drafts/${encodeURIComponent(id)}`, e),
  deleteDraft: (id: string) => req("DELETE", `/api/drafts/${encodeURIComponent(id)}`),
  approveClean: () => req<{ approved: number }>("POST", "/api/drafts-approve-clean"),
  send: (dry_run: boolean) => req<{ queued: number; skipped: string[] }>("POST", "/api/send", { dry_run }),
  sendlog: () => req<{ log: string; errors: string[] }>("GET", "/api/sendlog"),
  testEmail: () => req("POST", "/api/test-email"),
  history: () => req<Record<string, string | number | null>[]>("GET", "/api/history"),
  ycRebuild: () => req("POST", "/api/yc/rebuild"),
};

export async function waitTask(id: string, onTick: (t: Task) => void): Promise<Task> {
  for (;;) {
    const t = await api.task(id);
    onTick(t);
    if (t.done) {
      if (t.error) throw new Error(t.error);
      return t;
    }
    await new Promise((r) => setTimeout(r, 700));
  }
}
