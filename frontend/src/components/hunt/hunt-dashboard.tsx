import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ArrowDownWideNarrow,
  ArrowUpRight,
  BriefcaseBusiness,
  Building2,
  Check,
  ChevronDown,
  Copy,
  FileText,
  GraduationCap,
  Inbox,
  Users,
  Linkedin,
  LogOut,
  Mail,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Rocket,
  Search,
  Send,
  Settings,
  SlidersHorizontal,
  Sparkles,
  Square,
  Trash2,
  UserRound,
  WandSparkles,
} from "lucide-react";
import { toast } from "sonner";

import {
  api, errText, waitTask,
  type Account, type AppState, type AppliedRow, type Draft, type Hidden, type JobRow, type Me, type SearchReq,
  type SentRow, type Task,
} from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { JobCard, tone, type CardAction } from "@/components/hunt/job-card";
import { MultiSelect } from "@/components/hunt/multi-select";
import { ResumeInput } from "@/components/hunt/resume-input";
import { SettingsView } from "@/components/hunt/settings";
import { PeoplePanel, ReferralsView, XraySection } from "@/components/hunt/xray";
import { Logo } from "@/components/hunt/logo";
import { ThemeToggle } from "@/components/hunt/theme-toggle";

type DashboardTab = "Jobs" | "Drafts" | "Applied" | "Sent" | "Hidden" | "Referrals" | "Settings";
type View = "all" | "short" | "startups" | "big" | "email" | "notapplied" | "open";

const ROLES = ["Internship", "Full-time", "Part-time", "Contract"];
const LOCATIONS = ["India", "US", "Europe", "Global"];
const MODES = ["Remote", "Hybrid", "Onsite"];
const VIEWS: [View, string][] = [["all", "All"], ["short", "Shortlisted"], ["startups", "Startups"], ["big", "Big companies"],
  ["email", "Has email"], ["notapplied", "Not applied"], ["open", "Open to me"]];
const PAGE = 60;
const BATCH = 25;
const TASK_LABEL: Record<string, string> = { search: "Finding jobs", contacts: "Finding contacts", drafts: "Drafting",
  send: "Sending", sync: "Checking replies", autofill: "Auto-fill", xray: "X-ray search", people: "Finding people",
  referrers: "Finding referrers" };
const LINK_ICON: Record<string, ReactNode> = { "LinkedIn Jobs": <Linkedin />, Naukri: <Building2 />,
  Internshala: <GraduationCap />, Indeed: <Search />, Wellfound: <Rocket />, "YC Work at a Startup": <Sparkles /> };

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("") || "?";
}

