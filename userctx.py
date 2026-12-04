import contextvars
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class User:
    id: int
    email: str
    dir: Path
    me: dict = field(default_factory=dict)
    secrets: dict = field(default_factory=dict)


CURRENT: contextvars.ContextVar[User | None] = contextvars.ContextVar("hunt_user", default=None)


def current() -> User | None:
    return CURRENT.get()


def submit(ex, fn, *args, **kwargs):
    return ex.submit(contextvars.copy_context().run, fn, *args, **kwargs)
