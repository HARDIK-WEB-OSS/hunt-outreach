import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import {
  ArrowDownWideNarrow,
  ArrowUpRight,
  BriefcaseBusiness,
  Building2,
  Check,
  ChevronDown,
  CircleHelp,
  FileText,
  GraduationCap,
  Inbox,
  Linkedin,
  Mail,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  RefreshCw,
  Rocket,
  Search,
  Send,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  UserRound,
  WandSparkles,
} from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { JobCard, type Job } from "@/components/hunt/job-card";

type DashboardTab = "Jobs" | "Drafts" | "Applied" | "Sent" | "Hidden";

const jobs: Job[] = [
  {
    id: "j1", title: "Product Designer", company: "Linear", initial: "L", avatarTone: "lilac",
    location: "New York, NY", mode: "Hybrid", posted: "2h ago", match: 97, contact: "Verified",
    tags: ["Startup", "YC"],
    description: "Shape thoughtful workflows for teams that build software. Partner closely with product and engineering to make complex work feel simple.",
  },
  {
    id: "j2", title: "Product Designer, Core", company: "Vercel", initial: "V", avatarTone: "mint",
    location: "Remote · US", mode: "Remote", posted: "5h ago", match: 94, contact: "Verified",
    tags: ["Big", "Remote"],
    description: "Help craft the tools and experiences behind the frontend cloud. You'll turn developer needs into clear, polished product experiences.",
  },
  {
    id: "j3", title: "Associate Product Designer", company: "Notion", initial: "N", avatarTone: "gold",
    location: "San Francisco, CA", mode: "Hybrid", posted: "1d ago", match: 91, contact: "Unverified",
    tags: ["Big", "Remote"],
    description: "Join a small team making software more human. Bring curiosity, strong craft, and a point of view to products used around the world.",
  },
  {
    id: "j4", title: "Product Designer", company: "Stripe", initial: "S", avatarTone: "blue",
    location: "New York, NY", mode: "On-site", posted: "1d ago", match: 89, contact: "Verified",
    tags: ["Big"],
    description: "Design elegant experiences for businesses moving money online. Work across research, prototyping, and detailed interaction design.",
  },
  {
    id: "j5", title: "Founding Product Designer", company: "Arc", initial: "A", avatarTone: "coral",
    location: "Remote · US", mode: "Remote", posted: "2d ago", match: 84, contact: "None",
    tags: ["Startup", "YC", "Remote"],
    description: "Set the design direction from day one at an early-stage team building a better way to explore the web and get work done.",
  },
  {
    id: "j6", title: "Product Designer, Growth", company: "Framer", initial: "F", avatarTone: "teal",
    location: "New York, NY", mode: "Hybrid", posted: "3d ago", match: 78, contact: "Unverified",
    tags: ["Startup", "Remote"],
    description: "Make it easier for anyone to publish their ideas. You'll work on activation and growth experiences with a tight product team.",
  },
];

const tabs: { name: DashboardTab; count: string; icon: typeof BriefcaseBusiness }[] = [
  { name: "Jobs", count: "24", icon: BriefcaseBusiness },
  { name: "Drafts", count: "6", icon: FileText },
  { name: "Applied", count: "18", icon: Check },
  { name: "Sent", count: "12", icon: Send },
  { name: "Hidden", count: "4", icon: Inbox },
];

const draftItems = [
  { id: "d1", company: "Linear", role: "Product Designer", recipient: "Maya Chen", initials: "MC", tone: "lilac", status: "Ready" },
  { id: "d2", company: "Vercel", role: "Product Designer, Core", recipient: "Jordan Lee", initials: "JL", tone: "mint", status: "Needs review" },
  { id: "d3", company: "Notion", role: "Associate Product Designer", recipient: "Hiring team", initials: "N", tone: "gold", status: "Ready" },
  { id: "d4", company: "Stripe", role: "Product Designer", recipient: "Elena Park", initials: "EP", tone: "blue", status: "Ready" },
];

const initialDraft = {
  to: "maya@linear.app",
  subject: "Product design at Linear — Avery Morgan",
  body: "Hi Maya,\n\nI’ve been following how Linear makes complex product work feel calm and focused. That same balance of clarity and craft has guided my work designing tools for people who build things.\n\nMost recently, I led the redesign of a workflow used by 12,000+ teams, partnering from early research through launch. I’d love to bring that perspective to Linear’s product design team.\n\nWould you be open to a short conversation?\n\nBest,\nAvery",
};

