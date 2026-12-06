import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, PenLine, Search, Sparkles } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Account, type ColdLead, type ColdRow, type JobRow, type PersonRow } from "@/api";
import { Deck, Mono, ago } from "@/components/hunt/deck";
import type { Tracker } from "@/components/hunt/feed-app";

const pct = (n: number | null | undefined) => Math.max(0, Math.min(100, Math.round(n ?? 0)));
const Meter = ({ v, label }: { v: number; label: string }) => (
  <span className="fd-meter"><i style={{ ["--v" as string]: `${pct(v)}%` }} />{label}</span>
);

function Empty({ title, text, action, onAction }: { title: string; text: string; action?: string; onAction?: () => void }) {
  return <div><h2>{title}</h2><p>{text}</p>{action ? <button type="button" className="fd-primary" onClick={onAction}><Search size={14} /> {action}</button> : null}</div>;
}

// ---------------- Jobs ----------------

const WITHIN: [string, number][] = [["Any time", 0], ["24 h", 1], ["3 days", 3], ["7 days", 7], ["30 days", 30]];

function postedMs(j: JobRow) {
  const t = j.posted ? new Date(j.posted).getTime() : NaN;
  return Number.isNaN(t) ? 0 : t;
}

function PostedTag({ j }: { j: JobRow }) {
  const t = postedMs(j);
  if (!t) return <span className="fd-tag">{j.dating ? "Checking posting date…" : "Posting date not published"}</span>;
  const fresh = Date.now() - t < 86400_000;
  const when = ago(j.posted);
  const exact = new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  if (j.posted_how === "alert") return <span className={`fd-tag${fresh ? " is-new" : ""}`} title={`Alert email received ${exact}`}>In your job alerts {when}</span>;
  if (j.posted_how === "search") return <span className={`fd-tag${fresh ? " is-new" : ""}`} title={`From the search result, ${exact}`}>Posted ~{when}</span>;
  return <span className={`fd-tag${fresh ? " is-new" : ""}`} title={exact}>Posted {when} · {exact}</span>;
}

