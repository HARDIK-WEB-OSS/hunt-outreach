import json
import os
import re
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import accounts
import autofill
import candidate
import drafts
import finder
import jobs
import keytests
import mailer as mail
import notes
import worker
import xray
from hunt import db, mailer as hmailer
from hunt.config import ROOT, settings
from userctx import CURRENT, User, submit

MODE = (os.environ.get("APP_MODE") or "local").strip().lower()
HOST = os.environ.get("HOST") or ("0.0.0.0" if MODE == "hosted" else "127.0.0.1")
PORT = int(os.environ.get("PORT") or 8765)
ALLOW_SIGNUP = (os.environ.get("ALLOW_SIGNUP") or "true").lower() != "false"
COOKIE_SECURE = (os.environ.get("COOKIE_SECURE") or ("true" if MODE == "hosted" else "false")).lower() == "true"
DIST = Path(os.environ.get("UI_DIR") or ROOT / "frontend" / "dist")
COOKIE = "hunt_session"
BATCH = 25
EMAIL_RE = re.compile(r"^[\w.%+-]+@[\w-]+(\.[\w-]+)+$")
AUTOFILL = MODE == "local"

accounts.fernet()
app = FastAPI(title="Hunt", docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD") \
            and request.headers.get("x-hunt") != "1":
        return JSONResponse({"detail": "Missing X-Hunt header"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp


def auth(request: Request) -> User:
    uid = accounts.session_user(request.cookies.get(COOKIE))
    u = accounts.load(uid) if uid else None
    if not u:
        raise HTTPException(401, "Sign in first")
    return u


@contextmanager
def as_user(u: User):
    tok = CURRENT.set(u)
    try:
        yield
    finally:
        CURRENT.reset(tok)


DEFAULT = {"resume": "", "resume_name": "", "resume_file": "", "profile": None, "profile_note": "", "jobs": [],
           "status": {}, "fetch_secs": 0, "short": [], "hidden": [], "rejected": [], "contacts": {}, "drafts": {},
           "searched": [], "filters": {}}


class State:
    def __init__(self, u: User):
        self.path = u.dir / "state.json"
        self.lock = threading.RLock()
        self.S = json.loads(json.dumps(DEFAULT))
        try:
            self.S.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        with self.lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.S), encoding="utf-8")
            tmp.replace(self.path)


_states: dict[int, State] = {}
_slock = threading.Lock()


def st(u: User) -> State:
    with _slock:
        if u.id not in _states:
            _states[u.id] = State(u)
        return _states[u.id]


def by_key(S: dict) -> dict[str, dict]:
    return {j["key"]: j for j in S["jobs"]}


def companies_of(S: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for j in S["jobs"]:
        out.setdefault(j["company"], []).append(j)
    for c, js in out.items():
        if c not in S["contacts"] and any(j["email"] for j in js):
            S["contacts"][c] = {"email": next(j["email"] for j in js if j["email"]), "src": "the job post"}
    return out


def best(js: list[dict]) -> dict:
    return max(js, key=lambda j: j["score"])


class Creds(BaseModel):
    email: str
    password: str


def _login_cookie(resp: Response, uid: int) -> None:
    resp.set_cookie(COOKIE, accounts.new_session(uid), max_age=accounts.session_cookie_age(), httponly=True,
                    samesite="strict", secure=COOKIE_SECURE, path="/")


@app.get("/api/me")
def me(request: Request):
    uid = accounts.session_user(request.cookies.get(COOKIE))
    return {"user": accounts.public(uid) if uid and accounts.row(uid) else None, "mode": MODE,
            "autofill": AUTOFILL, "signup": ALLOW_SIGNUP, "links": keytests.LINKS}


@app.post("/api/signup")
def signup(c: Creds, response: Response):
    if not ALLOW_SIGNUP:
        raise HTTPException(403, "Sign-ups are closed on this server")
    email = c.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email")
    if err := accounts.check_password_rules(c.password, email):
        raise HTTPException(400, err)
    first = accounts.count() == 0
    try:
        uid = accounts.create(email, c.password)
    except Exception:
        raise HTTPException(400, "An account with this email already exists")
    if first and MODE == "local":
        accounts.import_legacy(uid)
    _login_cookie(response, uid)
    return {"user": accounts.public(uid)}


@app.post("/api/login")
def login(c: Creds, request: Request, response: Response):
    email = c.email.strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    if accounts.throttled(key):
        raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
    uid = accounts.verify(email, c.password)
    if not uid:
        accounts.failed(key)
        raise HTTPException(401, "Wrong email or password")
    accounts.cleared(key)
    _login_cookie(response, uid)
    return {"user": accounts.public(uid)}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    accounts.end_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class Password(BaseModel):
    password: str


PUBLIC_URL = (os.environ.get("PUBLIC_URL") or "").rstrip("/")
FORGOT_MSG = ("If that account exists, a reset link has been emailed to it (valid 60 minutes). No email? On the computer "
              "or server running Hunt, run:  python server.py reset-password <your email>")


class ChangePw(BaseModel):
    current: str
    new: str


@app.post("/api/password/change")
def change_password(c: ChangePw, response: Response, u: User = Depends(auth)):
    if not accounts.verify(u.email, c.current):
        raise HTTPException(401, "Current password is wrong")
    if err := accounts.check_password_rules(c.new, u.email):
        raise HTTPException(400, err)
    accounts.set_password(u.id, c.new)
    _login_cookie(response, u.id)
    return {"ok": True}


def _reset_link_base() -> str:
    if PUBLIC_URL:
        return PUBLIC_URL
    return f"http://127.0.0.1:{PORT}" if MODE == "local" else ""


def _send_reset(uid: int, to: str, link: str) -> bool:
    import smtplib
    import ssl
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["Subject"] = "Reset your Hunt password"
    msg["To"] = to
    msg.set_content(f"Someone asked to reset the password for {to} on Hunt.\n\nSet a new password (valid 60 minutes, "
                    f"one use):\n{link}\n\nIf this wasn't you, ignore this email; your password stays the same.")
    host = os.environ.get("SMTP_HOST", "").strip()
    try:
        if host:
            user, pw = os.environ.get("SMTP_USER", ""), os.environ.get("SMTP_PASSWORD", "")
            msg["From"] = os.environ.get("SMTP_FROM") or user
            port = int(os.environ.get("SMTP_PORT") or 465)
            if port == 465:
                srv = smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30)
            else:
                srv = smtplib.SMTP(host, port, timeout=30)
                srv.starttls(context=ssl.create_default_context())
            with srv:
                if user:
                    srv.login(user, pw)
                srv.send_message(msg)
            return True
        u = accounts.load(uid)
        gmail, pw = (u.me.get("gmail") or "").strip(), u.secrets.get("GMAIL_APP_PASSWORD", "")
        if not (gmail and pw):
            return False
        msg["From"] = gmail
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=30) as srv:
            srv.login(gmail, pw)
            srv.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as e:
        print(f"password reset email failed: {type(e).__name__}")
        return False


