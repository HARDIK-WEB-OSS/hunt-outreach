import { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { ArrowUpRight, AtSign, Check, Copy, Github, Globe, Linkedin, Mail, Search, Trash2, UserRoundSearch, Users, X } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Guess, type NoteDraft, type PeopleData, type Person, type Quota, type RefItem, type SearchReq, type Task, type XLink } from "@/api";
import { Button } from "@/components/ui/button";

type Mode = "free" | "auto";
const KEY = "hunt-xray-mode";
const subs = new Set<() => void>();
let mode: Mode = (() => { try { return localStorage.getItem(KEY) === "auto" ? "auto" : "free"; } catch { return "free"; } })();

export function useXrayMode(): [Mode, (m: Mode) => void] {
  const m = useSyncExternalStore((cb) => { subs.add(cb); return () => subs.delete(cb); }, () => mode);
  return [m, (next: Mode) => { mode = next; try { localStorage.setItem(KEY, next); } catch { /* per-visit only */ } subs.forEach((f) => f()); }];
}

export function useQuota() {
  const [q, setQ] = useState<Quota | null>(null);
  const load = useCallback(() => { api.xrayQuota().then(setQ).catch(() => undefined); }, []);
  useEffect(() => { load(); }, [load]);
  return [q, load] as const;
}

function quotaText(q: Quota | null) {
  if (!q) return "";
  const parts = [];
  if (q.tavily) parts.push(`Tavily ${q.tavily.left ?? "?"} left`);
  if (q.serpapi) parts.push(`SerpApi ${q.serpapi.left ?? "?"} left`);
  const used = Object.entries(q.used_this_month).map(([k, v]) => `${v} ${k}`).join(", ");
  return (parts.join(" · ") || "No Tavily or SerpApi key") + (used ? ` · used this month: ${used}` : "");
}

export function ModeSwitch({ quota }: { quota: Quota | null }) {
  const [m, setM] = useXrayMode();
  return (
    <div className="hx-mode">
      <div className="hx-seg" role="radiogroup" aria-label="X-ray mode">
        <button type="button" role="radio" aria-checked={m === "free"} className={m === "free" ? "is-on" : ""} onClick={() => setM("free")}>Free</button>
        <button type="button" role="radio" aria-checked={m === "auto"} className={m === "auto" ? "is-on" : ""} onClick={() => setM("auto")}
          title={quota && !quota.auto ? "Add a Tavily or SerpApi key in Settings" : "Runs searches for you"}>Auto</button>
      </div>
      <span className="hx-help hx-small">{m === "free" ? "Opens Google in your browser. Unlimited." : quotaText(quota)}</span>
    </div>
  );
}

export function XraySection({ filters, onRun, running }: { filters: SearchReq; onRun: () => void; running: boolean }) {
  const [m] = useXrayMode();
  const [quota, reloadQuota] = useQuota();
  const [links, setLinks] = useState<XLink[]>([]);
  useEffect(() => {
    const id = setTimeout(() => { api.xrayJobLinks(filters).then(setLinks).catch(() => undefined); }, 400);
    return () => clearTimeout(id);
  }, [filters]);
  useEffect(() => { if (!running) reloadQuota(); }, [running, reloadQuota]);

  return (
    <section className="hunt-sidebar-section">
      <div className="hunt-sidebar-heading"><span>X-RAY SEARCH</span><Search size={13} /></div>
      <ModeSwitch quota={quota} />
      {m === "auto" ? (
        <Button type="button" variant="outline" className="hx-wide hx-mt-sm" disabled={running || (quota ? !quota.auto : false)} onClick={onRun}>
          <Search size={14} /> {running ? "Searching job boards…" : "Run X-ray on job boards"}
        </Button>
      ) : (
        <div className="hx-xlinks">
          {links.map((l) => (
            <a key={l.url} href={l.url} target="_blank" rel="noreferrer" className={l.group === "all" ? "is-all" : ""}>
              {l.group === "all" ? <Globe size={11} /> : <Search size={11} />} {l.label} <ArrowUpRight size={11} />
            </a>
          ))}
        </div>
      )}
      <p className="hx-help hx-small">Uses your keywords, role and location. Edit the sites in sites.yaml.</p>
    </section>
  );
}