const historyRows = {
  Applied: [
    { company: "Figma", url: "https://www.figma.com/careers/", role: "Product Designer", date: "Nov 28, 2026", status: "Interview" },
    { company: "Webflow", url: "https://webflow.com/careers", role: "Product Designer II", date: "Nov 25, 2026", status: "Applied" },
    { company: "Ramp", url: "https://ramp.com/careers", role: "Product Designer", date: "Nov 21, 2026", status: "Replied" },
    { company: "Airtable", url: "https://airtable.com/careers", role: "Associate Product Designer", date: "Nov 18, 2026", status: "Applied" },
    { company: "Brex", url: "https://www.brex.com/careers", role: "Product Designer, Growth", date: "Nov 12, 2026", status: "Interview" },
  ],
  Sent: [
    { company: "Linear", url: "https://linear.app/careers", role: "Product Designer", date: "Today, 10:42 AM", status: "Sent" },
    { company: "Vercel", url: "https://vercel.com/careers", role: "Product Designer, Core", date: "Today, 9:18 AM", status: "Sent" },
    { company: "Notion", url: "https://www.notion.so/careers", role: "Associate Product Designer", date: "Yesterday", status: "Bounced" },
    { company: "Stripe", url: "https://stripe.com/jobs", role: "Product Designer", date: "Nov 29, 2026", status: "Replied" },
    { company: "Arc", url: "https://thebrowser.company/careers", role: "Founding Product Designer", date: "Nov 27, 2026", status: "Sent" },
  ],
};

const hiddenJobs = [
  { company: "DataRidge", title: "Senior Product Designer", reason: "Requires 5+ years of experience", date: "Nov 29" },
  { company: "Northstar Labs", title: "Product Design Lead", reason: "Role is based outside your selected locations", date: "Nov 27" },
  { company: "PixelForge", title: "UI Designer", reason: "Job title doesn't match your role preferences", date: "Nov 24" },
];

function showPreviewToast(action: string) {
  toast.message("Preview only", { description: `${action} isn't connected in this dashboard yet.` });
}

