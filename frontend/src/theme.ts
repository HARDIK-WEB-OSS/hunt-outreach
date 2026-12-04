import { useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
const KEY = "hunt-theme";
const listeners = new Set<() => void>();

function initial(): Theme {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {  }
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

let current: Theme = initial();

function apply(t: Theme) {
  const el = document.documentElement;
  el.dataset.theme = t;
  el.classList.toggle("dark", t === "dark");
  el.style.colorScheme = t;
}
apply(current);

export function setTheme(t: Theme) {
  current = t;
  apply(t);
  try { localStorage.setItem(KEY, t); } catch {  }
  listeners.forEach((l) => l());
}

export function useTheme(): [Theme, () => void] {
  const t = useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => current);
  return [t, () => setTheme(t === "dark" ? "light" : "dark")];
}