const PLAT_ICON: Record<string, React.ReactNode> = { linkedin: <Linkedin size={12} />, github: <Github size={12} />, x: <AtSign size={12} /> };
const PLAT_NAME: Record<string, string> = { linkedin: "LinkedIn", github: "GitHub", x: "X", xing: "Xing", wantedly: "Wantedly",
  profile: "Profile", blog: "Blog", event: "Event", site: "Website" };
const TAGS = ["Alumni", "Diaspora", "Same role", "Same stack", "Same office", "Public builder"];

function bestLink(p: Person): [string, string] {
  for (const k of ["linkedin", "github", "x", "xing", "wantedly", "profile", "blog", "event", "site"]) if (p.links[k]) return [k, p.links[k]!];
  return [p.platform, p.url];
}

function Copyable({ label, text, limit }: { label: string; text: string; limit?: string }) {
  if (!text) return null;
  return (
    <div className="hx-copy">
      <div className="hx-copy__head"><span>{label}{limit ? ` · ${limit}` : ""}</span>
        <button type="button" onClick={() => navigator.clipboard.writeText(text).then(() => toast.success("Copied"))}><Copy size={11} /> Copy</button>
      </div>
      <p>{text}</p>
    </div>
  );
}

function PersonCard({ p, jobKey, referrer, track, afterTask, onTracked }: {
  p: Person; jobKey: string; referrer: boolean;
  track: (tid: string, onDone?: (t: Task) => void) => void; afterTask: (k: string) => (t: Task) => void; onTracked: () => void;
}) {
  const [draft, setDraft] = useState<NoteDraft | null>(null);
  const [guess, setGuess] = useState<Guess | null>(null);
  const [busy, setBusy] = useState("");
  const [plat, url] = bestLink(p);

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what);
    try { await fn(); } catch (e) { toast.error(errText(e)); } finally { setBusy(""); }
  };
  const draftIt = () => run("draft", async () => setDraft(await (referrer ? api.referralDraft(jobKey, p.id) : api.linkedinNote(jobKey, p.id))));
  const guessIt = () => run("guess", async () => setGuess(await api.guessEmail(jobKey, p.id)));
  const draftEmail = (email: string) => run("mail", async () => {
    const { task } = await api.draftGuess(jobKey, p.id, email);
    track(task, afterTask("drafts"));
    toast.message("Drafting to an UNVERIFIED address", { description: "Find it in Drafts. Sending asks you to confirm." });
  });
  const contacted = () => run("track", async () => { await api.addReferral(jobKey, p.id, plat); toast.success("Added to Referrals. Follow-up reminder in 5 days."); onTracked(); });

  return (
    <article className="hx-person">
      <div className="hx-person__top">
        <div>
          <strong>{p.name}</strong>
          <span>{[p.title, p.company].filter(Boolean).join(" · ")}</span>
          {p.location ? <span>{p.location}</span> : null}
        </div>
        {referrer && p.score !== undefined ? <span className="hx-score" title="Referral score">{p.score}</span> : null}
      </div>
      {p.tags?.length ? <div className="hx-ptags">{p.tags.map((t) => <span key={t}>{t}</span>)}</div> : null}
      <div className="hx-plinks">
        {Object.entries(p.links).map(([k, v]) => <a key={k} href={v} target="_blank" rel="noreferrer">{PLAT_ICON[k] ?? <Globe size={12} />} {PLAT_NAME[k] ?? k}</a>)}
        <a href={p.source} target="_blank" rel="noreferrer" className="hx-src-link">source</a>
      </div>
      <div className="hx-pactions">
        <Button asChild type="button" size="sm" variant="outline"><a href={url} target="_blank" rel="noreferrer">{PLAT_ICON[plat] ?? <ArrowUpRight />} Open {PLAT_NAME[plat] ?? "profile"}</a></Button>
        <Button type="button" size="sm" variant="outline" disabled={!!busy} onClick={draftIt}>{busy === "draft" ? "Writing…" : referrer ? "Draft referral request" : "Draft LinkedIn note"}</Button>
        {!referrer ? <Button type="button" size="sm" variant="ghost" disabled={!!busy} onClick={guessIt}><Mail /> {busy === "guess" ? "Checking…" : "Guess email"}</Button> : null}
        {referrer ? <Button type="button" size="sm" variant="ghost" disabled={!!busy} onClick={contacted}><Check /> Mark contacted</Button> : null}
      </div>
      {draft ? (
        <div className="hx-drafted">
          {draft.error ? <p className="hx-result is-bad">{draft.error}</p> : null}
          <Copyable label="LinkedIn note" text={draft.note ?? ""} limit={`${(draft.note ?? "").length}/300 chars`} />
          <Copyable label="Follow-up after they accept" text={draft.followup ?? ""} limit={`${(draft.followup ?? "").split(/\s+/).filter(Boolean).length}/120 words`} />
          <Copyable label="Message" text={draft.message ?? ""} />
          {draft.issues?.length ? <ul className="hx-issues">{draft.issues.map((i) => <li key={i}>{i}</li>)}</ul> : null}
        </div>
      ) : null}
      {guess ? (
        <div className="hx-guess">
          <p className="hx-warn-text">{guess.note}</p>
          {guess.guesses.map((g) => (
            <div key={g} className="hx-guess__row"><code>{g}</code><span className="hx-unverified">UNVERIFIED</span>
              <Button type="button" size="sm" variant="ghost" disabled={!!busy} onClick={() => draftEmail(g)}>Draft email</Button></div>
          ))}
        </div>
      ) : null}
    </article>
  );
}

