import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, AppState, Company, Draft, Job, waitTask } from "./api";
import { JobTable } from "./JobTable";
import { Badge, ChipGroup, Empty, Progress, Toggle, useToast } from "./ui";

const ROLES = ["Internship", "Full-time", "Part-time", "Contract"] as const;
const LOCATIONS = ["India", "US", "Europe", "Global"] as const;
const MODES = ["Remote", "Hybrid", "Onsite"] as const;
const TABS = ["Jobs", "Shortlist", "Companies", "Drafts", "Outbox"] as const;
type Tab = (typeof TABS)[number];
type Busy = { label: string; progress: number; message: string } | null;

function usePersist<T>(key: string, init: T): [T, (v: T) => void] {
  const [v, setV] = useState<T>(() => {
    try {
      const s = localStorage.getItem(key);
      return s ? (JSON.parse(s) as T) : init;
    } catch {
      return init;
    }
  });
  const set = (x: T) => {
    setV(x);
    try {
      localStorage.setItem(key, JSON.stringify(x));
    } catch {
      /* storage blocked */
    }
  };
  return [v, set];
}

export default function App() {
  const toast = useToast();
  const [st, setSt] = useState<AppState | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [tab, setTab] = usePersist<Tab>("tab", "Jobs");
  const [busy, setBusy] = useState<Busy>(null);
  const [detail, setDetail] = useState<{ title: string; company: string; url: string; description: string } | null>(null);

  const refresh = useCallback(async () => {
    const [s, j] = await Promise.all([api.state(), api.jobs()]);
    setSt(s);
    setJobs(j);
  }, []);
  useEffect(() => {
    refresh().catch((e) => toast("err", String(e.message ?? e)));
  }, [refresh, toast]);

  const run = useCallback(
    async (label: string, start: () => Promise<{ task: string }>, done?: (r: unknown) => string) => {
      if (busy) return toast("info", "Wait for the current task to finish.");
      setBusy({ label, progress: 0, message: "starting…" });
      try {
        const { task } = await start();
        const t = await waitTask(task, (t) => setBusy({ label, progress: t.progress, message: t.message }));
        await refresh();
        toast("ok", done ? done(t.result) : `${label}: done`);
      } catch (e) {
        toast("err", `${label} failed: ${(e as Error).message}`);
      } finally {
        setBusy(null);
      }
    },
    [busy, refresh, toast],
  );

  const act = useCallback(
    async (fn: () => Promise<unknown>, ok: string) => {
      try {
        await fn();
        await refresh();
        toast("ok", ok);
      } catch (e) {
        toast("err", (e as Error).message);
      }
    },
    [refresh, toast],
  );

  const openDetail = async (j: Job) => {
    try {
      setDetail(await api.job(j.key));
    } catch (e) {
      toast("err", (e as Error).message);
    }
  };

  const short = useMemo(() => jobs.filter((j) => j.shortlisted), [jobs]);

  const jobActions = (sel: Job[], clear: () => void, inShortlist = false) => {
    const keys = sel.map((j) => j.key);
    return (
      <>
        {!inShortlist && (
          <button className="btn" onClick={() => act(() => api.shortAdd(keys), `${keys.length} added to shortlist`).then(clear)}>
            ⭐ Shortlist
          </button>
        )}
        <button className="btn" onClick={() => act(() => api.open(keys), `Opened ${Math.min(keys.length, 25)} apply pages`)}>
          ↗ Open apply pages
        </button>
        <button className="btn" onClick={() => act(() => api.applied(keys), `${keys.length} marked applied`).then(clear)}>
          ✅ Mark applied
        </button>
        <button
          className="btn primary"
          disabled={keys.length > 25}
          title={keys.length > 25 ? "Max 25 per batch" : ""}
          onClick={() =>
            run("Drafting", () => api.draftJobs(keys), (n) => `${n} drafts ready`).then(() => {
              clear();
              setTab("Drafts");
            })
          }
        >
          ✍️ Draft {keys.length > 25 ? "(max 25)" : ""}
        </button>
        {inShortlist && (
          <button className="btn danger" onClick={() => act(() => api.shortRemove(keys), "Removed").then(clear)}>
            Remove
          </button>
        )}
      </>
    );
  };

  return (
    <div className="app">
      <Sidebar st={st} busy={busy} run={run} refresh={refresh} />
      <main className="main">
        <header className="topbar">
          <div className="stats">
            <Stat label="Jobs" value={st?.jobs} />
            <Stat label="Companies" value={st?.companies} />
            <Stat label="Shortlisted" value={st?.short} />
            <Stat label="Drafts" value={st?.drafts} />
            <Stat label="Applied" value={st?.applied} />
          </div>
          {st?.status?.total && (
            <div className="fetchinfo" title={`Hidden: ${st.status.hidden ?? "none"}`}>
              {st.status.total} · {st.fetch_secs}s · hidden: {st.status.hidden ?? "none"}
            </div>
          )}
        </header>
        <nav className="tabs">
          {TABS.map((t) => (
            <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
              {t}
              <span className="tab-count">
                {t === "Jobs" ? jobs.length : t === "Shortlist" ? short.length : t === "Companies" ? st?.companies ?? 0 : t === "Drafts" ? st?.drafts ?? 0 : ""}
              </span>
            </button>
          ))}
        </nav>
        <section className="content">
          {tab === "Jobs" &&
            (jobs.length ? (
              <JobTable jobs={jobs} height={window.innerHeight - 300} onOpen={openDetail} actions={(s, c) => jobActions(s, c)} />
            ) : (
              <Empty title="No jobs yet">Upload your resume, set filters on the left and click Find jobs.</Empty>
            ))}
          {tab === "Shortlist" &&
            (short.length ? (
              <JobTable jobs={short} height={window.innerHeight - 300} onOpen={openDetail} actions={(s, c) => jobActions(s, c, true)} />
            ) : (
              <Empty title="Shortlist is empty">Select jobs in the Jobs tab and click ⭐ Shortlist.</Empty>
            ))}
          {tab === "Companies" && <Companies run={run} act={act} goDrafts={() => setTab("Drafts")} />}
          {tab === "Drafts" && <Drafts refresh={refresh} />}
          {tab === "Outbox" && <Outbox st={st} refresh={refresh} />}
        </section>
      </main>
      {detail && (
        <div className="drawer-bg" onClick={() => setDetail(null)}>
          <aside className="drawer" onClick={(e) => e.stopPropagation()}>
            <div className="drawer-head">
              <div>
                <div className="drawer-title">{detail.title}</div>
                <div className="muted">{detail.company}</div>
              </div>
              <button className="btn ghost" onClick={() => setDetail(null)}>
                ✕
              </button>
            </div>
            <a className="btn primary" href={detail.url} target="_blank" rel="noreferrer">
              Apply on company site ↗
            </a>
            <div className="desc">{detail.description}</div>
          </aside>
        </div>
      )}
    </div>
  );
}

