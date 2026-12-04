"""The signed-in user whose work is running right now.

Every request and every background task sets CURRENT, so the shared modules (hunt.db, hunt.config.env/settings,
candidate, drafts, groqllm) read that user's database, folder, profile and decrypted keys instead of globals.
Thread pools do not copy context variables on their own, so code that fans out uses submit() below.
"""
import contextvars
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class User:
    id: int
    email: str
    dir: Path                                            # data/users/<id>/
    me: dict = field(default_factory=dict)              # name, gmail, phone, linkedin, github, college, grad_year...
    secrets: dict = field(default_factory=dict)         # decrypted keys, only in memory, never sent to the browser


CURRENT: contextvars.ContextVar[User | None] = contextvars.ContextVar("hunt_user", default=None)


def current() -> User | None:
    return CURRENT.get()


def submit(ex, fn, *args, **kwargs):
    """ThreadPoolExecutor.submit that carries the current user into the worker thread."""
    return ex.submit(contextvars.copy_context().run, fn, *args, **kwargs)