export function PeoplePanel({ jobKey, tab: initial, onClose, track, afterTask }: {
  jobKey: string; tab: "people" | "referrers"; onClose: () => void;
  track: (tid: string, onDone?: (t: Task) => void) => void; afterTask: (k: string) => (t: Task) => void;
}) {
  const [m] = useXrayMode();
  const [quota, reloadQuota] = useQuota();
  const [tab, setTab] = useState(initial);
  const [data, setData] = useState<PeopleData | null>(null);
  const [running, setRunning] = useState(false);
  const [fCountry, setFCountry] = useState("");
  const [fTag, setFTag] = useState("");
  const [fSource, setFSource] = useState("");

  const load = useCallback(() => api.people(jobKey).then(setData).catch((e) => toast.error(errText(e))), [jobKey]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  const runSearch = async () => {
    setRunning(true);
    try {
      const { task } = await (tab === "people" ? api.findPeople(jobKey) : api.findReferrers(jobKey));
      track(task, () => { void load(); setRunning(false); reloadQuota(); });
    } catch (e) { toast.error(errText(e)); setRunning(false); }
  };

  const list = tab === "people" ? data?.people ?? [] : data?.referrers ?? [];
  const countries = useMemo(() => [...new Set((data?.referrers ?? []).map((p) => p.country).filter(Boolean))] as string[], [data]);
  const sources = useMemo(() => [...new Set((data?.referrers ?? []).flatMap((p) => Object.keys(p.links)))], [data]);
  const shown = tab === "people" ? list : list.filter((p) => (!fCountry || p.country === fCountry) && (!fTag || p.tags?.includes(fTag)) && (!fSource || p.links[fSource]));
  const freeLinks = tab === "people" ? data?.people_links ?? [] : data?.referrer_links ?? [];

  return (
    <div className="hx-drawer-wrap" role="dialog" aria-modal="true" aria-label="People and referrers">
      <button type="button" className="hx-drawer-backdrop" aria-label="Close" onClick={onClose} />
      <aside className="hx-drawer">
        <header className="hx-drawer__head">
          <div>
            <p className="hunt-eyebrow">X-RAY</p>
            <h2>{data?.job.company ?? "…"}</h2>
            <p className="hx-help">{data?.job.title}</p>
          </div>
          <Button type="button" variant="ghost" size="icon" aria-label="Close" onClick={onClose}><X /></Button>
        </header>
        <div className="hx-seg hx-seg--wide" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "people"} className={tab === "people" ? "is-on" : ""} onClick={() => setTab("people")}><UserRoundSearch size={13} /> Recruiters & managers</button>
          <button type="button" role="tab" aria-selected={tab === "referrers"} className={tab === "referrers" ? "is-on" : ""} onClick={() => setTab("referrers")}><Users size={13} /> Referrers</button>
        </div>
        <ModeSwitch quota={quota} />
        {m === "free" ? (
          <div className="hx-xlinks">
            {freeLinks.map((l) => <a key={l.url} href={l.url} target="_blank" rel="noreferrer"><Search size={11} /> {l.label} <ArrowUpRight size={11} /></a>)}
            {tab === "referrers" && data ? (
              <p className="hx-help hx-small">
                Searching as: {[data.plan.college && `alumni of ${data.plan.college}`, data.plan.country && `from ${data.plan.country}`,
                  data.plan.role && `role "${data.plan.role}"`, data.plan.skills.length ? `skills ${data.plan.skills.join(", ")}` : "",
                  data.plan.city && `office ${data.plan.city}`].filter(Boolean).join(" · ") || "add your college in Settings for alumni search"}
              </p>
            ) : null}
          </div>
        ) : (
          <Button type="button" className="hunt-primary-button hx-wide" disabled={running || (quota ? !quota.auto : false)} onClick={runSearch}>
            <Search size={14} /> {running ? "Searching…" : tab === "people" ? "Find recruiters & managers (2 searches)" : "Find referrers (max 4 searches)"}
          </Button>
        )}
        <p className="hx-help hx-small">Only what search results show (title, snippet, link). LinkedIn pages are never opened by the app.</p>

        {tab === "referrers" && list.length ? (
          <div className="hx-filters">
            <select value={fCountry} onChange={(e) => setFCountry(e.target.value)} aria-label="Country"><option value="">All countries</option>{countries.map((c) => <option key={c}>{c}</option>)}</select>
            <select value={fTag} onChange={(e) => setFTag(e.target.value)} aria-label="Tag"><option value="">All tags</option>{TAGS.map((t) => <option key={t}>{t}</option>)}</select>
            <select value={fSource} onChange={(e) => setFSource(e.target.value)} aria-label="Source"><option value="">All sources</option>{sources.map((s) => <option key={s} value={s}>{PLAT_NAME[s] ?? s}</option>)}</select>
          </div>
        ) : null}
        {data?.notes.length ? <p className="hx-help hx-small">{data.notes.join(" · ")}</p> : null}
        <div className="hx-people">
          {shown.map((p) => <PersonCard key={p.id} p={p} jobKey={jobKey} referrer={tab === "referrers"} track={track} afterTask={afterTask} onTracked={() => undefined} />)}
          {!shown.length ? <p className="hunt-list-empty">{m === "auto" ? "No results yet. Run the search above." : "Open the searches above in Google, or switch to Auto."}</p> : null}
        </div>
      </aside>
    </div>
  );
}