export function HuntDashboard() {
  const [activeTab, setActiveTab] = useState<DashboardTab>("Jobs");
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [sort, setSort] = useState("Match");
  const [search, setSearch] = useState("");
  const searchInputRef = useRef<HTMLInputElement>(null);
  const [selectedDraftId, setSelectedDraftId] = useState("d1");
  const [draftEdits, setDraftEdits] = useState<Record<string, typeof initialDraft>>({});
  const [draftSearch, setDraftSearch] = useState("");

  const visibleJobs = useMemo(() => {
    const query = search.trim().toLowerCase();
    const matched = jobs.filter((job) => [job.title, job.company, job.location, ...job.tags].join(" ").toLowerCase().includes(query));
    return [...matched].sort((a, b) => sort === "Match" ? b.match - a.match : jobs.indexOf(a) - jobs.indexOf(b));
  }, [search, sort]);

  const selectedDraft = draftItems.find((draft) => draft.id === selectedDraftId);
  if (!selectedDraft) return <div className="hunt-app" />;
  const selectedDraftContent = draftEdits[selectedDraft.id] ?? initialDraft;
  const filteredDrafts = draftItems.filter((draft) => `${draft.company} ${draft.role}`.toLowerCase().includes(draftSearch.toLowerCase()));
  const wordCount = selectedDraftContent.body.trim().split(/\s+/).filter(Boolean).length;

  useEffect(() => {
    const handleShortcut = (event: KeyboardEvent) => {
      const target = event.target;
      const isEditing = target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));
      if (event.key === "/" && !isEditing && !event.metaKey && !event.ctrlKey && !event.altKey) {
        event.preventDefault();
        searchInputRef.current?.focus();
      }
      if (event.key === "Escape" && document.activeElement === searchInputRef.current) {
        searchInputRef.current?.blur();
      }
    };
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

  const updateDraft = (field: keyof typeof initialDraft, value: string) => {
    setDraftEdits((current) => ({
      ...current,
      [selectedDraft.id]: { ...selectedDraftContent, [field]: value },
    }));
  };

  const handleJobAction = (job: Job, action: string) => {
    showPreviewToast(`${action} for ${job.company}`);
  };

  const toggleSidebar = () => {
    if (window.matchMedia("(max-width: 760px)").matches) {
      setMobileSidebarOpen((open) => !open);
      return;
    }
    setSidebarOpen((open) => !open);
  };

  return (
    <div className={`hunt-app${sidebarOpen ? "" : " hunt-app--collapsed"}${mobileSidebarOpen ? " hunt-app--mobile-open" : ""}`}>
      <header className="hunt-topbar">
        <div className="hunt-topbar__brand-group">
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="hunt-sidebar-toggle"
            aria-label="Toggle sidebar"
            title="Toggle sidebar"
            onClick={toggleSidebar}
          >
            {sidebarOpen ? <PanelLeftClose /> : <PanelLeftOpen />}
          </Button>
          <div className="hunt-brand-mark"><Sparkles size={16} /></div>
          <span className="hunt-brand-name">Hunt</span>
          <span className="hunt-brand-divider" />
          <span className="hunt-brand-context">Job search</span>
        </div>
        <div className="hunt-daily-summary" aria-label="Today: 38 of 100 sent, 6 applied">
          <div className="hunt-daily-summary__line">
            <span className="hunt-today-label">Today:</span>
            <strong>38 / 100 sent</strong>
            <span className="hunt-summary-dot">·</span>
            <span>6 applied</span>
          </div>
          <div className="hunt-daily-progress" role="progressbar" aria-label="Daily outreach" aria-valuenow={38} aria-valuemin={0} aria-valuemax={100}>
            <span />
          </div>
        </div>
      </header>

      <div className="hunt-workspace">
        {sidebarOpen ? <Sidebar onFindJobs={() => showPreviewToast("Find jobs")} /> : null}
        <main className="hunt-main">
          <nav className="hunt-tabs" aria-label="Dashboard sections">
            {tabs.map(({ name, count, icon: Icon }) => (
              <Button
                key={name}
                type="button"
                variant="ghost"
                className={`hunt-tab${activeTab === name ? " is-active" : ""}`}
                aria-current={activeTab === name ? "page" : undefined}
                onClick={() => setActiveTab(name)}
              >
                <Icon size={15} />
                <span>{name}</span>
                <span className="hunt-tab__count">{count}</span>
              </Button>
            ))}
          </nav>

          {activeTab === "Jobs" ? (
            <section className="hunt-view" aria-label="Job matches">
              <div className="hunt-view-heading">
                <div>
                  <p className="hunt-eyebrow">DISCOVER</p>
                  <h1>Good morning, Avery<span>.</span></h1>
                  <p className="hunt-view-subtitle">Your next opportunity is in the details.</p>
                </div>
                <div className="hunt-heading-stats">
                  <div className="hunt-stat">
                    <span className="hunt-stat__value">24</span>
                    <span className="hunt-stat__label">new matches</span>
                  </div>
                  <span className="hunt-stat-divider" />
                  <div className="hunt-stat">
                    <span className="hunt-stat__value">6</span>
                    <span className="hunt-stat__label">above 90%</span>
                  </div>
                </div>
              </div>
              <div className="hunt-results-toolbar">
                <div className="hunt-results-count"><strong>{search ? visibleJobs.length : 24}</strong> roles matched</div>
                <div className="hunt-results-controls">
                  <label className="hunt-search-field">
                    <Search size={15} />
                    <Input ref={searchInputRef} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search these results" aria-label="Search these results" />
                    <kbd>/</kbd>
                  </label>
                  <label className="hunt-sort-field">
                    <ArrowDownWideNarrow size={14} />
                    <span className="hunt-sort-caption">Sort</span>
                    <select aria-label="Sort jobs" value={sort} onChange={(event) => setSort(event.target.value)}>
                      <option>Match</option>
                      <option>Newest</option>
                    </select>
                    <ChevronDown size={13} />
                  </label>
                  <Button type="button" variant="outline" size="icon" className="hunt-filter-button" title="More filters" aria-label="More filters" onClick={() => showPreviewToast("More filters")}>
                    <SlidersHorizontal />
                  </Button>
                </div>
              </div>
              {visibleJobs.length > 0 ? (
                <div className="hunt-job-grid">
                  {visibleJobs.map((job) => <JobCard key={job.id} job={job} onAction={handleJobAction} />)}
                </div>
              ) : (
                <div className="hunt-empty-state">
                  <div className="hunt-empty-state__icon"><Search size={19} /></div>
                  <h2>No matching roles</h2>
                  <p>Try a different title, company, location, or keyword.</p>
                  <Button type="button" variant="outline" size="sm" onClick={() => setSearch("")}>Clear search</Button>
                </div>
              )}
            </section>
          ) : null}

          {activeTab === "Drafts" ? (
            <section className="hunt-view hunt-drafts-view" aria-label="Email drafts">
              <div className="hunt-section-heading">
                <div>
                  <p className="hunt-eyebrow">OUTREACH</p>
                  <h1>Drafts<span>.</span></h1>
                  <p className="hunt-view-subtitle">Review every note before it leaves your outbox.</p>
                </div>
                <Button type="button" variant="outline" size="sm" onClick={() => showPreviewToast("New draft")}><Plus /> New draft</Button>
              </div>
              <div className="hunt-drafts-layout">
                <aside className="hunt-draft-list" aria-label="Draft list">
                  <label className="hunt-draft-search">
                    <Search size={14} />
                    <Input value={draftSearch} onChange={(event) => setDraftSearch(event.target.value)} placeholder="Find a draft" aria-label="Find a draft" />
                  </label>
                  <div className="hunt-draft-list__items">
                    {filteredDrafts.map((draft) => (
                      <button key={draft.id} type="button" className={`hunt-draft-row${draft.id === selectedDraftId ? " is-selected" : ""}`} onClick={() => setSelectedDraftId(draft.id)}>
                        <span className={`hunt-draft-avatar hunt-draft-avatar--${draft.tone}`}>{draft.initials}</span>
                        <span className="hunt-draft-row__copy">
                          <span className="hunt-draft-row__company">{draft.company}</span>
                          <span className="hunt-draft-row__role">{draft.role}</span>
                          <span className={`hunt-draft-status${draft.status === "Ready" ? " is-ready" : ""}`}>{draft.status}</span>
                        </span>
                      </button>
                    ))}
                    {filteredDrafts.length === 0 ? <p className="hunt-list-empty">No drafts found.</p> : null}
                  </div>
                  <div className="hunt-draft-list__footer"><span>4 of 6 drafts</span><Button type="button" variant="ghost" size="icon" aria-label="Draft list options" title="Draft list options"><CircleHelp /></Button></div>
                </aside>

                <div className="hunt-draft-editor">
                  <div className="hunt-draft-editor__top">
                    <div className="hunt-draft-editor__recipient">
                      <span className={`hunt-draft-avatar hunt-draft-avatar--${selectedDraft.tone}`}>{selectedDraft.initials}</span>
                      <div><h2>{selectedDraft.company}</h2><p>{selectedDraft.role}</p></div>
                    </div>
                    <span className="hunt-editor-status"><span /> Ready to review</span>
                  </div>
                  <div className="hunt-draft-fields">
                    <label className="hunt-editor-field"><span>To</span><Input value={selectedDraftContent.to} onChange={(event) => updateDraft("to", event.target.value)} aria-label="Draft recipient" /></label>
                    <label className="hunt-editor-field"><span>Subject</span><Input value={selectedDraftContent.subject} onChange={(event) => updateDraft("subject", event.target.value)} aria-label="Draft subject" /></label>
                    <label className="hunt-editor-field hunt-editor-field--body"><span>Message</span><Textarea value={selectedDraftContent.body} onChange={(event) => updateDraft("body", event.target.value)} aria-label="Draft message" /></label>
                  </div>
                  <div className="hunt-draft-sources">
                    <div className="hunt-draft-sources__title"><span>Sources</span><span className="hunt-source-count">2</span></div>
                    <a href="https://linear.app/careers" target="_blank" rel="noreferrer">Linear careers <ArrowUpRight size={12} /></a>
                    <a href="https://www.linkedin.com/jobs/" target="_blank" rel="noreferrer">LinkedIn job listing <ArrowUpRight size={12} /></a>
                  </div>
                  <div className="hunt-draft-editor__footer">
                    <span>{wordCount} words <span aria-hidden="true">·</span> Edited just now</span>
                    <div className="hunt-draft-actions">
                      <Button type="button" variant="ghost" size="sm" className="hunt-delete-button" onClick={() => showPreviewToast("Delete draft")}><Trash2 /> Delete</Button>
                      <Button type="button" variant="outline" size="sm" onClick={() => showPreviewToast("Regenerate draft")}><RefreshCw /> Regenerate</Button>
                      <Button type="button" variant="default" size="sm" className="hunt-primary-button" onClick={() => showPreviewToast("Send draft")}><Send /> Send</Button>
                    </div>
                  </div>
                </div>
              </div>
              <div className="hunt-send-all-bar">
                <div><span className="hunt-send-all-icon"><WandSparkles size={16} /></span><span><strong>Ready when you are</strong><small>3 drafts approved for sending</small></span></div>
                <Button type="button" variant="default" className="hunt-primary-button" onClick={() => showPreviewToast("Send all approved drafts")}><Send /> Send all approved <span className="hunt-button-count">3</span></Button>
              </div>
            </section>
          ) : null}

          {activeTab === "Applied" || activeTab === "Sent" ? (
            <HistoryView tab={activeTab} />
          ) : null}

          {activeTab === "Hidden" ? (
            <section className="hunt-view" aria-label="Hidden jobs">
              <div className="hunt-section-heading">
                <div>
                  <p className="hunt-eyebrow">FILTERED OUT</p>
                  <h1>Hidden roles<span>.</span></h1>
                  <p className="hunt-view-subtitle">These roles didn't meet your current eligibility filters.</p>
                </div>
              </div>
              <div className="hunt-hidden-list">
                {hiddenJobs.map((job) => (
                  <article className="hunt-hidden-row" key={job.company}>
                    <div className="hunt-hidden-row__icon"><BriefcaseBusiness size={16} /></div>
                    <div className="hunt-hidden-row__main"><strong>{job.title}</strong><span>{job.company} <span aria-hidden="true">·</span> Hidden {job.date}</span></div>
                    <div className="hunt-hidden-reason"><span>Reason</span><strong>{job.reason}</strong></div>
                    <Button type="button" variant="outline" size="sm" onClick={() => showPreviewToast(`Unhide ${job.company}`)}>Unhide</Button>
                  </article>
                ))}
              </div>
            </section>
          ) : null}
        </main>
      </div>
    </div>
  );
}

