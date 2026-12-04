"""Auto-fill an application form (Greenhouse, Lever, Ashby, Workable) in a visible browser. Local mode only.

It fills name, email, phone, LinkedIn, GitHub, college and graduation year, uploads the resume, and answers
free-text questions with Groq using only the resume and the job post. It NEVER clicks Submit: the browser stays
open for you to check every field and submit yourself. Questions the resume can't answer are left empty.
"""
import re
from pathlib import Path

from groqllm import GroqError, chat_json

ATS_HOSTS = {"greenhouse.io": "greenhouse", "lever.co": "lever", "ashbyhq.com": "ashby", "workable.com": "workable"}
NUM = re.compile(r"\d+(?:[.,]\d+)?%?")

# label regex -> profile field. Checked in order; the first match wins.
FIELDS = [
    (r"first\s*name|given\s*name|preferred\s*first", "first"),
    (r"last\s*name|surname|family\s*name", "last"),
    (r"linkedin", "linkedin"),
    (r"github", "github"),
    (r"e-?mail", "email"),
    (r"phone|mobile|contact\s*number", "phone"),
    (r"school|college|university|institution", "college"),
    (r"graduat\w*\s*(year|date)|class\s*of|expected\s*graduation|year\s*of\s*graduation", "grad_year"),
    (r"^(\*\s*)?(full\s*|legal\s*)?name\b|your\s*name", "name"),
    (r"website|portfolio|personal\s*(site|url)", "github"),
]
# Never auto-answered: personal, legal or preference questions only the candidate can answer.
SKIP = re.compile(r"(?i)salary|compensation|visa|sponsor|authori[sz]ed|gender|race|ethnic|veteran|disab|pronoun|"
                  r"address|street|zip|postal|city|country|location|referr|how did you hear|start date|notice|"
                  r"relocat|citizen|birth|age\b|signature|consent|agree|privacy|current company|employer|"
                  r"earliest|when.{0,30}start|deadline|timeline|availability|pronounc|preferred name|nickname|"
                  r"cover letter|captcha|policy|arbitrat|"
                  r"^\W*(are|do|have|will|would|can|did|is)\s+you\b")  # yes/no questions are yours to answer

SYSTEM = """You fill job-application questions for a candidate. Return JSON: {"answers": [{"id": <id>, "answer": "..."}]}.
Answer each question in 1-4 plain sentences, first person, using ONLY facts stated in the resume or the job post.
If the resume does not contain what the question asks, return an empty string for that answer.
Never invent employers, dates, numbers, skills, links or personal details. No flattery, no "passionate"."""

JS_SCAN = """() => {
  const out = [];
  const els = document.querySelectorAll('input, textarea');
  let i = 0;
  for (const el of els) {
    const t = (el.getAttribute('type') || 'text').toLowerCase();
    if (!['text','email','tel','url','number','file',''].includes(t) && el.tagName !== 'TEXTAREA') continue;
    if (el.disabled || el.readOnly) continue;
    // dropdowns (react-select, comboboxes) are left for you: typing into them would pick an option
    if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-autocomplete') ||
        el.closest('[class*="select__input"], [class*="select__value"], [role="listbox"]')) continue;
    if (t !== 'file' && el.offsetParent === null) continue;
    let label = el.getAttribute('aria-label') || '';
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) label = l.innerText; }
    if (!label) { const l = el.closest('label'); if (l) label = l.innerText; }
    if (!label) {
      let p = el.parentElement, n = 0;
      while (p && n < 4 && !label) {
        const l = p.querySelector('label, legend, .application-label, .text');
        if (l && l.innerText && l.innerText.length < 400) label = l.innerText;
        p = p.parentElement; n++;
      }
    }
    label = (label || el.getAttribute('placeholder') || el.name || el.id || '').replace(/\\s+/g, ' ').trim();
    el.setAttribute('data-hunt-idx', String(i));
    out.push({idx: i, tag: el.tagName.toLowerCase(), type: t, label: label.slice(0, 300),
              name: (el.name || el.id || '').toLowerCase(), required: el.required || /\\*/.test(label),
              empty: !el.value});
    i++;
  }
  return out;
}"""


def supported(url: str) -> str:
    host = re.sub(r"^https?://", "", url or "").split("/")[0].lower()
    return next((v for k, v in ATS_HOSTS.items() if host.endswith(k)), "")


def apply_url(url: str) -> str:
    ats, u = supported(url), url.split("?")[0].rstrip("/")
    if ats == "lever" and not u.endswith("/apply"):
        return u + "/apply"
    if ats == "ashby" and not u.endswith("/application"):
        return u + "/application"
    if ats == "workable" and "/j/" in u and not u.endswith("/apply"):
        return u + "/apply/"
    return url