export function JobsFeed({ version, onFind }: { version: number; onFind: () => void }) {
  const [rows, setRows] = useState<JobRow[]>([]);
  const [sort, setSort] = useState<"match" | "new">("new");
  const [within, setWithin] = useState(0);
  const load = useCallback(() => { api.jobs().then((r) => setRows(r.filter((j) => !j.app))).catch((e) => toast.error(errText(e))); }, []);
  useEffect(load, [load, version]);
  const dating = rows.filter((j) => j.dating).length;
  useEffect(() => {
    if (!dating) return;
    const id = setInterval(load, 8000);
    return () => clearInterval(id);
  }, [dating, load]);

  const cutoff = within ? Date.now() - within * 86400_000 : 0;
  const items = rows
    .filter((j) => !cutoff || postedMs(j) >= cutoff)
    .sort((a, b) => (sort === "new" ? (postedMs(b) - postedMs(a)) || (b.score - a.score) : b.score - a.score));
  const undated = rows.filter((j) => !postedMs(j)).length;
  const bar = (
    <>
      <button type="button" className={`fd-chipbtn${sort === "new" ? " is-on" : ""}`} onClick={() => setSort("new")}>Latest posted</button>
      <button type="button" className={`fd-chipbtn${sort === "match" ? " is-on" : ""}`} onClick={() => setSort("match")}>Best match</button>
      <select className="fd-chipbtn" value={within} onChange={(e) => setWithin(Number(e.target.value))} aria-label="Posted within">
        {WITHIN.map(([l, d]) => <option key={d} value={d}>{d ? `Posted in ${l}` : "Posted any time"}</option>)}
      </select>
      {dating ? <span className="fd-chipbtn"><span className="fd-spin" style={{ display: "inline-block", marginRight: 6 }} />reading dates · {dating}</span>
        : undated && within ? <span className="fd-chipbtn" title="Their pages don't publish a date">{undated} without a date hidden</span> : null}
    </>
  );

  return (
    <Deck items={items} keyOf={(j) => j.key} yesLabel="Apply" noLabel="Pass" bar={bar}
      onYes={async (j) => {
        try {
          await api.apply([j.key]);
          toast.success(`Queued: ${j.title}`, { description: j.company, action: { label: "Undo", onClick: () => { void api.unqueue([j.key]).then(load); } } });
        } catch (e) { toast.error(errText(e)); load(); }
      }}
      onNo={async (j) => {
        try {
          await api.hide([j.key]);
          toast(`Passed on ${j.company}`, { action: { label: "Undo", onClick: () => { void api.unhide([j.key]).then(load); } } });
        } catch (e) { toast.error(errText(e)); }
      }}
      empty={rows.length
        ? <Empty title="Nothing posted in that window" text="Widen “Posted in”, or search again for fresh postings." action="Find jobs" onAction={onFind} />
        : <Empty title="No jobs waiting" text="Search job boards, company career pages and your job-alert emails. New matches land here, one at a time." action="Find jobs" onAction={onFind} />}
      render={(j) => (
        <>
          <div className="fd-kicker"><Mono name={j.company} /><div><strong>{j.company}</strong><span>{j.site}</span></div></div>
          <h2 className="fd-title">{j.title}</h2>
          <div className="fd-tags">
            <PostedTag j={j} />
            {j.location ? <span className="fd-tag">{j.location}</span> : null}
            {j.mode ? <span className="fd-tag">{j.mode}</span> : null}
            {j.eligibility ? <span className={`fd-tag ${j.eligibility.startsWith("Locked") ? "is-bad" : j.eligibility === "Open" ? "is-ok" : ""}`}>{j.eligibility}</span> : null}
          </div>
          <div className="fd-scroll"><p className="fd-text">{j.snippet || "Open the posting to read the full description."}</p></div>
          <div className="fd-foot">
            <Meter v={j.score} label={`${pct(j.score)}% match`} />
            <a href={j.url} target="_blank" rel="noreferrer">Open posting <ArrowUpRight size={12} /></a>
          </div>
        </>
      )} />
  );
}

// ---------------- Companies ----------------

const UNSURE = ["guessed", "risky", "unverified"];

