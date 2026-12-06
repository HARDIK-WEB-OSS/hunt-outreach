"""Apply bot: Playwright, headed, one persistent browser profile per user.

Fills and submits Greenhouse, Lever, Ashby, Workable and SmartRecruiters forms. LinkedIn / Indeed / Naukri / other
pages: follows an "apply on company site" link when it leads to one of those; otherwise hands the page over to you.
Pauses and asks you (dashboard + screenshot) on CAPTCHA, login walls, salary/visa questions and required questions it
can't answer. Mode "review" (default) stops before Submit; "auto" submits.
"""
import json
import random
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote, urlparse

from rapidfuzz import fuzz, process

import answers
from groqllm import GroqError, chat_json
from hunt import db
from userctx import CURRENT, User

DAILY_CAP = 50
GAP = (20, 60)
MAX_FAILS = 3
SUPPORTED = {"greenhouse.io": "greenhouse", "lever.co": "lever", "ashbyhq.com": "ashby", "workable.com": "workable",
             "smartrecruiters.com": "smartrecruiters"}
NUM = re.compile(r"\d+(?:[.,]\d+)?%?")

SCHEMA = """CREATE TABLE IF NOT EXISTS applications(
  id TEXT PRIMARY KEY, job_key TEXT, company TEXT, title TEXT, url TEXT, apply_url TEXT, ats TEXT, mode TEXT,
  status TEXT, created_at TEXT, finished_at TEXT, screenshot TEXT, confirm_shot TEXT, error TEXT, log TEXT,
  filled TEXT, cover_letter TEXT, contact_email TEXT)"""


# ---------- helpers ----------

def ats_of(url: str) -> str:
    h = urlparse(url).netloc.lower()
    return next((v for k, v in SUPPORTED.items() if h == k or h.endswith("." + k)), "")


def apply_url(url: str) -> str:
    ats, u = ats_of(url), url.split("#")[0]
    base = u.split("?")[0].rstrip("/")
    if ats == "lever" and not base.endswith("/apply"):
        return base + "/apply"
    if ats == "ashby" and not base.endswith("/application"):
        return base + "/application"
    if ats == "workable" and "/j/" in base and not base.endswith("/apply"):
        return base + "/apply/"
    return u


def con():
    c = db.connect()
    c.execute(SCHEMA)
    return c


def today_submitted() -> int:
    return con().execute("SELECT COUNT(*) FROM applications WHERE status='submitted' AND substr(finished_at,1,10)=?",
                         (db.today(),)).fetchone()[0]


def history(limit: int = 500) -> list[dict]:
    return [dict(r) for r in con().execute("SELECT * FROM applications ORDER BY created_at DESC LIMIT ?", (limit,))]


QUESTION_SYSTEM = """You fill job-application questions for a candidate. Return JSON: {"answers": [{"id": <id>, "answer": "..."}]}.
Answer each question in 1-4 plain sentences, first person, using ONLY facts stated in the resume or the job post.
If the resume does not contain what the question asks, return an empty string for that answer.
Never invent employers, dates, numbers, skills, links or personal details. No flattery, no "passionate"."""

COVER_SYSTEM = """Write a cover letter for a student/early-career candidate. Return JSON: {"letter": "..."}.
150-230 words, plain and direct, first person, 3 short paragraphs, starting "Dear Hiring Team," and ending with
"Sincerely,\\n<candidate name>". Use ONLY facts from the resume (projects, skills, numbers) and from the job post
(what the team does, what the role needs). Never invent employers, dates, numbers, skills or achievements.
No "passionate", "excited", "thrilled", flattery or clichés."""


def _numbers_ok(text: str, allowed: str) -> bool:
    return all(n.lower() in allowed for n in NUM.findall(text))


def cover_letter(job: dict, resume: str, name: str) -> str:
    allowed = (resume + " " + job.get("description", "") + " " + job.get("title", "")).lower()
    prompt = (f"CANDIDATE NAME: {name}\n\nRESUME:\n{resume[:5000]}\n\nJOB: {job['title']} at {job['company']}\n"
              f"JOB POST:\n{job.get('description', '')[:4500]}")
    for _ in range(2):
        out, _m = chat_json(COVER_SYSTEM, prompt, temperature=0.3)
        letter = str(out.get("letter") or "").strip()
        if letter and _numbers_ok(letter, allowed):
            return letter
        prompt += "\n\nYour last letter used numbers that are not in the resume or job post. Use only those."
    raise GroqError("cover letter kept using numbers that are not in the resume or job post")


def groq_answers(questions: list[dict], job: dict, resume: str) -> dict[int, str]:
    qs = "\n".join(f'{i}: {q["label"]}' for i, q in enumerate(questions))
    prompt = (f"RESUME:\n{resume[:5000]}\n\nJOB: {job['title']} at {job['company']}\nJOB POST:\n"
              f"{job.get('description', '')[:4000]}\n\nQUESTIONS (id: question):\n{qs}")
    out, _ = chat_json(QUESTION_SYSTEM, prompt, temperature=0.2)
    allowed = (resume + " " + job.get("description", "")).lower()
    res = {}
    for a in out.get("answers") or []:
        try:
            k, text = int(a.get("id")), str(a.get("answer") or "").strip()
        except (TypeError, ValueError):
            continue
        if text and _numbers_ok(text, allowed):
            res[k] = text
    return res