class Forgot(BaseModel):
    email: str


@app.post("/api/password/forgot")
def forgot(f: Forgot, request: Request):
    key = f"forgot|{request.client.host if request.client else ''}"
    if accounts.throttled(key):
        raise HTTPException(429, "Too many requests. Try again in 15 minutes.")
    accounts.failed(key)
    uid = accounts.user_id(f.email.strip().lower())
    base = _reset_link_base()
    if uid and base:
        link = f"{base}/reset?token={accounts.new_reset(uid)}"
        threading.Thread(target=_send_reset, args=(uid, f.email.strip().lower(), link), daemon=True).start()
    return {"message": FORGOT_MSG}


class ResetReq(BaseModel):
    token: str
    password: str


@app.post("/api/password/reset")
def reset_password(r: ResetReq, response: Response):
    if err := accounts.check_password_rules(r.password, accounts.reset_email(r.token)):
        raise HTTPException(400, err)
    uid = accounts.use_reset(r.token)
    if not uid:
        raise HTTPException(400, "This reset link is invalid, used or expired. Ask for a new one.")
    accounts.set_password(uid, r.password)
    _login_cookie(response, uid)
    return {"user": accounts.public(uid)}


@app.post("/api/account/delete")
def delete_account(p: Password, request: Request, response: Response, u: User = Depends(auth)):
    if not accounts.verify(u.email, p.password):
        raise HTTPException(401, "Wrong password")
    worker.shutdown_user(u.id)
    with _slock:
        _states.pop(u.id, None)
    accounts.delete(u.id)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class Profile(BaseModel):
    name: str | None = None
    gmail: str | None = None
    phone: str | None = None
    linkedin: str | None = None
    github: str | None = None
    college: str | None = None
    grad_year: str | None = None
    resume_url: str | None = None


@app.put("/api/profile")
def put_profile(p: Profile, u: User = Depends(auth)):
    if p.gmail and not EMAIL_RE.match(p.gmail.strip()):
        raise HTTPException(400, "Enter a valid Gmail address")
    accounts.update_profile(u.id, p.model_dump(exclude_none=True))
    return accounts.public(u.id)


class Secret(BaseModel):
    value: str = ""


def _clean(name: str, v: str) -> str:
    return v.replace(" ", "").strip() if name == "GMAIL_APP_PASSWORD" else v.strip()


@app.put("/api/secrets/{name}")
def put_secret(name: str, s: Secret, u: User = Depends(auth)):
    if name not in accounts.SECRET_FIELDS:
        raise HTTPException(404)
    if not s.value.strip():
        raise HTTPException(400, "Empty value")
    accounts.set_secret(u.id, name, _clean(name, s.value))
    return accounts.public(u.id)


