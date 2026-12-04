import { useState, type FormEvent } from "react";

import { api, errText, type Account } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Logo } from "@/components/hunt/logo";
import { PasswordChecklist, passwordOk } from "@/components/hunt/password-rules";

type Mode = "login" | "signup" | "forgot";

function Brand() {
  return <div className="hx-auth__brand"><div className="hunt-brand-mark"><Logo size={17} /></div><span className="hunt-brand-name">Hunt</span></div>;
}

export function AuthScreen({ canSignup, onDone }: { canSignup: boolean; onDone: (a: Account) => void }) {
  const [mode, setMode] = useState<Mode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  const go = (m: Mode) => { setMode(m); setError(""); setInfo(""); };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (mode === "forgot") {
        setInfo((await api.forgotPassword(email)).message);
      } else {
        const r = mode === "login" ? await api.login(email, password) : await api.signup(email, password);
        onDone(r.user);
      }
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-center">
      <form className="hx-card hx-auth" onSubmit={submit}>
        <Brand />
        <h1>{mode === "login" ? "Sign in" : mode === "signup" ? "Create your account" : "Reset your password"}</h1>
        <p className="hx-help">
          {mode === "forgot"
            ? "Enter your account email. We'll send a link to set a new password. Your saved keys and data stay as they are."
            : "Your resume, jobs, drafts, contacts and Gmail stay in your own account."}
        </p>
        <label className="hx-field"><span>Email</span>
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="hx-input" />
        </label>
        {mode !== "forgot" ? (
          <label className="hx-field"><span>Password</span>
            <Input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8}
              value={password} onChange={(e) => setPassword(e.target.value)} className="hx-input" />
          </label>
        ) : null}
        {mode === "signup" ? <PasswordChecklist password={password} email={email} /> : null}
        {mode === "login" ? <button type="button" className="hx-link hx-link--right" onClick={() => go("forgot")}>Forgot password?</button> : null}
        {error ? <p className="hx-result is-bad">{error}</p> : null}
        {info ? <p className="hx-note">{info}</p> : null}
        <Button type="submit" className="hunt-primary-button hx-wide" disabled={busy || (mode === "forgot" && !!info) || (mode === "signup" && !passwordOk(password, email))}>
          {busy ? "Please wait…" : mode === "login" ? "Sign in" : mode === "signup" ? "Create account" : "Send reset link"}
        </Button>
        {mode === "forgot" ? (
          <button type="button" className="hx-link" onClick={() => go("login")}>Back to sign in</button>
        ) : canSignup ? (
          <button type="button" className="hx-link" onClick={() => go(mode === "login" ? "signup" : "login")}>
            {mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}
          </button>
        ) : null}
      </form>
    </div>
  );
}

export function ResetScreen({ token, onDone }: { token: string; onDone: (a: Account) => void }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (pw !== pw2) { setError("The two passwords don't match"); return; }
    setBusy(true);
    setError("");
    try {
      const r = await api.resetPassword(token, pw);
      window.history.replaceState(null, "", "/");
      onDone(r.user);
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-center">
      <form className="hx-card hx-auth" onSubmit={submit}>
        <Brand />
        <h1>Set a new password</h1>
        <p className="hx-help">This signs you out on every other device. Your saved keys and data stay as they are.</p>
        <label className="hx-field"><span>New password</span>
          <Input type="password" autoComplete="new-password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} className="hx-input" />
        </label>
        <label className="hx-field"><span>Repeat it</span>
          <Input type="password" autoComplete="new-password" required minLength={8} value={pw2} onChange={(e) => setPw2(e.target.value)} className="hx-input" />
        </label>
        <PasswordChecklist password={pw} confirm={pw2} />
        {error ? <p className="hx-result is-bad">{error}</p> : null}
        <Button type="submit" className="hunt-primary-button hx-wide" disabled={busy || !passwordOk(pw) || pw !== pw2}>{busy ? "Saving…" : "Save new password"}</Button>
        <a className="hx-link" href="/">Back to sign in</a>
      </form>
    </div>
  );
}
