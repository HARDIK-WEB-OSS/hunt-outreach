"""streamlit run app.py"""
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd
import streamlit as st

import drafts
import jobs
from hunt.config import DATA, ROOT

st.set_page_config(page_title="Job outreach", layout="wide")
ss = st.session_state
SEND_LOG = DATA / "send.log"


if "resume" not in ss:
    default = ROOT / "resume.pdf"
    ss.resume, ss.resume_name = (jobs.pdf_text(default), default.name) if default.exists() else ("", "")
ss.setdefault("jobs", [])
ss.setdefault("drafts", [])

st.title("Job outreach")
c1, c2, c3 = st.columns([2, 2, 2])
roles = c1.pills("Role", jobs.ROLES, selection_mode="multi", default=["Internship"])
locs = c2.pills("Location", jobs.LOCATIONS, selection_mode="multi", default=["India", "Global"])
mode = c3.segmented_control("Mode", jobs.MODES, default="Any") or "Any"
c4, c5, c6 = st.columns([3, 2, 1])
keywords = c4.text_input("Keywords (comma separated)", "machine learning, python")
up = c5.file_uploader("Resume (PDF)", type="pdf")
if up is not None and up.name != ss.resume_name:
    ss.resume, ss.resume_name = jobs.pdf_text(up), up.name
c6.caption(f"Resume: {ss.resume_name or 'none'} ({len(ss.resume.split())} words)")

with st.sidebar:
    st.header("Apply by hand")
    st.caption("Pre-filled searches. These sites are not scraped.")
    for name, url in jobs.deep_links(roles, locs, mode, keywords).items():
        st.link_button(name, url, width="stretch")
    st.divider()
    only_ok = st.toggle("Hide US/EU-only (region-locked) roles", value=True)
    only_email = st.toggle("Only rows with a published email", value=False)
    st.divider()
    st.caption(jobs.yc_info())
    if st.button("Rebuild YC list", width="stretch"):
        subprocess.Popen([sys.executable, str(ROOT / "jobs.py"), "build-yc"], cwd=ROOT,
                         stdout=open(DATA / "yc_build.log", "w"), stderr=subprocess.STDOUT)
        st.info("Rebuilding in the background (a few minutes). Reload the page to see the new count.")

if st.button("Find jobs", type="primary"):
    bar = st.progress(0.0, text="Fetching every page of every source...")
    t0 = time.time()
    ss.jobs, ss.fetch_status = jobs.fetch(roles, locs, mode, keywords, ss.resume,
                                          progress=lambda f, msg: bar.progress(f, text=msg), only_eligible=only_ok)
    bar.progress(1.0, text=f"Done in {time.time() - t0:.0f}s")
    ss.drafts = []
if ss.get("fetch_status"):
    st.caption(" · ".join(f"{k}: {v}" for k, v in ss.fetch_status.items()))

if ss.jobs:
    rows = [j for j in ss.jobs if j["email"] or not only_email]
    df = pd.DataFrame([{"pick": False, "score": j["score"], "title": j["title"], "company": j["company"],
                        "location": j["location"], "mode": j["mode"], "eligibility": j["eligibility"],
                        "source": j["source"], "email": j["email"], "link": j["url"]} for j in rows])
    st.caption(f"{len(rows)} jobs · {sum(1 for j in rows if j['email'])} with a published email · "
               "sources: Himalayas, Remotive, Jobicy, Arbeitnow, HN Who is hiring, company boards in companies.yaml, Adzuna (if key)")
    ed = st.data_editor(df, hide_index=True, width="stretch", height=420, disabled=list(df.columns[1:]),
                        column_config={"pick": st.column_config.CheckboxColumn(width="small"),
                                       "score": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d"),
                                       "link": st.column_config.LinkColumn(display_text="open")})
    picked = [rows[i] for i in ed.index[ed["pick"]]]
    no_mail = [j for j in picked if not j["email"]]
    if no_mail:
        st.info(f"{len(no_mail)} picked rows have no published email: apply through their link instead.")
    if st.button(f"Draft emails ({len(picked) - len(no_mail)})", disabled=not (picked and len(no_mail) < len(picked))):
        bar = st.progress(0.0)
        todo = [j for j in picked if j["email"]]
        ss.drafts = []
        for i, j in enumerate(todo, 1):
            d = drafts.draft(j, ss.resume)
            ss.drafts.append({"job": j, **d, "approve": not d["issues"]})
            bar.progress(i / len(todo), text=f"{i}/{len(todo)} drafted")

for i, d in enumerate(ss.drafts):
    j = d["job"]
    with st.container(border=True):
        st.markdown(f"**{j['title']}** · {j['company']} · to `{j['email']}` · via {d['provider']} · [post]({j['url']})")
        d["subject"] = st.text_input("Subject", d["subject"], key=f"s{i}")
        d["body"] = st.text_area("Body (signature + unsubscribe line are added on send)", d["body"], height=220,
                                 key=f"b{i}")
        for label, quote in d.get("evidence", []):
            st.caption(f"{label}: “{quote}”")
        live = drafts.problems(d["body"], d["subject"], j, ss.resume)
        if live:
            st.warning("Check: " + "; ".join(live))
        d["approve"] = st.checkbox("Approve", d["approve"], key=f"a{i}")

if ss.drafts:
    approved = [d for d in ss.drafts if d["approve"]]
    dry = st.toggle("Dry run (print only, nothing is sent)", value=True)
    if st.button(f"Send approved ({len(approved)})", type="primary", disabled=not approved):
        n, skipped = drafts.queue(approved)
        for s in skipped:
            st.warning(s)
        args = [sys.executable, str(ROOT / "mailer.py"), "run"] + (["--dry-run"] if dry else [])
        with open(SEND_LOG, "w", encoding="utf-8") as fh:
            subprocess.Popen(args, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
        st.success(f"{n} queued. Mailer started in the background (daily cap, warmup and delays apply).")

if SEND_LOG.exists():
    with st.expander("Mailer log", expanded=bool(ss.drafts)):
        st.button("Refresh log")
        st.code(Path(SEND_LOG).read_text(encoding="utf-8", errors="ignore")[-6000:] or "(empty)")
