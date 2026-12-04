import { useEffect, useState } from "react";
import { Check, Mail } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Account, type AppState, type Me } from "@/api";
import { Button } from "@/components/ui/button";
import { ProfileForm } from "@/components/hunt/profile-form";
import { ResumeInput } from "@/components/hunt/resume-input";
import { Logo } from "@/components/hunt/logo";
import { GmailHelp, OPTIONAL_KEYS, SecretRow } from "@/components/hunt/secrets";

const STEPS = ["You", "Gmail", "Resume", "API keys", "Test email"] as const;

export function Wizard({ me, account, setAccount, onFinish, onLogout }: {
  me: Me; account: Account; setAccount: (a: Account) => void; onFinish: () => void; onLogout: () => void;
}) {
  const [step, setStep] = useState(0);
  const [st, setSt] = useState<AppState | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.state().then(setSt).catch(() => undefined); }, []);

  const ok = [
    !!(account.profile.name && account.profile.gmail),
    account.secrets.GMAIL_APP_PASSWORD,
    !!st?.resume_name,
    account.secrets.GROQ_API_KEY,
    true,
  ];

  const sendTest = async () => {
    setBusy(true);
    try { setAccount(await api.testEmail()); toast.success("Test email sent. Check your inbox."); }
    catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };
  const finish = async () => {
    setBusy(true);
    try { setAccount(await api.onboarded()); onFinish(); }
    catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-center">
      <div className="hx-card hx-wizard">
        <div className="hx-wizard__top">
          <div className="hx-auth__brand"><div className="hunt-brand-mark"><Logo size={17} /></div><span className="hunt-brand-name">Set up Hunt</span></div>
          <button type="button" className="hx-link" onClick={onLogout}>Sign out</button>
        </div>
        <ol className="hx-steps">
          {STEPS.map((s, i) => (
            <li key={s} className={i === step ? "is-active" : ok[i] && i < step ? "is-done" : ""}>
              <button type="button" onClick={() => setStep(i)} disabled={i > step && !ok.slice(0, i).every(Boolean)}>
                <span>{ok[i] && i < step ? <Check size={11} /> : i + 1}</span>{s}
              </button>
            </li>
          ))}
        </ol>

        {step === 0 ? (
          <section>
            <h2>About you</h2>
            <p className="hx-help">Only name and Gmail are required. The rest fills application forms and your email footer.</p>
            <ProfileForm account={account} onChange={setAccount} />
          </section>
        ) : null}

        {step === 1 ? (
          <section>
            <h2>Gmail App Password</h2>
            <p className="hx-help">Sending to <b>{account.profile.gmail}</b>. The password is encrypted on the server and never shown again.</p>
            <GmailHelp link={me.links.GMAIL_APP_PASSWORD} />
            <SecretRow name="GMAIL_APP_PASSWORD" account={account} link={me.links.GMAIL_APP_PASSWORD} onChange={setAccount} />
          </section>
        ) : null}

        {step === 2 ? (
          <section>
            <h2>Your resume</h2>
            <p className="hx-help">Used to rank jobs, hide roles you can't apply for, and quote real lines in drafts.</p>
            {st?.resume_name ? (
              <div className="hx-note">
                <strong>{st.resume_name}</strong>
                {st.profile ? <span> · {st.profile.degree || "degree not found"} · graduating {st.profile.grad_year ?? "?"} · {st.profile.skills?.length ?? 0} skills</span> : null}
                {st.profile_note ? <p className="hx-result is-bad">{st.profile_note}</p> : null}
              </div>
            ) : null}
            <ResumeInput onDone={setSt} />
            {!account.secrets.GROQ_API_KEY ? <p className="hx-help">Tip: add the Groq key first (step 4) for a better read of your resume. Without it a basic read is used.</p> : null}
          </section>
        ) : null}

        {step === 3 ? (
          <section>
            <h2>API keys</h2>
            <p className="hx-help">Groq is required. The others are optional and each adds one thing. Keys are encrypted; after saving you only see ••••.</p>
            <SecretRow name="GROQ_API_KEY" account={account} link={me.links.GROQ_API_KEY} onChange={setAccount} />
            <details className="hx-details">
              <summary>Optional keys ({OPTIONAL_KEYS.filter((k) => account.secrets[k]).length} of {OPTIONAL_KEYS.length} added)</summary>
              {OPTIONAL_KEYS.map((k) => <SecretRow key={k} name={k} account={account} link={me.links[k]} onChange={setAccount} />)}
            </details>
          </section>
        ) : null}

        {step === 4 ? (
          <section>
            <h2>Send a test email to yourself</h2>
            <p className="hx-help">Sending stays locked until this works. It sends one email from and to <b>{account.profile.gmail}</b>.</p>
            {account.test_ok ? <p className="hx-result is-ok"><Check size={12} /> Test email sent. Sending is unlocked.</p> : null}
            <Button type="button" variant="outline" disabled={busy} onClick={sendTest}><Mail /> {busy ? "Sending…" : "Send test email to myself"}</Button>
          </section>
        ) : null}

        <div className="hx-wizard__nav">
          <Button type="button" variant="ghost" disabled={step === 0} onClick={() => setStep(step - 1)}>Back</Button>
          {step < STEPS.length - 1 ? (
            <Button type="button" className="hunt-primary-button" disabled={!ok[step]} onClick={() => setStep(step + 1)}>Next</Button>
          ) : (
            <Button type="button" className="hunt-primary-button" disabled={busy} onClick={finish}>
              {account.test_ok ? "Finish" : "Finish without sending (locked)"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
