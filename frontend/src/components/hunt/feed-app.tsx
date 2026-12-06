import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, Briefcase, Building2, LogOut, Plus, Settings, UserRound, X } from "lucide-react";
import { toast } from "sonner";

import { api, errText, waitTask, type Account, type AppState, type Filters, type ImportResult, type Me, type Task } from "@/api";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Logo } from "@/components/hunt/logo";
import { ThemeToggle } from "@/components/hunt/theme-toggle";
import { MultiSelect } from "@/components/hunt/multi-select";
import { ResumeInput } from "@/components/hunt/resume-input";
import { SettingsView } from "@/components/hunt/settings";
import { ApplyingView } from "@/components/hunt/applying";
import { DoneView } from "@/components/hunt/done";
import { LeadPanel, OutreachView } from "@/components/hunt/outreach";
import { CompaniesFeed, JobsFeed, PeopleFeed } from "@/components/hunt/feeds";

export type Tracker = (tid: string, onDone?: (t: Task) => void) => void;
type Mode = "jobs" | "companies" | "people" | "activity" | "settings";

export const TASK_LABEL: Record<string, string> = { xray: "Searching jobs", boards: "Company boards", links: "Pasted links",
  alerts: "Job-alert emails", followup: "Follow-up", send: "Sending", sync: "Checking replies", cold_add: "Finding companies",
  cold: "Researching", cold_rewrite: "Rewriting", cold_followups: "Follow-ups", cold_import: "Importing contacts" };
const ROLES = ["Internship", "Full-time", "Part-time", "Contract"];
const MODES = ["Remote", "Hybrid", "Onsite"];

export function FeedApp({ me, account, setAccount, onLogout }: {
  me: Me; account: Account; setAccount: (a: Account) => void; onLogout: () => void;
}) {
  const [mode, setMode] = useState<Mode>("companies");
  const [st, setSt] = useState<AppState | null>(null);
  const [tasks, setTasks] = useState<Record<string, Task>>({});
  const [version, setVersion] = useState(0);
  const [find, setFind] = useState(false);
  const [edit, setEdit] = useState("");
  const [needsMe, setNeedsMe] = useState(false);
  const tracked = useRef(new Set<string>());

  const refresh = useCallback(async () => { try { setSt(await api.state()); } catch { } }, []);
  const bump = useCallback(() => setVersion((v) => v + 1), []);

  const track: Tracker = useCallback((tid, onDone) => {
    if (tracked.current.has(tid)) return;
    tracked.current.add(tid);
    waitTask(tid, (t) => setTasks((m) => ({ ...m, [tid]: t })))
      .then((t) => { onDone?.(t); bump(); })
      .catch((e) => toast.error(errText(e)))
      .finally(() => {
        setTasks((m) => { const n = { ...m }; delete n[tid]; return n; });
        void refresh();
      });
  }, [refresh, bump]);

  useEffect(() => { void refresh(); const id = setInterval(refresh, 6000); return () => clearInterval(id); }, [refresh]);
  useEffect(() => { for (const t of st?.tasks ?? []) track(t.id); }, [st, track]);
  useEffect(() => {
    const poll = () => api.botStatus().then((b) => setNeedsMe(!!b.needs)).catch(() => undefined);
    void poll();
    const id = setInterval(poll, 5000);
    return () => clearInterval(id);
  }, []);

  const running = Object.values(tasks);
  const seg: { k: Mode; label: string; icon: typeof Briefcase; count?: number; dot?: boolean }[] = [
    { k: "companies", label: "Companies", icon: Building2 },
    { k: "people", label: "People", icon: UserRound },
    { k: "jobs", label: "Jobs", icon: Briefcase, count: st?.inbox },
    { k: "activity", label: "Activity", icon: Activity, dot: needsMe },
  ];

  return (
    <div className="fd">
      <header className="fd-top">
        <div className="fd-brand"><Logo size={18} /><b>Hunt</b></div>
        <nav className="fd-seg" aria-label="Sections">
          {seg.map(({ k, label, icon: Icon, count, dot }) => (
            <button key={k} type="button" className={mode === k ? "is-on" : ""} aria-current={mode === k ? "page" : undefined} onClick={() => setMode(k)}>
              <Icon size={14} />{label}{dot ? <span className="fd-dot" title="The apply bot needs you" /> : count ? <span className="fd-count">{count}</span> : null}
            </button>
          ))}
        </nav>
        <div className="fd-right">
          {running.length ? <span className="fd-task" title={running.map((t) => `${TASK_LABEL[t.kind] ?? t.kind}: ${t.message}`).join("\n")}>
            <i className="fd-spin" /><span>{TASK_LABEL[running[0].kind] ?? running[0].kind} · {running[0].message}</span></span> : null}
          {mode !== "activity" && mode !== "settings" ? <button type="button" className="fd-find" onClick={() => setFind(true)}><Plus size={14} /> Find</button> : null}
          <ThemeToggle />
          <button type="button" className="fd-icon" aria-label="Settings" onClick={() => setMode("settings")}><Settings size={16} /></button>
          <button type="button" className="fd-icon" aria-label="Sign out" onClick={onLogout}><LogOut size={16} /></button>
        </div>
      </header>

      <main className="fd-main">
        {mode === "jobs" ? <JobsFeed version={version} onFind={() => setFind(true)} /> : null}
        {mode === "companies" ? <CompaniesFeed version={version} account={account} setAccount={setAccount} track={track} onFind={() => setFind(true)} onEdit={setEdit} /> : null}
        {mode === "people" ? <PeopleFeed version={version} onFind={() => setFind(true)} /> : null}
        {mode === "activity" ? <ActivityPage st={st} refresh={refresh} account={account} setAccount={setAccount} track={track} /> : null}
        {mode === "settings" ? <div className="fd-page"><SettingsView me={me} account={account} setAccount={setAccount} onDeleted={onLogout} /></div> : null}
      </main>

      {find ? (
        <Sheet title={mode === "jobs" ? "Find jobs" : mode === "people" ? "Find people" : "Find companies"} onClose={() => setFind(false)}>
          {mode === "jobs" ? <FindJobs st={st} setSt={setSt} track={track} running={running} done={() => setFind(false)} />
            : <FindCompanies people={mode === "people"} track={track} done={() => setFind(false)} />}
        </Sheet>
      ) : null}
      {edit ? (
        <Sheet title="Edit email" wide onClose={() => { setEdit(""); bump(); }}>
          <LeadPanel id={edit} account={account} track={track} onChange={bump} onClose={() => { setEdit(""); bump(); }}
            process={(ids, redo) => { void api.coldProcess(ids, redo).then((r) => track(r.task)); }}
            send={(ids) => { void api.coldSend(ids, false).then((r) => { if (r.task) track(r.task); if (r.skipped.length) toast.warning(r.skipped.join("\n")); setEdit(""); bump(); }); }} />
        </Sheet>
      ) : null}
    </div>
  );
}