function fmtDate(iso: string | null) {
  if (!iso) return "";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function csv(rows: (string | number | null)[][]) {
  return rows.map((r) => r.map((c) => `"${String(c ?? "").replaceAll('"', '""')}"`).join(",")).join("\n");
}

function download(name: string, text: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

export function HuntDashboard({ me, account, setAccount, onLogout }: {
  me: Me; account: Account; setAccount: (a: Account) => void; onLogout: () => void;
}) {
  const [activeTab, setActiveTab] = useState<DashboardTab>("Jobs");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [st, setSt] = useState<AppState | null>(null);
  const [jobs, setJobs] = useState<JobRow[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [tasks, setTasks] = useState<Record<string, Task>>({});
  const [busy, setBusy] = useState<Record<string, CardAction>>({});
  const [sort, setSort] = useState("Match");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<View>("all");
  const [showViews, setShowViews] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const [panel, setPanel] = useState<{ key: string; tab: "people" | "referrers" } | null>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);
  const tracked = useRef(new Set<string>());

  const [filters, setFilters] = useState<SearchReq>({ roles: [], locations: [], modes: [], keywords: "", hide_locked: true });
  const filtersLoaded = useRef(false);

  const refreshState = useCallback(async () => {
    try { setSt(await api.state()); } catch {  }
  }, []);
  const loadJobs = useCallback(async () => { try { setJobs(await api.jobs()); } catch (e) { toast.error(errText(e)); } }, []);
  const loadDrafts = useCallback(async () => { try { setDrafts(await api.drafts()); } catch (e) { toast.error(errText(e)); } }, []);

  const track = useCallback((tid: string, onDone?: (t: Task) => void) => {
    if (tracked.current.has(tid)) return;
    tracked.current.add(tid);
    waitTask(tid, (t) => setTasks((m) => ({ ...m, [tid]: t })))
      .then((t) => onDone?.(t))
      .catch((e) => toast.error(errText(e)))
      .finally(() => {
        setTasks((m) => { const n = { ...m }; delete n[tid]; return n; });
        void refreshState();
      });
  }, [refreshState]);

  const afterTask = useCallback((kind: string) => (t: Task) => {
    const r = t.result as Record<string, unknown> | number | null;
    if (kind === "search") { void loadJobs(); setLimit(PAGE); toast.success(`${r} jobs found`); }
    if (kind === "contacts") {
      void loadJobs();
      const x = r as { found: number; checked: number; reasons: Record<string, string> };
      if (x.found) toast.success(`Found ${x.found} published email${x.found > 1 ? "s" : ""} (${x.checked} checked)`);
      else toast.message("No published email found", { description: Object.values(x.reasons)[0] });
    }
    if (kind === "drafts") {
      void loadDrafts(); void loadJobs();
      const x = r as { drafted: number; failed: number };
      toast.success(`${x.drafted} drafted${x.failed ? `, ${x.failed} failed (see Drafts)` : ""}`);
    }
    if (kind === "send") { void loadDrafts(); toast.message("Sending finished. See the Sent tab."); }
    if (kind === "sync") toast.success("Replies, bounces and unsubscribes updated");
    if (kind === "xray") { void loadJobs(); const x = r as { added: number }; toast.success(`X-ray added ${x.added} new job${x.added === 1 ? "" : "s"}`); }
    if (kind === "autofill") {
      const x = r as { filled: string[]; left: string[] };
      toast.message(`Auto-fill: ${x.filled.length} fields filled`, { description: x.left.length ? `Left for you: ${x.left.slice(0, 6).join("; ")}` : undefined });
    }
  }, [loadJobs, loadDrafts]);

  useEffect(() => {
    void refreshState(); void loadJobs(); void loadDrafts();
    const id = setInterval(refreshState, 5000);
    return () => clearInterval(id);
  }, [refreshState, loadJobs, loadDrafts]);

  useEffect(() => {
    if (!st) return;
    for (const t of st.tasks) track(t.id, afterTask(t.kind));
    if (!filtersLoaded.current) {
      filtersLoaded.current = true;
      setFilters((f) => ({ ...f, ...st.filters }));
    }
  }, [st, track, afterTask]);

  useEffect(() => {
    const handleShortcut = (event: KeyboardEvent) => {
      const target = event.target;
      const isEditing = target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if (event.key === "/" && !isEditing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        setActiveTab("Jobs");
        setTimeout(() => searchInputRef.current?.focus(), 0);
      }
      if (event.key === "Escape" && document.activeElement === searchInputRef.current) searchInputRef.current?.blur();
    };
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

  const running = Object.values(tasks);
  const searching = running.some((t) => t.kind === "search");
  const sending = running.find((t) => t.kind === "send");

  const visibleJobs = useMemo(() => {
    const q = search.trim().toLowerCase();
    const pass = (j: JobRow) => view === "all" || (view === "short" && j.shortlisted) || (view === "startups" && !j.big)
      || (view === "big" && j.big) || (view === "email" && !!j.email) || (view === "notapplied" && !j.applied)
      || (view === "open" && !j.eligibility.startsWith("Locked"));
    const list = jobs.filter((j) => pass(j) && (!q || `${j.title} ${j.company} ${j.location} ${j.mode} ${j.source}`.toLowerCase().includes(q)));
    if (sort === "Newest") return [...list].sort((a, b) => b.posted.localeCompare(a.posted));
    if (sort === "Company") return [...list].sort((a, b) => a.company.localeCompare(b.company));
    return [...list].sort((a, b) => b.score - a.score);
  }, [jobs, search, sort, view]);

  const patchJobs = (keys: string[], patch: Partial<JobRow>) =>
    setJobs((js) => js.map((j) => (keys.includes(j.key) ? { ...j, ...patch } : j)));

  const setCardBusy = (key: string, a: CardAction | null) =>
    setBusy((b) => { const n = { ...b }; if (a) n[key] = a; else delete n[key]; return n; });

  const handleJobAction = async (job: JobRow, action: CardAction) => {
    try {
      if (action === "shortlist") {
        await api.shortlist([job.key], !job.shortlisted);
        patchJobs([job.key], { shortlisted: !job.shortlisted });
      } else if (action === "contact") {
        setCardBusy(job.key, "contact");
        const { task } = await api.findContacts([job.company]);
        track(task, (t) => { afterTask("contacts")(t); setCardBusy(job.key, null); });
      } else if (action === "draft") {
        setCardBusy(job.key, "draft");
        const { task } = await api.draftJobs([job.key]);
        track(task, (t) => { afterTask("drafts")(t); setCardBusy(job.key, null); });
      } else if (action === "apply") {
        if (me.autofill && job.ats) {
          setCardBusy(job.key, "apply");
          const { task } = await api.autofill(job.key);
          toast.message("Opening a browser window", { description: "Check every field and click Submit yourself. Hunt never submits." });
          track(task, (t) => { afterTask("autofill")(t); setCardBusy(job.key, null); });
        } else {
          window.open(job.url, "_blank", "noopener");
        }
      } else if (action === "applied") {
        await api.applied([job.key]);
        patchJobs([job.key], { applied: true });
        void refreshState();
      } else if (action === "people" || action === "referrers") {
        setPanel({ key: job.key, tab: action });
      } else if (action === "hide") {
        await api.hide([job.key]);
        setJobs((js) => js.filter((j) => j.key !== job.key));
        void refreshState();
        toast.message(`Hid ${job.title}`, { description: "Find it in the Hidden tab." });
      }
    } catch (e) {
      setCardBusy(job.key, null);
      toast.error(errText(e));
    }
  };

  const shortlisted = jobs.filter((j) => j.shortlisted);
  const bulk = async (what: "contacts" | "draft" | "applied" | "clear") => {
    const keys = shortlisted.map((j) => j.key);
    try {
      if (what === "contacts") {
        const cos = [...new Set(shortlisted.filter((j) => !j.email).map((j) => j.company))];
        if (!cos.length) return toast.message("Every shortlisted company already has an email");
        const { task } = await api.findContacts(cos);
        track(task, afterTask("contacts"));
      } else if (what === "draft") {
        const { task } = await api.draftJobs(keys.slice(0, BATCH));
        track(task, afterTask("drafts"));
        if (keys.length > BATCH) toast.message(`Drafting the first ${BATCH}. Run again for the rest.`);
      } else if (what === "applied") {
        const r = await api.applied(keys);
        patchJobs(keys, { applied: true });
        toast.success(`${r.marked} marked as applied`);
        void refreshState();
      } else {
        await api.shortlist(keys, false);
        patchJobs(keys, { shortlisted: false });
      }
    } catch (e) { toast.error(errText(e)); }
  };

  const runXray = async () => {
    try {
      const { task } = await api.xrayJobs(filters);
      track(task, afterTask("xray"));
    } catch (e) { toast.error(errText(e)); }
  };

  const findJobs = async () => {
    try {
      const { task } = await api.search(filters);
      track(task, afterTask("search"));
      void refreshState();
    } catch (e) { toast.error(errText(e)); }
  };

  const toggleSidebar = () => {
    if (window.matchMedia("(max-width: 760px)").matches) { setMobileSidebarOpen((open) => !open); return; }
    setSidebarOpen((open) => !open);
  };

  const name = account.profile.name || account.email;
  const firstName = (account.profile.name || "").split(" ")[0];
  const capPct = st && st.cap_today ? Math.min(100, Math.round((100 * st.sent_today) / st.cap_today)) : 0;
  const tabs: { name: DashboardTab; count: number; icon: typeof BriefcaseBusiness }[] = [
    { name: "Jobs", count: jobs.length, icon: BriefcaseBusiness },
    { name: "Drafts", count: drafts.filter((d) => !d.queued).length, icon: FileText },
    { name: "Applied", count: st?.applied ?? 0, icon: Check },
    { name: "Sent", count: st?.sent ?? 0, icon: Send },
    { name: "Hidden", count: st?.hidden ?? 0, icon: Inbox },
    { name: "Referrals", count: st?.referrals ?? 0, icon: Users },
  ];

  return (
    <div className={`hunt-app${sidebarOpen ? "" : " hunt-app--collapsed"}${mobileSidebarOpen ? " hunt-app--mobile-open" : ""}`}>
      <header className="hunt-topbar">
        <div className="hunt-topbar__brand-group">
          <Button type="button" variant="ghost" size="icon" className="hunt-sidebar-toggle" aria-label="Toggle sidebar" title="Toggle sidebar" onClick={toggleSidebar}>
            {sidebarOpen ? <PanelLeftClose /> : <PanelLeftOpen />}
          </Button>
          <div className="hunt-brand-mark"><Logo size={17} /></div>
          <span className="hunt-brand-name">Hunt</span>
          <span className="hunt-brand-divider" />
          <span className="hunt-brand-context">Job search</span>
        </div>
        <div className="hunt-topbar__right">
        <ThemeToggle />
        <div className="hunt-daily-summary" aria-label={`Today: ${st?.sent_today ?? 0} of ${st?.cap_today ?? 0} sent, ${st?.applied_today ?? 0} applied`}>
          <div className="hunt-daily-summary__line">
            <span className="hunt-today-label">Today:</span>
            <strong>{st?.sent_today ?? 0} / {st?.cap_today ?? 0} sent</strong>
            <span className="hunt-summary-dot">·</span>
            <span>{st?.applied_today ?? 0} applied</span>
          </div>
          <div className="hunt-daily-progress" role="progressbar" aria-label="Daily sending cap" aria-valuenow={capPct} aria-valuemin={0} aria-valuemax={100}>
            <span style={{ width: `${capPct}%` }} />
          </div>
        </div>
        </div>
      </header>

      <div className="hunt-workspace">
        {sidebarOpen || mobileSidebarOpen ? (
          <Sidebar st={st} setSt={setSt} filters={filters} setFilters={setFilters} onFindJobs={findJobs} searching={searching}
            onXray={runXray} xraying={running.some((t) => t.kind === "xray")}
            searchTask={running.find((t) => t.kind === "search")} name={name} email={account.email}
            onSettings={() => setActiveTab("Settings")} onLogout={onLogout} />
        ) : null}
        <main className="hunt-main">
          <nav className="hunt-tabs" aria-label="Dashboard sections">
            {tabs.map(({ name: tab, count, icon: Icon }) => (
              <Button key={tab} type="button" variant="ghost" className={`hunt-tab${activeTab === tab ? " is-active" : ""}`}
                aria-current={activeTab === tab ? "page" : undefined} onClick={() => setActiveTab(tab)}>
                <Icon size={15} /><span>{tab}</span><span className="hunt-tab__count">{count}</span>
              </Button>
            ))}
          </nav>

          {running.length ? (
            <div className="hx-tasks" aria-live="polite">
              {running.map((t) => (
                <div className="hx-task" key={t.id}>
                  <span className="hx-task__label">{TASK_LABEL[t.kind] ?? t.kind}</span>
                  <span className="hx-task__bar"><span style={{ width: `${Math.max(3, t.progress * 100)}%` }} /></span>
                  <span className="hx-task__msg">{t.message}</span>
                </div>
              ))}
            </div>
          ) : null}

          {activeTab === "Jobs" ? (
            <section className="hunt-view" aria-label="Job matches">
              <div className="hunt-view-heading">
                <div>
                  <p className="hunt-eyebrow">DISCOVER</p>
                  <h1>{greeting()}{firstName ? `, ${firstName}` : ""}<span>.</span></h1>
                  <p className="hunt-view-subtitle">
                    {st?.status.total ? `${st.status.total} · fetched in ${st.fetch_secs}s` : "Pick your filters and click Find jobs."}
                  </p>
                </div>
                <div className="hunt-heading-stats">
                  <div className="hunt-stat"><span className="hunt-stat__value">{jobs.length}</span><span className="hunt-stat__label">matches</span></div>
                  <span className="hunt-stat-divider" />
                  <div className="hunt-stat"><span className="hunt-stat__value">{jobs.filter((j) => j.email).length}</span><span className="hunt-stat__label">with email</span></div>
                  <span className="hunt-stat-divider" />
                  <div className="hunt-stat"><span className="hunt-stat__value">{shortlisted.length}</span><span className="hunt-stat__label">shortlisted</span></div>
                </div>
              </div>
              <div className="hunt-results-toolbar">
                <div className="hunt-results-count"><strong>{visibleJobs.length}</strong> roles {view === "all" ? "matched" : `· ${VIEWS.find((v) => v[0] === view)?.[1]}`}</div>
                <div className="hunt-results-controls">
                  <label className="hunt-search-field">
                    <Search size={15} />
                    <Input ref={searchInputRef} value={search} onChange={(e) => { setSearch(e.target.value); setLimit(PAGE); }} placeholder="Search these results" aria-label="Search these results" />
                    <kbd>/</kbd>
                  </label>
                  <label className="hunt-sort-field">
                    <ArrowDownWideNarrow size={14} />
                    <span className="hunt-sort-caption">Sort</span>
                    <select aria-label="Sort jobs" value={sort} onChange={(e) => setSort(e.target.value)}>
                      <option>Match</option><option>Newest</option><option>Company</option>
                    </select>
                    <ChevronDown size={13} />
                  </label>
                  <Button type="button" variant="outline" size="icon" className={`hunt-filter-button${showViews || view !== "all" ? " is-on" : ""}`}
                    title="Views" aria-label="Views" aria-expanded={showViews} onClick={() => setShowViews((v) => !v)}>
                    <SlidersHorizontal />
                  </Button>
                </div>
              </div>
              {showViews ? (
                <div className="hx-views" role="group" aria-label="Views">
                  {VIEWS.map(([v, label]) => (
                    <button key={v} type="button" className={`hx-chip${view === v ? " is-on" : ""}`} onClick={() => { setView(v); setLimit(PAGE); }}>{label}</button>
                  ))}
                </div>
              ) : null}
              {view === "short" && shortlisted.length ? (
                <div className="hx-bulk">
                  <span><strong>{shortlisted.length}</strong> shortlisted</span>
                  <Button type="button" size="sm" variant="outline" onClick={() => bulk("contacts")}>Find contacts</Button>
                  <Button type="button" size="sm" className="hunt-primary-button" onClick={() => bulk("draft")}>Draft {Math.min(BATCH, shortlisted.length)}</Button>
                  <Button type="button" size="sm" variant="outline" onClick={() => bulk("applied")}>Mark all applied</Button>
                  <Button type="button" size="sm" variant="ghost" onClick={() => bulk("clear")}>Clear shortlist</Button>
                </div>
              ) : null}
              {visibleJobs.length > 0 ? (
                <>
                  <div className="hunt-job-grid">
                    {visibleJobs.slice(0, limit).map((job) => (
                      <JobCard key={job.key} job={job} autofill={me.autofill} busy={busy[job.key] ?? null} onAction={handleJobAction} />
                    ))}
                  </div>
                  {visibleJobs.length > limit ? (
                    <div className="hx-more"><Button type="button" variant="outline" size="sm" onClick={() => setLimit(limit + PAGE)}>
                      Show {Math.min(PAGE, visibleJobs.length - limit)} more ({visibleJobs.length - limit} left)
                    </Button></div>
                  ) : null}
                </>
              ) : (
                <div className="hunt-empty-state">
                  <div className="hunt-empty-state__icon"><Search size={19} /></div>
                  {jobs.length === 0 ? (
                    <>
                      <h2>{searching ? "Searching every source…" : "No jobs yet"}</h2>
                      <p>{st?.resume_name ? "Choose filters in the sidebar and click Find jobs." : "Upload your resume in the sidebar first."}</p>
                    </>
                  ) : (
                    <>
                      <h2>No matching roles</h2>
                      <p>Try a different title, company, location, or view.</p>
                      <Button type="button" variant="outline" size="sm" onClick={() => { setSearch(""); setView("all"); }}>Clear search</Button>
                    </>
                  )}
                </div>
              )}
            </section>
          ) : null}

          {activeTab === "Drafts" ? (
            <DraftsView drafts={drafts} setDrafts={setDrafts} account={account} sending={sending} track={track}
              afterTask={afterTask} onSettings={() => setActiveTab("Settings")} />
          ) : null}

          {activeTab === "Applied" || activeTab === "Sent" ? <HistoryView tab={activeTab} track={track} afterTask={afterTask} /> : null}

          {activeTab === "Hidden" ? <HiddenView onChange={() => { void loadJobs(); void refreshState(); }} /> : null}

          {activeTab === "Referrals" ? <ReferralsView /> : null}

          {activeTab === "Settings" ? (
            <SettingsView me={me} account={account} setAccount={setAccount} onDeleted={onLogout} />
          ) : null}
        </main>
      </div>
      {panel ? <PeoplePanel jobKey={panel.key} tab={panel.tab} onClose={() => { setPanel(null); void refreshState(); }} track={track} afterTask={afterTask} /> : null}
    </div>
  );
}

function Sidebar({ st, setSt, filters, setFilters, onFindJobs, searching, searchTask, name, email, onSettings, onLogout, onXray, xraying }: {
  st: AppState | null; setSt: (s: AppState) => void; filters: SearchReq; setFilters: (f: SearchReq) => void;
  onXray: () => void; xraying: boolean;
  onFindJobs: () => void; searching: boolean; searchTask?: Task; name: string; email: string;
  onSettings: () => void; onLogout: () => void;
}) {
  const [links, setLinks] = useState<Record<string, string>>({});
  useEffect(() => {
    const id = setTimeout(() => { api.links(filters).then(setLinks).catch(() => undefined); }, 400);
    return () => clearTimeout(id);
  }, [filters]);
  const prof = st?.profile;

  return (
    <aside className="hunt-sidebar" aria-label="Search preferences">
      <div className="hunt-sidebar__scroll">
        <section className="hunt-sidebar-section hunt-resume-section">
          <div className="hunt-sidebar-heading"><span>YOUR RESUME</span></div>
          {st?.resume_name ? (
            <div className="hunt-resume-file">
              <div className="hunt-resume-file__icon"><FileText size={17} /></div>
              <div className="hunt-resume-file__copy"><strong>{st.resume_name}</strong><span>{prof?.skills?.length ?? 0} skills read</span></div>
              <span className="hunt-resume-check"><Check size={12} /></span>
            </div>
          ) : <p className="hx-help">No resume yet.</p>}
          {prof ? (
            <div className="hunt-resume-chips">
              {prof.name ? <span><UserRound size={11} /> {prof.name}</span> : null}
              {prof.degree ? <span><GraduationCap size={12} /> {prof.degree}</span> : null}
              {prof.grad_year ? <span>Class of {prof.grad_year}</span> : null}
            </div>
          ) : null}
          {st?.profile_note ? <p className="hx-result is-bad hx-small">{st.profile_note}</p> : null}
          <ResumeInput onDone={setSt} compact />
        </section>

        <section className="hunt-sidebar-section hunt-preferences-section">
          <div className="hunt-sidebar-heading"><span>SEARCH PREFERENCES</span><SlidersHorizontal size={13} /></div>
          <MultiSelect label="Role" options={ROLES} value={filters.roles} anyLabel="Any role" onChange={(roles) => setFilters({ ...filters, roles })} />
          <MultiSelect label="Location" options={LOCATIONS} value={filters.locations} anyLabel="Anywhere" onChange={(locations) => setFilters({ ...filters, locations })} />
          <MultiSelect label="Mode" options={MODES} value={filters.modes} anyLabel="Any mode" onChange={(modes) => setFilters({ ...filters, modes })} />
          <label className="hunt-keyword-label" htmlFor="hunt-keywords">Keywords</label>
          <Input id="hunt-keywords" className="hunt-keyword-input" value={filters.keywords} placeholder="e.g. machine learning, python"
            onChange={(e) => setFilters({ ...filters, keywords: e.target.value })} aria-label="Keywords"
            onKeyDown={(e) => { if (e.key === "Enter" && !searching) onFindJobs(); }} />
          <label className="hx-check">
            <input type="checkbox" checked={filters.hide_locked} onChange={(e) => setFilters({ ...filters, hide_locked: e.target.checked })} />
            Hide US/EU-only roles
          </label>
          <Button type="button" variant="default" className="hunt-find-button hunt-primary-button" disabled={searching || !st?.resume_name} onClick={onFindJobs}>
            <Search size={16} /> {searching ? `Searching… ${Math.round((searchTask?.progress ?? 0) * 100)}%` : "Find jobs"} <ArrowUpRight size={14} />
          </Button>
          {searching ? <p className="hx-help hx-small">{searchTask?.message} · keeps running if you close this tab</p> : null}
        </section>

        <XraySection filters={filters} onRun={onXray} running={xraying} />

        <section className="hunt-sidebar-section hunt-platforms-section">
          <div className="hunt-sidebar-heading"><span>QUICK LINKS</span><span className="hunt-live-dot" title="Searches with your filters" /></div>
          <div className="hunt-platform-links">
            {Object.entries(links).map(([label, href]) => (
              <PlatformLink key={label} href={href} label={label}>{LINK_ICON[label] ?? <ArrowUpRight />}</PlatformLink>
            ))}
          </div>
        </section>
      </div>
      <div className="hunt-sidebar-bottom">
        <div className="hunt-avatar-user">{initials(name)}</div>
        <div className="hunt-sidebar-user"><strong>{name}</strong><span>{email}</span></div>
        <Button type="button" variant="ghost" size="icon" aria-label="Settings" title="Settings" onClick={onSettings}><Settings /></Button>
        <Button type="button" variant="ghost" size="icon" aria-label="Sign out" title="Sign out" onClick={onLogout}><LogOut /></Button>
      </div>
    </aside>
  );
}

function PlatformLink({ href, label, children }: { href: string; label: string; children: ReactNode }) {
  return <a className="hunt-platform-link" href={href} target="_blank" rel="noreferrer" aria-label={label} title={label}>{children}</a>;
}

function draftStatus(d: Draft): [string, boolean] {
  if (d.error) return ["Error", false];
  if (d.queued) return ["Queued", true];
  if (d.approve) return ["Approved", true];
  if (d.issues?.length) return ["Needs review", false];
  return ["Ready", true];
}

function DraftsView({ drafts, setDrafts, account, sending, track, afterTask, onSettings }: {
  drafts: Draft[]; setDrafts: (f: (d: Draft[]) => Draft[]) => void; account: Account; sending?: Task;
  track: (tid: string, onDone?: (t: Task) => void) => void; afterTask: (k: string) => (t: Task) => void; onSettings: () => void;
}) {
  const [selectedId, setSelectedId] = useState<string>("");
  const [draftSearch, setDraftSearch] = useState("");
  const [edit, setEdit] = useState<{ to: string; subject: string; body: string }>({ to: "", subject: "", body: "" });
  const [log, setLog] = useState<{ log: string; errors: string[] }>({ log: "", errors: [] });

  const filtered = drafts.filter((d) => `${d.job.company} ${d.job.title}`.toLowerCase().includes(draftSearch.toLowerCase()));
  const selected = drafts.find((d) => d.id === selectedId) ?? filtered[0];
  const approved = drafts.filter((d) => d.kind === "email" && d.approve && !d.queued && !d.error && !d.guessed);

  useEffect(() => {
    if (selected) setEdit({ to: selected.to ?? "", subject: selected.subject ?? "", body: selected.body ?? "" });
  }, [selected?.id, selected?.body, selected?.subject, selected?.to]);

  useEffect(() => {
    const load = () => api.sendlog().then(setLog).catch(() => undefined);
    void load();
    if (!sending) return;
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [sending]);

  const replace = (d: Draft) => setDrafts((ds) => ds.map((x) => (x.id === d.id ? d : x)));
  const save = async (field: "to" | "subject" | "body") => {
    if (!selected || (selected[field] ?? "") === edit[field]) return;
    try { replace(await api.editDraft(selected.id, { [field]: edit[field] })); }
    catch (e) { toast.error(errText(e)); setEdit((x) => ({ ...x, [field]: selected[field] ?? "" })); }
  };
  const act = async (what: "delete" | "regenerate" | "approve" | "send" | "copy") => {
    if (!selected) return;
    try {
      if (what === "delete") { await api.deleteDraft(selected.id); setDrafts((ds) => ds.filter((x) => x.id !== selected.id)); }
      if (what === "regenerate") { const { task } = await api.regenerate(selected.id); track(task, afterTask("drafts")); }
      if (what === "approve") replace(await api.editDraft(selected.id, { approve: !selected.approve }));
      if (what === "send") {
        if (selected.guessed && !window.confirm(`${selected.to} is a GUESSED address (UNVERIFIED). It may bounce or reach the wrong person. Send anyway?`)) return;
        const r = await api.send([selected.id], !!selected.guessed); track(r.task, afterTask("send")); toast.success(`${r.queued} queued for sending`); setDrafts((ds) => ds.map((x) => (x.id === selected.id ? { ...x, queued: true } : x))); }
      if (what === "copy") { await navigator.clipboard.writeText(edit.body); toast.success("Message copied"); }
    } catch (e) { toast.error(errText(e)); }
  };
  const sendAll = async () => {
    try {
      const r = await api.send();
      track(r.task, afterTask("send"));
      setDrafts((ds) => ds.map((x) => (approved.some((a) => a.id === x.id) ? { ...x, queued: true } : x)));
      toast.success(`${r.queued} queued`, { description: r.skipped.length ? `Skipped: ${r.skipped.join("; ")}` : undefined });
    } catch (e) { toast.error(errText(e)); }
  };
  const approveAllClean = async () => {
    const clean = drafts.filter((d) => d.kind === "email" && !d.error && !d.issues?.length && !d.approve && !d.queued);
    for (const d of clean) { try { replace(await api.editDraft(d.id, { approve: true })); } catch (e) { toast.error(errText(e)); } }
    toast.success(`${clean.length} approved`);
  };

  const wordCount = edit.body.trim().split(/\s+/).filter(Boolean).length;
  const [status, good] = selected ? draftStatus(selected) : ["", true];
  const locked = !!selected?.queued;

  return (
    <section className="hunt-view hunt-drafts-view" aria-label="Email drafts">
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">OUTREACH</p>
          <h1>Drafts<span>.</span></h1>
          <p className="hunt-view-subtitle">Review every note before it leaves your outbox. Each draft quotes the job post and your resume.</p>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={approveAllClean}><Check /> Approve all clean</Button>
      </div>
      {drafts.length === 0 ? (
        <div className="hunt-empty-state hx-mt">
          <div className="hunt-empty-state__icon"><FileText size={19} /></div>
          <h2>No drafts yet</h2>
          <p>Click Draft on a job card, or shortlist jobs and draft them together.</p>
        </div>
      ) : (
        <div className="hunt-drafts-layout">
          <aside className="hunt-draft-list" aria-label="Draft list">
            <label className="hunt-draft-search">
              <Search size={14} />
              <Input value={draftSearch} onChange={(e) => setDraftSearch(e.target.value)} placeholder="Find a draft" aria-label="Find a draft" />
            </label>
            <div className="hunt-draft-list__items">
              {filtered.map((d) => {
                const [s, ok] = draftStatus(d);
                return (
                  <button key={d.id} type="button" className={`hunt-draft-row${d.id === selected?.id ? " is-selected" : ""}`} onClick={() => setSelectedId(d.id)}>
                    <span className={`hunt-draft-avatar hunt-draft-avatar--${tone(d.job.company)}`}>{d.job.company.charAt(0).toUpperCase()}</span>
                    <span className="hunt-draft-row__copy">
                      <span className="hunt-draft-row__company">{d.job.company}</span>
                      <span className="hunt-draft-row__role">{d.kind === "referral" ? "Referral · " : ""}{d.job.title}</span>
                      <span className={`hunt-draft-status${ok ? " is-ready" : ""}`}>{s}</span>
                    </span>
                  </button>
                );
              })}
              {filtered.length === 0 ? <p className="hunt-list-empty">No drafts found.</p> : null}
            </div>
            <div className="hunt-draft-list__footer"><span>{filtered.length} of {drafts.length} drafts</span></div>
          </aside>

          {selected ? (
            <div className="hunt-draft-editor">
              <div className="hunt-draft-editor__top">
                <div className="hunt-draft-editor__recipient">
                  <span className={`hunt-draft-avatar hunt-draft-avatar--${tone(selected.job.company)}`}>{selected.job.company.charAt(0).toUpperCase()}</span>
                  <div><h2>{selected.job.company}</h2><p>{selected.job.title}{selected.model ? ` · written by ${selected.model}` : ""}</p></div>
                </div>
                <span className="hx-row">{selected.guessed ? <span className="hx-unverified" title="Guessed from a name pattern. Sending asks you to confirm.">UNVERIFIED ADDRESS</span> : null}
                <span className={`hunt-editor-status${good ? "" : " hx-warn"}`}><span /> {status}</span></span>
              </div>
              {selected.error ? (
                <p className="hx-result is-bad hx-block">{selected.error}</p>
              ) : (
                <div className="hunt-draft-fields">
                  {selected.kind === "email" ? (
                    <>
                      <label className="hunt-editor-field"><span>To</span><Input value={edit.to} disabled={locked} onChange={(e) => setEdit({ ...edit, to: e.target.value })} onBlur={() => save("to")} aria-label="Draft recipient" /></label>
                      <label className="hunt-editor-field"><span>Subject</span><Input value={edit.subject} disabled={locked} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} onBlur={() => save("subject")} aria-label="Draft subject" /></label>
                    </>
                  ) : null}
                  <label className="hunt-editor-field hunt-editor-field--body"><span>Message</span><Textarea value={edit.body} disabled={locked} onChange={(e) => setEdit({ ...edit, body: e.target.value })} onBlur={() => save("body")} aria-label="Draft message" /></label>
                </div>
              )}
              {selected.issues?.length ? (
                <ul className="hx-issues">{selected.issues.map((i) => <li key={i}>{i}</li>)}</ul>
              ) : null}
              {selected.evidence?.length ? (
                <div className="hx-evidence">
                  {selected.evidence.map(([k, v]) => <p key={k}><span>{k}</span>“{v}”</p>)}
                </div>
              ) : null}
              <div className="hunt-draft-sources">
                <div className="hunt-draft-sources__title"><span>Sources</span></div>
                <a href={selected.job.url} target="_blank" rel="noreferrer">Job post <ArrowUpRight size={12} /></a>
                {selected.to_source?.startsWith("http") ? <a href={selected.to_source} target="_blank" rel="noreferrer">Where the email was published <ArrowUpRight size={12} /></a> : null}
                {selected.to_source && !selected.to_source.startsWith("http") ? <span className="hx-src">Email from {selected.to_source}</span> : null}
                {Object.entries(selected.links ?? {}).map(([k, v]) => <a key={k} href={v} target="_blank" rel="noreferrer"><Linkedin size={11} /> {k} <ArrowUpRight size={12} /></a>)}
              </div>
              <div className="hunt-draft-editor__footer">
                <span>{wordCount} words{selected.created ? <> <span aria-hidden="true">·</span> {fmtDate(selected.created)}</> : null}</span>
                <div className="hunt-draft-actions">
                  <Button type="button" variant="ghost" size="sm" className="hunt-delete-button" onClick={() => act("delete")}><Trash2 /> Delete</Button>
                  {!locked ? <Button type="button" variant="outline" size="sm" onClick={() => act("regenerate")}><RefreshCw /> Regenerate</Button> : null}
                  {selected.kind === "referral" && !selected.error ? (
                    <Button type="button" variant="default" size="sm" className="hunt-primary-button" onClick={() => act("copy")}><Copy /> Copy message</Button>
                  ) : null}
                  {selected.kind === "email" && !selected.error && !locked ? (
                    <>
                      <Button type="button" variant="outline" size="sm" onClick={() => act("approve")}><Check /> {selected.approve ? "Unapprove" : "Approve"}</Button>
                      <Button type="button" variant="default" size="sm" className="hunt-primary-button" disabled={!account.test_ok || !edit.to}
                        title={account.test_ok ? "Queue and send now (daily cap and delays apply)" : "Send a test email in Settings first"} onClick={() => act("send")}><Send /> Send</Button>
                    </>
                  ) : null}
                </div>
              </div>
            </div>
          ) : null}
        </div>
      )}
      <div className="hunt-send-all-bar">
        <div>
          <span className="hunt-send-all-icon"><WandSparkles size={16} /></span>
          <span>
            {sending ? <><strong>Sending</strong><small>{sending.message} · keeps going if you close this tab</small></>
              : account.test_ok ? <><strong>{approved.length ? "Ready when you are" : "Nothing approved yet"}</strong><small>{approved.length} draft{approved.length === 1 ? "" : "s"} approved for sending · daily cap and 90-300 s gaps apply</small></>
                : <><strong>Sending is locked</strong><small>Send a test email to yourself first.</small></>}
            {log.errors.length ? <small className="hx-bad-text">{log.errors[log.errors.length - 1]}</small> : null}
          </span>
        </div>
        {sending ? (
          <Button type="button" variant="outline" onClick={() => api.stopSend().then(() => toast.message("Stopping after the current email"))}><Square /> Stop sending</Button>
        ) : account.test_ok ? (
          <Button type="button" variant="default" className="hunt-primary-button" disabled={!approved.length} onClick={sendAll}><Send /> Send all approved <span className="hunt-button-count">{approved.length}</span></Button>
        ) : (
          <Button type="button" variant="outline" onClick={onSettings}><Mail /> Open Settings</Button>
        )}
      </div>
    </section>
  );
}

function sentStatus(r: SentRow) {
  if (r.bounced) return "Bounced";
  if (r.replied) return "Replied";
  if (r.status === "approved") return "Queued";
  if (r.status === "failed") return "Failed";
  return "Sent";
}

function HistoryView({ tab, track, afterTask }: {
  tab: "Applied" | "Sent"; track: (tid: string, onDone?: (t: Task) => void) => void; afterTask: (k: string) => (t: Task) => void;
}) {
  const [data, setData] = useState<{ sent: SentRow[]; applied: AppliedRow[] } | null>(null);
  const load = useCallback(() => api.history().then(setData).catch((e) => toast.error(errText(e))), []);
  useEffect(() => { void load(); }, [load, tab]);

  const rows = tab === "Applied"
    ? (data?.applied ?? []).map((r) => ({ company: r.company, role: r.title, url: r.url, date: r.applied_at, status: r.replied ? "Replied" : "Applied", extra: "" }))
    : (data?.sent ?? []).map((r) => ({ company: r.company, role: r.title ?? r.subject, url: r.url ?? "", date: r.sent_at ?? r.created_at, status: sentStatus(r), extra: r.email }));
  const replies = rows.filter((r) => r.status === "Replied").length;

  const exportCsv = () => download(`hunt-${tab.toLowerCase()}.csv`, csv([
    ["company", "role", tab === "Sent" ? "email" : "", "status", "date", "url"],
    ...rows.map((r) => [r.company, r.role, r.extra, r.status, r.date, r.url]),
  ]));
  const sync = async () => {
    try { const { task } = await api.sync(); track(task, (t) => { afterTask("sync")(t); void load(); }); }
    catch (e) { toast.error(errText(e)); }
  };

  return (
    <section className="hunt-view" aria-label={`${tab} history`}>
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">YOUR PIPELINE</p>
          <h1>{tab}<span>.</span></h1>
          <p className="hunt-view-subtitle">{tab === "Sent" ? "Every email sent from your Gmail, with replies and bounces." : "Every job you marked as applied."}</p>
        </div>
        <div className="hx-row">
          {tab === "Sent" ? <Button type="button" variant="outline" size="sm" onClick={sync}><RefreshCw /> Check replies</Button> : null}
          <Button type="button" variant="outline" size="sm" disabled={!rows.length} onClick={exportCsv}><ArrowUpRight /> Export CSV</Button>
        </div>
      </div>
      <div className="hunt-history-summary">
        <div><span className="hunt-history-summary__icon"><Mail size={15} /></span><strong>{rows.length}</strong><span>{tab === "Applied" ? "applications" : "messages"}</span></div>
        <div className="hunt-history-summary__secondary"><span className="hunt-status-dot hunt-status-dot--green" />{replies} {replies === 1 ? "reply" : "replies"}</div>
      </div>
      {rows.length ? (
        <div className="hunt-table-wrap">
          <table className="hunt-history-table">
            <thead><tr><th>COMPANY & ROLE</th><th>STATUS</th><th>DATE</th><th aria-label="Open link" /></tr></thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={`${row.company}-${row.date}-${i}`}>
                  <td><a className="hunt-company-link" href={row.url || undefined} target="_blank" rel="noreferrer"><span className="hunt-company-mini">{row.company.charAt(0)}</span><span><strong>{row.company}</strong><small>{row.role}{row.extra ? ` · ${row.extra}` : ""}</small></span></a></td>
                  <td><span className={`hunt-history-status hunt-history-status--${row.status.toLowerCase()}`}><span />{row.status}</span></td>
                  <td className="hunt-history-date">{fmtDate(row.date)}</td>
                  <td>{row.url ? <a className="hunt-row-link" href={row.url} target="_blank" rel="noreferrer" aria-label={`Open ${row.company}`}><ArrowUpRight size={14} /></a> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="hunt-empty-state hx-mt"><div className="hunt-empty-state__icon"><Inbox size={19} /></div><h2>Nothing here yet</h2>
          <p>{tab === "Applied" ? "Click Mark applied on a job card after you apply." : "Approved emails appear here once sent."}</p></div>
      )}
    </section>
  );
}

function HiddenView({ onChange }: { onChange: () => void }) {
  const [data, setData] = useState<Hidden | null>(null);
  const load = useCallback(() => api.hidden().then(setData).catch((e) => toast.error(errText(e))), []);
  useEffect(() => { void load(); }, [load]);

  const unhide = async (key: string) => {
    try { await api.unhide([key]); await load(); onChange(); toast.success("Back in Jobs"); }
    catch (e) { toast.error(errText(e)); }
  };

  return (
    <section className="hunt-view" aria-label="Hidden jobs">
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">FILTERED OUT</p>
          <h1>Hidden roles<span>.</span></h1>
          <p className="hunt-view-subtitle">Roles you hid, and roles your eligibility filters removed in the last search.</p>
        </div>
      </div>
      {data?.summary ? <p className="hx-help hx-mt">Last search hid: {data.summary}</p> : null}
      <h2 className="hx-subhead">Hidden by you ({data?.mine.length ?? 0})</h2>
      <div className="hunt-hidden-list">
        {data?.mine.map((job) => (
          <article className="hunt-hidden-row" key={job.key}>
            <div className="hunt-hidden-row__icon"><BriefcaseBusiness size={16} /></div>
            <div className="hunt-hidden-row__main"><strong>{job.title}</strong><span>{job.company} <span aria-hidden="true">·</span> Hidden {job.date}</span></div>
            <div className="hunt-hidden-reason"><span>Reason</span><strong>Hidden by you</strong></div>
            <Button type="button" variant="outline" size="sm" onClick={() => unhide(job.key)}>Unhide</Button>
          </article>
        ))}
        {data && !data.mine.length ? <p className="hunt-list-empty">You haven't hidden any jobs.</p> : null}
      </div>
      <h2 className="hx-subhead">Not eligible ({data?.filtered_total ?? 0}{data && data.filtered_total > data.filtered.length ? `, first ${data.filtered.length} shown` : ""})</h2>
      <p className="hx-help">To include US/EU-only roles, turn off "Hide US/EU-only roles" and search again.</p>
      <div className="hunt-hidden-list">
        {data?.filtered.map((job, i) => (
          <article className="hunt-hidden-row" key={`${job.url}-${i}`}>
            <div className="hunt-hidden-row__icon"><BriefcaseBusiness size={16} /></div>
            <div className="hunt-hidden-row__main"><strong>{job.title}</strong><span>{job.company} <span aria-hidden="true">·</span> {job.location}</span></div>
            <div className="hunt-hidden-reason"><span>Reason</span><strong>{job.reason}</strong></div>
            <a className="hunt-row-link" href={job.url} target="_blank" rel="noreferrer" aria-label={`Open ${job.title}`}><ArrowUpRight size={14} /></a>
          </article>
        ))}
        {data && !data.filtered.length ? <p className="hunt-list-empty">Nothing was filtered out.</p> : null}
      </div>
    </section>
  );
}
