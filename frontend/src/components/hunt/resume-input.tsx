import { useRef, useState } from "react";
import { FileText, Plus } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type AppState } from "@/api";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";

/** Upload (PDF, DOCX, TXT) or paste a resume. Groq then reads degree, graduation year and skills. */
export function ResumeInput({ onDone, compact }: { onDone: (s: AppState) => void; compact?: boolean }) {
  const file = useRef<HTMLInputElement>(null);
  const [paste, setPaste] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (p: Promise<AppState>) => {
    setBusy(true);
    try {
      const s = await p;
      onDone(s);
      setPaste(false);
      setText("");
      toast.success("Resume read", { description: s.profile_note || undefined });
    } catch (e) { toast.error(errText(e)); } finally { setBusy(false); }
  };

  return (
    <>
      <input ref={file} type="file" accept=".pdf,.docx,.txt" hidden onChange={(e) => {
        const f = e.target.files?.[0];
        if (f) void run(api.uploadResume(f));
        e.target.value = "";
      }} />
      <div className="hunt-resume-actions">
        <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => file.current?.click()}>
          <Plus /> {busy ? "Reading…" : "Upload"}
        </Button>
        <Button type="button" variant="ghost" size="sm" disabled={busy} onClick={() => setPaste((v) => !v)}><FileText /> Paste text</Button>
      </div>
      {paste ? (
        <div className={compact ? "hx-paste hx-paste--compact" : "hx-paste"}>
          <Textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste your resume text" rows={compact ? 6 : 10} />
          <Button type="button" size="sm" className="hunt-primary-button" disabled={!text.trim() || busy} onClick={() => run(api.pasteResume(text))}>Use this text</Button>
        </div>
      ) : null}
      <span className="hunt-file-types">PDF, DOCX, TXT</span>
    </>
  );
}