function Sheet({ title, children, onClose, wide }: { title: string; children: React.ReactNode; onClose: () => void; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <>
      <div className="fd-veil" onClick={onClose} />
      <aside className={`fd-sheet${wide ? " is-wide" : ""}`} role="dialog" aria-label={title}>
        <header><h2>{title}</h2><button type="button" className="fd-icon" aria-label="Close" onClick={onClose}><X size={16} /></button></header>
        <div className="fd-body">{children}</div>
      </aside>
    </>
  );
}

function FindCompanies({ people, track, done }: { people: boolean; track: Tracker; done: () => void }) {
  const [src, setSrc] = useState<"theme" | "paste" | "inbox" | "list" | "import">("theme");
  const [text, setText] = useState("");
  const [limit, setLimit] = useState(25);
  const [auto, setAuto] = useState(people);

  const go = async () => {
    if (src === "import") {
      try {
        const { task } = await api.coldImport(text);
        track(task, (t) => {
          const r = t.result as ImportResult;
          toast.success(`${r.imported} contacts imported into ${r.companies} companies`, {
            description: [r.verified ? `${r.verified} verified` : "", r.invalid ? `${r.invalid} invalid dropped` : "",
              r.unchecked ? `${r.unchecked} not checked (verifier limit)` : "", r.over_limit ? `${r.over_limit} rows over the 100-row limit skipped` : "",
              r.skipped.length ? `${r.skipped.length} skipped: ${r.skipped.slice(0, 3).join("; ")}` : ""].filter(Boolean).join(" · ") || undefined });
        });
        done();
      } catch (e) { toast.error(errText(e)); }
      return;
    }
    try {
      const { task } = await api.coldAdd(src, text, limit);
      track(task, async (t) => {
        const r = t.result as { added: number; duplicate: number; found: number };
        toast.success(`${r.added} companies added`, { description: `${r.found} found, ${r.duplicate} already in your list` });
        if (auto && r.added) {
          const rows = await api.cold();
          const ids = rows.filter((x) => x.status === "new").slice(0, Math.min(r.added, 10)).map((x) => x.id);
          if (ids.length) track((await api.coldProcess(ids)).task);
        }
      });
      done();
    } catch (e) { toast.error(errText(e)); }
  };

  const tabs = [["theme", "By theme"], ["paste", "Paste a list"], ["inbox", "From my jobs"], ["list", "Employer list"], ["import", "Import contacts"]] as const;
  const readFile = (f?: File) => { if (f) void f.text().then(setText); };
  return (
    <>
      {people ? <div className="fd-sec"><p>People come from the companies you research: founders and engineering leads on their team pages,
        public profiles in search results, and GitHub. Add companies here and they are researched straight away.</p></div> : null}
      <div className="fd-sec">
        <h3>Where from</h3>
        <div className="fd-pills">{tabs.map(([k, l]) => <button key={k} type="button" className={`fd-chipbtn${src === k ? " is-on" : ""}`} onClick={() => setSrc(k)}>{l}</button>)}</div>
        {src === "theme" ? <><Input className="hx-input" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="AI agent startups in Bangalore" />
          <p>Describe the kind of company: industry, stage, city. Hunt searches the web and keeps only real companies named in the results.</p></> : null}
        {src === "paste" ? <><Textarea rows={6} autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder={"One per line: a name, a website, or both\nsarvam.ai\nRazorpay\nTrovex https://trovex.ai"} /></> : null}
        {src === "inbox" ? <p>Every company behind the jobs in your Jobs feed.</p> : null}
        {src === "import" ? <>
          <p>Contacts you found with other tools (Hunter, Apollo, Snov.io, Lusha exports, or a spreadsheet). Columns like name, email, company, website,
            title and email status are recognised; plain lines like <code>Jane Doe, jane@acme.com, Acme</code> work too. Up to 100 rows per import;
            unverified addresses are checked with your Hunter/ZeroBounce keys (10 per import).</p>
          <input type="file" accept=".csv,.tsv,.txt" onChange={(e) => readFile(e.target.files?.[0])} />
          <Textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} placeholder={"name,email,company,title\nJane Doe,jane@acme.com,Acme,CTO"} />
        </> : null}
        {src === "list" ? <><Input className="hx-input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter names, e.g. stripe, notion (empty = any)" />
          <p>2,500+ employers whose job boards Hunt can read.</p></> : null}
      </div>
      {src !== "import" ? <div className="fd-sec">
        <h3>How many</h3>
        <div className="fd-pills">{[10, 25, 50, 100].map((n) => <button key={n} type="button" className={`fd-chipbtn${limit === n ? " is-on" : ""}`} onClick={() => setLimit(n)}>{n}</button>)}</div>
        <label className="hx-check"><input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> Research the first 10 right away (otherwise swipe right on each one)</label>
      </div> : null}
      <button type="button" className="fd-primary" disabled={(src === "theme" || src === "paste" || src === "import") && !text.trim()} onClick={go}>
        {src === "import" ? "Import contacts" : "Find companies"}</button>
    </>
  );
}

