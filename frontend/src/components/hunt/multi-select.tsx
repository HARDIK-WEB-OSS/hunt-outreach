import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";

/** Sidebar filter: the same control for Role, Location and Mode. Pick any number; none = any. */
export function MultiSelect({ label, options, value, onChange, anyLabel }: {
  label: string; options: string[]; value: string[]; onChange: (v: string[]) => void; anyLabel: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const toggle = (o: string) => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o]);
  const summary = value.length === 0 ? anyLabel : value.length <= 2 ? value.join(", ") : `${value.length} selected`;

  return (
    <div className="hunt-filter-select hx-multi" ref={ref}>
      <span>{label}</span>
      <button type="button" className="hunt-filter-select__control hx-multi__button" aria-haspopup="listbox"
        aria-expanded={open} aria-label={`${label}: ${summary}`} onClick={() => setOpen((o) => !o)}>
        <span className="hx-multi__summary">{summary}</span><ChevronDown size={13} />
      </button>
      {open ? (
        <div className="hx-multi__menu" role="listbox" aria-multiselectable="true" aria-label={label}>
          {options.map((o) => (
            <button key={o} type="button" role="option" aria-selected={value.includes(o)}
              className={`hx-multi__option${value.includes(o) ? " is-on" : ""}`} onClick={() => toggle(o)}>
              <span className="hx-multi__check">{value.includes(o) ? <Check size={11} /> : null}</span>{o}
            </button>
          ))}
          {value.length ? <button type="button" className="hx-multi__clear" onClick={() => onChange([])}>Clear ({anyLabel.toLowerCase()})</button> : null}
        </div>
      ) : null}
    </div>
  );
}