const TZ: Record<string, string> = { India: "Asia/Kolkata", "United States": "America/New_York", USA: "America/New_York", US: "America/New_York",
  "United Kingdom": "Europe/London", UK: "Europe/London", England: "Europe/London", Ireland: "Europe/Dublin", Germany: "Europe/Berlin",
  France: "Europe/Paris", Netherlands: "Europe/Amsterdam", Spain: "Europe/Madrid", Italy: "Europe/Rome", Switzerland: "Europe/Zurich",
  Sweden: "Europe/Stockholm", Poland: "Europe/Warsaw", Canada: "America/Toronto", Australia: "Australia/Sydney", "New Zealand": "Pacific/Auckland",
  Singapore: "Asia/Singapore", Japan: "Asia/Tokyo", China: "Asia/Shanghai", "United Arab Emirates": "Asia/Dubai", UAE: "Asia/Dubai",
  "Saudi Arabia": "Asia/Riyadh", Israel: "Asia/Jerusalem", Brazil: "America/Sao_Paulo", Mexico: "America/Mexico_City",
  Nigeria: "Africa/Lagos", Kenya: "Africa/Nairobi", "South Africa": "Africa/Johannesburg", Indonesia: "Asia/Jakarta", Vietnam: "Asia/Ho_Chi_Minh" };

