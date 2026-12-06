import { useState } from "react";
import { Check, Mail, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Account, type Me } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ProfileForm } from "@/components/hunt/profile-form";
import { PasswordChecklist, passwordOk } from "@/components/hunt/password-rules";
import { GmailHelp, OPTIONAL_KEYS, SecretRow } from "@/components/hunt/secrets";
import { ExtensionPanel } from "@/components/hunt/extension-panel";
import { AnswerBank } from "@/components/hunt/answer-bank";

export function SettingsView({ me, account, setAccount, onDeleted }: {
  me: Me; account: Account; setAccount: (a: Account) => void; onDeleted: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState(false);

  const sendTest = async () => {
    setBusy(true);
    try { setAccount(await api.testEmail()); toast.success("Test email sent. Check your inbox."); }
    catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  const del = async () => {
    setBusy(true);
    try { await api.deleteAccount(pw); onDeleted(); }
    catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };

  return (
    <section className="hunt-view" aria-label="Settings">
      <div className="hunt-section-heading">
        <div>
          <p className="hunt-eyebrow">ACCOUNT</p>
          <h1>Settings<span>.</span></h1>
          <p className="hunt-view-subtitle">Signed in as {account.email}. Keys are stored encrypted and never shown again.</p>
        </div>
      </div>

      <div className="hx-settings">
        <div className="hx-panel">
          <h2>Profile</h2>
          <ProfileForm account={account} onChange={setAccount} />
        </div>

        <AnswerBank />

        <div className="hx-panel">
          <h2>Sending</h2>
          <GmailHelp link={me.links.GMAIL_APP_PASSWORD} />
          <SecretRow name="GMAIL_APP_PASSWORD" account={account} link={me.links.GMAIL_APP_PASSWORD} onChange={setAccount} />
          <div className="hx-row">
            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={sendTest}><Mail /> Send test email to myself</Button>
            {account.test_ok
              ? <span className="hx-result is-ok"><Check size={12} /> Sending unlocked</span>
              : <span className="hx-result is-bad">Sending is locked until a test email goes through.</span>}
          </div>
        </div>

        <div className="hx-panel">
          <h2>API keys</h2>
          <SecretRow name="GROQ_API_KEY" account={account} link={me.links.GROQ_API_KEY} onChange={setAccount} />
          {OPTIONAL_KEYS.map((k) => <SecretRow key={k} name={k} account={account} link={me.links[k]} onChange={setAccount} />)}
        </div>

        <ExtensionPanel />

        <ChangePassword email={account.email} />

        <div className="hx-panel hx-danger">
          <h2>Delete my account and all data</h2>
          <p className="hx-help">Deletes your login, resume, jobs, applications, screenshots, answer bank, browser profile, drafts, sent log and every saved key from this server. This can't be undone.</p>
          {confirm ? (
            <div className="hx-row">
              <Input type="password" placeholder="Your password" value={pw} onChange={(e) => setPw(e.target.value)} className="hx-input hx-input--short" />
              <Button type="button" variant="destructive" size="sm" disabled={!pw || busy} onClick={del}><Trash2 /> Delete everything</Button>
              <Button type="button" variant="ghost" size="sm" onClick={() => { setConfirm(false); setPw(""); }}>Cancel</Button>
            </div>
          ) : (
            <Button type="button" variant="outline" size="sm" className="hx-danger-btn" onClick={() => setConfirm(true)}><Trash2 /> Delete my account</Button>
          )}
        </div>
      </div>
    </section>
  );
}

function ChangePassword({ email }: { email: string }) {
  const [cur, setCur] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (next !== again) { toast.error("The two new passwords don't match"); return; }
    setBusy(true);
    try {
      await api.changePassword(cur, next);
      setCur(""); setNext(""); setAgain("");
      toast.success("Password changed. Other devices were signed out.");
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-panel">
      <h2>Change password</h2>
      <div className="hx-grid">
        <label className="hx-field"><span>Current password</span>
          <Input type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} className="hx-input" />
        </label>
        <span />
        <label className="hx-field"><span>New password</span>
          <Input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className="hx-input" />
        </label>
        <label className="hx-field"><span>Repeat new password</span>
          <Input type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} className="hx-input" />
        </label>
      </div>
      {next ? <PasswordChecklist password={next} email={email} confirm={again} /> : null}
      <Button type="button" size="sm" className="hunt-primary-button hx-self-start" disabled={!cur || !passwordOk(next, email) || next !== again || busy} onClick={save}>
        {busy ? "Saving…" : "Change password"}
      </Button>
    </div>
  );
}