def _values(me: dict, email: str) -> dict:
    name = (me.get("name") or "").strip()
    first, _, last = name.partition(" ")
    return {"name": name, "first": first, "last": last.strip(), "email": me.get("gmail") or email,
            "phone": me.get("phone", ""), "linkedin": me.get("linkedin", ""), "github": me.get("github", ""),
            "college": me.get("college", ""), "grad_year": str(me.get("grad_year") or "")}


def _field_for(label: str) -> str:
    low = label.lower()
    return next((f for rx, f in FIELDS if re.search(rx, low)), "")


def _answers(questions: list[dict], job: dict, resume: str) -> dict[int, str]:
    if not questions:
        return {}
    qs = "\n".join(f'{q["key"]}: {q["label"]}' for q in questions)
    prompt = (f"RESUME:\n{resume[:5000]}\n\nJOB: {job['title']} at {job['company']}\nJOB POST:\n"
              f"{job.get('description', '')[:4000]}\n\nQUESTIONS (id: question):\n{qs}")
    out, _ = chat_json(SYSTEM, prompt, temperature=0.2)
    allowed = (resume + " " + job.get("description", "")).lower()
    res = {}
    for a in out.get("answers") or []:
        try:
            k, text = int(a.get("id")), str(a.get("answer") or "").strip()
        except (TypeError, ValueError):
            continue
        if text and all(n.lower() in allowed for n in NUM.findall(text)):  # drop answers with made-up numbers
            res[k] = text
    return res


def run(job: dict, me: dict, email: str, resume: str, resume_file: Path | None, log) -> dict:
    """Blocks until you close the browser tab. Returns what was filled."""
    from playwright.sync_api import sync_playwright

    url = apply_url(job["url"])
    vals = _values(me, email)
    filled, left, questions = [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        page = browser.new_context(viewport=None).new_page()
        log(0.1, f"opening {url}")
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        frames = [f for f in page.frames if f.url and f.url != "about:blank"]
        uploaded = False
        for fi, frame in enumerate(frames):
            try:
                fields = frame.evaluate(JS_SCAN)
            except Exception:  # noqa: BLE001 - cross-origin or detached frames
                continue
            for f in fields:
                loc = frame.locator(f'[data-hunt-idx="{f["idx"]}"]')
                label = f["label"] or f["name"]
                if f["type"] == "file":
                    is_resume = re.search(r"resume|cv", f"{label} {f['name']}", re.I)
                    if resume_file and not uploaded and (is_resume or not any(
                            x["type"] == "file" and re.search(r"resume|cv", x["label"] + x["name"], re.I)
                            for x in fields)):
                        try:
                            loc.set_input_files(str(resume_file))
                            uploaded = True
                            filled.append("Resume upload")
                        except Exception as e:  # noqa: BLE001
                            left.append(f"Resume upload ({type(e).__name__})")
                    continue
                if not f["empty"]:
                    continue
                if SKIP.search(label):  # personal / legal / preference questions stay yours to answer
                    if f["required"]:
                        left.append(label[:60])
                    continue
                key = _field_for(label)
                if key and vals.get(key):
                    try:
                        loc.fill(vals[key])
                        filled.append(label[:60])
                    except Exception:  # noqa: BLE001
                        left.append(label[:60])
                elif not key and not SKIP.search(label) and (f["tag"] == "textarea" or len(label) > 25):
                    questions.append({"key": len(questions), "frame": fi, "idx": f["idx"], "label": label})
                elif f["required"]:
                    left.append(label[:60])
        if questions:
            log(0.6, f"answering {len(questions)} questions from your resume")
            try:
                ans = _answers(questions, job, resume)
            except GroqError as e:
                ans = {}
                left.append(f"free-text answers (Groq failed: {e})")
            for q in questions:
                text = ans.get(q["key"])
                if not text:
                    left.append(q["label"][:60] + " (not in your resume)")
                    continue
                try:
                    frames[q["frame"]].locator(f'[data-hunt-idx="{q["idx"]}"]').fill(text)
                    filled.append(q["label"][:60])
                except Exception:  # noqa: BLE001
                    left.append(q["label"][:60])
        if not uploaded and resume_file:
            left.append("Resume upload (no upload field found)")
        log(0.9, f"filled {len(filled)} fields. Check everything, then click Submit yourself. "
                 "Close the tab when done.")
        page.wait_for_event("close", timeout=0)
        browser.close()
    return {"filled": filled, "left": left}
