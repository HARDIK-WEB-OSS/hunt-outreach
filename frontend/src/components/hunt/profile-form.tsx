import { useState } from "react";
import { toast } from "sonner";

import { api, errText, type Account, type Profile } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

const FIELDS: { k: keyof Profile; label: string; hint?: string; type?: string; required?: boolean }[] = [
  { k: "name", label: "Full name", required: true, hint: "Signs your emails and fills application forms." },
  { k: "gmail", label: "Gmail address", type: "email", required: true, hint: "Emails are sent from this account." },
  { k: "phone", label: "Phone", hint: "Used only to fill application forms." },
  { k: "linkedin", label: "LinkedIn URL" },
  { k: "github", label: "GitHub or portfolio URL" },
  { k: "college", label: "College / university" },
  { k: "grad_year", label: "Graduation year" },
  { k: "resume_url", label: "Public resume link", hint: "Optional. Goes in the email footer (e.g. a Google Drive link)." },
];

export function ProfileForm({ account, onChange, only }: {
  account: Account; onChange: (a: Account) => void; only?: (keyof Profile)[];
}) {
  const [p, setP] = useState<Profile>({ ...account.profile });
  const [busy, setBusy] = useState(false);
  const fields = only ? FIELDS.filter((f) => only.includes(f.k)) : FIELDS;
  const dirty = fields.some((f) => (p[f.k] ?? "") !== (account.profile[f.k] ?? ""));

  const save = async () => {
    setBusy(true);
    try {
      const body: Profile = {};
      for (const f of fields) body[f.k] = (p[f.k] ?? "").toString();
      onChange(await api.putProfile(body));
      toast.success("Saved");
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };

  return (
    <div className="hx-form">
      <div className="hx-grid">
        {fields.map((f) => (
          <label className="hx-field" key={f.k}>
            <span>{f.label}{f.required ? <em>required</em> : null}</span>
            <Input type={f.type ?? "text"} value={(p[f.k] ?? "").toString()} className="hx-input"
              onChange={(e) => setP({ ...p, [f.k]: e.target.value })} />
            {f.hint ? <small>{f.hint}</small> : null}
          </label>
        ))}
      </div>
      <Button type="button" size="sm" className="hunt-primary-button" disabled={!dirty || busy} onClick={save}>
        {busy ? "Saving…" : dirty ? "Save" : "Saved"}
      </Button>
    </div>
  );
}