function Stat(props: { label: string; value?: number }) {
  return (
    <div className="stat">
      <div className="stat-value">{(props.value ?? 0).toLocaleString()}</div>
      <div className="stat-label">{props.label}</div>
    </div>
  );
}

type Run = (label: string, start: () => Promise<{ task: string }>, done?: (r: unknown) => string) => Promise<void>;
type Act = (fn: () => Promise<unknown>, ok: string) => Promise<void>;

function Sidebar(props: { st: AppState | null; busy: Busy; run: Run; refresh: () => Promise<void> }) {
  const toast = useToast();
  const [roles, setRoles] = usePersist<string[]>("roles", ["Internship"]);
  const [locs, setLocs] = usePersist<string[]>("locs", ["India", "Global"]);
  const [modes, setModes] = usePersist<string[]>("modes", []);
  const [kw, setKw] = usePersist("kw", "machine learning, python");
  const [hide, setHide] = usePersist("hide", true);
  const [paste, setPaste] = useState("");
  const [showPaste, setShowPaste] = useState(false);
  const [links, setLinks] = useState<Record<string, string>>({});
  const [reading, setReading] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    api.links({ roles, locations: locs, modes, keywords: kw }).then(setLinks).catch(() => setLinks({}));
  }, [roles, locs, modes, kw]);

  const upload = async (f: File | undefined) => {
    if (!f) return;
    setReading(true);
    try {
      await api.uploadResume(f);
      await props.refresh();
      toast("ok", `Resume loaded: ${f.name}`);
    } catch (e) {
      toast("err", (e as Error).message);
    } finally {
      setReading(false);
    }
  };
  const p = props.st?.profile;

  return (
    <aside className="sidebar">
      <div className="brand">🎯 Job Outreach</div>

      <div className="card">
        <div className="card-title">Resume</div>
        <div
          className="drop"
          onClick={() => fileRef.current?.click()}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            upload(e.dataTransfer.files[0]);
          }}
        >
          {reading ? "Reading…" : props.st?.resume_name ? `📄 ${props.st.resume_name}` : "Drop PDF / DOCX / TXT or click"}
          <input ref={fileRef} type="file" accept=".pdf,.docx,.txt" hidden onChange={(e) => upload(e.target.files?.[0])} />
        </div>
        <button className="linkbtn" onClick={() => setShowPaste(!showPaste)}>
          {showPaste ? "Hide paste box" : "or paste text"}
        </button>
        {showPaste && (
          <>
            <textarea className="ta" rows={6} value={paste} onChange={(e) => setPaste(e.target.value)} placeholder="Paste resume text" />
            <button
              className="btn small"
              disabled={!paste.trim()}
              onClick={async () => {
                try {
                  await api.pasteResume(paste);
                  await props.refresh();
                  toast("ok", "Resume text loaded");
                } catch (e) {
                  toast("err", (e as Error).message);
                }
              }}
            >
              Use text
            </button>
          </>
        )}
        {props.st?.profile_note && <div className="note warn">{props.st.profile_note}</div>}
        {p && (
          <div className="profile">
            {p.degree && <Badge tone="info">{p.degree}</Badge>}
            {p.grad_year && <Badge tone="ok">Grad {p.grad_year}</Badge>}
            <Badge>{p.years_experience ?? 0} yrs exp</Badge>
            {!!p.skills?.length && <div className="skills">{p.skills.slice(0, 14).join(" · ")}</div>}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-title">Filters</div>
        <ChipGroup label="Role" options={ROLES} value={roles} onChange={setRoles} />
        <ChipGroup label="Location" options={LOCATIONS} value={locs} onChange={setLocs} />
        <ChipGroup label="Mode (none = any)" options={MODES} value={modes} onChange={setModes} />
        <div className="field">
          <div className="field-label">Keywords</div>
          <input className="input" value={kw} onChange={(e) => setKw(e.target.value)} placeholder="machine learning, python" />
        </div>
        <Toggle checked={hide} onChange={setHide} label="Hide US/EU-only roles" />
        <button
          className="btn primary block"
          disabled={!!props.busy}
          onClick={() =>
            props.run("Find jobs", () => api.search({ roles, locations: locs, modes, keywords: kw, hide_locked: hide }), (n) => `${n} jobs found`)
          }
        >
          🔎 Find jobs
        </button>
        {props.busy && (
          <div className="busy">
            <div className="busy-label">{props.busy.label}</div>
            <Progress value={props.busy.progress} label={props.busy.message} />
          </div>
        )}
      </div>

      <details className="card">
        <summary className="card-title">Apply by hand (job boards)</summary>
        <div className="linklist">
          {Object.entries(links).map(([n, u]) => (
            <a key={n} className="btn small" href={u} target="_blank" rel="noreferrer">
              {n} ↗
            </a>
          ))}
        </div>
      </details>
      <details className="card">
        <summary className="card-title">Maintenance</summary>
        <button className="btn small" onClick={() => api.ycRebuild().then(() => toast("info", "Rebuilding YC list in the background (~10 min)"))}>
          Rebuild YC company list
        </button>
      </details>
    </aside>
  );
}