def _pdf(text: str, path: Path) -> Path:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(60, 60, 535, 790), text, fontsize=11, fontname="helv")
    doc.save(str(path))
    return path


# ---------- form scanning (runs in the page, pierces open shadow roots) ----------

JS_SCAN = r"""() => {
  const all = (root, sel, out = []) => {
    root.querySelectorAll(sel).forEach(e => out.push(e));
    root.querySelectorAll('*').forEach(e => { if (e.shadowRoot) all(e.shadowRoot, sel, out); });
    return out;
  };
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const byId = (root, id) => { try { return root.getElementById ? root.getElementById(id) : null; } catch (e) { return null; } };
  const labelOf = (el) => {
    const root = el.getRootNode();
    const lb = el.getAttribute('aria-labelledby');
    if (lb) { const t = lb.split(/\s+/).map(i => (byId(root, i) || document.getElementById(i) || {}).innerText || '').join(' ');
      if (clean(t)) return clean(t); }
    if (el.id) { try { const l = root.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l && clean(l.innerText)) return clean(l.innerText); } catch (e) {} }
    const wrap = el.closest('label'); if (wrap && clean(wrap.innerText)) return clean(wrap.innerText);
    if (el.getAttribute('aria-label')) return clean(el.getAttribute('aria-label'));
    let p = el.parentElement;
    for (let n = 0; p && n < 6; n++, p = p.parentElement) {
      const l = p.querySelector(':scope > label, :scope > legend, :scope > .application-label, :scope > div > label, [class*="label" i], [class*="question" i]');
      if (l && l !== el && !l.contains(el) && clean(l.innerText) && clean(l.innerText).length < 500) return clean(l.innerText);
    }
    return clean(el.getAttribute('placeholder') || el.name || el.id || '');
  };
  const isReq = (t) => !!t && (/\*|✱/.test(t.innerText || '') || /required/i.test(t.className || '') || (!!t.querySelector && !!t.querySelector('[class*="required" i]')));
  const titleIn = (box) => box && box.querySelector(':scope > legend, :scope > label, [class*="question-title" i], [class*="question" i] > label, :scope > .application-label, :scope > div > label');
  const groupHead = (el) => {
    const name = el.getAttribute('name');
    const root = el.getRootNode();
    let p = el.parentElement;
    for (let n = 0; p && n < 8; n++, p = p.parentElement) {
      const same = name ? p.querySelectorAll('input[name="' + CSS.escape(name) + '"]').length : 1;
      const total = name ? root.querySelectorAll('input[name="' + CSS.escape(name) + '"]').length : 1;
      if (same < total) continue;
      const t = titleIn(p);
      if (t && !t.contains(el) && !t.querySelector('input') && clean(t.innerText)) return t;
      if (p.tagName === 'FIELDSET' || p.getAttribute('role') === 'radiogroup' || p.getAttribute('role') === 'group') {
        const l = p.getAttribute('aria-label') || (p.getAttribute('aria-labelledby') && (document.getElementById(p.getAttribute('aria-labelledby')) || {}).innerText);
        if (clean(l)) return {innerText: l, className: ''};
      }
    }
    return null;
  };
  const groupLabel = (el) => { const h = groupHead(el); return h ? clean(h.innerText) : ''; };
  let i = 0; const out = []; const groups = {};
  for (const el of all(document, 'input, textarea, select')) {
    const t = (el.getAttribute('type') || (el.tagName === 'SELECT' ? 'select' : el.tagName === 'TEXTAREA' ? 'textarea' : 'text')).toLowerCase();
    if (['hidden', 'submit', 'button', 'image', 'reset', 'search', 'password'].includes(t) || el.disabled) continue;
    const idx = String(i++); el.setAttribute('data-hunt-idx', idx);
    const req = el.required || el.getAttribute('aria-required') === 'true';
    if (t === 'radio' || t === 'checkbox') {
      const lab = el.closest('label');
      const own = clean((lab && lab.innerText) || (el.id && (el.getRootNode().querySelector('label[for="' + CSS.escape(el.id) + '"]') || {}).innerText) || el.value);
      const head = groupHead(el);
      const key = el.name ? 'n:' + el.name : 'l:' + (head ? clean(head.innerText) : own);
      const shown = vis(el) || (lab && vis(lab)) || (el.parentElement && vis(el.parentElement));
      if (!shown) continue;
      if (!groups[key]) { groups[key] = {kind: t, label: (head && clean(head.innerText)) || own, options: [], required: isReq(head), idxs: [], checked: false}; out.push(groups[key]); }
      const g = groups[key]; g.options.push(own); g.idxs.push(idx); g.required = g.required || req; g.checked = g.checked || el.checked;
      continue;
    }
    if (t === 'file') {
      let lab = labelOf(el);
      if (/^(attach|upload|browse|choose|drop|select)/i.test(lab) || lab.length < 3) { const h = groupHead(el); if (h) lab = clean(h.innerText); }
      out.push({kind: 'file', idx, label: lab, name: ((el.name || '') + ' ' + (el.id || '')).toLowerCase(), required: req,
                accept: el.accept || '', filled: el.files && el.files.length > 0});
      continue;
    }
    if (!vis(el)) continue;
    const role = el.getAttribute('role');
    if (role === 'combobox' || el.getAttribute('aria-autocomplete') === 'list') {
      const box = el.closest('[class*="select" i], [class*="combobox" i], [class*="field" i]') || el.parentElement;
      const val = box ? clean(box.innerText) : '';
      out.push({kind: 'combo', idx, label: labelOf(el), required: req || /\*|✱/.test(labelOf(el)), value: clean(el.value) || (/select\.\.\.|^select$/i.test(val) ? '' : val)});
      continue;
    }
    if (el.tagName === 'SELECT') {
      out.push({kind: 'select', idx, label: labelOf(el), required: req || /\*|✱/.test(labelOf(el)),
                options: [...el.options].map(o => clean(o.text)).filter(x => x), value: el.selectedIndex > 0 ? clean(el.options[el.selectedIndex].text) : ''});
      continue;
    }
    const lt = labelOf(el);
    const lbEl = el.id ? el.getRootNode().querySelector('label[for="' + CSS.escape(el.id) + '"]') : null;
    out.push({kind: el.tagName === 'TEXTAREA' ? 'textarea' : 'text', type: t, idx, label: lt, name: (el.name || el.id || '').toLowerCase(),
              required: req || /\*|✱/.test(lt) || isReq(lbEl), value: el.value || ''});
  }
  // Yes/No button pairs (Ashby boolean questions)
  for (const box of all(document, 'div')) {
    const bs = [...box.querySelectorAll(':scope > button')];
    if (bs.length === 2 && /^yes$/i.test(clean(bs[0].innerText)) && /^no$/i.test(clean(bs[1].innerText)) && vis(box)) {
      const idx = String(i++); box.setAttribute('data-hunt-idx', idx);
      const lab = groupLabel(bs[0]) || labelOf(bs[0]);
      const on = bs.some(b => /active|selected|checked/i.test(b.className) || b.getAttribute('aria-pressed') === 'true');
      out.push({kind: 'yesno', idx, label: lab, required: /\*|✱/.test(lab), checked: on, options: ['Yes', 'No']});
    }
  }
  for (const g of out) if (g.label) g.label = g.label.slice(0, 400);
  return out;
}"""

