import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Check, X } from "lucide-react";

/** Full-screen vertical feed: scroll (or ↑ ↓) for the next card, drag right / → to pick, drag left / ← to pass. */
export function Deck<T>({ items, keyOf, render, onYes, onNo, yesLabel, noLabel, canYes = () => true, confirmYes, mid, empty, bar, yesText, whyNot }: {
  items: T[];
  keyOf: (t: T) => string;
  render: (t: T, active: boolean) => ReactNode;
  onYes: (t: T) => void;
  onNo: (t: T) => void;
  yesLabel: string;
  noLabel: string;
  canYes?: (t: T) => boolean;
  confirmYes?: (t: T) => boolean;
  yesText?: (t: T) => string;
  whyNot?: (t: T) => string;
  mid?: (t: T) => ReactNode;
  empty: ReactNode;
  bar?: ReactNode;
}) {
  const [gone, setGone] = useState<Set<string>>(new Set());
  const [idx, setIdx] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const live = items.filter((t) => !gone.has(keyOf(t)));
  const liveRef = useRef(live);
  liveRef.current = live;

  const decide = useCallback((t: T, yes: boolean, card?: HTMLElement | null) => {
    if (yes && !canYes(t)) return;
    if (yes && confirmYes && !confirmYes(t)) {
      const c = card ?? box.current?.querySelector<HTMLElement>(`[data-k="${CSS.escape(keyOf(t))}"] .fd-card`);
      if (c) c.style.transform = "";
      return;
    }
    const k = keyOf(t);
    const el = card ?? box.current?.querySelector<HTMLElement>(`[data-k="${CSS.escape(k)}"] .fd-card`);
    if (el) {
      el.style.transform = `translateX(${yes ? 120 : -120}vw) rotate(${yes ? 14 : -14}deg)`;
      el.style.opacity = "0";
    }
    window.setTimeout(() => {
      setGone((g) => new Set(g).add(k));
      (yes ? onYes : onNo)(t);
    }, 260);
  }, [keyOf, onYes, onNo, canYes, confirmYes]);

  // keyboard
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || document.querySelector(".fd-sheet")) return;
      const cur = liveRef.current[idx];
      const h = box.current?.clientHeight ?? 0;
      if (e.key === "ArrowRight" && cur) { e.preventDefault(); decide(cur, true); }
      else if (e.key === "ArrowLeft" && cur) { e.preventDefault(); decide(cur, false); }
      else if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); box.current?.scrollBy({ top: h, behavior: "smooth" }); }
      else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); box.current?.scrollBy({ top: -h, behavior: "smooth" }); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [idx, decide]);

  useEffect(() => { if (idx > live.length - 1) setIdx(Math.max(0, live.length - 1)); }, [live.length, idx]);

  const onScroll = () => {
    const b = box.current;
    if (b && b.clientHeight) setIdx(Math.round(b.scrollTop / b.clientHeight));
  };

  if (!live.length) return <>{bar ? <div className="fd-bar">{bar}</div> : null}<div className="fd-empty">{empty}</div></>;
  return (
    <>
      {bar ? <div className="fd-bar">{bar}</div> : null}
      <span className="fd-pos">{Math.min(idx + 1, live.length)} / {live.length}</span>
      <div className="fd-deck" ref={box} onScroll={onScroll}>
        {live.map((t, i) => (
          <div className="fd-slide" key={keyOf(t)} data-k={keyOf(t)}>
            <div className="fd-stack">
              <Swipe onDecide={(yes, el) => decide(t, yes, el)} yesOk={canYes(t)} yesLabel={yesLabel} noLabel={noLabel}>
                {Math.abs(i - idx) <= 2 ? render(t, i === idx) : null}
              </Swipe>
              <div className="fd-actions">
                <button type="button" className="fd-btn is-no" aria-label={noLabel} title={`${noLabel} (←)`} onClick={() => decide(t, false)}><X size={22} /></button>
                {mid ? mid(t) : null}
                {yesText ? (
                  <button type="button" className="fd-send" title={`${yesLabel} (→)`} disabled={!canYes(t)} onClick={() => decide(t, true)}><Check size={17} /> {yesText(t)}</button>
                ) : <button type="button" className="fd-btn is-yes" aria-label={yesLabel} title={`${yesLabel} (→)`} disabled={!canYes(t)} onClick={() => decide(t, true)}><Check size={24} /></button>}
              </div>
              {whyNot && !canYes(t) ? <p className="fd-why">{whyNot(t)}</p> : null}
              <p className="fd-hint">Swipe or <kbd>←</kbd> {noLabel.toLowerCase()} · <kbd>→</kbd> {yesLabel.toLowerCase()} · scroll or <kbd>↓</kbd> next</p>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}

function Swipe({ children, onDecide, yesOk, yesLabel, noLabel }: {
  children: ReactNode; onDecide: (yes: boolean, el: HTMLElement) => void; yesOk: boolean; yesLabel: string; noLabel: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const yes = useRef<HTMLSpanElement>(null);
  const no = useRef<HTMLSpanElement>(null);
  const s = useRef({ x: 0, y: 0, dx: 0, on: false, horiz: false, id: -1 });

  const paint = (dx: number) => {
    const el = ref.current;
    if (!el) return;
    el.style.transform = dx ? `translateX(${dx}px) rotate(${dx / 28}deg)` : "";
    if (yes.current) yes.current.style.opacity = String(Math.max(0, Math.min(1, dx / 110)));
    if (no.current) no.current.style.opacity = String(Math.max(0, Math.min(1, -dx / 110)));
  };

  return (
    <div ref={ref} className="fd-card"
      onPointerDown={(e) => {
        if ((e.target as HTMLElement).closest("a,button,input,textarea,select,.fd-mail,.fd-noswipe")) return;
        s.current = { x: e.clientX, y: e.clientY, dx: 0, on: true, horiz: false, id: e.pointerId };
      }}
      onPointerMove={(e) => {
        const st = s.current;
        if (!st.on || e.pointerId !== st.id) return;
        const dx = e.clientX - st.x, dy = e.clientY - st.y;
        if (!st.horiz) {
          if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { st.on = false; return; }
          if (Math.abs(dx) < 8) return;
          st.horiz = true;
          ref.current?.setPointerCapture(e.pointerId);
          ref.current?.classList.add("is-drag");
        }
        st.dx = dx < 0 || yesOk ? dx : dx / 4;
        paint(st.dx);
      }}
      onPointerUp={() => {
        const st = s.current;
        if (!st.on) return;
        st.on = false;
        ref.current?.classList.remove("is-drag");
        if (st.horiz && Math.abs(st.dx) > 110 && (st.dx < 0 || yesOk) && ref.current) onDecide(st.dx > 0, ref.current);
        else paint(0);
      }}
      onPointerCancel={() => { s.current.on = false; ref.current?.classList.remove("is-drag"); paint(0); }}>
      <span ref={yes} className="fd-stamp is-yes">{yesLabel}</span>
      <span ref={no} className="fd-stamp is-no">{noLabel}</span>
      {children}
    </div>
  );
}

/** Soft monogram tile, tinted from the name. */
export function Mono({ name, round }: { name: string; round?: boolean }) {
  let h = 0;
  for (const c of name) h = (h * 31 + c.charCodeAt(0)) % 360;
  const hue = [35, 70, 110, 150, 190, 230, 300][h % 7];
  const letters = round ? name.split(/\s+/).slice(0, 2).map((w) => w[0]).join("") : name.trim()[0] ?? "?";
  return <span className={`fd-mono${round ? " is-round" : ""}`}
    style={{ background: `oklch(0.9 0.03 ${hue} / .55)`, color: `oklch(0.42 0.06 ${hue})` }}>{letters.toUpperCase()}</span>;
}

export function ago(iso?: string | null) {
  if (!iso) return "";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 30) return `${Math.floor(s / 86400)} d ago`;
  return new Date(t).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