function Sidebar({ onFindJobs }: { onFindJobs: () => void }) {
  return (
    <aside className="hunt-sidebar" aria-label="Search preferences">
      <div className="hunt-sidebar__scroll">
        <section className="hunt-sidebar-section hunt-resume-section">
          <div className="hunt-sidebar-heading"><span>YOUR RESUME</span><Button type="button" variant="ghost" size="icon" aria-label="Resume options" title="Resume options"><ChevronDown /></Button></div>
          <div className="hunt-resume-file">
            <div className="hunt-resume-file__icon"><FileText size={17} /></div>
            <div className="hunt-resume-file__copy"><strong>Avery_Morgan_Resume.pdf</strong><span>Updated Nov 26, 2026</span></div>
            <span className="hunt-resume-check"><Check size={12} /></span>
          </div>
          <div className="hunt-resume-chips">
            <span><UserRound size={11} /> Avery Morgan</span>
            <span><GraduationCap size={12} /> B.S. Computer Science</span>
            <span>Class of 2026</span>
          </div>
          <div className="hunt-resume-actions">
            <Button type="button" variant="outline" size="sm" onClick={() => showPreviewToast("Resume upload")}><Plus /> Upload</Button>
            <Button type="button" variant="ghost" size="sm" onClick={() => showPreviewToast("Paste resume")}><FileText /> Paste text</Button>
          </div>
          <span className="hunt-file-types">PDF, DOCX, TXT</span>
        </section>

        <section className="hunt-sidebar-section hunt-preferences-section">
          <div className="hunt-sidebar-heading"><span>SEARCH PREFERENCES</span><SlidersHorizontal size={13} /></div>
          <FilterSelect label="Role" value="Product Designer" options={["Product Designer", "UX Designer", "Product Design Intern"]} />
          <FilterSelect label="Location" value="New York + Remote" options={["New York + Remote", "Remote · US", "San Francisco"]} />
          <FilterSelect label="Mode" value="Any mode" options={["Any mode", "Remote", "Hybrid", "On-site"]} />
          <label className="hunt-keyword-label" htmlFor="hunt-keywords">Keywords</label>
          <Input id="hunt-keywords" className="hunt-keyword-input" defaultValue="Figma, SaaS, early-stage" aria-label="Keywords" />
          <Button type="button" variant="default" className="hunt-find-button hunt-primary-button" onClick={onFindJobs}><Search size={16} /> Find jobs <ArrowUpRight size={14} /></Button>
        </section>

        <section className="hunt-sidebar-section hunt-platforms-section">
          <div className="hunt-sidebar-heading"><span>QUICK LINKS</span><span className="hunt-live-dot" title="5 sources" /></div>
          <div className="hunt-platform-links">
            <PlatformLink href="https://www.linkedin.com/jobs/" label="LinkedIn"><Linkedin /></PlatformLink>
            <PlatformLink href="https://www.naukri.com/" label="Naukri"><Building2 /></PlatformLink>
            <PlatformLink href="https://internshala.com/" label="Internshala"><GraduationCap /></PlatformLink>
            <PlatformLink href="https://www.indeed.com/" label="Indeed"><Search /></PlatformLink>
            <PlatformLink href="https://wellfound.com/jobs" label="Wellfound"><Rocket /></PlatformLink>
          </div>
        </section>
      </div>
      <div className="hunt-sidebar-bottom"><div className="hunt-avatar-user">AM</div><div className="hunt-sidebar-user"><strong>Avery Morgan</strong><span>Free plan</span></div><Button type="button" variant="ghost" size="icon" aria-label="Account options" title="Account options"><ChevronDown /></Button></div>
    </aside>
  );
}

