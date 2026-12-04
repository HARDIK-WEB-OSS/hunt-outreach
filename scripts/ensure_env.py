"""Used by run.bat / run.sh: create .env from .env.example if missing, and make sure APP_SECRET is set.
Never prints the secret."""
import secrets
import shutil
from pathlib import Path

root = Path(__file__).resolve().parent.parent
env, example = root / ".env", root / ".env.example"
if not env.exists():
    shutil.copy(example, env)
lines = env.read_text(encoding="utf-8").splitlines()
have = [l for l in lines if l.strip().startswith("APP_SECRET=")]
if have and len(have[0].split("=", 1)[1].strip()) >= 32:
    raise SystemExit(0)
key = secrets.token_urlsafe(48)
if have:
    lines = [f"APP_SECRET={key}" if l.strip().startswith("APP_SECRET=") else l for l in lines]
else:
    lines += ["", "# Master key for encrypting saved passwords and API keys. Keep it; don't share it.", f"APP_SECRET={key}"]
env.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("Created APP_SECRET in .env")