@app.delete("/api/secrets/{name}")
def del_secret(name: str, u: User = Depends(auth)):
    if name not in accounts.SECRET_FIELDS:
        raise HTTPException(404)
    accounts.set_secret(u.id, name, None)
    return accounts.public(u.id)


@app.post("/api/secrets/{name}/test")
def test_secret(name: str, s: Secret, u: User = Depends(auth)):
    if name not in accounts.SECRET_FIELDS:
        raise HTTPException(404)
    value = _clean(name, s.value) or u.secrets.get(name, "")
    res = keytests.test(name, value, {**u.secrets, "gmail": u.me.get("gmail", "")})
    return {"ok": res == "ok", "message": "Works" if res == "ok" else res}


@app.post("/api/test-email")
def test_email(u: User = Depends(auth)):
    with as_user(u):
        res = mail.send_test()
    if res != "ok":
        raise HTTPException(400, f"SMTP error: {res}")
    accounts.mark_test_ok(u.id)
    return accounts.public(u.id)


@app.post("/api/onboarded")
def onboarded(u: User = Depends(auth)):
    S = st(u).S
    missing = [n for n, ok in (("your name", u.me.get("name")), ("your Gmail address", u.me.get("gmail")),
                               ("the Gmail App Password", u.secrets.get("GMAIL_APP_PASSWORD")),
                               ("a Groq key", u.secrets.get("GROQ_API_KEY")), ("your resume", S["resume"])) if not ok]
    if missing:
        raise HTTPException(400, "Still needed: " + ", ".join(missing))
    accounts.set_onboarded(u.id)
    return accounts.public(u.id)


def _today_counts(u: User) -> dict:
    with as_user(u):
        con = db.connect()
        sent_today = con.execute("SELECT COUNT(*) FROM drafts WHERE status='sent' AND substr(sent_at,1,10)=?",
                                 (db.today(),)).fetchone()[0]
        applied_today = con.execute("SELECT COUNT(*) FROM jobs WHERE applied=1 AND substr(applied_at,1,10)=?",
                                    (db.today(),)).fetchone()[0]
        applied = con.execute("SELECT COUNT(*) FROM jobs WHERE applied=1").fetchone()[0]
        sent = con.execute("SELECT COUNT(*) FROM drafts WHERE kind='dashboard' AND status IN ('sent','approved','failed')"
                           ).fetchone()[0]
        cap = hmailer.todays_cap(con, settings())
    return {"sent_today": sent_today, "cap_today": cap, "applied_today": applied_today, "applied": applied,
            "sent": sent}


@app.get("/api/state")
def state(u: User = Depends(auth)):
    S = st(u).S
    return {"resume_name": S["resume_name"], "profile": S["profile"], "profile_note": S["profile_note"],
            "status": S["status"], "fetch_secs": S["fetch_secs"], "jobs": len(S["jobs"]), "short": len(S["short"]),
            "drafts": len(S["drafts"]), "hidden": len(S["hidden"]) + len(S["rejected"]),
            "referrals": len(S.get("referrals", [])),
            "filters": S["filters"], "tasks": worker.active(u.id), **_today_counts(u),
            "account": accounts.public(u.id)}


@app.post("/api/resume")
async def resume(file: UploadFile | None = File(None), text: str = Form(""), u: User = Depends(auth)):
    if file is not None:
        data = await file.read()
        if len(data) > 8_000_000:
            raise HTTPException(400, "File is larger than 8 MB")
        name = file.filename or "resume.txt"
        ext = Path(name).suffix.lower()
        if ext not in (".pdf", ".docx", ".txt"):
            raise HTTPException(400, "Use a PDF, DOCX or TXT file")
        body = candidate.read_resume(name, data)
        path = u.dir / f"resume{ext}"
    elif text.strip():
        body, name, data, path = text, "pasted text", text.encode("utf-8"), u.dir / "resume.txt"
    else:
        raise HTTPException(400, "Send a file or text")
    if not body.strip():
        raise HTTPException(400, "Could not read any text from that file")
    for old in u.dir.glob("resume.*"):
        old.unlink(missing_ok=True)
    path.write_bytes(data)
    with as_user(u):
        prof, note = candidate.extract_profile(body)
    s = st(u)
    s.S.update(resume=body, resume_name=name, resume_file=path.name, profile=prof, profile_note=note)
    s.save()
    fill = {k: v for k, v in (("name", prof.get("name")), ("grad_year", prof.get("grad_year"))) if v and not u.me.get(k)}
    if fill:
        accounts.update_profile(u.id, fill)
    return state(u)


def start(u: User, lane: str, kind: str, fn) -> str:
    s = st(u)
    return worker.submit(u, lane, kind, fn, after=s.save)


@app.get("/api/tasks/{tid}")
def task(tid: str, u: User = Depends(auth)):
    t = worker.get(u.id, tid)
    if not t:
        raise HTTPException(404)
    return t


