"""Job-hunt outreach. Run `python hunt.py -h` for commands; see README.md for setup."""
import argparse
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main():
    ap = argparse.ArgumentParser(description="Find matching AI/ML roles, find people, draft unique emails, review, send.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="read resume.pdf -> data/profile.json (re-run when your resume changes)")
    sub.add_parser("check-boards", help="test the Greenhouse/Lever/Ashby slugs in companies.yaml")
    sub.add_parser("discover", help="pull new job listings from all sources")
    m = sub.add_parser("match", help="score new listings against your resume")
    m.add_argument("--limit", type=int)
    sub.add_parser("contacts", help="find recruiters/managers/engineers at matched companies (Hunter + GitHub)")
    i = sub.add_parser("import-contacts", help="import a CSV exported from Apollo/ContactOut/Hunter/etc.")
    i.add_argument("csv")
    p = sub.add_parser("pattern", help="set a company's email pattern, e.g. pattern Acme '{first}.{last}' acme.com")
    p.add_argument("company"); p.add_argument("pattern"); p.add_argument("domain", nargs="?")
    d = sub.add_parser("draft", help="research companies and write emails into the review queue")
    d.add_argument("--limit", type=int)
    sub.add_parser("followups", help="draft in-thread follow-ups for unanswered emails (if enabled)")
    sub.add_parser("review", help="open the review dashboard at http://127.0.0.1:5050")
    s = sub.add_parser("send", help="send APPROVED emails within today's cap")
    s.add_argument("--dry-run", action="store_true"); s.add_argument("--limit", type=int)
    sub.add_parser("sync", help="read Gmail inbox: mark replies, bounces, unsubscribes")
    sub.add_parser("daily", help="sync -> discover -> match -> contacts -> draft -> followups")
    o = sub.add_parser("optout", help="never email these addresses")
    o.add_argument("emails", nargs="+")
    # Claude Code mode (no API key): the AI steps are done by Claude Code via files in data/handoff/
    sub.add_parser("resume-text", help="print the text of resume.pdf (Claude Code builds the profile from it)")
    ip = sub.add_parser("import-profile", help="save a profile JSON written by Claude Code")
    ip.add_argument("json")
    em = sub.add_parser("export-match", help="write jobs to score -> data/handoff/match_tasks.json")
    em.add_argument("--limit", type=int, default=40)
    im = sub.add_parser("import-match", help="read data/handoff/match_results.json")
    im.add_argument("json", nargs="?")
    ew = sub.add_parser("export-write", help="write emails to draft -> data/handoff/write_tasks.json")
    ew.add_argument("--limit", type=int)
    iw = sub.add_parser("import-write", help="read data/handoff/write_results.json into the review queue")
    iw.add_argument("json", nargs="?")
    ec = sub.add_parser("export-contacts", help="write companies needing contacts -> data/handoff/contacts_tasks.json")
    ec.add_argument("--limit", type=int, default=15)
    ic = sub.add_parser("import-found-contacts", help="read data/handoff/contacts_results.json (people found by /hunt)")
    ic.add_argument("json", nargs="?")
    a = ap.parse_args()

    from hunt import contacts, db, jobs, mailer, match, profile, writer
    from hunt.config import settings
    claude_code = settings().get("ai", {}).get("mode", "claude-code") == "claude-code"
    if claude_code and a.cmd in ("init", "match", "draft", "followups"):
        sys.exit(f"`{a.cmd}` uses the paid API. You're in Claude Code mode (settings.yaml -> ai.mode): "
                 "open Claude Code in this folder and type /hunt instead.")

    if a.cmd == "resume-text":
        print(profile.resume_text())
    elif a.cmd in ("import-profile", "export-match", "import-match", "export-write", "import-write",
                   "export-contacts", "import-found-contacts"):
        from hunt import handoff
        if a.cmd == "export-contacts":
            handoff.export_contacts(a.limit)
        elif a.cmd == "import-found-contacts":
            handoff.import_contacts(a.json)
        elif a.cmd == "import-profile":
            handoff.import_profile(a.json)
        elif a.cmd == "export-match":
            handoff.export_match(a.limit)
        elif a.cmd == "import-match":
            handoff.import_match(a.json)
        elif a.cmd == "export-write":
            handoff.export_write(a.limit)
        else:
            handoff.import_write(a.json)
    elif a.cmd == "init":
        p = profile.build()
        print(f"profile saved: {len(p.projects)} projects, {len(p.skills)} skills -> data/profile.json (edit it if anything is off)")
    elif a.cmd == "check-boards":
        jobs.discover(check_only=True)
    elif a.cmd == "discover":
        jobs.discover()
    elif a.cmd == "match":
        match.run(a.limit)
    elif a.cmd == "contacts":
        contacts.run()
    elif a.cmd == "import-contacts":
        contacts.import_csv(a.csv)
    elif a.cmd == "pattern":
        con = db.connect()
        db.ensure_company(con, a.company, a.domain)
        con.execute("UPDATE companies SET email_pattern=? WHERE name=?", (a.pattern, a.company))
        con.commit()
        print(f"{a.company}: pattern {a.pattern}")
    elif a.cmd == "draft":
        writer.run(a.limit)
    elif a.cmd == "followups":
        writer.followups()
    elif a.cmd == "review":
        from hunt import web
        web.serve()
    elif a.cmd == "send":
        mailer.send(a.dry_run, a.limit)
    elif a.cmd == "sync":
        mailer.sync()
    elif a.cmd == "daily":
        from hunt.config import env
        if env("GMAIL_APP_PASSWORD"):
            mailer.sync()
        jobs.discover()
        if claude_code:
            n = db.connect().execute("SELECT COUNT(*) FROM jobs WHERE status='new'").fetchone()[0]
            print(f"\n{n} jobs passed the free filters and are waiting for AI screening.")
            print("Next: open Claude Code in this folder and type /hunt   (it screens jobs, finds contacts, writes drafts)")
            print("Then: python hunt.py review   ->   python hunt.py send")
            return
        match.run()
        contacts.run()
        writer.run()
        writer.followups()
        print("\nNext: python hunt.py review   (approve emails), then: python hunt.py send")
    elif a.cmd == "optout":
        con = db.connect()
        for e in a.emails:
            con.execute("INSERT OR IGNORE INTO optout VALUES(?)", (e.strip().lower(),))
        con.commit()
        print("opted out:", ", ".join(a.emails))


if __name__ == "__main__":
    main()
