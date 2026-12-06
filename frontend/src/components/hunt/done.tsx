import { useEffect, useState } from "react";
import { ArrowUpRight, Mail, RefreshCw, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { api, errText, shotUrl, type Account, type Application, type Draft, type SentRow } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import type { Tracker } from "@/components/hunt/feed-app";

const LABEL: Record<string, string> = { submitted: "Submitted", ready_for_review: "Waiting for review", needs_me: "Needs you",
  failed: "Failed", skipped: "Skipped", handed_over: "Handed over" };

function when(iso: string) {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export function DoneView({ account, track }: { account: Account; track: Tracker }) {
  const [apps, setApps] = useState<Application[]>([]);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [sent, setSent] = useState<SentRow[]>([]);
  const [open, setOpen] = useState<string>("");
  const [emails, setEmails] = useState<Record<string, string>>({});

  const load = () => {
    api.applications().then(setApps).catch((e) => toast.error(errText(e)));
    api.drafts().then(setDrafts).catch(() => undefined);
    api.sent().then(setSent).catch(() => undefined);
  };
  useEffect(() => { load(); }, []);

  const draft = async (a: Application) => {
    try {
      const { task } = await api.followup(a.id, emails[a.id] ?? a.contact_email);
      track(task, (t) => {
        const r = t.result as { error: string };
        if (r.error) toast.error(r.error); else toast.success("Follow-up drafted");
        setOpen(a.id); load();
      });
    } catch (e) { toast.error(errText(e)); }
  };
  const sync = async () => { try { track((await api.sync()).task, () => { toast.success("Replies and bounces updated"); load(); }); } catch (e) { toast.error(errText(e)); } };

  return (
    <section className="hunt-view" aria-label="Done">
      <div className="hunt-view-heading">
        <div>
          <p className="hunt-eyebrow">DONE</p>
          <h1>Applications<span>.</span></h1>
          <p className="hunt-view-subtitle">Every application the bot touched, with its status and screenshots. Submitted ones with a contact email can get a follow-up.</p>
        </div>
        <Button type="button" variant="outline" size="sm" onClick={load}><RefreshCw size={13} /> Refresh</Button>
      </div>
      {apps.length ? (
        <table className="hx-table hx-mt">
          <thead><tr><th>Job</th><th>Status</th><th>When</th><th>Screenshots</th><th>Follow-up</th></tr></thead>
          <tbody>
            {apps.map((a) => {
              const d = drafts.find((x) => x.id === a.id);
              return (
                <tr key={a.id}>
                  <td><a className="hx-title-link" href={a.url} target="_blank" rel="noreferrer">{a.title} <ArrowUpRight size={11} /></a>
                    <div className="hx-sub">{a.company} · {a.ats || "?"} · {a.mode}</div>
                    {a.error ? <div className="hx-sub hx-bad-text">{a.error}</div> : null}
                    <details className="hx-details"><summary>{a.filled.length} fields filled · log</summary>
                      <pre className="hx-log">{a.filled.join("\n")}{"\n\n"}{a.log.join("\n")}</pre>
                      {a.cover_letter ? <><strong className="hx-sub">Cover letter</strong><pre className="hx-log">{a.cover_letter}</pre></> : null}
                    </details>
                  </td>
                  <td><span className={`hx-badge is-${a.status}`}>{LABEL[a.status] ?? a.status}</span></td>
                  <td className="hx-sub">{when(a.finished_at || a.created_at)}</td>
                  <td className="hx-thumbs">
                    {a.screenshot ? <a href={shotUrl(a.screenshot)} target="_blank" rel="noreferrer"><img src={shotUrl(a.screenshot)} alt="Filled form" /></a> : null}
                    {a.confirm_shot ? <a href={shotUrl(a.confirm_shot)} target="_blank" rel="noreferrer"><img src={shotUrl(a.confirm_shot)} alt="Confirmation" /></a> : null}
                  </td>
                  <td>
                    {a.status !== "submitted" ? <span className="hx-help">after submit</span> : d ? (
                      <Button type="button" size="sm" variant="outline" onClick={() => setOpen(open === a.id ? "" : a.id)}><Mail size={12} /> {d.queued ? "Queued" : "Draft"}</Button>
                    ) : (
                      <div className="hx-row">
                        <Input className="hx-input hx-input--short" placeholder="contact email" value={emails[a.id] ?? a.contact_email}
                          onChange={(e) => setEmails({ ...emails, [a.id]: e.target.value })} />
                        <Button type="button" size="sm" variant="outline" disabled={!(emails[a.id] ?? a.contact_email)} onClick={() => draft(a)}>Draft follow-up</Button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : <p className="hx-help hx-mt">Nothing yet.</p>}

      {open && drafts.find((d) => d.id === open) ? (
        <DraftEditor d={drafts.find((d) => d.id === open)!} account={account} track={track} onChange={load} />
      ) : null}

      <div className="hx-panel hx-mt">
        <div className="hx-row"><h2>Sent follow-ups ({sent.length})</h2>
          <Button type="button" size="sm" variant="ghost" onClick={sync}><RefreshCw size={12} /> Check replies & bounces</Button></div>
        {sent.length ? (
          <table className="hx-table hx-table--dense"><tbody>
            {sent.map((s, i) => (
              <tr key={i}><td>{s.company}<div className="hx-sub">{s.email}</div></td><td className="hx-sub">{s.subject}</td>
                <td><span className={`hx-badge is-${s.status}`}>{s.bounced ? "bounced" : s.replied ? "replied" : s.status}</span></td>
                <td className="hx-sub">{s.sent_at ? when(s.sent_at) : "queued"}</td></tr>
            ))}
          </tbody></table>
        ) : <p className="hx-help">None yet.</p>}
      </div>
    </section>
  );
}

function DraftEditor({ d, account, track, onChange }: { d: Draft; account: Account; track: Tracker; onChange: () => void }) {
  const [e, setE] = useState({ to: d.to ?? "", subject: d.subject ?? "", body: d.body ?? "" });
  useEffect(() => { setE({ to: d.to ?? "", subject: d.subject ?? "", body: d.body ?? "" }); }, [d.id, d.body, d.subject, d.to]);
  const save = async () => { try { await api.editDraft(d.id, e); toast.success("Saved"); onChange(); } catch (x) { toast.error(errText(x)); } };
  const send = async () => {
    try {
      await api.editDraft(d.id, e);
      const r = await api.send([d.id]);
      toast.success(`${r.queued} queued`, { description: r.skipped.join("; ") || "Sends within today's cap with a random gap." });
      track(r.task, onChange);
      onChange();
    } catch (x) { toast.error(errText(x)); }
  };
  const del = async () => { try { await api.deleteDraft(d.id); onChange(); } catch (x) { toast.error(errText(x)); } };
  if (d.error) return <div className="hx-panel hx-mt"><p className="hx-result is-bad">{d.error}</p><Button type="button" size="sm" variant="ghost" onClick={del}>Delete</Button></div>;
  return (
    <div className="hx-panel hx-mt">
      <h2>Follow-up to {d.job.company} · {d.job.title}</h2>
      <label className="hx-field"><span>To</span><Input className="hx-input" value={e.to} onChange={(x) => setE({ ...e, to: x.target.value })} disabled={d.queued} /></label>
      <label className="hx-field"><span>Subject</span><Input className="hx-input" value={e.subject} onChange={(x) => setE({ ...e, subject: x.target.value })} disabled={d.queued} /></label>
      <Textarea rows={9} value={e.body} onChange={(x) => setE({ ...e, body: x.target.value })} disabled={d.queued} />
      {d.issues?.length ? <ul className="hx-issues">{d.issues.map((i) => <li key={i}>{i}</li>)}</ul> : null}
      {d.evidence?.length ? <div className="hx-evidence">{d.evidence.map(([k, v]) => <p key={k}><strong>{k}:</strong> “{v}”</p>)}</div> : null}
      <p className="hx-help">Written by {d.model}. Your footer (name, links, unsubscribe line) is added when sent.</p>
      {d.queued ? <span className="hx-result is-ok">Queued for sending</span> : (
        <div className="hx-row">
          <Button type="button" size="sm" variant="outline" onClick={save}>Save</Button>
          <Button type="button" size="sm" className="hunt-primary-button" disabled={!account.test_ok} onClick={send}><Send size={13} /> Send</Button>
          <Button type="button" size="sm" variant="ghost" onClick={del}><Trash2 size={13} /> Delete</Button>
          {!account.test_ok ? <span className="hx-result is-bad">Send a test email first (Settings → Sending)</span> : null}
        </div>
      )}
    </div>
  );
}