function localHours(country: string): string {
  const tz = TZ[country];
  if (!tz) return country ? "Their time zone isn't known. Send on a weekday morning." : "";
  const now = new Date();
  const theirHour = Number(new Intl.DateTimeFormat("en-GB", { hour: "numeric", hourCycle: "h23", timeZone: tz }).format(now));
  const offset = theirHour - now.getHours();
  const fmt = (h: number) => `${((h % 24) + 24) % 24}:00`;
  const working = theirHour >= 9 && theirHour < 18;
  return `${working ? "Now is" : "Now isn't"} their working hours (${fmt(theirHour)} there). Best: 9:00–18:00 their time = ${fmt(9 - offset)}–${fmt(18 - offset)} yours.`;
}

export function ReferralsView() {
  const [rows, setRows] = useState<RefItem[]>([]);
  const load = useCallback(() => api.referrals().then(setRows).catch((e) => toast.error(errText(e))), []);
  useEffect(() => { void load(); }, [load]);
  const today = new Date().toISOString().slice(0, 10);
  const due = rows.filter((r) => r.status === "Requested" && r.follow_up <= today);

  const setStatus = async (id: string, status: RefItem["status"]) => {
    try { const r = await api.setReferral(id, status); setRows((xs) => xs.map((x) => (x.id === id ? r : x))); }
    catch (e) { toast.error(errText(e)); }
  };
  const remove = async (id: string) => {
    try { await api.deleteReferral(id); setRows((xs) => xs.filter((x) => x.id !== id)); } catch (e) { toast.error(errText(e)); }
  };

  return (
    <section className="hunt-view" aria-label="Referrals">
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">YOUR NETWORK</p>
          <h1>Referrals<span>.</span></h1>
          <p className="hunt-view-subtitle">People you asked for a referral. Use Find referrers on a job card, then Mark contacted.</p>
        </div>
      </div>
      <div className="hunt-history-summary">
        <div><span className="hunt-history-summary__icon"><Users size={15} /></span><strong>{rows.length}</strong><span>requests</span></div>
        <div className="hunt-history-summary__secondary">
          <span className="hunt-status-dot hunt-status-dot--green" />{rows.filter((r) => r.status === "Referred").length} referred
          <span className="hunt-history-summary__separator">·</span>{due.length} follow-up{due.length === 1 ? "" : "s"} due
        </div>
      </div>
      {rows.length ? (
        <div className="hunt-table-wrap">
          <table className="hunt-history-table hx-ref-table">
            <thead><tr><th>PERSON</th><th>JOB</th><th>STATUS</th><th>CONTACTED</th><th>WHEN TO SEND</th><th aria-label="Actions" /></tr></thead>
            <tbody>
              {rows.map((r) => {
                const isDue = r.status === "Requested" && r.follow_up <= today;
                return (
                  <tr key={r.id}>
                    <td><a className="hunt-company-link" href={r.profile} target="_blank" rel="noreferrer"><span className="hunt-company-mini">{r.name.charAt(0)}</span>
                      <span><strong>{r.name}</strong><small>{[r.title, r.company, PLAT_NAME[r.platform] ?? r.platform, r.country].filter(Boolean).join(" · ")}</small></span></a></td>
                    <td><a className="hx-job-link" href={r.job_url} target="_blank" rel="noreferrer">{r.job}</a></td>
                    <td>
                      <select className="hx-status" value={r.status} onChange={(e) => setStatus(r.id, e.target.value as RefItem["status"])} aria-label="Status">
                        {["Requested", "Accepted", "Referred", "No reply"].map((s) => <option key={s}>{s}</option>)}
                      </select>
                      {isDue ? <span className="hx-due">Follow up</span> : null}
                    </td>
                    <td className="hunt-history-date">{r.contacted}<br /><small>follow up {r.follow_up}</small></td>
                    <td className="hx-tz">{localHours(r.country)}</td>
                    <td><Button type="button" variant="ghost" size="icon" aria-label="Remove" onClick={() => remove(r.id)}><Trash2 /></Button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="hunt-empty-state hx-mt"><div className="hunt-empty-state__icon"><Users size={19} /></div><h2>No referral requests yet</h2>
          <p>Open Find referrers on a job card, send your note, then click Mark contacted.</p></div>
      )}
    </section>
  );
}
