import { useState, type FormEvent } from "react";
import { Sparkles } from "lucide-react";

import { api, errText, type Account } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function AuthScreen({ canSignup, onDone }: { canSignup: boolean; onDone: (a: Account) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = mode === "login" ? await api.login(email, password) : await api.signup(email, password);
      onDone(r.user);
    } catch (err) { setError(errText(err)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-center">
      <form className="hx-card hx-auth" onSubmit={submit}>
        <div className="hx-auth__brand"><div className="hunt-brand-mark"><Sparkles size={16} /></div><span className="hunt-brand-name">Hunt</span></div>
        <h1>{mode === "login" ? "Sign in" : "Create your account"}</h1>
        <p className="hx-help">Your resume, jobs, drafts, contacts and Gmail stay in your own account.</p>
        <label className="hx-field"><span>Email</span>
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} className="hx-input" />
        </label>
        <label className="hx-field"><span>Password</span>
          <Input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} required minLength={8}
            value={password} onChange={(e) => setPassword(e.target.value)} className="hx-input" />
        </label>
        {mode === "signup" ? <p className="hx-help">At least 8 characters.</p> : null}
        {error ? <p className="hx-result is-bad">{error}</p> : null}
        <Button type="submit" className="hunt-primary-button hx-wide" disabled={busy}>
          {busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
        </Button>
        {canSignup ? (
          <button type="button" className="hx-link" onClick={() => { setMode(mode === "login" ? "signup" : "login"); setError(""); }}>
            {mode === "login" ? "New here? Create an account" : "Have an account? Sign in"}
          </button>
        ) : null}
      </form>
    </div>
  );
}