CAPTCHA_JS = r"""() => {
  const f = [...document.querySelectorAll('iframe')].find(x => /recaptcha\/api2\/bframe|hcaptcha\.com.*(challenge|frame=challenge)|challenges\.cloudflare\.com/.test(x.src)
     && x.getBoundingClientRect().height > 50 && getComputedStyle(x).visibility !== 'hidden');
  const anchor = [...document.querySelectorAll('iframe')].find(x => /recaptcha\/api2\/anchor|hcaptcha\.com.*checkbox|turnstile/.test(x.src) && x.getBoundingClientRect().height > 30);
  const text = /verify you are human|are you a robot|press and hold|complete the security check|unusual traffic/i.test(document.body ? document.body.innerText.slice(0, 3000) : '');
  return !!(f || anchor || text);
}"""


# ---------- field logic ----------

PROFILE_RX = [
    (r"\bfirst\s*name|given\s*name|preferred\s*(first\s*)?name", "first"),
    (r"\blast\s*name|surname|family\s*name", "last"),
    (r"^\W*(full\s*|legal\s*)?name\W*$|^\W*(your\s*)?full\s*name|^\W*name\s*\*?$", "name"),
    (r"e-?mail", "email"),
    (r"phone|mobile|contact\s*number", "phone"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"website|portfolio|personal\s*(site|url)|other\s*(link|url)|^\W*url", "website"),
    (r"school|college|university|institution", "college"),
    (r"^\W*degree\b|degree\s*(type|level)|highest\s*(level\s*of\s*)?education", "degree"),
    (r"discipline|major|field\s*of\s*study|area\s*of\s*study", "major"),
    (r"graduat\w*\s*(year|date)|class\s*of|expected\s*graduation|year\s*of\s*graduation|end\s*date\s*year", "grad_year"),
    (r"^\W*(current\s*)?(location|city)\b|where\s*(are\s*you|do\s*you)\s*(currently\s*)?(located|live|based)", "location"),
    (r"^\W*country\b", "country"),
]
PAUSE_RX = re.compile(r"(?i)salary|compensation|pay\s*expectation|expected\s*(pay|ctc)|\bctc\b|visa|sponsor|"
                      r"immigration|work\s*permit")
AUTH_RX = re.compile(r"(?i)(legally\s+)?(authori[sz]ed|eligible|permitted|right)\s+to\s+work")
EEO_RX = re.compile(r"(?i)gender|race|ethnic|veteran|disabilit|hispanic|latino|sexual\s*orientation|transgender|pronoun")
DECLINE_RX = re.compile(r"(?i)decline|prefer\s*not|don.?t\s*wish|not\s*to\s*(say|answer|disclose|self)|choose\s*not")
COVER_RX = re.compile(r"(?i)cover\s*letter")
RESUME_RX = re.compile(r"(?i)resume|résumé|\bcv\b|curriculum")
COUNTRIES = ["united states", "usa", "us", "canada", "united kingdom", "uk", "india", "germany", "france", "ireland",
             "netherlands", "singapore", "australia", "japan", "uae", "israel", "mexico", "brazil", "spain", "poland",
             "sweden", "switzerland", "europe", "eu"]
