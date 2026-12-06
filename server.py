import json
import os
import re
import threading
import webbrowser
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import accounts
import answers
import applybot
import candidate
import cold
import drafts
import jobs
import keytests
import mailer as mail
import sources
import worker
import xray
from hunt import db, mailer as hmailer
from hunt.config import ROOT, settings
from userctx import CURRENT, User

MODE = (os.environ.get("APP_MODE") or "local").strip().lower()
HOST = os.environ.get("HOST") or ("0.0.0.0" if MODE == "hosted" else "127.0.0.1")
PORT = int(os.environ.get("PORT") or 8765)
ALLOW_SIGNUP = (os.environ.get("ALLOW_SIGNUP") or "true").lower() != "false"
COOKIE_SECURE = (os.environ.get("COOKIE_SECURE") or ("true" if MODE == "hosted" else "false")).lower() == "true"
DIST = Path(os.environ.get("UI_DIR") or ROOT / "frontend" / "dist")
COOKIE = "hunt_session"
EMAIL_RE = re.compile(r"^[\w.%+-]+@[\w-]+(\.[\w-]+)+$")
APPLY = MODE == "local"

accounts.fernet()
app = FastAPI(title="Hunt", docs_url=None, redoc_url=None, openapi_url=None)


EXT_ORIGIN = re.compile(r"^(chrome|moz)-extension://[a-z0-9-]+$")