export function CompaniesFeed({ version, account, setAccount, track, onFind, onEdit }: {
  version: number; account: Account; setAccount: (a: Account) => void; track: Tracker; onFind: () => void; onEdit: (id: string) => void;
}) {
  const [rows, setRows] = useState<ColdRow[]>([]);
  const [stage, setStage] = useState<"ready" | "todo" | "">("");
  const load = useCallback(() => { api.cold().then(setRows).catch((e) => toast.error(errText(e))); }, []);
  useEffect(load, [load, version]);
  useEffect(() => {
    if (!rows.some((r) => r.status === "researching")) return;
    const id = setInterval(load, 6000);
    return () => clearInterval(id);
  }, [rows, load]);

  const ready = rows.filter((r) => r.status === "drafted");
  const todo = rows.filter((r) => r.status === "new" || r.status === "error");
  const working = rows.filter((r) => r.status === "researching").length;
  const cur = stage || (ready.length ? "ready" : "todo");
  const items = cur === "ready" ? ready : todo;
  const guessed = ready.filter((r) => r.to && UNSURE.includes(r.to_status)).length;
  const noAddr = ready.filter((r) => !r.to).length;
  const bar = (
    <>
      <button type="button" className={`fd-chipbtn${cur === "ready" ? " is-on" : ""}`} onClick={() => setStage("ready")}>Ready to send · {ready.length}</button>
      {cur === "ready" && guessed ? <span className="fd-chipbtn is-warn" title="Addresses built from a name + pattern, not confirmed to exist">{guessed} guessed address{guessed > 1 ? "es" : ""}</span> : null}
      {cur === "ready" && noAddr ? <span className="fd-chipbtn is-bad" title="No address found: type one on the card, or skip">{noAddr} without an address</span> : null}
      <button type="button" className={`fd-chipbtn${cur === "todo" ? " is-on" : ""}`} onClick={() => setStage("todo")}>To research · {todo.length}</button>
      {working ? <span className="fd-chipbtn"><span className="fd-spin" style={{ display: "inline-block", marginRight: 6 }} />{working} researching</span> : null}
    </>
  );

  const skip = async (r: ColdRow) => {
    try {
      await api.coldEdit(r.id, { status: "skipped" });
      toast(`Skipped ${r.company}`, { action: { label: "Undo", onClick: () => { void api.coldEdit(r.id, { status: r.status === "drafted" ? "drafted" : "new" }).then(load); } } });
    } catch (e) { toast.error(errText(e)); }
  };

  return (
    <Deck items={items} keyOf={(r) => `${r.id}:${r.status}`} bar={bar}
      yesLabel={cur === "ready" ? "Send" : "Research"} noLabel="Skip"
      canYes={(r) => cur !== "ready" || (!!r.to && account.test_ok && !r.blocks)}
      yesText={cur === "ready" ? (r) => (r.to ? `Send to ${r.to}` : "Send email") : () => "Research + write email"}
      whyNot={(r) => !r.to ? "No email address for this company yet: type one on the card, or skip it."
        : !account.test_ok ? "Send yourself a test email first (button on the card) so we know Gmail sending works."
        : r.blocks ? "Fix the red items on the card first (Edit)." : ""}
      confirmYes={(r) => cur !== "ready" || !UNSURE.includes(r.to_status) ||
        window.confirm(`${r.to} is a guessed address that no verifier has confirmed. A bounce hurts your Gmail reputation. Send anyway?`)}
      mid={cur === "ready" ? (r) => <button type="button" className="fd-btn is-mid" title="Edit email" aria-label="Edit email" onClick={() => onEdit(r.id)}><PenLine size={17} /></button> : undefined}
      onYes={async (r) => {
        try {
          if (cur === "ready") {
            const unsure = UNSURE.includes(r.to_status);
            const res = await api.coldSend([r.id], unsure);
            if (res.queued) toast.success(`Queued to ${r.to}`, { description: "Goes out within today's cap, a few minutes apart." });
            else toast.error("Not queued", { description: res.skipped.join("\n") });
            if (res.task) track(res.task, load);
          } else {
            track((await api.coldProcess([r.id], r.status === "error")).task, load);
            toast(`Researching ${r.company}`, { description: "Its email will show up under Ready to send." });
          }
          load();
        } catch (e) { toast.error(errText(e)); load(); }
      }}
      onNo={skip}
      empty={cur === "ready"
        ? <Empty title="No emails ready" text={todo.length ? "Swipe right on companies under To research: Hunt reads their site, finds the right person and writes the email." : "Add companies by theme, list or name, then swipe right to research them."} action={todo.length ? undefined : "Find companies"} onAction={onFind} />
        : <Empty title="Nothing to research" text="Find companies by theme (“climate-tech startups in Berlin”), paste a list, or take the ones behind your jobs." action="Find companies" onAction={onFind} />}
      render={(r, active) => (cur === "ready" ? <DraftCard r={r} active={active} account={account} setAccount={setAccount} onChanged={load} /> : (
        <>
          <div className="fd-kicker"><Mono name={r.company} /><div><strong>{r.company}</strong><span>{r.domain || "website found during research"}</span></div></div>
          <h2 className="fd-title">{r.what || `Write to ${r.company}?`}</h2>
          <div className="fd-tags">
            <span className="fd-tag">{r.source}</span>
            {r.job ? <span className="fd-tag">Hiring: {r.job}</span> : null}
          </div>
          {r.error ? <p className="fd-text" style={{ color: "var(--clay)" }}>{r.error}</p> : (
            <p className="fd-text">Swipe right and Hunt will read {r.domain || "their website"}, pull what they build and aim for, find founders and
              engineering leads with their addresses, and write an email that connects their goals to your projects.</p>
          )}
          <div className="fd-foot"><span><Sparkles size={12} /> about 1 minute</span>
            {r.domain ? <a href={`https://${r.domain}`} target="_blank" rel="noreferrer">{r.domain} <ArrowUpRight size={12} /></a> : <span />}</div>
        </>
      ))} />
  );
}

