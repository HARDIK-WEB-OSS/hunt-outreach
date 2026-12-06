import { useState } from "react";
import { ArrowUpRight, Check, KeyRound, X } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type Account, type SecretName } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export const KEY_INFO: Record<SecretName, { label: string; what: string; required?: boolean }> = {
  GMAIL_APP_PASSWORD: { label: "Gmail App Password", required: true,
    what: "Lets the app send email from your Gmail. Use a 16-letter App Password, not your normal password." },
  GROQ_API_KEY: { label: "Groq API key", required: true,
    what: "Reads your resume, writes cover letters, answers open questions from your resume, drafts follow-ups. Free tier is enough." },
  GEMINI_API_KEY: { label: "Gemini API key",
    what: "Second model for drafts when Groq is rate-limited. Each draft shows which model wrote it." },
  SERPAPI_KEY: { label: "SerpApi key",
    what: "Second X-ray engine (real Google results, one call per group) when Tavily is missing or out of credits." },
  TAVILY_API_KEY: { label: "Tavily API key",
    what: "Faster, better web search for X-ray, company websites, theme search and LinkedIn people results; also adds recent news to company research." },
  HUNTER_API_KEY: { label: "Hunter.io API key",
    what: "Cold email: finds real people's work addresses at a company, the company's email pattern, and verifies addresses so guesses don't bounce. Free: 25 searches + 50 verifications a month." },
  ZEROBOUNCE_API_KEY: { label: "ZeroBounce API key",
    what: "Cold email: second address verifier (100 free checks a month). Verified addresses can be sent without your extra confirmation." },
  GITHUB_TOKEN: { label: "GitHub token",
    what: "Cold email: finds the company's GitHub org, its public email and public engineers. A fine-grained token with no permissions is enough." },
};

export const OPTIONAL_KEYS: SecretName[] = ["HUNTER_API_KEY", "ZEROBOUNCE_API_KEY", "TAVILY_API_KEY", "GITHUB_TOKEN", "SERPAPI_KEY", "GEMINI_API_KEY"];

export function SecretRow({ name, account, link, onChange, hideLabel }: {
  name: SecretName; account: Account; link: string; onChange: (a: Account) => void; hideLabel?: boolean;
}) {
  const info = KEY_INFO[name];
  const isSet = account.secrets[name];
  const [editing, setEditing] = useState(!isSet);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "test" | "del">("");
  const [result, setResult] = useState<{ ok: boolean; message: string } | null>(null);
  const showInput = editing || !isSet;

  const save = async () => {
    setBusy("save");
    try {
      const a = await api.putSecret(name, value);
      onChange(a);
      setValue("");
      setEditing(false);
      setResult(null);
      toast.success(`${info.label} saved`);
    } catch (e) { toast.error(errText(e)); } finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test");
    try { setResult(await api.testSecret(name, showInput ? value : "")); }
    catch (e) { setResult({ ok: false, message: errText(e) }); } finally { setBusy(""); }
  };
  const del = async () => {
    setBusy("del");
    try { onChange(await api.delSecret(name)); setEditing(true); setResult(null); toast.success(`${info.label} deleted`); }
    catch (e) { toast.error(errText(e)); } finally { setBusy(""); }
  };

  return (
    <div className="hx-secret">
      {!hideLabel ? (
        <div className="hx-secret__head">
          <span className="hx-secret__label"><KeyRound size={12} /> {info.label}{info.required ? <em>required</em> : <em className="is-optional">optional</em>}</span>
          <a href={link} target="_blank" rel="noreferrer">Get key <ArrowUpRight size={11} /></a>
        </div>
      ) : null}
      <p className="hx-help">{info.what}</p>
      <div className="hx-secret__row">
        {showInput ? (
          <Input type="password" autoComplete="off" value={value} placeholder={isSet ? "New value" : "Paste here"}
            onChange={(e) => setValue(e.target.value)} aria-label={info.label} className="hx-input" />
        ) : <span className="hx-masked">••••••••••••</span>}
        {showInput ? (
          <Button type="button" size="sm" className="hunt-primary-button" disabled={!value.trim() || !!busy} onClick={save}>
            {busy === "save" ? "Saving…" : "Save"}
          </Button>
        ) : (
          <Button type="button" size="sm" variant="outline" onClick={() => setEditing(true)}>Replace</Button>
        )}
        <Button type="button" size="sm" variant="outline" disabled={!!busy || (showInput && !value.trim() && !isSet)} onClick={test}>
          {busy === "test" ? "Testing…" : "Test"}
        </Button>
        {isSet && editing ? <Button type="button" size="sm" variant="ghost" onClick={() => { setEditing(false); setValue(""); }}>Cancel</Button> : null}
        {isSet && !editing ? <Button type="button" size="sm" variant="ghost" className="hunt-delete-button" disabled={!!busy} onClick={del}>Delete</Button> : null}
      </div>
      {result ? (
        <p className={`hx-result${result.ok ? " is-ok" : " is-bad"}`}>{result.ok ? <Check size={12} /> : <X size={12} />}{result.message}</p>
      ) : null}
    </div>
  );
}

export function GmailHelp({ link }: { link: string }) {
  return (
    <div className="hx-note">
      <strong>How to get a Gmail App Password</strong>
      <ol>
        <li>Turn on <b>2-Step Verification</b> for your Google account (App Passwords don't exist without it).</li>
        <li>Open <a href={link} target="_blank" rel="noreferrer">myaccount.google.com/apppasswords <ArrowUpRight size={11} /></a>, type a name like "Hunt" and click Create.</li>
        <li>Copy the 16-letter password and paste it here. Spaces are fine.</li>
      </ol>
    </div>
  );
}
