import { useVirtualizer } from "@tanstack/react-virtual";
import { ReactNode, useMemo, useRef, useState } from "react";
import type { Job } from "./api";
import { Badge } from "./ui";

type SortKey = "score" | "title" | "company" | "location" | "mode" | "posted_at";
const VIEWS = ["All", "Startups", "Big companies", "Has email", "Not applied", "Open to me"] as const;
type View = (typeof VIEWS)[number];

const COLS: { key: SortKey | null; label: string; width: string }[] = [
  { key: "score", label: "Match", width: "88px" },
  { key: "title", label: "Role", width: "minmax(240px, 2.4fr)" },
  { key: "company", label: "Company", width: "minmax(140px, 1.2fr)" },
  { key: "location", label: "Location", width: "minmax(140px, 1.2fr)" },
  { key: "mode", label: "Mode", width: "86px" },
  { key: null, label: "Status", width: "minmax(170px, 1.1fr)" },
  { key: "posted_at", label: "Posted", width: "96px" },
  { key: null, label: "", width: "74px" },
];
const GRID = `40px ${COLS.map((c) => c.width).join(" ")}`;

export function JobTable(props: {
  jobs: Job[];
  height?: number;
  actions: (selected: Job[], clear: () => void) => ReactNode;
  onOpen: (j: Job) => void;
}) {
  const [q, setQ] = useState("");
  const [view, setView] = useState<View>("All");
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "score", dir: -1 });
  const [sel, setSel] = useState<Set<string>>(new Set());

  const rows = useMemo(() => {
    const ql = q.trim().toLowerCase();
    const out = props.jobs.filter(
      (j) =>
        (!ql || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(ql)) &&
        (view === "All" ||
          (view === "Startups" && !j.big) ||
          (view === "Big companies" && j.big) ||
          (view === "Has email" && !!j.email) ||
          (view === "Not applied" && !j.applied) ||
          (view === "Open to me" && !j.eligibility.startsWith("Locked"))),
    );
    const k = sort.key;
    out.sort((a, b) => {
      const x = a[k] ?? "";
      const y = b[k] ?? "";
      return (typeof x === "number" ? (x as number) - (y as number) : String(x).localeCompare(String(y))) * sort.dir;
    });
    return out;
  }, [props.jobs, q, view, sort]);

  const parent = useRef<HTMLDivElement>(null);
  const v = useVirtualizer({ count: rows.length, getScrollElement: () => parent.current, estimateSize: () => 52, overscan: 12 });

  const selected = props.jobs.filter((j) => sel.has(j.key));
  const allOn = rows.length > 0 && rows.every((j) => sel.has(j.key));
  const toggle = (k: string) =>
    setSel((s) => {
      const n = new Set(s);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  const toggleAll = () => setSel(allOn ? new Set() : new Set(rows.map((j) => j.key)));
  const clickSort = (k: SortKey | null) =>
    k && setSort((s) => (s.key === k ? { key: k, dir: (s.dir * -1) as 1 | -1 } : { key: k, dir: k === "score" || k === "posted_at" ? -1 : 1 }));

  return (
    <div className="table-wrap">
      <div className="table-toolbar">
        <input className="search" placeholder="Search role, company, location…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="seg">
          {VIEWS.map((x) => (
            <button key={x} className={view === x ? "on" : ""} onClick={() => setView(x)}>
              {x}
            </button>
          ))}
        </div>
        <div className="count">
          {rows.length.toLocaleString()} of {props.jobs.length.toLocaleString()}
        </div>
      </div>

      <div className={`bulkbar ${selected.length ? "show" : ""}`}>
        <span>
          <b>{selected.length}</b> selected
        </span>
        {props.actions(selected, () => setSel(new Set()))}
        <button className="btn ghost" onClick={() => setSel(new Set())}>
          Clear
        </button>
      </div>

      <div className="grid-head" style={{ gridTemplateColumns: GRID }}>
        <div>
          <input type="checkbox" checked={allOn} onChange={toggleAll} title="Select all shown" />
        </div>
        {COLS.map((c) => (
          <div key={c.label + c.width} className={c.key ? "sortable" : ""} onClick={() => clickSort(c.key)}>
            {c.label}
            {c.key && sort.key === c.key ? (sort.dir === -1 ? " ↓" : " ↑") : ""}
          </div>
        ))}
      </div>
      <div ref={parent} className="grid-body" style={{ height: props.height ?? 560 }}>
        <div style={{ height: v.getTotalSize(), position: "relative" }}>
          {v.getVirtualItems().map((vi) => {
            const j = rows[vi.index];
            const on = sel.has(j.key);
            return (
              <div
                key={j.key}
                className={`grid-row ${on ? "selected" : ""}`}
                style={{ gridTemplateColumns: GRID, transform: `translateY(${vi.start}px)`, height: vi.size }}
                onClick={() => toggle(j.key)}
              >
                <div>
                  <input type="checkbox" checked={on} onChange={() => toggle(j.key)} onClick={(e) => e.stopPropagation()} />
                </div>
                <div className="match">
                  <div className="meter">
                    <div style={{ width: `${j.score}%` }} />
                  </div>
                  <span>{j.score}</span>
                </div>
                <div className="cell-title">
                  <a
                    onClick={(e) => {
                      e.stopPropagation();
                      props.onOpen(j);
                    }}
                  >
                    {j.title}
                  </a>
                  <span className="src">via {j.source}</span>
                </div>
                <div className="cell-strong">
                  {j.company}
                  <Badge tone={j.big ? "info" : "muted"}>{j.big ? "Big" : "Startup"}</Badge>
                </div>
                <div className="muted ellipsis" title={j.location}>
                  {j.location}
                </div>
                <div>{j.mode}</div>
                <div className="badges">
                  {j.applied && <Badge tone="ok">Applied</Badge>}
                  {j.shortlisted && <Badge tone="accent">Shortlisted</Badge>}
                  {j.email && <Badge tone="accent">✉ email</Badge>}
                  <Badge tone={j.eligibility.startsWith("Locked") ? "warn" : "ok"}>
                    {j.eligibility.startsWith("Locked") ? "Region locked" : j.eligibility}
                  </Badge>
                </div>
                <div className="muted">{j.posted_at}</div>
                <div>
                  <a className="btn tiny" href={j.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()}>
                    Apply ↗
                  </a>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