@app.middleware("http")
async def guard(request: Request, call_next):
    origin = request.headers.get("origin", "")
    ext = request.url.path.startswith("/api/ext/") and EXT_ORIGIN.match(origin)
    if ext and request.method == "OPTIONS":          # the browser extension's CORS preflight
        return Response(status_code=204, headers={"Access-Control-Allow-Origin": origin,
                                                  "Access-Control-Allow-Methods": "GET, POST",
                                                  "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Hunt",
                                                  "Access-Control-Max-Age": "600"})
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD") \
            and request.headers.get("x-hunt") != "1":
        return JSONResponse({"detail": "Missing X-Hunt header"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    if ext:
        resp.headers["Access-Control-Allow-Origin"] = origin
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


VERSION = 2
DEFAULT = {"v": VERSION, "resume": "", "resume_name": "", "resume_file": "", "profile": None, "profile_note": "",
           "jobs": [], "hidden": [], "status": {}, "drafts": {}, "filters": {}, "apply_mode": "review"}
KEEP_ON_UPGRADE = ("resume", "resume_name", "resume_file", "profile", "profile_note")


class State:
    def __init__(self, u: User):
        self.path = u.dir / "state.json"
        self.lock = threading.RLock()
        self.S = json.loads(json.dumps(DEFAULT))
        try:
            old = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("v") == VERSION:
            self.S.update(old)
        else:  # v1 state held jobs from the removed feeds, referral and people data: keep only the resume
            self.S.update({k: old[k] for k in KEEP_ON_UPGRADE if k in old})
            for f in ("xray_cache.json", "xray_usage.json", "xray_raw.json"):
                (u.dir / f).unlink(missing_ok=True)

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
            "apply": APPLY, "signup": ALLOW_SIGNUP, "links": keytests.LINKS}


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
    applybot.bot(u, lambda: ("", None, None)).stop()
    with _slock:
        _states.pop(u.id, None)
    accounts.delete(u.id)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


# ---------------- profile, keys, onboarding ----------------

class Profile(BaseModel):
    name: str | None = None
    gmail: str | None = None
    phone: str | None = None
    linkedin: str | None = None
    github: str | None = None
    website: str | None = None
    college: str | None = None
    degree: str | None = None
    major: str | None = None
    grad_year: str | None = None
    city: str | None = None
    country: str | None = None
    authorized_countries: str | None = None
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


def _counts(u: User) -> dict:
    with as_user(u):
        con = db.connect()
        sent_today = con.execute("SELECT COUNT(*) FROM drafts WHERE status='sent' AND substr(sent_at,1,10)=?",
                                 (db.today(),)).fetchone()[0]
        cap = hmailer.todays_cap(con, settings())
        applied_today = applybot.today_submitted()
    return {"sent_today": sent_today, "cap_today": cap, "applied_today": applied_today, "apply_cap": applybot.DAILY_CAP}


@app.get("/api/state")
def state(u: User = Depends(auth)):
    S = st(u).S
    with as_user(u):
        engine = xray.engines()[0]
    return {"resume_name": S["resume_name"], "profile": S["profile"], "profile_note": S["profile_note"],
            "status": S["status"], "inbox": len(S["jobs"]), "hidden": len(S["hidden"]), "drafts": len(S["drafts"]),
            "filters": S["filters"], "apply_mode": S["apply_mode"], "tasks": worker.active(u.id),
            "xray_engine": engine, **_counts(u), "account": accounts.public(u.id)}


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


# ---------------- Inbox ----------------

HOME = {"india": "India", "united states": "US", "usa": "US", "us": "US"}


def _home(u: User) -> str:
    c = (u.me.get("country") or "").strip().lower()
    if c in HOME:
        return HOME[c]
    return "Europe" if c in jobs.LOC_WORDS["Europe"] else (u.me.get("country") or "India")


def _pair(j: dict) -> tuple[str, str]:
    return re.sub(r"\W", "", j["company"].lower()), re.sub(r"\W", "", j["title"].lower())


def ingest(u: User, found: list[dict], keywords: str = "") -> dict:
    """Dedupe, eligibility filter (hidden with a reason, never dropped silently), match score. Returns counts."""
    try:
        sources.learn(found)          # employers on boards we can read directly join "Company boards"
    except Exception:
        pass
    s = st(u)
    S = s.S
    kws = [k.strip().lower() for k in keywords.split(",") if k.strip()]
    terms = list(dict.fromkeys(jobs.resume_terms(S["resume"]) + [k.lower() for k in (S["profile"] or {}).get("skills", [])[:20]]))
    home = _home(u)
    with s.lock:
        have = {j["key"] for j in S["jobs"]} | {h["key"] for h in S["hidden"]}
        pairs = {_pair(j) for j in S["jobs"]}
        c = {"added": 0, "duplicate": 0, "hidden": 0}
        for j in found:
            j["key"] = drafts.job_key(j)
            j.setdefault("description", "")
            j.setdefault("site", "")
            if j["key"] in have or _pair(j) in pairs:
                c["duplicate"] += 1
                continue
            have.add(j["key"])
            j["email"] = jobs.find_email(j["description"], "post")
            j["eligibility"] = "Check post" if j["location"] == "See post" else jobs.eligibility(j, home)
            j["score"] = jobs.score(j, terms, kws)
            j["found_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            j["posted_at"] = jobs.posted_iso(j.get("posted_at"), "")
            j["posted_how"] = (j.get("posted_how") or "post") if j["posted_at"] else ""
            why = candidate.ineligible(j, S["profile"]) if S["profile"] else None
            modes = S["filters"].get("modes") or []
            if not why and modes and j.get("mode") and j["mode"] not in modes:
                why = f"mode: {j['mode']} (you chose {', '.join(modes)})"
            if not why and S["filters"].get("hide_locked", True) and j["eligibility"].startswith("Locked"):
                why = f"location: {j['location'][:40]} (not open to applicants in {home})"
            if why:
                S["hidden"].insert(0, j | {"reason": why})
                c["hidden"] += 1
                continue
            pairs.add(_pair(j))
            S["jobs"].append(j)
            c["added"] += 1
        S["jobs"].sort(key=lambda j: -j["score"])
        S["hidden"] = S["hidden"][:3000]
    if c["added"]:
        threading.Thread(target=fill_dates, args=(u,), daemon=True).start()
    return c


_dating: set[int] = set()


def fill_dates(u: User) -> None:
    """Read the real posting date of every job that lacks one (company API or the date the posting page declares).
    Postings that say they are closed move to Hidden."""
    if u.id in _dating:
        return
    _dating.add(u.id)
    try:
        s = st(u)
        if not s.S.get("dates_v2"):        # old parser read "apply today" as "posted today": redo those dates
            with s.lock:
                for j in s.S["jobs"] + s.S["hidden"]:
                    if j.get("posted_how") in (None, "", "search"):
                        j["posted_at"] = jobs.posted_iso("", f"{j.get('title', '')} {j.get('description', '')[:600]}")
                        j["posted_how"] = "search" if j["posted_at"] else ""
                        j["date_checked"] = False
                s.S["dates_v2"] = True
            s.save()
        todo = [j for j in s.S["jobs"] if not j.get("posted_at") and not j.get("date_checked")]
        from concurrent.futures import ThreadPoolExecutor

        def one(j):
            try:
                return j["key"], *sources.posting_date(j["url"])
            except Exception:
                return j["key"], "", False
        with ThreadPoolExecutor(8) as ex:
            for key, when, closed in ex.map(one, todo):
                with s.lock:
                    j = next((x for x in s.S["jobs"] if x["key"] == key), None)
                    if not j:
                        continue
                    j["date_checked"] = True
                    if when:
                        j["posted_at"], j["posted_how"] = when, "post"
                    if closed:
                        s.S["jobs"].remove(j)
                        s.S["hidden"].insert(0, j | {"reason": "the posting says it is closed"})
        s.save()
    finally:
        _dating.discard(u.id)


class XraySearch(BaseModel):
    keywords: str = ""
    roles: list[str] = []
    locations: list[str] = []
    modes: list[str] = []          # Remote / Hybrid / Onsite; empty = all
    hide_locked: bool = True
    watch: bool = False            # re-check company boards every 15 min and add new matches


@app.post("/api/xray")
def xray_run(x: XraySearch, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")
    s.S["filters"] = x.model_dump()
    s.save()

    def run(prog):
        c = {"added": 0, "duplicate": 0, "hidden": 0}

        def on_group(found):          # each group's jobs reach the Inbox as soon as that group is done
            for k, v in ingest(u, found, x.keywords).items():
                c[k] += v
            s.save()
        out = xray.run(x.keywords, x.roles, x.locations, prog, on_group=on_group)
        per = {g["label"]: g for g in out["status"].values()}
        s.S["status"]["x-ray"] = {"at": datetime.now().isoformat(timespec="seconds"), "query": out["query"],
                                  "groups": per, "found": len(out["jobs"]), **c}
        return {"found": len(out["jobs"]), **c, "free": out["free"]}
    return {"task": start(u, "search", "xray", run)}


@app.get("/api/xray/raw")
def xray_raw(u: User = Depends(auth)):
    p = u.dir / "xray_raw.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"raw": [], "status": {}, "query": ""}


@app.get("/api/xray/google")
def xray_google(keywords: str = "", roles: str = "", locations: str = "", u: User = Depends(auth)):
    return xray.google_links(keywords, [r for r in roles.split(",") if r], [l for l in locations.split(",") if l])


@app.get("/api/xray/locations")
def xray_locations(u: User = Depends(auth)):
    return xray.conf().get("locations", [])


class BoardSearch(BaseModel):
    keywords: str = ""
    roles: list[str] = []
    modes: list[str] = []
    watch: bool | None = None


@app.post("/api/boards")
def boards(b: BoardSearch, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")
    s.S["filters"] = s.S["filters"] | {"keywords": b.keywords, "roles": b.roles, "modes": b.modes} | (
        {"watch": b.watch} if b.watch is not None else {})
    s.save()

    def run(prog):
        found, stats = sources.fetch_boards(b.keywords, b.roles, prog)
        c = ingest(u, found, b.keywords)
        st(u).S["status"]["boards"] = {"at": datetime.now().isoformat(timespec="seconds"), **stats, **c}
        return {**stats, **c}
    return {"task": start(u, "search", "boards", run)}


class Links(BaseModel):
    text: str


@app.post("/api/links")
def paste_links(l: Links, u: User = Depends(auth)):
    if not l.text.strip():
        raise HTTPException(400, "Paste at least one link")

    def run(prog):
        found, rejected = sources.from_links(l.text)
        c = ingest(u, found)
        st(u).S["status"]["pasted"] = {"at": datetime.now().isoformat(timespec="seconds"), "rejected": rejected, **c}
        return {**c, "rejected": rejected}
    return {"task": start(u, "search", "links", run)}


class Alerts(BaseModel):
    days: int = 14


@app.post("/api/alerts")
def alerts(a: Alerts, u: User = Depends(auth)):
    def run(prog):
        found, stats = sources.from_alerts(max(1, min(a.days, 60)), prog)
        c = ingest(u, found)
        st(u).S["status"]["alerts"] = {"at": datetime.now().isoformat(timespec="seconds"), **stats, **c}
        return {**stats, **c}
    return {"task": start(u, "search", "alerts", run)}


def _app_status(u: User) -> dict[str, dict]:
    with as_user(u):
        out = {}
        for a in reversed(applybot.history(2000)):
            out[a["job_key"]] = {"status": a["status"], "id": a["id"]}
        return out


JOB_OUT = ("key", "title", "company", "location", "mode", "site", "source", "url", "score", "eligibility", "email")


@app.get("/api/jobs")
def list_jobs(u: User = Depends(auth)):
    S = st(u).S
    if not S.get("dates_v2") or any(not j.get("posted_at") and not j.get("date_checked") for j in S["jobs"]):
        threading.Thread(target=fill_dates, args=(u,), daemon=True).start()
    apps = _app_status(u)
    return [{k: j.get(k, "") for k in JOB_OUT} |
            {"snippet": re.sub(r"\s+", " ", j.get("description", ""))[:240], "posted": j.get("posted_at") or "",
             "posted_how": j.get("posted_how") or ("post" if j.get("posted_at") else ""),
             "dating": not j.get("posted_at") and not j.get("date_checked"),
             "found_at": j.get("found_at") or "",
             "ats": applybot.ats_of(j["url"]), "app": apps.get(j["key"])} for j in S["jobs"]]


@app.get("/api/jobs/hidden")
def hidden(u: User = Depends(auth)):
    return [{k: j.get(k, "") for k in JOB_OUT + ("reason",)} for j in st(u).S["hidden"][:1000]]


class Keys(BaseModel):
    keys: list[str]


@app.post("/api/jobs/hide")
def hide(k: Keys, u: User = Depends(auth)):
    s = st(u)
    with s.lock:
        keys = set(k.keys)
        moved = [j | {"reason": "hidden by you"} for j in s.S["jobs"] if j["key"] in keys]
        s.S["jobs"] = [j for j in s.S["jobs"] if j["key"] not in keys]
        s.S["hidden"] = moved + s.S["hidden"]
    s.save()
    return {"hidden": len(moved)}


@app.post("/api/jobs/unhide")
def unhide(k: Keys, u: User = Depends(auth)):
    s = st(u)
    with s.lock:
        keys = set(k.keys)
        back = [{x: v for x, v in j.items() if x != "reason"} for j in s.S["hidden"] if j["key"] in keys]
        s.S["hidden"] = [j for j in s.S["hidden"] if j["key"] not in keys]
        s.S["jobs"] = sorted(s.S["jobs"] + back, key=lambda j: -j.get("score", 0))
    s.save()
    return {"restored": len(back)}


@app.post("/api/jobs/clear")
def clear_inbox(u: User = Depends(auth)):
    s = st(u)
    with s.lock:
        s.S["jobs"], s.S["hidden"] = [], []
    s.save()
    return {"ok": True}


class EmailSet(BaseModel):
    email: str


@app.put("/api/jobs/{key}/email")
def set_job_email(key: str, e: EmailSet, u: User = Depends(auth)):
    v = e.email.strip().lower()
    if v and not EMAIL_RE.match(v):
        raise HTTPException(400, f"Not a valid email: {v}")
    s = st(u)
    j = by_key(s.S).get(key)
    if not j:
        raise HTTPException(404)
    j["email"], j["email_src"] = v, "entered by you"
    s.save()
    return {"ok": True}


# ---------------- Apply bot ----------------

def _bot(u: User) -> applybot.Bot:
    s = st(u)

    def get_state():
        S = s.S
        rf = u.dir / S["resume_file"] if S["resume_file"] else None
        return S["resume"], rf, S["profile"]
    return applybot.bot(u, get_state)


class ApplyReq(BaseModel):
    keys: list[str]
    mode: str = ""


@app.post("/api/apply")
def apply(r: ApplyReq, u: User = Depends(auth)):
    if not APPLY:
        raise HTTPException(403, "The apply bot drives a browser on this computer, so it runs only in local mode.")
    s = st(u)
    if not s.S["resume_file"] or not (u.dir / s.S["resume_file"]).exists():
        raise HTTPException(400, "Upload your resume first (the bot attaches it to each form)")
    missing = [n for n, k in (("name", "name"), ("email", "gmail"), ("phone", "phone")) if not u.me.get(k)]
    if missing:
        raise HTTPException(400, f"Add your {', '.join(missing)} in Settings → Profile first (every form asks)")
    js = [by_key(s.S)[k] for k in r.keys if k in by_key(s.S)]
    if not js:
        raise HTTPException(400, "No such jobs in the Inbox")
    mode = r.mode or s.S["apply_mode"]
    with as_user(u):
        n = _bot(u).enqueue(js, mode)
    return {"queued": n, "mode": mode}


@app.get("/api/apply/status")
def apply_status(u: User = Depends(auth)):
    with as_user(u):
        return _bot(u).status()


class Respond(BaseModel):
    action: str
    answer: str = ""
    save: bool = True


@app.post("/api/apply/respond")
def apply_respond(r: Respond, u: User = Depends(auth)):
    if r.action not in ("continue", "submit", "skip", "submitted_by_me", "answer"):
        raise HTTPException(400, "Unknown action")
    b = _bot(u)
    if not b.needs:
        raise HTTPException(409, "The bot isn't waiting for you right now")
    if r.action == "answer" and not r.answer.strip():
        raise HTTPException(400, "Type an answer")
    b.respond(r.model_dump())
    return {"ok": True}


@app.post("/api/apply/stop")
def apply_stop(u: User = Depends(auth)):
    _bot(u).stop()
    return {"ok": True}


@app.post("/api/apply/remove")
def apply_remove(k: Keys, u: User = Depends(auth)):
    b = _bot(u)
    for key in k.keys:
        b.remove(key)
    return {"ok": True}


class Mode(BaseModel):
    mode: str


@app.put("/api/apply/mode")
def apply_mode(m: Mode, u: User = Depends(auth)):
    if m.mode not in ("review", "auto"):
        raise HTTPException(400, "mode is review or auto")
    s = st(u)
    s.S["apply_mode"] = m.mode
    s.save()
    _bot(u).mode = m.mode
    return {"mode": m.mode}


@app.get("/api/apply/shot/{name}")
def apply_shot(name: str, u: User = Depends(auth)):
    p = applybot.shot_path(u, name)
    if not p:
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png")


@app.get("/api/applications")
def applications(u: User = Depends(auth)):
    with as_user(u):
        rows = applybot.history()
    S = st(u).S
    jobs_by = by_key(S)
    for r in rows:
        r["log"] = json.loads(r["log"] or "[]")
        r["filled"] = json.loads(r["filled"] or "[]")
        j = jobs_by.get(r["job_key"])
        r["contact_email"] = (j or {}).get("email") or r.get("contact_email") or ""
        r["draft"] = r["id"] in S["drafts"]
    return rows


# ---------------- Answer bank ----------------

class Answer(BaseModel):
    q: str | None = None
    a: str | None = None


@app.get("/api/answers")
def answers_list(u: User = Depends(auth)):
    with as_user(u):
        return answers.all_items()


@app.post("/api/answers")
def answers_add(a: Answer, u: User = Depends(auth)):
    if not (a.q or "").strip() or a.a is None:
        raise HTTPException(400, "Question and answer are both needed")
    with as_user(u):
        return answers.put(a.q, a.a)


@app.put("/api/answers/{aid}")
def answers_edit(aid: str, a: Answer, u: User = Depends(auth)):
    with as_user(u):
        it = answers.update(aid, a.q, a.a)
    if not it:
        raise HTTPException(404)
    return it


@app.delete("/api/answers/{aid}")
def answers_del(aid: str, u: User = Depends(auth)):
    with as_user(u):
        answers.delete(aid)
    return {"ok": True}


# ---------------- Outreach: follow-up email after an application ----------------

class FollowReq(BaseModel):
    email: str = ""


@app.post("/api/followup/{app_id}")
def followup(app_id: str, f: FollowReq, u: User = Depends(auth)):
    s = st(u)
    with as_user(u):
        a = next((r for r in applybot.history() if r["id"] == app_id), None)
    if not a or a["status"] != "submitted":
        raise HTTPException(400, "Follow-ups are offered only for submitted applications")
    j = by_key(s.S).get(a["job_key"]) or {"key": a["job_key"], "title": a["title"], "company": a["company"],
                                            "url": a["url"], "description": "", "location": ""}
    to = (f.email or j.get("email") or a.get("contact_email") or "").strip().lower()
    if not EMAIL_RE.match(to or "x"):
        raise HTTPException(400, "No contact email for this job. Type one (e.g. from the job post).")
    src = "the job post" if to == (j.get("email") or "") else "entered by you"

    def run(prog):
        prog(0.2, "drafting with Groq")
        if not j.get("description") and "greenhouse" in j["url"]:
            j["description"] = sources.greenhouse_description(j["url"])
        d = drafts.followup(j, s.S["resume"], to)
        with s.lock:
            s.S["drafts"][app_id] = {"id": app_id, "job": {k: j.get(k, "") for k in ("key", "title", "company", "url",
                                                                                       "location", "description", "source")},
                                     "to_source": src, "approve": False, "created": datetime.now().isoformat(timespec="seconds"), **d}
        return {"error": d.get("error", "")}
    return {"task": start(u, "work", "followup", run)}


def _public_draft(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "job"} | {"job": {k: v for k, v in d["job"].items() if k != "description"}}


@app.get("/api/drafts")
def list_drafts(u: User = Depends(auth)):
    return sorted((_public_draft(d) for d in st(u).S["drafts"].values()), key=lambda d: d.get("created", ""), reverse=True)


class DraftEdit(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None


@app.put("/api/drafts/{did}")
def edit_draft(did: str, e: DraftEdit, u: User = Depends(auth)):
    s = st(u)
    d = s.S["drafts"].get(did)
    if not d:
        raise HTTPException(404)
    if d.get("queued"):
        raise HTTPException(400, "Already queued for sending")
    if e.to is not None and e.to.strip().lower() != (d.get("to") or ""):
        to = e.to.strip().lower()
        if not EMAIL_RE.match(to):
            raise HTTPException(400, f"Not a valid email: {to}")
        d["to"], d["to_source"] = to, "entered by you"
    for k in ("subject", "body"):
        if getattr(e, k) is not None:
            d[k] = getattr(e, k)
    if e.subject is not None or e.body is not None:
        d["issues"] = drafts.problems(d.get("body", ""), d.get("subject", "x"), d["job"], s.S["resume"])
    s.save()
    return _public_draft(d)


@app.delete("/api/drafts/{did}")
def delete_draft(did: str, u: User = Depends(auth)):
    s = st(u)
    s.S["drafts"].pop(did, None)
    s.save()
    return {"ok": True}


def _send_log(u: User):
    path = u.dir / "send.log"

    def log(*parts):
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%H:%M:%S} " + " ".join(str(p) for p in parts) + "\n")
    return path, log


class SendReq(BaseModel):
    ids: list[str]


@app.post("/api/send")
def send(r: SendReq, u: User = Depends(auth)):
    if not accounts.public(u.id)["test_ok"]:
        raise HTTPException(403, "Send a test email to yourself first (Settings → Sending)")
    s = st(u)
    chosen = [d for d in s.S["drafts"].values() if d["id"] in set(r.ids) and not d.get("error") and not d.get("queued")]
    if not chosen:
        raise HTTPException(400, "Nothing to send")
    with as_user(u):
        n, skipped = drafts.queue(chosen, u.me)
    for d in chosen:
        d["queued"] = True
    s.save()
    path, log = _send_log(u)
    for x in skipped:
        log("skipped:", x)
    stop = worker.stop_event(u.id, "send")
    stop.clear()

    def run(prog):
        prog(0.05, f"{n} queued; sending with the daily cap, warmup and 90-300 s gaps")
        try:
            hmailer.send(dry_run=False, log=log, stop=stop.is_set)
        except SystemExit as e:
            log(f"SMTP ERROR: {e}")
        return {"queued": n}
    return {"queued": n, "skipped": skipped, "task": start(u, "send", "send", run)}


@app.post("/api/send/stop")
def send_stop(u: User = Depends(auth)):
    worker.stop_event(u.id, "send").set()
    return {"ok": True}


@app.get("/api/sendlog")
def sendlog(u: User = Depends(auth)):
    p = u.dir / "send.log"
    log = p.read_text(encoding="utf-8", errors="ignore") if p.exists() else ""
    return {"log": log[-8000:], "errors": [l for l in log.splitlines() if "SMTP ERROR" in l or "STOP:" in l]}


@app.post("/api/sync")
def sync_inbox(u: User = Depends(auth)):
    path, log = _send_log(u)

    def run(prog):
        prog(0.1, "reading your Gmail inbox for replies and bounces")
        hmailer.sync(log=log)
        return {"ok": True}
    return {"task": start(u, "work", "sync", run)}


@app.get("/api/sent")
def sent(u: User = Depends(auth)):
    with as_user(u):
        return [dict(r) for r in db.connect().execute(
            "SELECT d.status, d.sent_at, d.created_at, c.email, c.company, j.title, d.subject, d.replied, d.bounced, "
            "d.error FROM drafts d JOIN contacts c ON c.id=d.contact_id LEFT JOIN jobs j ON j.id=d.job_id "
            "WHERE d.kind IN ('dashboard','cold','followup') ORDER BY d.id DESC LIMIT 500")]


# ---------------- Cold email to companies ----------------

class ColdAdd(BaseModel):
    source: str                     # inbox | paste | theme | list
    text: str = ""
    limit: int = 40


@app.get("/api/cold")
def cold_list(u: User = Depends(auth)):
    with as_user(u):
        cold.sync_status()
        L = cold.load()
    out = []
    for l in L.values():
        d = l.get("draft") or {}
        r = l.get("research") or {}
        to = next((c for c in l.get("contacts") or [] if c["email"] == d.get("to")), None)
        out.append({k: l.get(k) for k in ("id", "company", "domain", "source", "status", "error", "added", "updated")}
                   | {"fit": (l.get("fit") or {}).get("score"), "what": r.get("what_they_do", "")[:200],
                      "to": d.get("to", ""), "to_status": (to or {}).get("status", "entered" if d.get("to") else ""),
                      "subject": d.get("subject", ""), "people": len(l.get("people") or []),
                      "contacts": len(l.get("contacts") or []), "job": (l.get("job") or {}).get("title", ""),
                      "sent_at": d.get("sent_at"), "followup": bool(l.get("followup")),
                      "blocks": sum(1 for c in d.get("checks") or [] if c["level"] == "block"),
                      "warns": sum(1 for c in d.get("checks") or [] if c["level"] == "warn")})
    return sorted(out, key=lambda x: (x["status"] in ("sent", "replied", "followed up"), -(x["fit"] or -1), x["added"] or ""))


@app.get("/api/cold/{lid}")
def cold_get(lid: str, u: User = Depends(auth)):
    with as_user(u):
        l = cold.load().get(lid)
    if not l:
        raise HTTPException(404)
    r = dict(l.get("research") or {})
    r.pop("page_text", None)
    return l | {"research": r}


@app.post("/api/cold/add")
def cold_add(a: ColdAdd, u: User = Depends(auth)):
    s = st(u)

    def run(prog):
        stats = {}
        if a.source == "inbox":
            items = cold.from_inbox(s.S["jobs"])
        elif a.source == "paste":
            items = cold.from_paste(a.text)
        elif a.source == "theme":
            if not a.text.strip():
                raise RuntimeError("Type a theme, e.g. 'AI healthcare startups in India'")
            items, stats = cold.from_theme(a.text.strip(), prog)
        elif a.source == "list":
            items = cold.from_list(a.text, a.limit)
        else:
            raise RuntimeError("unknown source")
        items = items[: max(1, min(a.limit, 300))]
        return cold.add(items) | {"found": len(items), **stats}
    with as_user(u):
        return {"task": start(u, "work", "cold_add", lambda prog: _in(u, run, prog))}


def _in(u: User, fn, *args):
    with as_user(u):
        return fn(*args)


class ColdIds(BaseModel):
    ids: list[str]
    redo: bool = False
    confirm_unverified: bool = False


@app.post("/api/cold/process")
def cold_process(r: ColdIds, u: User = Depends(auth)):
    s = st(u)
    if not s.S["resume"]:
        raise HTTPException(400, "Upload your resume first")
    if not r.ids:
        raise HTTPException(400, "Pick companies first")
    stop = worker.stop_event(u.id, "cold")
    stop.clear()

    def run(prog):
        return cold.run_many(r.ids, s.S["resume"], u.me, prog, r.redo, stop.is_set)
    return {"task": start(u, "cold", "cold", lambda prog: _in(u, run, prog))}


@app.post("/api/cold/stop")
def cold_stop(u: User = Depends(auth)):
    worker.stop_event(u.id, "cold").set()
    return {"ok": True}


class ColdEdit(BaseModel):
    to: str | None = None
    subject: str | None = None
    body: str | None = None
    greeting: str | None = None
    status: str | None = None
    followup_body: str | None = None


@app.put("/api/cold/{lid}")
def cold_edit(lid: str, e: ColdEdit, u: User = Depends(auth)):
    with as_user(u):
        L = cold.load()
        l = L.get(lid)
        if not l:
            raise HTTPException(404)
        d = l.get("draft")
        if e.status in ("skipped", "new", "drafted"):
            l["status"] = e.status
        if d and not d.get("queued"):
            if e.to is not None:
                to = e.to.strip().lower()
                if to and not EMAIL_RE.match(to):
                    raise HTTPException(400, f"Not a valid email: {to}")
                d["to"] = to
                c = next((c for c in l["contacts"] if c["email"] == to), None)
                if c and e.greeting is None:
                    d["greeting"] = cold._greeting(c, l["company"])
                elif not c and to:
                    l["contacts"].append({"email": to, "name": "", "title": "", "source": "entered by you", "url": "",
                                          "status": "entered"})
            for k in ("subject", "body", "greeting"):
                if getattr(e, k) is not None:
                    d[k] = getattr(e, k)
            c = next((c for c in l["contacts"] if c["email"] == d.get("to")), {"status": "entered"})
            d["checks"] = cold.spam_check(d["subject"], cold.full_body(d, u.me), d.get("to", ""), c)
        if e.followup_body is not None and l.get("followup") and not l["followup"].get("queued"):
            l["followup"]["body"] = e.followup_body
        cold.save(L)
    return cold_get(lid, u)


@app.delete("/api/cold/{lid}")
def cold_delete(lid: str, u: User = Depends(auth)):
    with as_user(u):
        L = cold.load()
        if (L.get(lid) or {}).get("draft", {}) and L[lid]["draft"].get("queued") and L[lid]["status"] == "queued":
            raise HTTPException(400, "It is queued for sending: stop sending first")
        L.pop(lid, None)
        cold.save(L)
    return {"ok": True}


class ColdRewrite(BaseModel):
    to: str = ""
    note: str = ""                   # what you want changed, passed to the writer


@app.post("/api/cold/{lid}/rewrite")
def cold_rewrite(lid: str, r: ColdRewrite, u: User = Depends(auth)):
    s = st(u)

    def run(prog):
        L = cold.load()
        l = L[lid]
        to = next((c for c in l["contacts"] if c["email"] == (r.to or (l.get("draft") or {}).get("to"))), None) or \
            ({"email": r.to, "status": "entered"} if r.to else {})
        others = [x["draft"]["body"] for k, x in L.items() if k != lid and x.get("draft")]
        prog(0.3, "writing")
        d = cold.write(l, s.S["resume"], to, others, [r.note] if r.note.strip() else None)
        d["checks"] = cold.spam_check(d["subject"], cold.full_body(d, u.me), d["to"], to)
        cold.update(lid, draft=d, status="drafted")
        return {"issues": d["issues"]}
    return {"task": start(u, "work", "cold_rewrite", lambda prog: _in(u, run, prog))}


class TestSend(BaseModel):
    to: str


@app.post("/api/cold/{lid}/test")
def cold_test(lid: str, t: TestSend, u: User = Depends(auth)):
    to = t.to.strip()
    if not EMAIL_RE.match(to):
        raise HTTPException(400, "Enter a valid test address")
    with as_user(u):
        res = cold.test_send(lid, to, u.me)
    if res != "ok":
        raise HTTPException(400, res)
    return {"ok": True}


@app.post("/api/cold/send")
def cold_send(r: ColdIds, u: User = Depends(auth)):
    if not accounts.public(u.id)["test_ok"]:
        raise HTTPException(403, "Send a test email to yourself first (Settings → Sending)")
    with as_user(u):
        n, skipped = cold.queue(r.ids, u.me, r.confirm_unverified)
    path, log = _send_log(u)
    for x in skipped:
        log("skipped:", x)
    if not n:
        return {"queued": 0, "skipped": skipped, "task": ""}
    stop = worker.stop_event(u.id, "send")
    stop.clear()

    def run(prog):
        prog(0.05, f"{n} queued; sending within today's cap, 90-300 s apart")
        with as_user(u):
            try:
                hmailer.send(dry_run=False, log=log, stop=stop.is_set)
            except SystemExit as e:
                log(f"SMTP ERROR: {e}")
            cold.sync_status()
        return {"queued": n}
    return {"queued": n, "skipped": skipped, "task": start(u, "send", "send", run)}


@app.post("/api/cold/followups")
def cold_followups(u: User = Depends(auth)):
    s = st(u)
    return {"task": start(u, "work", "cold_followups",
                          lambda prog: _in(u, lambda: {"drafted": cold.draft_followups(s.S["resume"], u.me)}))}


@app.post("/api/cold/{lid}/followup/send")
def cold_followup_send(lid: str, u: User = Depends(auth)):
    with as_user(u):
        res = cold.queue_followup(lid, u.me)
    if res != "ok":
        raise HTTPException(400, res)
    stop = worker.stop_event(u.id, "send")
    stop.clear()
    path, log = _send_log(u)

    def run(prog):
        with as_user(u):
            hmailer.send(dry_run=False, log=log, stop=stop.is_set)
            cold.sync_status()
        return {"ok": True}
    return {"task": start(u, "send", "send", run)}


@app.get("/api/cold-people")
def cold_people(u: User = Depends(auth)):
    """Everyone found at researched companies, one row per person, with their address when we have one."""
    with as_user(u):
        L = cold.load()
    out = []
    for l in L.values():
        if l.get("status") == "skipped":
            continue
        by_name = {(c.get("name") or "").lower(): c for c in l.get("contacts") or [] if c.get("name")}
        for p in l.get("people") or []:
            c = by_name.get(p["name"].lower()) or {}
            out.append({"lead_id": l["id"], "company": l["company"], "domain": l.get("domain", ""),
                        "what": ((l.get("research") or {}).get("what_they_do") or "")[:220],
                        "fit": (l.get("fit") or {}).get("score"), "name": p["name"], "title": p.get("title", ""),
                        "url": p.get("url", ""), "source": p.get("source", ""), "email": c.get("email", ""),
                        "email_status": c.get("status", ""), "decision": p.get("decision", ""),
                        "is_recipient": bool(c.get("email")) and c.get("email") == (l.get("draft") or {}).get("to")})
    return sorted(out, key=lambda x: (bool(x["decision"]), not x["email"], -(x["fit"] or 0)))


class PersonPick(BaseModel):
    name: str
    decision: str = ""             # yes | no | "" (undo)


@app.post("/api/cold/{lid}/person")
def cold_person(lid: str, p: PersonPick, u: User = Depends(auth)):
    with as_user(u):
        L = cold.load()
        l = L.get(lid)
        if not l:
            raise HTTPException(404)
        person = next((x for x in l.get("people") or [] if x["name"] == p.name), None)
        if not person:
            raise HTTPException(404, "Person not found")
        person["decision"] = p.decision
        c = next((c for c in l.get("contacts") or [] if (c.get("name") or "").lower() == p.name.lower()), None)
        used = False
        d = l.get("draft")
        if p.decision == "yes" and c and d and not d.get("queued"):
            d["to"], d["greeting"] = c["email"], p.name.split()[0]
            d["checks"] = cold.spam_check(d["subject"], cold.full_body(d, u.me), c["email"], c)
            used = True
        cold.save(L)
    return {"ok": True, "email": (c or {}).get("email", ""), "recipient": used}


# ---------------- "Save to Hunt" browser extension + imports from other tools ----------------

EXT_CAPS = (25, 50, 100)


def _ext(u: User) -> dict:
    s = st(u)
    e = s.S.setdefault("ext", {"token_hash": "", "cap": 50, "day": "", "n": 0})
    today = datetime.now().strftime("%Y-%m-%d")
    if e.get("day") != today:
        e.update(day=today, n=0)
    return e


def ext_auth(request: Request) -> User:
    import hashlib
    import hmac
    tok = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
    uid, _, _ = tok.partition(".")
    u = accounts.load(int(uid)) if uid.isdigit() else None
    if not u:
        raise HTTPException(401, "Unknown token: copy a new one from Hunt → Settings → Browser extension")
    want = _ext(u).get("token_hash") or ""
    if not want or not hmac.compare_digest(want, hashlib.sha256(tok.encode()).hexdigest()):
        raise HTTPException(401, "Token was replaced or removed: copy a new one from Hunt → Settings → Browser extension")
    return u


@app.get("/api/ext")
def ext_info(u: User = Depends(auth)):
    e = _ext(u)
    return {"has_token": bool(e.get("token_hash")), "cap": e["cap"], "used_today": e["n"], "caps": EXT_CAPS}


@app.post("/api/ext/token")
def ext_token(u: User = Depends(auth)):
    import hashlib
    import secrets as pysecrets
    tok = f"{u.id}.{pysecrets.token_urlsafe(24)}"
    _ext(u)["token_hash"] = hashlib.sha256(tok.encode()).hexdigest()
    st(u).save()
    return {"token": tok}


@app.delete("/api/ext/token")
def ext_token_del(u: User = Depends(auth)):
    _ext(u)["token_hash"] = ""
    st(u).save()
    return {"ok": True}


class ExtCap(BaseModel):
    cap: int


@app.put("/api/ext/cap")
def ext_cap(c: ExtCap, u: User = Depends(auth)):
    if c.cap not in EXT_CAPS:
        raise HTTPException(400, f"Pick one of {EXT_CAPS}")
    _ext(u)["cap"] = c.cap
    st(u).save()
    return ext_info(u)


@app.get("/api/ext/status")
def ext_status(u: User = Depends(ext_auth)):
    e = _ext(u)
    return {"email": u.email, "cap": e["cap"], "used_today": e["n"], "remaining": max(0, e["cap"] - e["n"])}


class ExtSave(BaseModel):
    kind: str = "person"            # person | company
    url: str
    name: str = ""
    title: str = ""
    company: str = ""
    company_url: str = ""
    emails: list[str] = []


@app.post("/api/ext/save")
def ext_save(x: ExtSave, u: User = Depends(ext_auth)):
    e = _ext(u)
    if e["n"] >= e["cap"]:
        raise HTTPException(429, f"Daily limit reached ({e['cap']} saves). It resets tomorrow; you can change it in Hunt → Settings.")
    with as_user(u):
        try:
            r = cold.capture(x.kind if x.kind in ("person", "company") else "person", x.url[:500], x.name[:80],
                             x.title[:160], x.company[:120], x.company_url[:300], [m[:120] for m in x.emails[:20]])
        except RuntimeError as err:
            raise HTTPException(400, str(err))
    e["n"] += 1
    st(u).save()
    return r | {"used_today": e["n"], "remaining": max(0, e["cap"] - e["n"])}


class ImportReq(BaseModel):
    text: str


@app.post("/api/cold/import")
def cold_import(r: ImportReq, u: User = Depends(auth)):
    if len(r.text) > 2_000_000:
        raise HTTPException(400, "That file is too large")
    return {"task": start(u, "work", "cold_import", lambda prog: _in(u, cold.import_rows, r.text, 100, 10, prog))}


# ---------------- SPA ----------------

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


WATCH_EVERY = 15 * 60


def _board_watch():
    """Keep the public company-board cache fresh (re-read every 15 min), then add new matches for users who turned
    on Watch. New postings therefore reach the Inbox within about 15 minutes of going live."""
    import time as _t
    while True:
        t0 = _t.time()
        try:
            sources.fetch_boards("", [], limit_secs=WATCH_EVERY - 60, kinds={"greenhouse", "lever", "ashby", "recruitee"},
                                 max_age=WATCH_EVERY - 60)
        except Exception as e:
            print("board refresh failed:", e)
        for d in (accounts.USERS.iterdir() if accounts.USERS.exists() else []):
            try:
                u = accounts.load(int(d.name)) if d.name.isdigit() else None
                if not u:
                    continue
                s = st(u)
                f = s.S.get("filters") or {}
                if not f.get("watch") or not s.S.get("resume"):
                    continue
                with as_user(u):
                    found, stats = sources.fetch_boards(f.get("keywords", ""), f.get("roles", []), limit_secs=55)
                    c = ingest(u, found, f.get("keywords", ""))
                s.S["status"]["watch"] = {"at": datetime.now().isoformat(timespec="seconds"), **stats, **c}
                s.save()
            except Exception as e:
                print("watch failed for user", d.name, e)
        _t.sleep(max(60, WATCH_EVERY - (_t.time() - t0)))


if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "reset-password":
        _cli_reset(sys.argv[2])
        sys.exit(0)
    import uvicorn
    url = f"http://127.0.0.1:{PORT}"
    print(f"Hunt is running at {url}  (mode: {MODE})")
    if HOST in ("0.0.0.0", "::"):
        import socket
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as so:
                so.connect(("10.255.255.255", 1))
                lan = so.getsockname()[0]
            print(f"On your phone (same Wi-Fi): http://{lan}:{PORT}")
        except OSError:
            pass
    if MODE == "local" and not os.environ.get("NO_BROWSER"):
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    threading.Thread(target=_board_watch, daemon=True).start()
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
