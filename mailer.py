"""python mailer.py run [--dry-run] [--limit N] | sync  -- wraps hunt/mailer.py (daily cap, warmup, delays, opt-outs)."""
import argparse
import sys

from hunt import mailer

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["run", "sync"])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--limit", type=int)
    a = p.parse_args()
    if a.cmd == "run":
        mailer.send(dry_run=a.dry_run, limit=a.limit)
    else:
        mailer.sync()