ALIASES = {"us": "united states", "usa": "united states", "u.s.": "united states", "uk": "united kingdom"}


def profile_values(me: dict, email: str) -> dict:
    name = (me.get("name") or "").strip()
    first, _, last = name.partition(" ")
    loc = ", ".join(x for x in (me.get("city"), me.get("country")) if x)
    return {"name": name, "first": first, "last": last.strip(), "email": me.get("gmail") or email,
            "phone": me.get("phone", ""), "linkedin": me.get("linkedin", ""), "github": me.get("github", ""),
            "website": me.get("website") or me.get("github", ""), "college": me.get("college", ""),
            "degree": me.get("degree", ""), "major": me.get("major", ""), "grad_year": str(me.get("grad_year") or ""),
            "location": loc, "country": me.get("country", "")}


def profile_key(label: str) -> str:
    low = re.sub(r"[*✱]", "", label.lower()).strip()
    return next((k for rx, k in PROFILE_RX if re.search(rx, low)), "")


def auth_answer(label: str, me: dict) -> str:
    """Yes/No for 'authorized to work in <country>?' from the profile's authorized_countries; '' if unknown."""
    have = {ALIASES.get(c.strip().lower(), c.strip().lower()) for c in re.split(r"[,;/]", me.get("authorized_countries") or "") if c.strip()}
    if not have:
        return ""
    low = label.lower()
    named = {ALIASES.get(c, c) for c in COUNTRIES if re.search(rf"(?<![a-z]){re.escape(c)}(?![a-z])", low)}
    if not named:
        return ""
    return "Yes" if named <= have else "No"


def best_option(answer: str, options: list[str]) -> str:
    opts = [o for o in options if o and not re.match(r"(?i)^(select|choose|please select|--)", o)]
    if not opts:
        return ""
    a = answer.strip().lower()
    for o in opts:
        if o.strip().lower() == a:
            return o
    if a in ("yes", "no"):
        hit = [o for o in opts if re.match(rf"(?i)^\W*{a}\b", o)]
        return hit[0] if len(hit) == 1 else ""
    m = process.extractOne(answer, opts, scorer=fuzz.WRatio)
    return m[0] if m and m[1] >= 85 else ""


# ---------- the bot ----------

class Pause(Exception):
    pass


class Stop(Exception):
    pass