function DraftCard({ r, active, account, setAccount, onChanged }: {
  r: ColdRow; active: boolean; account: Account; setAccount: (a: Account) => void; onChanged: () => void;
}) {
  const [l, setL] = useState<ColdLead | null>(null);
  const [typed, setTyped] = useState("");
  const [testing, setTesting] = useState(false);
  useEffect(() => { api.coldLead(r.id).then(setL).catch(() => undefined); }, [r.id, r.updated, r.to, active]);
  const d = l?.draft;
  const to = l?.contacts.find((c) => c.email === r.to);
  const checks = (d?.checks ?? []).filter((c) => c.level !== "ok" && !/GUESSED|could not be confirmed/.test(c.msg));
  const safer = (l?.contacts ?? []).filter((c) => c.email !== r.to && ["verified", "published"].includes(c.status));
  const others = (l?.contacts ?? []).filter((c) => c.email !== r.to).slice(0, 6);
  const useAddr = async (email: string) => {
    try { setL(await api.coldEdit(r.id, { to: email })); setTyped(""); toast.success(`Recipient: ${email}`); onChanged(); }
    catch (e) { toast.error(errText(e)); }
  };
  const test = async () => {
    setTesting(true);
    try { setAccount(await api.testEmail()); toast.success("Test email sent to yourself: sending works"); }
    catch (e) { toast.error(errText(e)); } finally { setTesting(false); }
  };
  return (
    <>
      <div className="fd-kicker"><Mono name={r.company} /><div><strong>{r.company}</strong><span>{r.domain}</span></div></div>
      <h2 className="fd-title">{r.subject}</h2>
      <div className="fd-tags">
        {r.to ? <span className={`fd-tag ${UNSURE.includes(r.to_status) ? "is-warn" : "is-ok"}`}>To {to?.name ? `${to.name} · ` : ""}{r.to} · {r.to_status === "guessed" ? "guessed" : r.to_status}</span> : null}
        {to?.title ? <span className="fd-tag">{to.title}</span> : null}
      </div>
      {!r.to ? (
        <div className="fd-alert is-bad fd-noswipe">
          <strong>No email address found for {r.company}.</strong> Their site, search results{l?.contacts.length === 0 ? "" : " and verifiers"} gave nothing usable.
          Type one you trust (from their site, a post, or a reply), or swipe left to skip.
          <div className="fd-inline"><input className="hx-input" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={`name@${r.domain || "company.com"}`} />
            <button type="button" className="fd-ghost" disabled={!typed.includes("@")} onClick={() => useAddr(typed.trim())}>Use</button></div>
        </div>
      ) : UNSURE.includes(r.to_status) ? (
        <div className="fd-alert is-warn fd-noswipe">
          <strong>Guessed address.</strong> {r.to} was built from {to?.name ? `${to.name}'s name` : "a name"} and a common email pattern. Nobody has confirmed it exists.
          If it bounces, Gmail trusts your account less and more of your mail lands in spam.
          {safer.length ? <> Safer: {safer.map((c) => <button key={c.email} type="button" className="fd-linkbtn" onClick={() => useAddr(c.email)}>{c.email} ({c.status})</button>)}</>
            : <> Add a Hunter or ZeroBounce key in Settings to verify it, or type one you know.</>}
          {!safer.length && others.length ? <div className="fd-inline">{others.map((c) => <button key={c.email} type="button" className="fd-linkbtn" onClick={() => useAddr(c.email)}>{c.email}</button>)}</div> : null}
        </div>
      ) : null}
      {r.to && !account.test_ok ? (
        <div className="fd-alert fd-noswipe">One-time check before your first send: email yourself a test so we know Gmail sending works.
          <div className="fd-inline"><button type="button" className="fd-ghost" disabled={testing} onClick={test}>{testing ? "Sending…" : "Send me a test email"}</button></div></div>
      ) : null}
      <div className="fd-scroll">
        {d ? <div className="fd-mail"><b>Hi {d.greeting},</b>{d.body}</div> : <p className="fd-working"><span className="fd-spin" /> loading</p>}
        {l?.research ? (
          <>
            <p className="fd-label">Why them</p>
            <p className="fd-text">{l.fit?.reason || l.research.what_they_do}</p>
          </>
        ) : null}
        {checks.length ? (
          <>
            <p className="fd-label">Before sending</p>
            {checks.map((c, i) => <p key={i} className={`fd-check is-${c.level}`}>{c.msg}</p>)}
          </>
        ) : null}
        {d?.issues.length ? <><p className="fd-label">Writer notes</p>{d.issues.map((x) => <p key={x} className="fd-check is-warn">{x}</p>)}</> : null}
      </div>
      <div className="fd-foot">
        <Meter v={r.fit ?? 0} label={`${pct(r.fit)}% fit`} />
        <span>{r.blocks ? "fix the red items to send" : checks.length ? `${checks.length} to review` : "clean"}</span>
      </div>
    </>
  );
}