function FilterSelect({ label, value, options }: { label: string; value: string; options: string[] }) {
  return (
    <label className="hunt-filter-select">
      <span>{label}</span>
      <span className="hunt-filter-select__control"><select aria-label={label} defaultValue={value}>{options.map((option) => <option key={option}>{option}</option>)}</select><ChevronDown size={13} /></span>
    </label>
  );
}

function PlatformLink({ href, label, children }: { href: string; label: string; children: ReactNode }) {
  return <a className="hunt-platform-link" href={href} target="_blank" rel="noreferrer" aria-label={label} title={label}>{children}</a>;
}

function HistoryView({ tab }: { tab: "Applied" | "Sent" }) {
  const rows = historyRows[tab];
  return (
    <section className="hunt-view" aria-label={`${tab} history`}>
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">YOUR PIPELINE</p>
          <h1>{tab}<span>.</span></h1>
          <p className="hunt-view-subtitle">A clear view of every conversation in motion.</p>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={() => showPreviewToast(`Export ${tab.toLowerCase()} history`)}><ArrowUpRight /> Export</Button>
      </div>
      <div className="hunt-history-summary">
        <div><span className="hunt-history-summary__icon"><Mail size={15} /></span><strong>{tab === "Applied" ? "18" : "12"}</strong><span>{tab === "Applied" ? "applications" : "messages sent"}</span></div>
        <div className="hunt-history-summary__secondary"><span className="hunt-status-dot hunt-status-dot--green" />{tab === "Applied" ? "2 interviews" : "4 replies"}<span className="hunt-history-summary__separator">·</span>this month</div>
      </div>
      <div className="hunt-table-wrap">
        <table className="hunt-history-table">
          <thead><tr><th>COMPANY & ROLE</th><th>STATUS</th><th>DATE</th><th aria-label="Open company link" /></tr></thead>
          <tbody>
            {rows.map((row) => (
              <tr key={`${row.company}-${row.date}`}>
                <td><a className="hunt-company-link" href={row.url} target="_blank" rel="noreferrer"><span className="hunt-company-mini">{row.company.charAt(0)}</span><span><strong>{row.company}</strong><small>{row.role}</small></span></a></td>
                <td><span className={`hunt-history-status hunt-history-status--${row.status.toLowerCase().replaceAll(" ", "-")}`}><span />{row.status}</span></td>
                <td className="hunt-history-date">{row.date}</td>
                <td><a className="hunt-row-link" href={row.url} target="_blank" rel="noreferrer" aria-label={`Open ${row.company}`}><ArrowUpRight size={14} /></a></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}