function FindJobs({ st, setSt, track, running, done }: {
  st: AppState | null; setSt: (s: AppState) => void; track: Tracker; running: Task[]; done: () => void;
}) {
  const [f, setF] = useState<Filters>({ keywords: "", roles: [], locations: ["Global"], modes: [], hide_locked: true, watch: false, ...(st?.filters ?? {}) });
  const [locations, setLocations] = useState<string[]>([]);
  const [links, setLinks] = useState("");
  const [days, setDays] = useState(14);
  const busy = (k: string) => running.some((t) => t.kind === k);
  useEffect(() => { api.xrayLocations().then(setLocations).catch(() => undefined); }, []);

  const go = async (p: Promise<{ task: string }>, label: string) => {
    try {
      const { task } = await p;
      track(task, (t) => { const r = t.result as { added?: number; hidden?: number }; toast.success(`${label}: ${r?.added ?? 0} new jobs`, { description: r?.hidden ? `${r.hidden} hidden as not eligible` : undefined }); });
      done();
    } catch (e) { toast.error(errText(e)); }
  };

  return (
    <>
      <div className="fd-sec">
        <h3>Your resume</h3>
        {st?.resume_name ? <p>{st.resume_name} · {st.profile?.skills?.length ?? 0} skills read</p> : <p>Add your resume first: matching and emails are built from it.</p>}
        <ResumeInput onDone={setSt} compact />
      </div>
      <div className="fd-sec">
        <h3>What you want</h3>
        <Input className="hx-input" value={f.keywords} onChange={(e) => setF({ ...f, keywords: e.target.value })} placeholder="software engineer, ML, backend" />
        <MultiSelect label="Type" options={ROLES} value={f.roles} anyLabel="Any type" onChange={(roles) => setF({ ...f, roles })} />
        <MultiSelect label="Where" options={locations} value={f.locations} anyLabel="Global" onChange={(l) => setF({ ...f, locations: l })} />
        <MultiSelect label="Mode" options={MODES} value={f.modes ?? []} anyLabel="Any" onChange={(modes) => setF({ ...f, modes })} />
        <label className="hx-check"><input type="checkbox" checked={f.hide_locked} onChange={(e) => setF({ ...f, hide_locked: e.target.checked })} /> Hide roles not open where I live</label>
        <button type="button" className="fd-primary" disabled={busy("xray") || !st?.resume_name} onClick={() => go(api.xray(f), "Search")}>
          {busy("xray") ? "Searching…" : "Search job sites + career pages"}</button>
        <button type="button" className="fd-ghost" disabled={busy("boards") || !st?.resume_name} onClick={() => go(api.boards(f.keywords, f.roles, f.modes ?? [], !!f.watch), "Company boards")}>
          Check 2,500+ company boards</button>
        <label className="hx-check"><input type="checkbox" checked={!!f.watch} onChange={(e) => setF({ ...f, watch: e.target.checked })} /> Keep watching boards every 15 minutes</label>
        {st?.xray_engine === "free" ? <p>Using the free search engine: results arrive over a few minutes. A Tavily key in Settings makes it about a minute.</p> : null}
      </div>
      <div className="fd-sec">
        <h3>Your job-alert emails</h3>
        <p>LinkedIn, Naukri, Indeed and other alert emails in your Gmail, one posting each.</p>
        <div className="hx-row">
          {[7, 14, 30].map((n) => <button key={n} type="button" className={`fd-chipbtn${days === n ? " is-on" : ""}`} onClick={() => setDays(n)}>Last {n} days</button>)}
        </div>
        <button type="button" className="fd-ghost" disabled={busy("alerts")} onClick={() => go(api.alerts(days), "Alert emails")}>Read alert emails</button>
      </div>
      <div className="fd-sec">
        <h3>Paste links</h3>
        <Textarea rows={3} value={links} onChange={(e) => setLinks(e.target.value)} placeholder="Job posting links, one per line" />
        <button type="button" className="fd-ghost" disabled={!links.trim()} onClick={() => go(api.pasteLinks(links), "Links")}>Add links</button>
      </div>
    </>
  );
}

function ActivityPage({ st, refresh, account, setAccount, track }: { st: AppState | null; refresh: () => Promise<void>; account: Account; setAccount: (a: Account) => void; track: Tracker }) {
  const [sub, setSub] = useState<"emails" | "bot" | "apps">("emails");
  return (
    <div className="fd-page">
      <nav className="fd-subnav">
        <button type="button" className={sub === "emails" ? "is-on" : ""} onClick={() => setSub("emails")}>Emails · {st?.sent_today ?? 0}/{st?.cap_today ?? 0} today</button>
        <button type="button" className={sub === "bot" ? "is-on" : ""} onClick={() => setSub("bot")}>Apply bot · {st?.applied_today ?? 0}/{st?.apply_cap ?? 50} today</button>
        <button type="button" className={sub === "apps" ? "is-on" : ""} onClick={() => setSub("apps")}>Applications</button>
      </nav>
      {sub === "emails" ? <OutreachView account={account} track={track} setAccount={setAccount} /> : null}
      {sub === "bot" ? <ApplyingView st={st} refreshState={refresh} /> : null}
      {sub === "apps" ? <DoneView account={account} track={track} /> : null}
    </div>
  );
}