class Search(BaseModel):
    roles: list[str] = []
    locations: list[str] = []
    modes: list[str] = []
    keywords: str = ""
    hide_locked: bool = True


@app.post("/api/search")
def search(q: Search, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")
    s.S["filters"] = q.model_dump()
    s.save()

    def run(prog):
        t0, rejected = time.time(), []
        found, status = jobs.fetch(q.roles, q.locations, "Any", q.keywords, s.S["resume"], progress=prog,
                                   only_eligible=q.hide_locked, profile=s.S["profile"], rejected=rejected)
        if q.modes:
            kept = [j for j in found if j["mode"] in q.modes]
            if len(kept) < len(found):
                status["hidden"] = (status.get("hidden", "") + f", {len(found) - len(kept)} mode").strip(", ")
            found = kept
        for j in found:
            j["key"] = drafts.job_key(j)
        hidden = {h["key"] for h in s.S["hidden"]}
        found = [j for j in found if j["key"] not in hidden]
        status["total"] = status.get("total", "").split(",")[0] + f", {len(found)} shown"
        with s.lock:
            s.S.update(jobs=found, status=status, fetch_secs=round(time.time() - t0), rejected=rejected[:2000])
            s.S["short"] = [k for k in s.S["short"] if k in {j["key"] for j in found}]
        return len(found)
    return {"task": start(u, "work", "search", run)}


def _posted(p: str) -> str:
    return p[:10] if p else ""


@app.get("/api/jobs")
def list_jobs(u: User = Depends(auth)):
    s = st(u)
    with as_user(u):
        applied = drafts.applied_keys()
    S = s.S
    short = set(S["short"])
    cos = companies_of(S)
    out = []
    for j in S["jobs"]:
        ct = S["contacts"].get(j["company"], {})
        out.append({k: j[k] for k in ("key", "score", "title", "company", "location", "mode", "eligibility", "source",
                                      "url")} |
                   {"posted": _posted(j.get("posted_at", "")), "snippet": re.sub(r"\s+", " ", j["description"])[:260],
                    "big": finder.is_big(j), "applied": j["key"] in applied, "shortlisted": j["key"] in short,
                    "email": ct.get("email", ""), "email_src": ct.get("src", ""),
                    "contact_checked": j["company"] in S["contacts"], "roles_at_company": len(cos[j["company"]]),
                    "ats": autofill.supported(j["url"]), "drafted": ("job:" + j["key"]) in S["drafts"]})
    return out


@app.get("/api/jobs/{key}")
def job_detail(key: str, u: User = Depends(auth)):
    j = by_key(st(u).S).get(key)
    if not j:
        raise HTTPException(404)
    return {"title": j["title"], "company": j["company"], "url": j["url"], "description": j["description"]}


class Keys(BaseModel):
    keys: list[str]


@app.post("/api/shortlist/add")
def short_add(k: Keys, u: User = Depends(auth)):
    s = st(u)
    s.S["short"] = list(dict.fromkeys(s.S["short"] + [x for x in k.keys if x in by_key(s.S)]))
    s.save()
    return {"short": len(s.S["short"])}


@app.post("/api/shortlist/remove")
def short_remove(k: Keys, u: User = Depends(auth)):
    s = st(u)
    s.S["short"] = [x for x in s.S["short"] if x not in set(k.keys)]
    s.save()
    return {"short": len(s.S["short"])}


@app.post("/api/hide")
def hide(k: Keys, u: User = Depends(auth)):
    s = st(u)
    with s.lock:
        keys = set(k.keys)
        moved = [j for j in s.S["jobs"] if j["key"] in keys]
        s.S["jobs"] = [j for j in s.S["jobs"] if j["key"] not in keys]
        s.S["hidden"] = [{**j, "hidden_at": date.today().isoformat()} for j in moved] + s.S["hidden"]
        s.S["short"] = [x for x in s.S["short"] if x not in keys]
    s.save()
    return {"hidden": len(moved)}


@app.post("/api/unhide")
def unhide(k: Keys, u: User = Depends(auth)):
    s = st(u)
    with s.lock:
        keys = set(k.keys)
        back = [{x: v for x, v in j.items() if x != "hidden_at"} for j in s.S["hidden"] if j["key"] in keys]
        s.S["hidden"] = [j for j in s.S["hidden"] if j["key"] not in keys]
        s.S["jobs"] = sorted(s.S["jobs"] + back, key=lambda j: -j["score"])
    s.save()
    return {"restored": len(back)}


@app.get("/api/hidden")
def hidden(u: User = Depends(auth)):
    S = st(u).S
    return {"mine": [{"key": j["key"], "title": j["title"], "company": j["company"], "url": j["url"],
                      "date": j.get("hidden_at", "")} for j in S["hidden"]],
            "filtered": S["rejected"][:500], "filtered_total": len(S["rejected"]),
            "summary": S["status"].get("hidden", "")}


@app.post("/api/applied")
def applied(k: Keys, u: User = Depends(auth)):
    js = [by_key(st(u).S)[x] for x in k.keys if x in by_key(st(u).S)]
    with as_user(u):
        drafts.mark_applied(js)
    return {"ok": True, "marked": len(js)}


@app.get("/api/links")
def links(roles: str = "", locations: str = "", modes: str = "", keywords: str = "", u: User = Depends(auth)):
    m = [x for x in modes.split(",") if x]
    return jobs.deep_links([r for r in roles.split(",") if r], [l for l in locations.split(",") if l],
                           m[0] if len(m) == 1 else "Any", keywords)


class Names(BaseModel):
    companies: list[str]


@app.post("/api/contacts/find")
def find_contacts(n: Names, u: User = Depends(auth)):
    s = st(u)
    cos = companies_of(s.S)
    need = [c for c in dict.fromkeys(n.companies) if c in cos and not s.S["contacts"].get(c, {}).get("email")]
    if not need:
        raise HTTPException(400, "Those companies already have an email")

    def run(prog):
        found = 0
        with ThreadPoolExecutor(max_workers=8) as ex:
            futs = {submit(ex, finder.find_contact, best(cos[c])): c for c in need}
            for i, f in enumerate(as_completed(futs), 1):
                email, src = f.result()
                s.S["contacts"][futs[f]] = {"email": email, "src": src}
                found += bool(email)
                prog(i / len(futs), f"{i}/{len(futs)} checked · {found} found")
        return {"found": found, "checked": len(need),
                "reasons": {c: s.S["contacts"][c]["src"] for c in need if not s.S["contacts"][c]["email"]}}
    return {"task": start(u, "work", "contacts", run)}


class Contact(BaseModel):
    company: str
    email: str


@app.put("/api/contacts")
def set_contact(c: Contact, u: User = Depends(auth)):
    e = c.email.strip().lower()
    if e and not EMAIL_RE.match(e):
        raise HTTPException(400, f"Not a valid email: {e}")
    s = st(u)
    s.S["contacts"][c.company] = {"email": e, "src": "entered by you"} if e else {}
    s.save()
    return {"ok": True}


JOB_FIELDS = ("key", "title", "company", "location", "url", "source", "description", "score")


def _draft_task(u: User, items: list[tuple[str, dict, object]]) -> str:
    s = st(u)

    def run(prog):
        done = 0
        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = {submit(ex, fn): (did, j) for did, j, fn in items}
            for i, f in enumerate(as_completed(futs), 1):
                did, j = futs[f]
                res = f.result()
                with s.lock:
                    s.S["drafts"][did] = {"id": did, "job": {k: j[k] for k in JOB_FIELDS}, "approve": False,
                                          "created": datetime.now().isoformat(timespec="seconds"), **res}
                done += not res.get("error")
                prog(i / len(futs), f"{i}/{len(futs)} drafted")
        return {"drafted": done, "failed": len(items) - done}
    return start(u, "work", "drafts", run)


def _job_draft_fn(u: User, j: dict):
    s = st(u)

    def fn():
        ct = s.S["contacts"].get(j["company"], {})
        if not finder.is_big(j) and ct.get("email") and not j.get("email"):
            return drafts.draft_to(j, s.S["resume"], ct["email"], ct["src"])
        res = drafts.draft(j, s.S["resume"], finder.is_big(j))
        if res.get("to") and j["company"] not in s.S["contacts"]:
            s.S["contacts"][j["company"]] = {"email": res["to"], "src": res.get("to_source", "")}
        return res
    return fn


@app.post("/api/drafts/jobs")
def draft_jobs(k: Keys, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")
    js = [by_key(s.S)[x] for x in k.keys if x in by_key(s.S)][:BATCH]
    if not js:
        raise HTTPException(400, "No such jobs")
    return {"task": _draft_task(u, [("job:" + j["key"], j, _job_draft_fn(u, j)) for j in js])}


@app.post("/api/drafts/{did:path}/regenerate")
def regenerate(did: str, u: User = Depends(auth)):
    s = st(u)
    d = s.S["drafts"].get(did)
    if not d:
        raise HTTPException(404)
    j = by_key(s.S).get(d["job"]["key"]) or d["job"]
    return {"task": _draft_task(u, [(did, j, _job_draft_fn(u, j))])}


def _public_draft(d: dict) -> dict:
    x = {k: v for k, v in d.items() if k != "job"} | {"job": {k: v for k, v in d["job"].items() if k != "description"}}
    if x.get("kind") == "referral":
        x["links"] = finder.linkedin_links(d["job"]["company"], d["job"]["title"])
    return x


@app.get("/api/drafts")
def list_drafts(u: User = Depends(auth)):
    return sorted((_public_draft(d) for d in st(u).S["drafts"].values()), key=lambda d: d.get("created", ""),
                  reverse=True)


class DraftEdit(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    approve: bool | None = None


@app.put("/api/drafts/{did:path}")
def edit_draft(did: str, e: DraftEdit, u: User = Depends(auth)):
    s = st(u)
    d = s.S["drafts"].get(did)
    if not d:
        raise HTTPException(404)
    if d.get("queued"):
        raise HTTPException(400, "Already queued for sending")
    if e.to is not None:
        to = e.to.strip().lower()
        if to != (d.get("to") or ""):
            if not EMAIL_RE.match(to):
                raise HTTPException(400, f"Not a valid email: {to}")
            d["to"], d["to_source"] = to, "entered by you"
    for k in ("subject", "body", "approve"):
        v = getattr(e, k)
        if v is not None:
            d[k] = v
    if e.subject is not None or e.body is not None:
        d["issues"] = drafts.problems(d.get("body", ""), d.get("subject", "x"), d["job"], s.S["resume"])
    s.save()
    return _public_draft(d)


@app.delete("/api/drafts/{did:path}")
def delete_draft(did: str, u: User = Depends(auth)):
    s = st(u)
    s.S["drafts"].pop(did, None)
    s.save()
    return {"ok": True}


class SendReq(BaseModel):
    ids: list[str] = []
    confirm_guessed: bool = False


def _send_log(u: User):
    path = u.dir / "send.log"

    def log(*parts):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S} " + " ".join(str(p) for p in parts) + "\n")
    return path, log


@app.post("/api/send")
def send(r: SendReq, u: User = Depends(auth)):
    if not accounts.public(u.id)["test_ok"]:
        raise HTTPException(403, "Send a test email to yourself first (Settings → Sending)")
    s = st(u)
    pool = [d for d in s.S["drafts"].values() if d.get("kind") == "email" and not d.get("error")
            and not d.get("queued")]
    chosen = [d for d in pool if d["id"] in set(r.ids)] if r.ids else [d for d in pool if d.get("approve") and not d.get("guessed")]
    if any(d.get("guessed") for d in chosen) and not r.confirm_guessed:
        raise HTTPException(409, "This address is a GUESS (unverified). Confirm to send it anyway.")
    if r.ids:
        for d in chosen:
            d["approve"] = True
    if not chosen and not any(t["kind"] == "send" for t in worker.active(u.id)):
        raise HTTPException(400, "No approved emails to send")
    with as_user(u):
        n, skipped = drafts.queue(chosen)
    for d in chosen:
        d["queued"] = True
    s.save()
    path, log = _send_log(u)
    path.write_text("", encoding="utf-8")
    for x in skipped:
        log("skipped:", x)
    stop = worker.stop_event(u.id, "send")

    def run(prog):
        prog(0.05, f"{n} queued; sending with the daily cap and 90-300 s gaps")
        try:
            hmailer.send(dry_run=False, log=log, stop=stop.is_set)
        except SystemExit as e:
            log(f"SMTP ERROR: {e}")
        return {"queued": n}
    tid = start(u, "send", "send", run)
    return {"queued": n, "skipped": skipped, "task": tid}


@app.post("/api/send/stop")
def send_stop(u: User = Depends(auth)):
    worker.stop_event(u.id, "send").set()
    return {"ok": True}


@app.get("/api/sendlog")
def sendlog(u: User = Depends(auth)):
    p = u.dir / "send.log"
    log = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
    errs = [l for l in log.splitlines() if "SMTP ERROR" in l or "STOP:" in l]
    return {"log": log[-8000:], "errors": errs}


@app.post("/api/sync")
def sync_inbox(u: User = Depends(auth)):
    path, log = _send_log(u)

    def run(prog):
        prog(0.1, "reading your Gmail inbox for replies and bounces")
        hmailer.sync(log=log)
        return {"ok": True}
    return {"task": start(u, "work", "sync", run)}


@app.get("/api/history")
def history(u: User = Depends(auth)):
    with as_user(u):
        con = db.connect()
        sent = [dict(r) for r in con.execute(
            "SELECT d.status, d.sent_at, d.created_at, c.email, c.company, j.title, j.url, d.subject, d.replied, "
            "d.bounced, d.error FROM drafts d JOIN contacts c ON c.id=d.contact_id LEFT JOIN jobs j ON j.id=d.job_id "
            "WHERE d.kind='dashboard' ORDER BY d.id DESC LIMIT 500")]
        applied = [dict(r) for r in con.execute(
            "SELECT j.company, j.title, j.url, j.applied_at, "
            "EXISTS(SELECT 1 FROM drafts d WHERE d.job_id=j.id AND d.replied=1) AS replied "
            "FROM jobs j WHERE j.applied=1 ORDER BY j.applied_at DESC LIMIT 500")]
    return {"sent": sent, "applied": applied}


class XrayJobs(BaseModel):
    roles: list[str] = []
    locations: list[str] = []
    modes: list[str] = []
    keywords: str = ""
    hide_locked: bool = True


@app.get("/api/xray/quota")
def xray_quota(u: User = Depends(auth)):
    with as_user(u):
        return xray.quota(u.id)


@app.get("/api/xray/jobs/links")
def xray_job_links(roles: str = "", locations: str = "", keywords: str = "", u: User = Depends(auth)):
    return xray.job_links([r for r in roles.split(",") if r], [l for l in locations.split(",") if l], keywords)


@app.post("/api/xray/jobs")
def xray_jobs(x: XrayJobs, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")

    def run(prog):
        from candidate import ineligible
        found, status = xray.run_jobs(x.roles, x.locations, x.keywords, prog)
        kws = [k.strip().lower() for k in x.keywords.split(",") if k.strip()]
        terms = list(dict.fromkeys(jobs.resume_terms(s.S["resume"]) +
                                   [k.lower() for k in (s.S["profile"] or {}).get("skills", [])[:20]]))
        with s.lock:
            have = {j["key"] for j in s.S["jobs"]} | {h["key"] for h in s.S["hidden"]}
            pairs = {(re.sub(r"\W", "", j["company"].lower()), re.sub(r"\W", "", j["title"].lower())) for j in s.S["jobs"]}
            added, hidden = [], {"duplicate": 0, "not eligible": 0, "US/EU-only": 0, "mode": 0}
            for j in found:
                j["key"] = drafts.job_key(j)
                pair = (re.sub(r"\W", "", j["company"].lower()), re.sub(r"\W", "", j["title"].lower()))
                if j["key"] in have or pair in pairs:
                    hidden["duplicate"] += 1
                    continue
                if x.modes and j["mode"] not in x.modes:
                    hidden["mode"] += 1
                    continue
                why = ineligible(j, s.S["profile"]) if s.S["profile"] else None
                if why:
                    hidden["not eligible"] += 1
                    s.S["rejected"].append({k: j[k] for k in ("title", "company", "location", "url")} | {"reason": why})
                    continue
                j["eligibility"] = "Check post" if j["location"] == "See post" else jobs.eligibility(j)
                if x.hide_locked and j["eligibility"].startswith("Locked"):
                    hidden["US/EU-only"] += 1
                    continue
                j["score"] = jobs.score(j, terms, kws)
                j["company_jobs"] = 1
                have.add(j["key"])
                pairs.add(pair)
                added.append(j)
            s.S["jobs"] = sorted(s.S["jobs"] + added, key=lambda j: -j["score"])
            s.S["status"]["x-ray"] = (f"{len(added)} added, " + ", ".join(f"{n} {k}" for k, n in hidden.items() if n)
                                      + " | " + "; ".join(f"{k}: {v}" for k, v in status.items()))
        return {"added": len(added), "status": status}
    return {"task": start(u, "work", "xray", run)}


def _job_and_people(u: User, key: str):
    s = st(u)
    j = by_key(s.S).get(key)
    if not j:
        raise HTTPException(404, "Job not found")
    return s, j, s.S.setdefault("people", {}).setdefault(key, {"people": [], "referrers": [], "notes": []})


def _plan(u: User, s: State, j: dict) -> dict:
    return xray.referral_plan(j, u.me, s.S["profile"] or {})


@app.get("/api/xray/people/{key}")
def xray_people(key: str, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, key)
    plan = _plan(u, s, j)
    return {**P, "job": {k: j[k] for k in ("key", "title", "company", "url")}, "plan": plan,
            "people_links": xray.people_links(j["company"]), "referrer_links": xray.referral_sets(plan)}


@app.post("/api/xray/people/{key}")
def xray_people_run(key: str, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, key)

    def run(prog):
        prog(0.2, f"searching LinkedIn results for {j['company']}")
        found, notes = xray.run_people(j["company"])
        with s.lock:
            P["people"], P["notes"] = found, notes
        return {"found": len(found)}
    return {"task": start(u, "work", "people", run)}


@app.post("/api/xray/referrers/{key}")
def xray_referrers_run(key: str, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, key)
    plan = _plan(u, s, j)

    def run(prog):
        prog(0.2, f"searching for people at {j['company']} (max 4 searches)")
        known = {xray._norm(p["name"]) for p in P["people"]}
        found, notes = xray.run_referrers(j, plan, known, finder.domain(j))
        with s.lock:
            P["referrers"], P["notes"] = found, notes
        return {"found": len(found)}
    return {"task": start(u, "work", "referrers", run)}


class PersonReq(BaseModel):
    key: str
    person_id: str
    email: str = ""


def _find_person(P: dict, pid: str) -> dict:
    p = next((x for x in P["people"] + P["referrers"] if x["id"] == pid), None)
    if not p:
        raise HTTPException(404, "Person not found")
    return p


@app.post("/api/xray/note")
def xray_note(r: PersonReq, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, r.key)
    with as_user(u):
        return notes.linkedin_note(j, s.S["resume"], _find_person(P, r.person_id))


@app.post("/api/xray/referral-draft")
def xray_referral_draft(r: PersonReq, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, r.key)
    with as_user(u):
        return notes.referral_request(j, s.S["resume"], u.me.get("resume_url", ""), _find_person(P, r.person_id))


@app.post("/api/xray/guess")
def xray_guess(r: PersonReq, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, r.key)
    p = _find_person(P, r.person_id)
    d = finder.domain(j)
    return xray.guess_emails(p["name"], finder._root(d) if d else "")


@app.post("/api/xray/guess/draft")
def xray_guess_draft(r: PersonReq, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, r.key)
    p = _find_person(P, r.person_id)
    email = r.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Not a valid email")

    def fn():
        res = drafts.draft_to(j, s.S["resume"], email, f"GUESSED from {p['name']}'s name (UNVERIFIED)")
        return {**res, "guessed": True}
    return {"task": _draft_task(u, [(f"guess:{j['key']}:{email}", j, fn)])}


class Referral(BaseModel):
    key: str
    person_id: str
    platform: str = ""


class RefUpdate(BaseModel):
    status: str


REF_STATUS = ("Requested", "Accepted", "Referred", "No reply")


@app.get("/api/referrals")
def referrals(u: User = Depends(auth)):
    return st(u).S.get("referrals", [])


@app.post("/api/referrals")
def add_referral(r: Referral, u: User = Depends(auth)):
    s, j, P = _job_and_people(u, r.key)
    p = _find_person(P, r.person_id)
    plat = r.platform or p["platform"]
    today = date.today()
    item = {"id": f"{p['id']}:{j['key']}", "name": p["name"], "title": p.get("title", ""), "company": j["company"],
            "job": j["title"], "job_url": j["url"], "platform": plat, "profile": p["links"].get(plat) or p["url"],
            "country": p.get("country") or (p.get("location", "").split(",")[-1].strip() if p.get("location") else ""),
            "contacted": today.isoformat(), "follow_up": (today + timedelta(days=5)).isoformat(), "status": "Requested"}
    with s.lock:
        refs = [x for x in s.S.setdefault("referrals", []) if x["id"] != item["id"]]
        s.S["referrals"] = [item] + refs
    s.save()
    return item


@app.put("/api/referrals/{rid:path}")
def update_referral(rid: str, r: RefUpdate, u: User = Depends(auth)):
    if r.status not in REF_STATUS:
        raise HTTPException(400, f"Status must be one of {', '.join(REF_STATUS)}")
    s = st(u)
    item = next((x for x in s.S.get("referrals", []) if x["id"] == rid), None)
    if not item:
        raise HTTPException(404)
    item["status"] = r.status
    s.save()
    return item


@app.delete("/api/referrals/{rid:path}")
def delete_referral(rid: str, u: User = Depends(auth)):
    s = st(u)
    s.S["referrals"] = [x for x in s.S.get("referrals", []) if x["id"] != rid]
    s.save()
    return {"ok": True}


@app.post("/api/autofill/{key}")
def run_autofill(key: str, u: User = Depends(auth)):
    if not AUTOFILL:
        raise HTTPException(403, "Auto-fill runs only in local mode. Use Open apply page.")
    s = st(u)
    j = by_key(s.S).get(key)
    if not j:
        raise HTTPException(404)
    if not autofill.supported(j["url"]):
        raise HTTPException(400, "Auto-fill supports Greenhouse, Lever, Ashby and Workable forms")
    rf = u.dir / s.S["resume_file"] if s.S["resume_file"] else None

    def run(prog):
        return autofill.run(j, u.me, u.email, s.S["resume"], rf if rf and rf.exists() else None, prog)
    return {"task": start(u, f"autofill-{key}", "autofill", run)}


if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}")
def spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and f.is_file() and DIST.resolve() in f.parents:
        return FileResponse(f)
    if not (DIST / "index.html").exists():
        raise HTTPException(503, "UI not built. Run: cd frontend && npm install && npm run build")
    return FileResponse(DIST / "index.html")


def _cli_reset(email: str) -> None:
    import getpass
    import sys
    uid = accounts.user_id(email.strip().lower())
    if not uid:
        sys.exit(f"No account for {email}")
    pw = getpass.getpass("New password: ")
    if pw != getpass.getpass("Repeat it: "):
        sys.exit("Passwords don't match")
    if err := accounts.check_password_rules(pw, email):
        sys.exit(err)
    accounts.set_password(uid, pw)
    print("Password changed. Sign in with the new password.")


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "reset-password":
        _cli_reset(sys.argv[2])
        sys.exit(0)
    import uvicorn
    url = f"http://127.0.0.1:{PORT}"
    print(f"Hunt is running at {url}  (mode: {MODE})")
    if MODE == "local" and not os.environ.get("NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
