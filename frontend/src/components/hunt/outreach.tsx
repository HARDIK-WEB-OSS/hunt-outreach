import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight, Building2, FlaskConical, Mail, RefreshCw, Search, Send, Sparkles, Trash2, Users, X } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Account, type ColdLead, type ColdRow } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { Tracker } from "@/components/hunt/feed-app";

const STATUS: Record<string, string> = { new: "New", researching: "Researching", drafted: "Draft ready", queued: "Queued",
  sent: "Sent", replied: "Replied", bounced: "Bounced", failed: "Failed", error: "Error", skipped: "Skipped", "followed up": "Followed up" };
const BADGE: Record<string, string> = { drafted: "warn", queued: "warn", sent: "sent", replied: "ok", "followed up": "sent",
  bounced: "bounced", failed: "failed", error: "failed" };
const ADDR: Record<string, string> = { verified: "ok", published: "ok", entered: "ok", guessed: "warn", risky: "warn", unverified: "warn" };

export function OutreachView({ account, track, setAccount }: { account: Account; track: Tracker; setAccount?: (a: Account) => void }) {
  const [testing, setTesting] = useState(false);
  const selfTest = async () => {
    setTesting(true);
    try { const a = await api.testEmail(); setAccount?.(a); toast.success("Test email sent to yourself: sending works"); }
    catch (e) { toast.error(errText(e)); } finally { setTesting(false); }
  };
  const [rows, setRows] = useState<ColdRow[]>([]);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState("");
  const [src, setSrc] = useState<"theme" | "paste" | "inbox" | "list">("theme");
  const [text, setText] = useState("");
  const [limit, setLimit] = useState(30);
  const [filter, setFilter] = useState("todo");
  const [confirm, setConfirm] = useState(false);

  const load = useCallback(() => { api.cold().then(setRows).catch((e) => toast.error(errText(e))); }, []);
  useEffect(() => { load(); const id = setInterval(load, 6000); return () => clearInterval(id); }, [load]);

  const add = async () => {
    try {
      const { task } = await api.coldAdd(src, text, limit);
      track(task, (t) => {
        const r = t.result as { added: number; duplicate: number; found: number; results?: number; engines?: string[] };
        toast.success(`${r.added} companies added`, { description: `${r.found} found${r.results !== undefined ? ` in ${r.results} search results (${r.engines?.join(", ")})` : ""}, ${r.duplicate} already in the list` });
        load();
      });
    } catch (e) { toast.error(errText(e)); }
  };
  const process = async (ids: string[], redo = false) => {
    try { track((await api.coldProcess(ids, redo)).task, (t) => { const r = t.result as { drafted: number; error: number }; toast.success(`${r.drafted} drafts ready`, { description: r.error ? `${r.error} stopped: open them to see why` : undefined }); load(); }); load(); }
    catch (e) { toast.error(errText(e)); }
  };
  const send = async (ids: string[]) => {
    if (!account.test_ok) { toast.error("Send yourself a test email first (button at the top of this page)"); return; }
    try {
      const r = await api.coldSend(ids, confirm);
      if (r.queued) toast.success(`${r.queued} queued`, { description: "Sent within today's cap, 90-300 s apart." });
      if (r.skipped.length) toast.warning(`${r.skipped.length} not queued`, { description: r.skipped.join("\n") });
      if (r.task) track(r.task, load);
      load();
    } catch (e) { toast.error(errText(e)); }
  };
  const followups = async () => {
    try { track((await api.coldFollowups()).task, (t) => { toast.success(`${(t.result as { drafted: number }).drafted} follow-ups drafted`); load(); }); }
    catch (e) { toast.error(errText(e)); }
  };

  const readyRows = rows.filter((r) => r.status === "drafted" && r.to && !r.blocks);
  const unsure = readyRows.filter((r) => ["guessed", "risky", "unverified"].includes(r.to_status)).length;
  const shown = rows.filter((r) => filter === "all" ? true : filter === "todo" ? ["new", "drafted", "error", "researching"].includes(r.status)
    : filter === "sent" ? ["queued", "sent", "replied", "bounced", "failed", "followed up"].includes(r.status) : r.status === filter);
  const ids = [...sel].filter((id) => rows.some((r) => r.id === id));
  const toggle = (id: string) => { const n = new Set(sel); if (n.has(id)) n.delete(id); else n.add(id); setSel(n); };
  const count = (f: (r: ColdRow) => boolean) => rows.filter(f).length;

  return (
    <section className="hunt-view" aria-label="Outreach">
      <div className="hunt-view-heading">
        <div>
          <p className="hunt-eyebrow">COLD EMAIL</p>
          <h1>Write to companies<span>.</span></h1>
          <p className="hunt-view-subtitle">Pick companies, and for each one Hunt reads its website, finds the founders, engineering leads and their addresses,
            and writes an email about what that company is building and how your resume fits it. Every claim is checked against their pages and your resume.
            Nothing is sent until you press Send.</p>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={load}><RefreshCw size={13} /> Refresh</Button>
      </div>

      <div className="hx-panel">
        <div className="hx-row">
          <strong>Add companies</strong>
          {([["theme", "Find by theme", Search], ["paste", "Paste names / websites", Building2], ["inbox", "From my Inbox jobs", Mail], ["list", "From the 2,500-employer list", Users]] as const).map(([k, label, Icon]) => (
            <Button key={k} type="button" size="sm" variant={src === k ? "default" : "outline"} onClick={() => setSrc(k)}><Icon size={12} /> {label}</Button>
          ))}
        </div>
        {src === "theme" ? <Input className="hx-input" value={text} onChange={(e) => setText(e.target.value)} placeholder="e.g. AI agents startups in Bangalore · fintech infrastructure India · robotics startups Europe" /> : null}
        {src === "paste" ? <Textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder={"One per line: a name, a website, or both\nTrovex https://trovex.ai\nsarvam.ai\nRazorpay"} /> : null}
        {src === "list" ? <Input className="hx-input" value={text} onChange={(e) => setText(e.target.value)} placeholder="Filter by name, comma separated (empty = first N)" /> : null}
        {src === "inbox" ? <p className="hx-help">Every distinct company behind the jobs in your Inbox.</p> : null}
        <div className="hx-row">
          <label className="hx-help">Up to <Input className="hx-input hx-input--short" type="number" min={1} max={300} value={limit} onChange={(e) => setLimit(Number(e.target.value) || 30)} /> companies</label>
          <Button type="button" size="sm" className="hunt-primary-button" disabled={(src === "theme" || src === "paste") && !text.trim()} onClick={add}>Add</Button>
        </div>
      </div>

      <div className="hx-row hx-mt">
        {([["todo", `To do (${count((r) => ["new", "drafted", "error", "researching"].includes(r.status))})`], ["drafted", `Drafts (${count((r) => r.status === "drafted")})`],
          ["sent", `Sent (${count((r) => ["queued", "sent", "replied", "bounced", "failed", "followed up"].includes(r.status))})`], ["replied", `Replied (${count((r) => r.status === "replied")})`],
          ["skipped", "Skipped"], ["all", `All (${rows.length})`]] as const).map(([k, l]) => (
          <Button key={k} type="button" size="sm" variant={filter === k ? "default" : "ghost"} onClick={() => setFilter(k)}>{l}</Button>
        ))}
        <span style={{ flex: 1 }} />
        <Button type="button" size="sm" variant="outline" disabled={!ids.length} onClick={() => process(ids)}><Sparkles size={12} /> Research + draft ({ids.length})</Button>
        <Button type="button" size="sm" className="hunt-primary-button" disabled={!ids.length || !account.test_ok} onClick={() => send(ids)}><Send size={12} /> Send selected</Button>
        <Button type="button" size="sm" variant="ghost" onClick={() => api.coldStop().then(() => toast("Stopping after the current company"))}>Stop</Button>
        <Button type="button" size="sm" variant="ghost" onClick={followups}>Draft follow-ups (no reply in 4 days)</Button>
      </div>
      <label className="hx-help hx-row"><input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} />
        I confirm unverified (guessed) addresses for this send. Verified and published addresses never need this.</label>
      {!account.test_ok ? (
        <div className="fd-alert hx-mt">One-time check before your first send: email yourself a test so we know Gmail sending works.
          <div className="fd-inline"><button type="button" className="fd-primary" disabled={testing} onClick={selfTest}>{testing ? "Sending…" : "Send me a test email"}</button></div></div>
      ) : null}
      {readyRows.length ? (
        <div className="hx-row hx-mt">
          <button type="button" className="fd-primary" disabled={!account.test_ok} onClick={() => send(readyRows.map((r) => r.id))}>
            <Send size={14} /> Send all ready ({readyRows.length})</button>
          <span className="hx-help">{readyRows.length} drafted emails with an address and no blocking problem.
            {unsure ? ` ${unsure} use a guessed address and are only sent if you tick the confirm box above.` : ""}</span>
        </div>
      ) : null}

      {shown.length ? (
        <table className="hx-table hx-mt">
          <thead><tr>
            <th><input type="checkbox" aria-label="Select all" checked={shown.length > 0 && shown.every((r) => sel.has(r.id))}
              onChange={(e) => setSel(e.target.checked ? new Set([...sel, ...shown.map((r) => r.id)]) : new Set([...sel].filter((id) => !shown.some((r) => r.id === id))))} /></th>
            <th>Company</th><th>Fit</th><th>To</th><th>Email</th><th>Status</th><th></th>
          </tr></thead>
          <tbody>
            {shown.map((r) => (
              <tr key={r.id} className={open === r.id ? "is-open" : ""}>
                <td><input type="checkbox" checked={sel.has(r.id)} onChange={() => toggle(r.id)} aria-label={`Select ${r.company}`} /></td>
                <td><button type="button" className="hx-title-link" onClick={() => setOpen(open === r.id ? "" : r.id)}>{r.company}</button>
                  <div className="hx-sub">{r.domain || "website not found yet"} · {r.source}{r.job ? ` · job: ${r.job}` : ""}</div>
                  {r.what ? <div className="hx-sub">{r.what}</div> : null}</td>
                <td>{r.fit ?? "–"}</td>
                <td className="hx-sub">{r.to || (r.contacts ? `${r.contacts} addresses` : "–")}{r.to ? <> <span className={`hx-badge is-${ADDR[r.to_status] ?? ""}`}>{r.to_status}</span></> : null}
                  {r.people ? <div>{r.people} people</div> : null}</td>
                <td className="hx-sub">{r.subject || "–"}{r.blocks ? <div className="hx-bad-text">{r.blocks} blocking check(s)</div> : r.warns ? <div>{r.warns} warning(s)</div> : null}</td>
                <td><span className={`hx-badge is-${BADGE[r.status] ?? ""}`}>{STATUS[r.status] ?? r.status}</span>
                  {r.error ? <div className="hx-sub hx-bad-text">{r.error.slice(0, 120)}</div> : null}
                  {r.sent_at ? <div className="hx-sub">{new Date(r.sent_at).toLocaleString()}</div> : null}</td>
                <td>
                  {r.status === "drafted" ? (
                    r.to ? <Button type="button" size="sm" className="hunt-primary-button" disabled={!!r.blocks || !account.test_ok}
                      title={r.blocks ? "Fix the blocking checks first (open the company)" : !account.test_ok ? "Send yourself a test email first" : `Send to ${r.to}`}
                      onClick={() => {
                        const unsureOne = ["guessed", "risky", "unverified"].includes(r.to_status);
                        if (unsureOne && !confirm && !window.confirm(`${r.to} is a guessed address. A bounce hurts your Gmail reputation. Send anyway?`)) return;
                        void (async () => {
                          try {
                            const res = await api.coldSend([r.id], unsureOne);
                            if (res.queued) toast.success(`Queued to ${r.to}`); else toast.warning("Not queued", { description: res.skipped.join("; ") });
                            if (res.task) track(res.task, load);
                            load();
                          } catch (e) { toast.error(errText(e)); }
                        })();
                      }}><Send size={12} /> Send</Button>
                      : <Button type="button" size="sm" variant="outline" onClick={() => setOpen(r.id)}>Add address</Button>
                  ) : r.status === "new" || r.status === "error" ? (
                    <Button type="button" size="sm" variant="outline" onClick={() => process([r.id], r.status === "error")}><Sparkles size={12} /> Write</Button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : <p className="hx-help hx-mt">No companies here yet. Add some above, select them, then click Research + draft.</p>}

      {open ? <LeadPanel id={open} account={account} track={track} onChange={load} onClose={() => setOpen("")} process={process} send={send} /> : null}
    </section>
  );
}

export function LeadPanel({ id, account, track, onChange, onClose, process, send }: {
  id: string; account: Account; track: Tracker; onChange: () => void; onClose: () => void;
  process: (ids: string[], redo?: boolean) => void; send: (ids: string[]) => void;
}) {
  const [l, setL] = useState<ColdLead | null>(null);
  const [e, setE] = useState({ to: "", subject: "", body: "", greeting: "" });
  const [note, setNote] = useState("");
  const [testTo, setTestTo] = useState("");
  const [fu, setFu] = useState("");

  const load = useCallback(() => {
    api.coldLead(id).then((x) => {
      setL(x);
      if (x.draft) setE({ to: x.draft.to, subject: x.draft.subject, body: x.draft.body, greeting: x.draft.greeting });
      setFu(x.followup?.body ?? "");
    }).catch((err) => toast.error(errText(err)));
  }, [id]);
  useEffect(() => { load(); }, [load]);
  if (!l) return null;
  const d = l.draft, r = l.research;
  const locked = !!d?.queued;

  const save = async () => { try { setL(await api.coldEdit(id, e)); toast.success("Saved, checks updated"); onChange(); } catch (x) { toast.error(errText(x)); } };
  const rewrite = async () => { try { track((await api.coldRewrite(id, e.to, note)).task, () => { load(); onChange(); }); } catch (x) { toast.error(errText(x)); } };
  const test = async () => { try { await api.coldEdit(id, e); await api.coldTest(id, testTo); toast.success(`Sent to ${testTo}`, { description: "Check which folder it lands in (Inbox / Promotions / Spam)." }); } catch (x) { toast.error(errText(x)); } };
  const skip = async () => { try { await api.coldEdit(id, { status: "skipped" }); onChange(); onClose(); } catch (x) { toast.error(errText(x)); } };
  const del = async () => { try { await api.coldDelete(id); onChange(); onClose(); } catch (x) { toast.error(errText(x)); } };
  const sendFu = async () => {
    try { await api.coldEdit(id, { followup_body: fu }); track((await api.coldFollowupSend(id)).task, () => { load(); onChange(); }); toast.success("Follow-up queued in the same thread"); }
    catch (x) { toast.error(errText(x)); }
  };

  return (
    <div className="hx-panel hx-mt">
      <div className="hx-row"><h2>{l.company}</h2>
        {l.domain ? <a href={`https://${l.domain}`} target="_blank" rel="noreferrer">{l.domain} <ArrowUpRight size={11} /></a> : null}
        {l.fit ? <span className="hx-badge">fit {l.fit.score}/100</span> : null}
        <span style={{ flex: 1 }} /><Button type="button" size="sm" variant="ghost" onClick={onClose}><X size={13} /></Button></div>
      {l.error ? <p className="hx-result is-bad">{l.error}</p> : null}

      {r ? (
        <div className="hx-cols">
          <div>
            <strong className="hx-sub">What they do</strong><p>{r.what_they_do}</p>
            <strong className="hx-sub">Goals</strong><p>{r.goals}</p>
            {r.recent ? <><strong className="hx-sub">Recent</strong><p>{r.recent}</p></> : null}
            {l.fit?.reason ? <><strong className="hx-sub">How you fit</strong><p>{l.fit.reason}</p></> : null}
            {r.tech?.length ? <p className="hx-sub">{r.tech.join(" · ")}</p> : null}
            <details className="hx-details"><summary>{r.facts.length} verified quotes · {r.pages.length} pages read</summary>
              {r.facts.map((f, i) => <p key={i} className="hx-sub">“{f.quote}” <a href={f.url} target="_blank" rel="noreferrer">source</a></p>)}
              {r.pages.map((p) => <div key={p.url} className="hx-sub"><a href={p.url} target="_blank" rel="noreferrer">{p.title || p.url}</a></div>)}
            </details>
          </div>
          <div>
            <strong className="hx-sub">People ({l.people.length})</strong>
            {l.people.length ? l.people.map((p) => (
              <div key={p.name} className="hx-sub"><b>{p.name}</b> · {p.title} · {p.url ? <a href={p.url} target="_blank" rel="noreferrer">{p.source}</a> : p.source}</div>
            )) : <p className="hx-help">None found.</p>}
            <strong className="hx-sub hx-mt">Addresses ({l.contacts.length}) · click one to use it</strong>
            {l.contacts.map((c) => (
              <div key={c.email} className="hx-sub">
                <button type="button" className="hx-title-link" disabled={locked} onClick={() => setE({ ...e, to: c.email, greeting: c.name ? c.name.split(" ")[0] : e.greeting })}>{c.email}</button>
                {" "}<span className={`hx-badge is-${ADDR[c.status] ?? ""}`}>{c.status}</span> {c.name ? `${c.name} · ` : ""}{c.source}{c.verify_note ? ` · ${c.verify_note}` : ""}
              </div>
            ))}
          </div>
        </div>
      ) : <p className="hx-help">Not researched yet.</p>}

      {d ? (
        <>
          <div className="hx-row">
            <label className="hx-field" style={{ flex: 2 }}><span>To</span><Input className="hx-input" value={e.to} disabled={locked} onChange={(x) => setE({ ...e, to: x.target.value })} /></label>
            <label className="hx-field" style={{ flex: 1 }}><span>Greeting (Hi …,)</span><Input className="hx-input" value={e.greeting} disabled={locked} onChange={(x) => setE({ ...e, greeting: x.target.value })} /></label>
          </div>
          <label className="hx-field"><span>Subject</span><Input className="hx-input" value={e.subject} disabled={locked} onChange={(x) => setE({ ...e, subject: x.target.value })} /></label>
          <Textarea rows={10} value={e.body} disabled={locked} onChange={(x) => setE({ ...e, body: x.target.value })} />
          <p className="hx-help">{e.body.split(/\s+/).filter(Boolean).length} words · written by {d.model} · {d.similarity}% similar to your closest other email · "Hi {e.greeting}," your name and signature (links + opt-out line) are added when sent.</p>
          {d.issues.length ? <ul className="hx-issues">{d.issues.map((i) => <li key={i}>{i}</li>)}</ul> : null}
          {d.evidence?.length ? <div className="hx-evidence">{d.evidence.map(([k, v]) => <p key={k}><span>{k}</span>“{v}”</p>)}</div> : null}
          <div className="hx-evidence"><strong className="hx-sub">Spam & deliverability checks</strong>
            {d.checks.map((c, i) => <p key={i}><span className={`hx-badge is-${c.level === "block" ? "failed" : c.level === "warn" ? "warn" : "ok"}`}>{c.level}</span>{c.msg}</p>)}</div>
          {locked ? <p className="hx-result is-ok">{d.sent_at ? `Sent ${new Date(d.sent_at).toLocaleString()}` : "Queued for sending"}{d.send_error ? ` · ${d.send_error}` : ""}</p> : (
            <>
              <div className="hx-row">
                <Button type="button" size="sm" variant="outline" onClick={save}>Save + recheck</Button>
                <Input className="hx-input" style={{ maxWidth: 320 }} value={note} onChange={(x) => setNote(x.target.value)} placeholder="Rewrite note, e.g. 'mention my RAG project'" />
                <Button type="button" size="sm" variant="outline" onClick={rewrite}><Sparkles size={12} /> Rewrite</Button>
              </div>
              <div className="hx-row">
                <Input className="hx-input" style={{ maxWidth: 320 }} value={testTo} onChange={(x) => setTestTo(x.target.value)} placeholder="test address (mail-tester.com or another inbox)" />
                <Button type="button" size="sm" variant="outline" disabled={!testTo.includes("@")} onClick={test}><FlaskConical size={12} /> Send test</Button>
                <span style={{ flex: 1 }} />
                <Button type="button" size="sm" className="hunt-primary-button" disabled={!account.test_ok || !e.to}
                  title={!e.to ? "Add an address first" : !account.test_ok ? "Send yourself a test email first (Activity → Emails)" : ""}
                  onClick={async () => { await save(); send([id]); }}><Send size={12} /> Send to {e.to || "…"}</Button>
                <Button type="button" size="sm" variant="ghost" onClick={skip}>Skip company</Button>
                <Button type="button" size="sm" variant="ghost" onClick={del}><Trash2 size={12} /></Button>
              </div>
            </>
          )}
        </>
      ) : (
        <div className="hx-row">
          <Button type="button" size="sm" className="hunt-primary-button" onClick={() => process([id])}><Sparkles size={12} /> Research + draft</Button>
          <Button type="button" size="sm" variant="ghost" onClick={del}><Trash2 size={12} /> Remove</Button>
        </div>
      )}
      {d && !locked ? null : r ? <Button type="button" size="sm" variant="ghost" onClick={() => process([id], true)}>Research again</Button> : null}

      {l.followup ? (
        <div className="hx-panel">
          <strong>Follow-up (sent as a reply in the same thread)</strong>
          <Textarea rows={4} value={fu} disabled={l.followup.queued} onChange={(x) => setFu(x.target.value)} />
          {l.followup.issues.length ? <ul className="hx-issues">{l.followup.issues.map((i) => <li key={i}>{i}</li>)}</ul> : null}
          {l.followup.queued ? <span className="hx-result is-ok">Queued</span> : <Button type="button" size="sm" className="hunt-primary-button" onClick={sendFu}><Send size={12} /> Send follow-up</Button>}
        </div>
      ) : null}

      <details className="hx-details"><summary>Log</summary><pre className="hx-log">{l.log.join("\n")}</pre></details>
    </div>
  );
}
