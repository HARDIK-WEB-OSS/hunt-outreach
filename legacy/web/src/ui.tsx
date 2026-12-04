import { createContext, ReactNode, useCallback, useContext, useState } from "react";

export function ChipGroup<T extends string>(props: {
  label: string;
  options: readonly T[];
  value: T[];
  onChange: (v: T[]) => void;
}) {
  const toggle = (o: T) =>
    props.onChange(props.value.includes(o) ? props.value.filter((x) => x !== o) : [...props.value, o]);
  return (
    <div className="field">
      <div className="field-label">{props.label}</div>
      <div className="chip-group">
        {props.options.map((o) => (
          <button key={o} className={`chip-btn ${props.value.includes(o) ? "on" : ""}`} onClick={() => toggle(o)}>
            {o}
          </button>
        ))}
      </div>
    </div>
  );
}

export function Badge(props: { tone?: "ok" | "warn" | "info" | "accent" | "muted"; children: ReactNode }) {
  return <span className={`badge ${props.tone ?? "muted"}`}>{props.children}</span>;
}

export function Progress(props: { value: number; label?: string }) {
  return (
    <div className="progress">
      <div className="progress-bar" style={{ width: `${Math.round(props.value * 100)}%` }} />
      {props.label && <div className="progress-label">{props.label}</div>}
    </div>
  );
}

export function Toggle(props: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className="toggle">
      <input type="checkbox" checked={props.checked} onChange={(e) => props.onChange(e.target.checked)} />
      <span className="track">
        <span className="thumb" />
      </span>
      {props.label}
    </label>
  );
}

export function Empty(props: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-title">{props.title}</div>
      {props.children && <div className="empty-sub">{props.children}</div>}
    </div>
  );
}

type Toast = { id: number; kind: "ok" | "err" | "info"; text: string };
const ToastCtx = createContext<(kind: Toast["kind"], text: string) => void>(() => {});

export function ToastProvider(props: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((kind: Toast["kind"], text: string) => {
    const id = Date.now() + Math.random();
    setItems((x) => [...x, { id, kind, text }]);
    setTimeout(() => setItems((x) => x.filter((t) => t.id !== id)), kind === "err" ? 9000 : 4000);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {props.children}
      <div className="toasts">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind}`} onClick={() => setItems((x) => x.filter((y) => y.id !== t.id))}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
