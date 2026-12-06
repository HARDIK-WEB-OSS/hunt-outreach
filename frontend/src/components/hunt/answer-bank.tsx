import { useEffect, useState } from "react";
import { Plus, Save, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { api, errText, type AnswerItem } from "@/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export function AnswerBank() {
  const [items, setItems] = useState<AnswerItem[]>([]);
  const [edits, setEdits] = useState<Record<string, { q: string; a: string }>>({});
  const [q, setQ] = useState("");
  const [a, setA] = useState("");

  const load = () => api.answers().then(setItems).catch((e) => toast.error(errText(e)));
  useEffect(() => { void load(); }, []);

  const add = async () => {
    try { await api.addAnswer(q, a); setQ(""); setA(""); void load(); } catch (e) { toast.error(errText(e)); }
  };
  const save = async (id: string) => {
    const e = edits[id];
    try { await api.editAnswer(id, e.q, e.a); setEdits((x) => { const n = { ...x }; delete n[id]; return n; }); void load(); toast.success("Saved"); }
    catch (err) { toast.error(errText(err)); }
  };
  const del = async (id: string) => { try { await api.delAnswer(id); void load(); } catch (e) { toast.error(errText(e)); } };

  return (
    <div className="hx-panel">
      <h2>Answer bank ({items.length})</h2>
      <p className="hx-help">Answers you gave the apply bot. A new form question reuses one when the wording is very close
        and the key words (country, visa, salary, numbers, “not”) are the same. Edit or delete anything here.</p>
      <table className="hx-table hx-table--dense">
        <thead><tr><th>Question</th><th>Answer</th><th /></tr></thead>
        <tbody>
          {items.map((it) => {
            const e = edits[it.id];
            return (
              <tr key={it.id}>
                <td><Input className="hx-input" value={e?.q ?? it.q} onChange={(x) => setEdits({ ...edits, [it.id]: { q: x.target.value, a: e?.a ?? it.a } })} /></td>
                <td><Input className="hx-input" value={e?.a ?? it.a} onChange={(x) => setEdits({ ...edits, [it.id]: { q: e?.q ?? it.q, a: x.target.value } })} /></td>
                <td className="hx-actions">
                  {e ? <Button type="button" size="sm" variant="outline" onClick={() => save(it.id)}><Save size={12} /> Save</Button> : null}
                  <Button type="button" size="icon" variant="ghost" aria-label="Delete" onClick={() => del(it.id)}><Trash2 size={13} /></Button>
                </td>
              </tr>
            );
          })}
          <tr>
            <td><Input className="hx-input" placeholder="Question, e.g. How did you hear about us?" value={q} onChange={(e) => setQ(e.target.value)} /></td>
            <td><Input className="hx-input" placeholder="Answer" value={a} onChange={(e) => setA(e.target.value)} /></td>
            <td><Button type="button" size="sm" variant="outline" disabled={!q.trim() || !a.trim()} onClick={add}><Plus size={12} /> Add</Button></td>
          </tr>
        </tbody>
      </table>
    </div>
  );
}