class Bot:
    def __init__(self, user: User, state_getter):
        self.user = user
        self.get_state = state_getter      # -> (resume_text, resume_path, profile)
        self.queue: list[dict] = []
        self.current: dict | None = None
        self.needs: dict | None = None
        self.mode = "review"
        self.running = False
        self.fails = 0
        self.message = ""
        self.next_at = 0.0
        self._wake = threading.Event()
        self._answer: dict | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._pw = None
        self._ctx = None
        self.lock = threading.RLock()

    # ----- public API (called from server threads) -----

    def status(self) -> dict:
        n = self.needs
        return {"running": self.running, "mode": self.mode, "queue": [{k: j[k] for k in ("key", "title", "company", "url")} for j in self.queue],
                "current": self.current and {k: v for k, v in self.current.items() if k != "job"},
                "needs": n and {k: v for k, v in n.items() if k != "event"},
                "message": self.message, "fails": self.fails, "today": today_submitted(), "cap": DAILY_CAP,
                "next_in": max(0, round(self.next_at - time.time()))}

    def enqueue(self, jobs: list[dict], mode: str) -> int:
        with self.lock:
            have = {j["key"] for j in self.queue} | ({self.current["job"]["key"]} if self.current else set())
            new = [j for j in jobs if j["key"] not in have]
            self.queue += new
            self.mode = "auto" if mode == "auto" else "review"
            self._stop.clear()
            if not self._thread or not self._thread.is_alive():
                self.fails = 0
                self._thread = threading.Thread(target=self._run, name=f"apply-{self.user.id}", daemon=True)
                self._thread.start()
        return len(new)

    def remove(self, key: str) -> None:
        with self.lock:
            self.queue = [j for j in self.queue if j["key"] != key]

    def stop(self) -> None:
        with self.lock:
            self.queue.clear()
        self._stop.set()
        self.respond({"action": "skip"})

    def respond(self, ans: dict) -> None:
        self._answer = ans
        self._wake.set()

    # ----- worker thread -----

    def _say(self, msg: str) -> None:
        self.message = msg
        if self.current:
            self.current.setdefault("log", []).append(f"{datetime.now():%H:%M:%S} {msg}")

    def _context(self):
        if self._ctx and not getattr(self, "_ctx_closed", False):
            return self._ctx
        self._reset_browser()
        from playwright.sync_api import sync_playwright
        if not self._pw:
            self._pw = sync_playwright().start()
        prof = self.user.dir / "browser"
        prof.mkdir(exist_ok=True)
        self._ctx = self._pw.chromium.launch_persistent_context(str(prof), headless=False, viewport=None,
                                                                args=["--start-maximized"], accept_downloads=False)
        self._ctx_closed = False
        self._ctx.on("close", lambda *_: setattr(self, "_ctx_closed", True))   # window closed by you or a crash
        return self._ctx

    def _reset_browser(self) -> None:
        for close in (lambda: self._ctx and self._ctx.close(), lambda: self._pw and self._pw.stop()):
            try:
                close()
            except Exception:
                pass
        self._ctx, self._pw, self._ctx_closed = None, None, False

    def _run(self) -> None:
        CURRENT.set(self.user)
        self.running = True
        try:
            while not self._stop.is_set():
                with self.lock:
                    if not self.queue:
                        break
                    job = self.queue.pop(0)
                if today_submitted() >= DAILY_CAP:
                    self._say(f"Daily cap of {DAILY_CAP} submitted applications reached. Stopped.")
                    with self.lock:
                        self.queue.insert(0, job)
                    break
                ok = self._apply(job)
                if not ok and "closed" in (getattr(self, "last_error", "") or "").lower() and not self._stop.is_set():
                    self._say("The browser window was closed. Opening a new one and retrying this job once.")
                    self._reset_browser()
                    ok = self._apply(job)
                self.fails = 0 if ok else self.fails + 1
                if self.fails >= MAX_FAILS:
                    self.message = f"Stopped after {MAX_FAILS} failures in a row. Check the Done tab, then start again."
                    break
                if self.queue and not self._stop.is_set():
                    gap = random.uniform(*GAP)
                    self.next_at = time.time() + gap
                    self.message = f"Waiting {gap:.0f}s before the next application"
                    self._stop.wait(gap)
                    self.next_at = 0
        finally:
            self.running = False
            self.current = None
            self.needs = None
            if not self.message.startswith(("Stopped", "Daily")):
                self.message = "Queue finished"

    def _record(self, app: dict) -> None:
        c = con()
        c.execute("INSERT OR REPLACE INTO applications(id, job_key, company, title, url, apply_url, ats, mode, status, "
                  "created_at, finished_at, screenshot, confirm_shot, error, log, filled, cover_letter, contact_email) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (app["id"], app["job"]["key"], app["job"]["company"], app["job"]["title"], app["job"]["url"],
                   app.get("apply_url", ""), app.get("ats", ""), self.mode, app["status"], app["created_at"],
                   app.get("finished_at", ""), app.get("screenshot", ""), app.get("confirm_shot", ""),
                   app.get("error", ""), json.dumps(app.get("log", [])[-80:]), json.dumps(app.get("filled", [])),
                   app.get("cover", ""), app["job"].get("email", "")))
        c.commit()

    def _shot(self, page, name: str) -> str:
        d = self.user.dir / "apply"
        d.mkdir(exist_ok=True)
        p = d / f"{self.current['id']}-{name}.png"
        try:
            page.screenshot(path=str(p), full_page=True, timeout=20000)
        except Exception:
            try:
                page.screenshot(path=str(p), timeout=10000)
            except Exception:
                return ""
        return p.name

    def _ask(self, page, kind: str, question: str, options: list[str] | None = None, detail: str = "") -> dict:
        """Block until you answer in the dashboard. kind: captcha | login | question | salary_visa | review | handover | error."""
        shot = self._shot(page, f"needs-{int(time.time())}")
        self.current["status"] = "needs_me" if kind != "review" else "ready_for_review"
        self.current["screenshot"] = shot or self.current.get("screenshot", "")
        self._record(self.current)
        self._answer = None
        self._wake.clear()
        self.needs = {"id": uuid.uuid4().hex[:8], "kind": kind, "question": question, "options": options or [],
                      "detail": detail, "screenshot": shot, "job": {k: self.current["job"][k] for k in ("key", "title", "company", "url")},
                      "since": time.time()}
        self._say(f"Needs you: {kind}: {question[:120]}")
        while not self._wake.wait(1):
            if self._stop.is_set():
                break
        self.needs = None
        ans = self._answer or {"action": "skip"}
        if ans.get("action") == "skip" or self._stop.is_set():
            raise Stop("skipped by you")
        self.current["status"] = "filling"
        return ans

    # ----- one application -----

    def _apply(self, job: dict) -> bool:
        app = {"id": uuid.uuid4().hex[:12], "job": job, "status": "opening", "created_at": db.now(), "log": [], "filled": []}
        self.current = app
        page = None
        try:
            ctx = self._context()
            page = ctx.new_page()
            self._say(f"Opening {job['url']}")
            url = self._resolve(page, job["url"])
            app["ats"], app["apply_url"] = ats_of(url), apply_url(url)
            self._goto(page, app["apply_url"])
            self._open_form(page, app["ats"])
            self._blockers(page)
            self._fill(page, job)
            app["screenshot"] = self._shot(page, "filled")
            if self.mode == "review":
                ans = self._ask(page, "review", "Form filled. Check the browser window or the screenshot, then submit.",
                                detail="Submit = the bot clicks the form's submit button. 'I submitted it myself' if you did.")
                if ans.get("action") == "submitted_by_me":
                    return self._finish(page, "submitted", "you submitted it in the browser")
            return self._submit(page)
        except _Handled:
            return self._finish(page, "submitted", "you finished it in the browser")
        except Stop as e:
            app["error"] = str(e)
            return self._finish(page, "skipped", str(e), ok=True)
        except Exception as e:
            app["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            self._say(f"Failed: {app['error']}")
            if page:
                app["screenshot"] = self._shot(page, "error") or app.get("screenshot", "")
            return self._finish(page, "failed", app["error"])

    def _finish(self, page, status: str, note: str, ok: bool | None = None) -> bool:
        app = self.current
        app["status"], app["finished_at"] = status, db.now()
        self._say(f"{status}: {note}")
        self._record(app)
        if page and status != "handed_over":
            try:
                page.close()
            except Exception:
                pass
        self.last_error = app.get("error", "") if status == "failed" else ""
        self.current = None
        return status in ("submitted", "ready_for_review", "handed_over") if ok is None else ok

    def _goto(self, page, url: str) -> None:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_load_state("networkidle", timeout=10000)
        except Exception:
            pass
        for txt in ("Accept all", "Accept All", "Accept all cookies", "Accept Cookies", "Accept", "I agree", "Allow all"):
            try:
                b = page.get_by_role("button", name=txt, exact=True)
                if b.count() and b.first.is_visible():
                    b.first.click(timeout=2000)
                    break
            except Exception:
                pass

    def _resolve(self, page, url: str) -> str:
        """Job-board pages: find the company's ATS form behind 'Apply on company site'. Else hand over to you."""
        if ats_of(url):
            return url
        self._goto(page, url)
        found = self._ats_link(page)
        if not found:
            for name in (r"apply on company (site|website)", r"apply on employer", r"company site", r"^\s*apply( now)?\s*$"):
                loc = page.get_by_role("link", name=re.compile(name, re.I))
                if not loc.count():
                    loc = page.get_by_role("button", name=re.compile(name, re.I))
                if not loc.count():
                    continue
                try:
                    with page.context.expect_page(timeout=8000) as newp:
                        loc.first.click(timeout=4000)
                    np = newp.value
                    np.wait_for_load_state("domcontentloaded", timeout=30000)
                    if ats_of(np.url):
                        found = np.url
                    np.close()
                except Exception:
                    page.wait_for_timeout(4000)
                    if ats_of(page.url):
                        found = page.url
                if found:
                    break
        if found:
            self._say(f"Company form found: {found}")
            return found
        self._blockers(page)
        ans = self._ask(page, "handover", "This page isn't a Greenhouse/Lever/Ashby/Workable/SmartRecruiters form, "
                        "and no 'apply on company site' link led to one. Finish it yourself in the open browser window.",
                        detail="Click 'I submitted it myself' when done, or Skip.")
        if ans.get("action") == "submitted_by_me":
            raise _Handled()
        raise Stop("handed over")

    def _ats_link(self, page) -> str:
        try:
            html = page.content()
        except Exception:
            return ""
        text = unquote(unquote(html)).replace("\\u002F", "/").replace("&amp;", "&")
        for m in re.finditer(r"https?://[A-Za-z0-9.-]*(greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|smartrecruiters\.com)"
                             r"/[^\s\"'<>\\)]+", text):
            u = m.group(0).rstrip(".,;")
            if re.search(r"/(jobs?|j)/|lever\.co/[^/]+/[0-9a-f-]{36}|ashbyhq\.com/[^/]+/[0-9a-f-]{36}|smartrecruiters\.com/[^/]+/\d+", u):
                return u
        return ""

    def _open_form(self, page, ats: str) -> None:
        if ats == "smartrecruiters":
            for name in (r"i'?m interested", r"apply"):
                b = page.get_by_role("link", name=re.compile(name, re.I))
                if not b.count():
                    b = page.get_by_role("button", name=re.compile(name, re.I))
                if b.count():
                    b.first.click(timeout=5000)
                    page.wait_for_load_state("domcontentloaded", timeout=30000)
                    page.wait_for_timeout(3000)
                    break
        if ats == "greenhouse":
            b = page.get_by_role("button", name=re.compile(r"^\s*apply( for this job| now)?\s*$", re.I))
            if b.count() and b.first.is_visible():
                b.first.click(timeout=4000)
                page.wait_for_timeout(1500)
        if ats == "workable":
            b = page.get_by_role("button", name=re.compile(r"apply for this job", re.I))
            if b.count() and b.first.is_visible():
                b.first.click(timeout=4000)
                page.wait_for_timeout(2000)

    def _blockers(self, page) -> None:
        for _ in range(5):
            try:
                cap = page.evaluate(CAPTCHA_JS)
            except Exception:
                cap = False
            login = False
            try:
                login = page.locator("input[type=password]").first.is_visible(timeout=500) or \
                    bool(re.search(r"(?i)/(login|signin|sign-in|auth|uas/login|account/login)", urlparse(page.url).path))
            except Exception:
                pass
            if not cap and not login:
                return
            kind = "captcha" if cap else "login"
            self._ask(page, kind, "CAPTCHA on the page: solve it in the browser window, then click Continue." if cap
                      else "Login wall: sign in in the browser window (it stays signed in for next time), then click Continue.")
            page.wait_for_timeout(1500)

    def _fill(self, page, job: dict) -> None:
        resume, resume_path, prof = self.get_state()
        me = self.user.me
        vals = profile_values(me, self.user.email)
        cover = ""
        frames = [page.main_frame] + [f for f in page.frames if f != page.main_frame and re.search(
            r"greenhouse|lever|ashby|workable|smartrecruiters", f.url or "")]
        for rnd in range(3):
            changed = False
            free_q: list[tuple] = []
            for fr in frames:
                try:
                    fields = fr.evaluate(JS_SCAN)
                except Exception:
                    continue
                for f in fields:
                    label = f.get("label") or f.get("name") or ""
                    try:
                        if f["kind"] == "file":
                            if f.get("filled"):
                                continue
                            tag = f"{label} {f.get('name', '')}"
                            files = [x for x in fields if x["kind"] == "file"]
                            labelled = any(RESUME_RX.search(f"{x.get('label', '')} {x.get('name', '')}") for x in files)
                            if COVER_RX.search(tag.replace("_", " ")):
                                label = "Cover letter"
                            if RESUME_RX.search(tag) or (not labelled and not COVER_RX.search(tag.replace("_", " "))
                                                         and rnd == 0 and f is files[0]):
                                if resume_path and resume_path.exists():
                                    fr.locator(f'[data-hunt-idx="{f["idx"]}"]').set_input_files(str(resume_path))
                                    self._note(f"Resume uploaded ({label[:40]})")
                                    changed = True
                                    page.wait_for_timeout(2500)
                            elif COVER_RX.search(label):
                                cover = cover or self._cover(job, resume, vals["name"])
                                p = _pdf(cover, self.user.dir / "apply" / f"{self.current['id']}-cover-letter.pdf")
                                fr.locator(f'[data-hunt-idx="{f["idx"]}"]').set_input_files(str(p))
                                self._note("Cover letter uploaded (PDF)")
                                changed = True
                            continue
                        if self._has_value(f):
                            continue
                        ans = self._answer_for(f, label, vals, me, page)
                        if ans is None and f["kind"] in ("textarea", "text") and COVER_RX.search(label):
                            cover = cover or self._cover(job, resume, vals["name"])
                            ans = cover
                        if ans is None and f["kind"] in ("textarea", "text") and not PAUSE_RX.search(label) \
                                and (f["kind"] == "textarea" or len(label) > 30) and rnd == 0:
                            free_q.append((fr, f, label))
                            continue
                        if ans is None:
                            if f.get("required") or (f["kind"] in ("radio", "yesno") and rnd > 0 and f.get("required")):
                                ans = self._pause_question(page, f, label)
                            else:
                                continue
                        if ans is not None and self._set(fr, f, ans):
                            self._note(f"{label[:60]} = {ans[:60]}")
                            changed = True
                    except (Pause, Stop):
                        raise
                    except Exception as e:
                        self._say(f"Could not fill '{label[:50]}': {type(e).__name__}")
            if free_q:
                self._say(f"Answering {len(free_q)} open questions from your resume (Groq)")
                try:
                    got = groq_answers([{"label": l} for _, _, l in free_q], job, resume)
                except GroqError as e:
                    got = {}
                    self._say(f"Groq failed: {e}")
                for i, (fr, f, label) in enumerate(free_q):
                    text = got.get(i)
                    if not text and f.get("required"):
                        text = self._pause_question(page, f, label, "Your resume doesn't cover this. Type the answer.")
                    try:
                        if text and self._set(fr, f, text):
                            self._note(f"{label[:60]} = {text[:60]}…")
                            changed = True
                    except (Pause, Stop):
                        raise
                    except Exception as e:
                        self._say(f"Could not fill '{label[:50]}': {type(e).__name__}")
            if not changed:
                break
            page.wait_for_timeout(1200)

    def _cover(self, job, resume, name) -> str:
        if not job.get("description") and "greenhouse" in job["url"]:
            from sources import greenhouse_description
            job["description"] = greenhouse_description(job["url"])
        self._say("Writing a cover letter from your resume and the job post (Groq)")
        text = cover_letter(job, resume, name)
        self.current["cover"] = text
        return text

    def _note(self, s: str) -> None:
        self.current.setdefault("filled", []).append(s)
        self._say(f"Filled: {s}")

    @staticmethod
    def _has_value(f: dict) -> bool:
        if f["kind"] in ("radio", "checkbox", "yesno"):
            return bool(f.get("checked"))
        return bool((f.get("value") or "").strip())

    def _answer_for(self, f: dict, label: str, vals: dict, me: dict, page) -> str | None:
        key = profile_key(label)
        if key and f["kind"] in ("text", "textarea", "combo", "select") and vals.get(key) and not PAUSE_RX.search(label):
            return vals[key]
        saved = answers.find(label)
        if saved:
            return saved["a"]
        if AUTH_RX.search(label) and not re.search(r"(?i)sponsor|visa", label):
            a = auth_answer(label, me)
            if a:
                return a
        if EEO_RX.search(label) and f.get("options"):
            dec = [o for o in f["options"] if DECLINE_RX.search(o)]
            if dec:
                return dec[0]
        if PAUSE_RX.search(label):
            return self._pause_question(page, f, label, kind="salary_visa")
        return None

    def _pause_question(self, page, f: dict, label: str, detail: str = "", kind: str = "question") -> str:
        ans = self._ask(page, kind, label or "(unlabelled required field)", f.get("options"),
                        detail or "Required question the bot can't answer from your profile, resume or answer bank. "
                                  "Your answer is saved to the answer bank and reused.")
        text = (ans.get("answer") or "").strip()
        if not text:
            raise Stop("no answer given")
        if label and ans.get("save", True):
            answers.put(label, text)
        return text

    def _set(self, fr, f: dict, ans: str) -> bool:
        loc = fr.locator(f'[data-hunt-idx="{f.get("idx", (f.get("idxs") or [""])[0])}"]')
        k = f["kind"]
        if k in ("text", "textarea"):
            loc.first.fill(ans, timeout=5000)
            return True
        if k == "select":
            opt = best_option(ans, f["options"])
            if not opt:
                return False
            loc.first.select_option(label=opt, timeout=5000)
            return True
        if k == "combo":
            loc.first.click(timeout=5000)
            loc.first.fill(ans[:60], timeout=5000)
            fr.page.wait_for_timeout(1200)
            opts = fr.locator('[role="option"]')
            texts = [t.strip() for t in opts.all_inner_texts()][:200]
            pick = best_option(ans, texts) if texts else ""
            if not pick and texts:
                other = [t for t in texts if re.match(r"(?i)^other\b", t)]
                pick = other[0] if other else ""
            if pick:
                opts.nth(texts.index(pick)).click(timeout=5000)
                return True
            loc.first.press("Escape")
            loc.first.fill("", timeout=3000)
            return False
        if k in ("radio", "checkbox"):
            if k == "checkbox" and len(f["options"]) == 1:
                if re.match(r"(?i)^(yes|true|i agree|agree|checked|1)$", ans.strip()):
                    return self._tick(fr, f["idxs"][0])
                return False
            wanted = [a.strip() for a in ans.split(";")] if k == "checkbox" else [ans]
            done = False
            for w in wanted:
                opt = best_option(w, f["options"])
                if opt:
                    done = self._tick(fr, f["idxs"][f["options"].index(opt)]) or done
            return done
        if k == "yesno":
            opt = best_option(ans, ["Yes", "No"])
            if opt:
                loc.locator(f"button:text-is('{opt}')").click(timeout=5000)
                return True
        return False

    @staticmethod
    def _tick(fr, idx) -> bool:
        """Tick a radio/checkbox. Styled ATS forms hide the input, so click its label first, then the input, then JS."""
        el = fr.locator(f'[data-hunt-idx="{idx}"]')
        js_checked = "e => e.checked"
        for how in ("label", "input", "js"):
            try:
                if how == "label":
                    lab = el.evaluate_handle("e => (e.id && e.getRootNode().querySelector('label[for=\"' + CSS.escape(e.id) + '\"]')) || e.closest('label')")
                    if lab.as_element():
                        lab.as_element().click(timeout=4000)
                elif how == "input":
                    el.click(timeout=4000, force=True)
                else:
                    el.evaluate("e => { e.click(); e.dispatchEvent(new Event('change', {bubbles: true})); }")
                if el.evaluate(js_checked):
                    return True
            except Exception:
                continue
        return False

    def _submit(self, page) -> bool:
        self._blockers(page)
        btn = None
        for rx in (r"submit\s*(your\s*)?application", r"^\s*submit\s*$", r"send\s*application", r"^\s*apply( now)?\s*$"):
            b = page.get_by_role("button", name=re.compile(rx, re.I))
            if b.count() and b.first.is_visible():
                btn = b.first
                break
        if btn is None:
            b = page.locator("button[type=submit], input[type=submit]")
            btn = b.first if b.count() else None
        if btn is None:
            raise RuntimeError("no submit button found")
        start_url = page.url
        self._say("Submitting")
        btn.click(timeout=10000)
        for _ in range(30):
            page.wait_for_timeout(1000)
            try:
                if page.evaluate(CAPTCHA_JS):
                    self._ask(page, "captcha", "CAPTCHA after Submit: solve it in the browser window, then click Continue.")
                    continue
                body = page.inner_text("body", timeout=3000)[:6000]
            except Exception:
                continue
            if re.search(r"(?i)thank(s| you) for (applying|your (application|interest))|application (has been |was )?"
                         r"(received|submitted)|we.?ve received your application|successfully (submitted|applied)",
                         body) or re.search(r"(?i)/(confirmation|thank|success)", page.url) and page.url != start_url:
                self.current["confirm_shot"] = self._shot(page, "confirmation")
                return self._finish(page, "submitted", "confirmation page seen")
            errs = re.findall(r"(?i)(this field is required|is required|please (fill|complete|enter|select)[^.\n]{0,60}|"
                              r"invalid [^.\n]{0,40})", body)
            if errs and _ > 3:
                ans = self._ask(page, "question", "The form shows errors after Submit: " + "; ".join(e[0] if isinstance(e, tuple) else e for e in errs[:4]),
                                detail="Fix them in the browser window, then click 'I submitted it myself', or Skip.")
                if ans.get("action") == "submitted_by_me":
                    return self._finish(page, "submitted", "you fixed and submitted it")
                return self._submit(page)
        shot = self._shot(page, "after-submit")
        self.current["confirm_shot"] = shot
        raise RuntimeError("clicked Submit but saw no confirmation within 30s (see screenshot)")


class _Handled(Stop):
    pass


_bots: dict[int, Bot] = {}
_blk = threading.Lock()


def bot(user: User, state_getter) -> Bot:
    with _blk:
        b = _bots.get(user.id)
        if not b:
            b = _bots[user.id] = Bot(user, state_getter)
        b.user = user
        b.get_state = state_getter
        return b


def shot_path(user: User, name: str) -> Path | None:
    p = (user.dir / "apply" / name).resolve()
    return p if p.is_file() and (user.dir / "apply").resolve() in p.parents else None
