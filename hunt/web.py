"""Local review dashboard: http://127.0.0.1:5050 - approve / edit / skip every email before it is sent."""
import re

from flask import Flask, redirect, render_template_string, request, url_for

from . import db, profile, writer
from .config import settings

app = Flask(__name__)

BASE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Outreach review</title><style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mute:#667085;--line:#e4e7ec;--acc:#2f6feb;--ok:#1a7f37;--warn:#b54708;--bad:#b42318}
*{box-sizing:border-box}body{margin:0;font:15px/1.5 system-ui,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
nav{display:flex;gap:18px;align-items:center;padding:12px 20px;background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0}
nav a{color:var(--ink);text-decoration:none;font-weight:600}nav a.on{color:var(--acc)}nav .sp{flex:1}
main{max-width:960px;margin:20px auto;padding:0 16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:16px}
.meta{display:flex;flex-wrap:wrap;gap:8px 16px;color:var(--mute);font-size:13px;margin-bottom:10px}
.meta b{color:var(--ink)}.pill{border-radius:99px;padding:1px 9px;font-size:12px;font-weight:600;border:1px solid}
.ok{color:var(--ok);border-color:var(--ok)}.warn{color:var(--warn);border-color:var(--warn)}.bad{color:var(--bad);border-color:var(--bad)}
input[type=text],textarea{width:100%;font:inherit;border:1px solid var(--line);border-radius:8px;padding:8px 10px;background:#fff;color:var(--ink)}
textarea{min-height:300px;font-family:ui-monospace,Consolas,monospace;font-size:13.5px}
.row{display:flex;gap:8px;margin-top:10px;flex-wrap:wrap}button{font:inherit;border:1px solid var(--line);background:#fff;border-radius:8px;padding:7px 14px;cursor:pointer}
button.pri{background:var(--acc);color:#fff;border-color:var(--acc)}button.del{color:var(--bad)}
details{margin:8px 0;color:var(--mute);font-size:13px}details pre{white-space:pre-wrap;font:inherit}
table{width:100%;border-collapse:collapse;background:var(--card)}td,th{padding:8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;font-size:14px}
.wc{font-size:12px;color:var(--mute)}a{color:var(--acc)}
</style></head><body><nav><a href="/" class="{{'on' if tab=='review'}}">Review ({{counts.pending}})</a>
<a href="/approved" class="{{'on' if tab=='approved'}}">Approved ({{counts.approved}})</a>
<a href="/jobs" class="{{'on' if tab=='jobs'}}">Jobs to apply</a><a href="/stats" class="{{'on' if tab=='stats'}}">Stats</a><span class="sp"></span>
<span class="wc">Nothing is sent from here. Approved emails go out when you run <code>python hunt.py send</code>.</span></nav><main>{{content|safe}}</main></body></html>"""

DRAFTS = """{% if not rows %}<div class="card">Nothing waiting. Run <code>python hunt.py daily</code> to find jobs and draft emails.</div>{% endif %}
{% for d in rows %}<form class="card" method="post" action="/draft/{{d.id}}">
<div class="meta"><b>{{d.company}}</b><span>{{d.kind}}{% if d.kind=='followup' %} (in-thread){% endif %}</span>
<span>To: <b>{{d.name or '—'}}</b>, {{d.title or 'unknown title'}} &lt;{{d.email}}&gt;</span>
<span class="pill {{ 'ok' if d.verified in ('valid','high_confidence','public_profile','imported','public') else ('bad' if d.verified=='invalid' else 'warn') }}">{{d.verified}}</span>
{% if d.linkedin %}<a href="{{d.linkedin}}" target="_blank" rel="noopener">profile</a>{% endif %}</div>
<div class="meta"><span>Role: <a href="{{d.url}}" target="_blank" rel="noopener">{{d.job_title}}</a></span><span>score <b>{{d.score}}</b></span><span>{{d.match_reason}}</span></div>
{% if d.verified in ('guessed','unknown','accept_all') %}<div class="meta" style="color:var(--warn)">Email not verified: a bounce hurts your sender reputation. Approve only if you're fairly sure.</div>{% endif %}
<details><summary>Company research</summary><pre>{{d.research or 'none'}}</pre></details>
<input type="text" name="subject" value="{{d.subject}}">
<textarea name="body" style="margin-top:8px">{{d.body}}</textarea><div class="wc">{{d.body.split()|length}} words incl. footer</div>
<div class="row">{% if d.status=='pending' %}<button class="pri" name="a" value="approve">Approve</button>{% else %}<button name="a" value="unapprove">Back to review</button>{% endif %}
<button name="a" value="save">Save edits</button>{% if d.kind!='followup' %}<button name="a" value="regen">Rewrite</button>{% endif %}
<button class="del" name="a" value="skip">Skip</button></div></form>{% endfor %}"""

JOBS = """<div class="card"><b>Apply here yourself</b> — about 2 minutes each. The emails do better when you've also applied.</div>
<table><tr><th>Score</th><th>Company / role</th><th>Why</th><th>Applied</th></tr>
{% for j in rows %}<tr><td>{{j.score}}</td><td><b>{{j.company}}</b><br><a href="{{j.url}}" target="_blank" rel="noopener">{{j.title}}</a><br><span class="wc">{{j.location}} · {{j.source}}</span></td>
<td>{{j.match_reason}}{% if j.gaps %}<br><span class="wc">gaps: {{j.gaps}}</span>{% endif %}</td>
<td><form method="post" action="/job/applied"><input type="hidden" name="id" value="{{j.id}}"><button>{{ '✓ applied' if j.applied else 'mark' }}</button></form></td></tr>{% endfor %}</table>"""

STATS = """<div class="card"><table>{% for k,v in rows %}<tr><td>{{k}}</td><td><b>{{v}}</b></td></tr>{% endfor %}</table></div>"""

Q = ("SELECT d.*, c.name, c.title, c.email, c.verified, c.linkedin, c.company, j.title AS job_title, j.url, j.score, "
     "j.match_reason, co.research FROM drafts d JOIN contacts c ON c.id=d.contact_id LEFT JOIN jobs j ON j.id=d.job_id "
     "LEFT JOIN companies co ON co.name=c.company WHERE d.status=? ORDER BY j.score DESC, d.id")


def page(tab, inner, **kw):
    con = db.connect()
    counts = {s: con.execute("SELECT COUNT(*) FROM drafts WHERE status=?", (s,)).fetchone()[0] for s in ("pending", "approved")}
    return render_template_string(BASE, tab=tab, counts=counts, content=render_template_string(inner, **kw))


@app.get("/")
def review():
    return page("review", DRAFTS, rows=db.connect().execute(Q, ("pending",)).fetchall())


@app.get("/approved")
def approved():
    return page("approved", DRAFTS, rows=db.connect().execute(Q, ("approved",)).fetchall())


@app.post("/draft/<int:did>")
def act(did):
    con = db.connect()
    a = request.form.get("a")
    subj, body = request.form.get("subject", "").strip(), request.form.get("body", "").replace("\r\n", "\n").strip()
    if a in ("approve", "save", "unapprove"):
        status = {"approve": "approved", "unapprove": "pending"}.get(a)
        con.execute("UPDATE drafts SET subject=?, body=?" + (", status=?" if status else "") + " WHERE id=?",
                    (subj, body, status, did) if status else (subj, body, did))
    elif a == "skip":
        con.execute("UPDATE drafts SET status='skipped' WHERE id=?", (did,))
    elif a == "regen":
        d = con.execute("SELECT * FROM drafts WHERE id=?", (did,)).fetchone()
        job = con.execute("SELECT * FROM jobs WHERE id=?", (d["job_id"],)).fetchone()
        person = con.execute("SELECT * FROM contacts WHERE id=?", (d["contact_id"],)).fetchone()
        e = writer.compose(con, job, person, profile.as_text(profile.load()))
        if e:
            con.execute("UPDATE drafts SET subject=?, body=? WHERE id=?",
                        (e.subject, re.sub(r"\n{3,}", "\n\n", e.body.strip()) + "\n\n" + writer.footer(settings()), did))
    con.commit()
    return redirect(request.referrer or url_for("review"))


@app.get("/jobs")
def jobs():
    rows = db.connect().execute("SELECT * FROM jobs WHERE status='matched' ORDER BY applied, score DESC").fetchall()
    return page("jobs", JOBS, rows=rows)


@app.post("/job/applied")
def applied():
    con = db.connect()
    con.execute("UPDATE jobs SET applied = 1 - applied WHERE id=?", (request.form["id"],))
    con.commit()
    return redirect(url_for("jobs"))


@app.get("/stats")
def stats():
    con = db.connect()
    one = lambda q: con.execute(q).fetchone()[0]
    rows = [
        ("Job listings stored", one("SELECT COUNT(*) FROM jobs")),
        ("Passed keyword filter", one("SELECT COUNT(*) FROM jobs WHERE IFNULL(match_reason,'')!='keyword prefilter'")),
        ("Jobs matched to your resume", one("SELECT COUNT(*) FROM jobs WHERE status='matched'")),
        ("Jobs you marked applied", one("SELECT COUNT(*) FROM jobs WHERE applied=1")),
        ("Contacts found", one("SELECT COUNT(*) FROM contacts")),
        ("Emails sent", one("SELECT COUNT(*) FROM drafts WHERE status='sent'")),
        ("Replies", one("SELECT COUNT(DISTINCT contact_id) FROM drafts WHERE replied=1")),
        ("Bounces", one("SELECT COUNT(*) FROM drafts WHERE bounced=1")),
        ("Opted out", one("SELECT COUNT(*) FROM optout")),
        ("Hunter searches used this month", db.usage(con, "hunter_search")),
        ("Hunter verifications used this month", db.usage(con, "hunter_verify")),
    ]
    return page("stats", STATS, rows=rows)


def serve():
    print("Review dashboard: http://127.0.0.1:5050  (Ctrl+C to stop)")
    app.run(host="127.0.0.1", port=5050, debug=False)
