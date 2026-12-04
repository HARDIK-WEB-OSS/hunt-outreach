import { Check, X } from "lucide-react";

const COMMON = new Set(["password", "password1", "password123", "12345678", "123456789", "1234567890", "qwerty123",
  "qwertyuiop", "iloveyou", "admin123", "welcome1", "letmein1", "abc12345", "11111111", "00000000"]);

export function passwordRules(pw: string, email = "") {
  const local = email.split("@")[0]?.toLowerCase() ?? "";
  return [
    { ok: pw.length >= 8, label: "At least 8 characters" },
    { ok: /[a-z]/.test(pw) && /[A-Z]/.test(pw), label: "Upper- and lowercase letters" },
    { ok: /\d/.test(pw), label: "A number" },
    { ok: /[^A-Za-z0-9]/.test(pw), label: "A symbol (! @ # $ % …)" },
    { ok: !(local.length >= 3 && pw.toLowerCase().includes(local)) && !COMMON.has(pw.toLowerCase()) && pw.trim() === pw && new TextEncoder().encode(pw).length <= 72,
      label: "Not common, not your email name, no spaces at the ends" },
  ];
}

export const passwordOk = (pw: string, email = "") => passwordRules(pw, email).every((r) => r.ok);

export function PasswordChecklist({ password, email, confirm }: { password: string; email?: string; confirm?: string }) {
  const rules = passwordRules(password, email);
  if (confirm !== undefined) rules.push({ ok: !!password && password === confirm, label: "Both passwords match" });
  return (
    <ul className="hx-pwrules" aria-label="Password requirements">
      {rules.map((r) => (
        <li key={r.label} className={r.ok ? "is-ok" : ""}>{r.ok ? <Check size={11} /> : <X size={11} />}{r.label}</li>
      ))}
    </ul>
  );
}