function Companies(props: { run: Run; act: Act; goDrafts: () => void }) {
  const toast = useToast();
  const [rows, setRows] = useState<Company[]>([]);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [q, setQ] = useState("");
  const [view, setView] = useState("All");
  const [edit, setEdit] = useState<Record<string, string>>({});
  const load = useCallback(() => api.companies().then(setRows).catch((e) => toast("err", e.message)), [toast]);
  useEffect(() => {
    load();
  }, [load]);

  const shown = rows.filter(
    (r) =>
      (!q || r.company.toLowerCase().includes(q.toLowerCase())) &&
      (view === "All" || (view === "Has email" && r.email) || (view === "No email" && !r.email) || (view === "Startups" && !r.big) || (view === "Big companies" && r.big)),
  );
  const scope = sel.size ? rows.filter((r) => sel.has(r.company)) : shown;
  const need = scope.filter((r) => !r.email).map((r) => r.company);
  const ready = scope.filter((r) => r.email).map((r) => r.company);
  const toggle = (c: string) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(c)) n.delete(c);
      else n.add(c);
      return n;
    });
  const saveEmail = async (c: string) => {
    if (edit[c] === undefined) return;
    try {
      await api.setContact(c, edit[c]);
      setEdit(({ [c]: _drop, ...rest }) => rest);
      await load();
    } catch (e) {
      toast("err", (e as Error).message);
    }
  };

  if (!rows.length) return <Empty title="No companies yet">Run a search first.</Empty>;
  return (
    <div className="table-wrap">
      <div className="table-toolbar">
        <input className="search" placeholder="Search company…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="seg">
          {["All", "Has email", "No email", "Startups", "Big companies"].map((x) => (
            <button key={x} className={view === x ? "on" : ""} onClick={() => setView(x)}>
              {x}
            </button>
          ))}
        </div>
        <div className="count">
          {rows.filter((r) => r.email).length} of {rows.length} have an email
        </div>
      </div>
      <div className="bulkbar show">
        <span>{sel.size ? <><b>{sel.size}</b> selected</> : <>Acting on all <b>{shown.length}</b> shown</>}</span>
        <button
          className="btn"
          disabled={!need.length}
          onClick={() => props.run("Finding contacts", () => api.findContacts(need), (n) => `${n} new contacts found`).then(load)}
        >
          🔍 Find contacts ({need.length})
        </button>
        <button
          className="btn primary"
          disabled={!ready.length}
          onClick={() =>
            props.run("Drafting", () => api.draftCompanies(ready.slice(0, 25)), (n) => `${n} drafts ready`).then(props.goDrafts)
          }
        >
          ✍️ Draft emails ({Math.min(ready.length, 25)})
        </button>
        {sel.size > 0 && (
          <button className="btn ghost" onClick={() => setSel(new Set())}>
            Clear
          </button>
        )}
      </div>
      <div className="plain-table" style={{ maxHeight: window.innerHeight - 300 }}>
        <table>
          <thead>
            <tr>
              <th style={{ width: 40 }}>
                <input
                  type="checkbox"
                  checked={shown.length > 0 && shown.every((r) => sel.has(r.company))}
                  onChange={(e) => setSel(e.target.checked ? new Set(shown.map((r) => r.company)) : new Set())}
                />
              </th>
              <th>Company</th>
              <th>Roles</th>
              <th>Best match</th>
              <th style={{ width: 280 }}>Talent / hiring email</th>
              <th>Found on</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.company} className={sel.has(r.company) ? "selected" : ""}>
                <td>
                  <input type="checkbox" checked={sel.has(r.company)} onChange={() => toggle(r.company)} />
                </td>
                <td className="cell-strong">
                  {r.company} <Badge tone={r.big ? "info" : "muted"}>{r.big ? "Big" : "Startup"}</Badge>
                </td>
                <td>{r.roles}</td>
                <td className="ellipsis" title={r.best_title}>
                  <span className="score">{r.best_score}</span> {r.best_title}
                </td>
                <td>
                  <input
                    className="input slim"
                    placeholder="type an address you have"
                    value={edit[r.company] ?? r.email}
                    onChange={(e) => setEdit({ ...edit, [r.company]: e.target.value })}
                    onBlur={() => saveEmail(r.company)}
                    onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
                  />
                </td>
                <td className="muted ellipsis" title={r.src}>
                  {r.src.startsWith("http") ? (
                    <a href={r.src} target="_blank" rel="noreferrer">
                      {new URL(r.src).hostname}
                      {new URL(r.src).pathname}
                    </a>
                  ) : (
                    r.src
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function Drafts(props: { refresh: () => Promise<void> }) {
  const toast = useToast();
  const [items, setItems] = useState<Draft[]>([]);
  const load = useCallback(() => api.drafts().then(setItems).catch((e) => toast("err", e.message)), [toast]);
  useEffect(() => {
    load();
  }, [load]);

  const patch = async (d: Draft, e: { subject?: string; body?: string; approve?: boolean }) => {
    try {
      const n = await api.editDraft(d.id, e);
      setItems((xs) => xs.map((x) => (x.id === d.id ? { ...x, ...n } : x)));
    } catch (err) {
      toast("err", (err as Error).message);
    }
  };
  if (!items.length)
    return <Empty title="No drafts yet">Draft from the Jobs / Shortlist tabs (per job) or the Companies tab (talent-team emails).</Empty>;
  const clean = items.filter((d) => d.kind === "email" && !d.error && !d.issues?.length && !d.approve).length;
  const approved = items.filter((d) => d.approve).length;
  return (
    <div className="drafts">
      <div className="bulkbar show">
        <span>
          <b>{items.length}</b> drafts · <b>{approved}</b> approved
        </span>
        <button
          className="btn"
          disabled={!clean}
          onClick={async () => {
            const r = await api.approveClean();
            toast("ok", `${r.approved} approved`);
            load();
          }}
        >
          Approve {clean} clean emails
        </button>
      </div>
      {items.map((d) => (
        <article key={d.id} className={`draft ${d.approve ? "approved" : ""}`}>
          <header>
            <div>
              <div className="draft-title">{d.job.title}</div>
              <div className="muted">
                {d.job.company} · {d.job.location} · <Badge tone={d.kind === "email" ? "accent" : "info"}>{d.kind === "email" ? "Cold email" : "Referral message"}</Badge>
              </div>
            </div>
            <div className="row">
              <a className="btn small" href={d.job.url} target="_blank" rel="noreferrer">
                Posting ↗
              </a>
              <button
                className="btn small ghost"
                onClick={async () => {
                  await api.deleteDraft(d.id);
                  load();
                  props.refresh();
                }}
              >
                Discard
              </button>
            </div>
          </header>
          {d.error ? (
            <div className="note err">{d.error}</div>
          ) : d.kind === "referral" ? (
            <>
              <div className="row wrap">
                {Object.entries(d.links ?? {}).map(([n, u]) => (
                  <a key={n} className="btn small" href={u} target="_blank" rel="noreferrer">
                    LinkedIn: {n} ↗
                  </a>
                ))}
              </div>
              <textarea className="ta" rows={6} defaultValue={d.body} onBlur={(e) => patch(d, { body: e.target.value })} />
              <button
                className="btn small"
                onClick={() => {
                  navigator.clipboard.writeText(d.body ?? "");
                  toast("ok", "Copied. Replace {first_name} before sending on LinkedIn.");
                }}
              >
                Copy message
              </button>
            </>
          ) : (
            <>
              <div className="to">
                To <b>{d.to}</b> <span className="muted">· {d.to_source}</span>
              </div>
              <input className="input" defaultValue={d.subject} onBlur={(e) => patch(d, { subject: e.target.value })} />
              <textarea className="ta" rows={9} defaultValue={d.body} onBlur={(e) => patch(d, { body: e.target.value })} />
              <Toggle checked={d.approve} onChange={(v) => patch(d, { approve: v })} label={d.queued ? "Approved (queued)" : "Approve for sending"} />
            </>
          )}
          {d.evidence?.map(([l, q]) => (
            <div key={l} className="evidence">
              <b>{l}:</b> “{q}”
            </div>
          ))}
          {!!d.issues?.length && <div className="note warn">Check: {d.issues.join("; ")}</div>}
        </article>
      ))}
    </div>
  );
}

function Outbox(props: { st: AppState | null; refresh: () => Promise<void> }) {
  const toast = useToast();
  const [dry, setDry] = useState(true);
  const [log, setLog] = useState<{ log: string; errors: string[] }>({ log: "", errors: [] });
  const [hist, setHist] = useState<Record<string, string | number | null>[]>([]);
  const [approved, setApproved] = useState(0);
  const load = useCallback(async () => {
    const [l, h, d] = await Promise.all([api.sendlog(), api.history(), api.drafts()]);
    setLog(l);
    setHist(h);
    setApproved(d.filter((x) => x.kind === "email" && x.approve && !x.error).length);
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [load]);

  return (
    <div className="outbox">
      <div className="cards">
        <div className="card">
          <div className="card-title">Gmail</div>
          <Badge tone={props.st?.gmail_ready ? "ok" : "warn"}>{props.st?.gmail_ready ? "App password set" : "GMAIL_APP_PASSWORD missing in .env"}</Badge>
          <button
            className="btn"
            onClick={async () => {
              try {
                await api.testEmail();
                toast("ok", "Test email sent. Check your inbox.");
              } catch (e) {
                toast("err", (e as Error).message);
              }
            }}
          >
            ✉ Send test to myself
          </button>
        </div>
        <div className="card">
          <div className="card-title">Send queue</div>
          <div>
            <b>{approved}</b> approved email(s). Warmup (8/day, +3 daily, max 25), random 1.5–5 min gaps.
          </div>
          <Toggle checked={dry} onChange={setDry} label="Dry run (preview only)" />
          <button
            className={`btn ${dry ? "" : "danger"}`}
            disabled={!approved}
            onClick={async () => {
              try {
                const r = await api.send(dry);
                r.skipped.forEach((s) => toast("info", s));
                toast("ok", `${r.queued} queued${dry ? " (dry run)" : ""}. Mailer running.`);
                props.refresh();
              } catch (e) {
                toast("err", (e as Error).message);
              }
            }}
          >
            📤 {dry ? "Preview" : "Send"} {approved} email(s)
          </button>
        </div>
      </div>
      {log.errors.map((e, i) => (
        <div key={i} className="note err">
          {e}
        </div>
      ))}
      <div className="card">
        <div className="card-title">Mailer log</div>
        <pre className="log">{log.log || "No sends yet."}</pre>
      </div>
      {!!hist.length && (
        <div className="card">
          <div className="card-title">History</div>
          <div className="plain-table">
            <table>
              <thead>
                <tr>
                  {["status", "sent_at", "email", "company", "subject", "replied", "bounced", "error"].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {hist.map((h, i) => (
                  <tr key={i}>
                    <td>
                      <Badge tone={h.status === "sent" ? "ok" : h.status === "failed" ? "warn" : "muted"}>{String(h.status)}</Badge>
                    </td>
                    <td>{h.sent_at ?? ""}</td>
                    <td>{h.email}</td>
                    <td>{h.company}</td>
                    <td className="ellipsis">{h.subject}</td>
                    <td>{h.replied ? "✅" : ""}</td>
                    <td>{h.bounced ? "⚠️" : ""}</td>
                    <td className="muted">{h.error ?? ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
