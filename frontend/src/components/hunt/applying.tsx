import { useEffect, useState } from "react";
import { Bot, Check, Pause, Send, SkipForward, X } from "lucide-react";
import { toast } from "sonner";

import { api, errText, shotUrl, type AppState, type BotStatus } from "@/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

const KIND: Record<string, string> = { captcha: "CAPTCHA", login: "Login wall", question: "Question", salary_visa: "Salary / visa question",
  review: "Review before submit", handover: "Over to you", error: "Error" };

export function ApplyingView({ st, refreshState }: { st: AppState | null; refreshState: () => Promise<void> }) {
  const [b, setB] = useState<BotStatus | null>(null);
  const [answer, setAnswer] = useState("");
  const [save, setSave] = useState(true);
  const [busy, setBusy] = useState(false);

  const load = () => api.botStatus().then(setB).catch(() => undefined);
  useEffect(() => { void load(); const id = setInterval(load, 2000); return () => clearInterval(id); }, []);
  useEffect(() => { setAnswer(""); }, [b?.needs?.id]);

  const respond = async (action: string, text = "") => {
    setBusy(true);
    try { await api.respond(action, text, save); await load(); } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  const setMode = async (mode: "review" | "auto") => {
    if (mode === "auto" && !window.confirm("Auto-submit sends applications without showing them to you first. Pauses for CAPTCHAs, salary/visa and unknown questions still happen. Turn it on?")) return;
    try { await api.setMode(mode); await load(); void refreshState(); } catch (e) { toast.error(errText(e)); }
  };
  const n = b?.needs;
  const mode = b?.mode ?? st?.apply_mode ?? "review";

  return (
    <section className="hunt-view" aria-label="Applying">
      <div className="hunt-view-heading">
        <div>
          <p className="hunt-eyebrow">APPLY BOT</p>
          <h1>{b?.running ? "Applying" : "Idle"}<span>.</span></h1>
          <p className="hunt-view-subtitle">{b?.message || "Queue jobs from the Inbox with Apply."} · {b?.today ?? 0}/{b?.cap ?? 50} submitted today · stops after 3 failures in a row · 20–60 s between applications</p>
        </div>
        <div className="hx-row">
          <div className="hx-seg">
            <button type="button" className={mode === "review" ? "is-on" : ""} onClick={() => setMode("review")}>Review before submit</button>
            <button type="button" className={mode === "auto" ? "is-on" : ""} onClick={() => setMode("auto")}>Auto-submit</button>
          </div>
          {b?.running ? <Button type="button" variant="outline" size="sm" onClick={() => api.stopBot().then(load)}><Pause size={13} /> Stop queue</Button> : null}
        </div>
      </div>

      {n ? (
        <div className="hx-panel hx-needs hx-mt">
          <div className="hx-row"><span className="hx-badge is-needs_me">{KIND[n.kind] ?? n.kind}</span>
            <strong>{n.job.title}</strong><span className="hx-help">{n.job.company}</span></div>
          <p className="hx-question">{n.question}</p>
          {n.detail ? <p className="hx-help">{n.detail}</p> : null}
          {["question", "salary_visa"].includes(n.kind) ? (
            <>
              {n.options.length ? (
                <div className="hx-row">{n.options.filter((o) => o && !/^(select|choose)/i.test(o)).slice(0, 30).map((o) => (
                  <button key={o} type="button" className={`hx-chip${answer === o ? " is-on" : ""}`} onClick={() => setAnswer(o)}>{o}</button>
                ))}</div>
              ) : null}
              <Textarea rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} placeholder="Your answer" />
              <label className="hx-check"><input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} /> Save to my answer bank and reuse it</label>
              <div className="hx-row">
                <Button type="button" size="sm" className="hunt-primary-button" disabled={busy || !answer.trim()} onClick={() => respond("answer", answer)}><Check size={13} /> Use this answer</Button>
                <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => respond("skip")}><SkipForward size={13} /> Skip this job</Button>
              </div>
            </>
          ) : n.kind === "review" ? (
            <div className="hx-row">
              <Button type="button" size="sm" className="hunt-primary-button" disabled={busy} onClick={() => respond("submit")}><Send size={13} /> Submit</Button>
              <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => respond("submitted_by_me")}><Check size={13} /> I submitted it myself</Button>
              <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => respond("skip")}><X size={13} /> Don't submit</Button>
            </div>
          ) : (
            <div className="hx-row">
              {n.kind !== "handover" ? <Button type="button" size="sm" className="hunt-primary-button" disabled={busy} onClick={() => respond("continue")}><Check size={13} /> Done, continue</Button> : null}
              {n.kind === "handover" ? <Button type="button" size="sm" className="hunt-primary-button" disabled={busy} onClick={() => respond("submitted_by_me")}><Check size={13} /> I submitted it myself</Button> : null}
              <Button type="button" size="sm" variant="ghost" disabled={busy} onClick={() => respond("skip")}><SkipForward size={13} /> Skip this job</Button>
            </div>
          )}
          {n.screenshot ? <a href={shotUrl(n.screenshot)} target="_blank" rel="noreferrer"><img className="hx-shot" src={shotUrl(n.screenshot)} alt="Screenshot of the form" /></a> : null}
        </div>
      ) : null}

      {b?.current ? (
        <div className="hx-panel hx-mt">
          <h2><Bot size={14} /> Now: {b.current.ats || "opening"} · {b.current.status}</h2>
          {b.current.apply_url ? <a className="hx-sub hx-url" href={b.current.apply_url} target="_blank" rel="noreferrer">{b.current.apply_url}</a> : null}
          <pre className="hx-log">{(b.current.log ?? []).slice(-25).join("\n")}</pre>
        </div>
      ) : null}

      <div className="hx-panel hx-mt">
        <h2>Queue ({b?.queue.length ?? 0}){b?.next_in ? ` · next in ${b.next_in}s` : ""}</h2>
        {b?.queue.length ? (
          <table className="hx-table">
            <tbody>{b.queue.map((j) => (
              <tr key={j.key}><td><a className="hx-title-link" href={j.url} target="_blank" rel="noreferrer">{j.title}</a><div className="hx-sub">{j.company}</div></td>
                <td><Button type="button" size="sm" variant="ghost" onClick={() => api.unqueue([j.key]).then(load)}><X size={12} /> Remove</Button></td></tr>
            ))}</tbody>
          </table>
        ) : <p className="hx-help">Empty. Select jobs in the Inbox and click Apply.</p>}
      </div>
    </section>
  );
}