// ---------------- People ----------------

export function PeopleFeed({ version, onFind }: { version: number; onFind: () => void }) {
  const [rows, setRows] = useState<PersonRow[]>([]);
  const load = useCallback(() => { api.coldPeople().then((r) => setRows(r.filter((p) => !p.decision))).catch((e) => toast.error(errText(e))); }, []);
  useEffect(load, [load, version]);

  const pick = async (p: PersonRow, decision: string) => {
    try {
      const r = await api.coldPerson(p.lead_id, p.name, decision);
      const undo = { label: "Undo", onClick: () => { void api.coldPerson(p.lead_id, p.name, "").then(load); } };
      if (decision === "no") { toast(`Passed on ${p.name}`, { action: undo }); return; }
      if (r.recipient) toast.success(`${p.company}'s email now goes to ${p.name}`, { description: r.email, action: undo });
      else if (r.email) toast.success(`Saved ${p.name}`, { description: `${r.email}: research ${p.company} to write the email.`, action: undo });
      else {
        if (p.url) window.open(p.url, "_blank", "noopener");
        toast(`No address for ${p.name}`, { description: p.url ? "Opened their profile so you can connect there." : "Add a Hunter key to find more addresses.", action: undo });
      }
    } catch (e) { toast.error(errText(e)); }
  };

  return (
    <Deck items={rows} keyOf={(p) => `${p.lead_id}:${p.name}`} yesLabel="Reach out" noLabel="Pass"
      onYes={(p) => pick(p, "yes")} onNo={(p) => pick(p, "no")}
      empty={<Empty title="No people yet" text="People come from the companies you research: their team pages, public profiles and GitHub. Research a few companies and they show up here." action="Find companies" onAction={onFind} />}
      render={(p) => (
        <>
          <div className="fd-kicker"><Mono name={p.name} round /><div><strong>{p.name}</strong><span>{p.title || "role not shown"}</span></div></div>
          <h2 className="fd-title">{p.company}</h2>
          <div className="fd-tags">
            {p.email ? <span className={`fd-tag ${UNSURE.includes(p.email_status) ? "is-warn" : "is-ok"}`}>{p.email} · {p.email_status}</span> : <span className="fd-tag">no address yet</span>}
            <span className="fd-tag">{p.source}</span>
            {p.is_recipient ? <span className="fd-tag is-new">current recipient</span> : null}
          </div>
          <div className="fd-scroll"><p className="fd-text">{p.what || "Research this company to see what it builds."}</p></div>
          <div className="fd-foot">
            {p.fit != null ? <Meter v={p.fit} label={`${pct(p.fit)}% fit`} /> : <span />}
            {p.url ? <a href={p.url} target="_blank" rel="noreferrer">Profile <ArrowUpRight size={12} /></a> : <a href={`https://${p.domain}`} target="_blank" rel="noreferrer">{p.domain} <ArrowUpRight size={12} /></a>}
          </div>
        </>
      )} />
  );
}
