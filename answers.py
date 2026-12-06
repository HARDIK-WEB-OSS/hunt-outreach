"""Answer bank: answers you gave to application questions, reused on later forms (fuzzy match)."""
import json
import re
import threading
import time

from rapidfuzz import fuzz

from hunt.config import user_dir

_lock = threading.Lock()
STOP = set("a an the to in of for and or you your are is do does did have has be will would can please this that "
           "with on at as if any our we us".split())
# Words that change the meaning of a question: two questions must agree on all of these to share an answer.
KEY = re.compile(r"(?i)\b(\d+|not|no|never|without|united states|usa|u\.s\.|uk|united kingdom|canada|india|europe|eu|"
                 r"germany|france|ireland|netherlands|singapore|australia|japan|uae|israel|mexico|brazil|remote|hybrid|"
                 r"onsite|relocat\w*|sponsor\w*|visa|authori[sz]\w*|eligib\w*|citizen\w*|salary|compensation|"
                 r"gender|race|ethnic\w*|veteran|disab\w*|hispanic|latino|pronoun\w*|gpa|cgpa|degree|year|month)\b")


def _path():
    return user_dir() / "answers.json"


def _load() -> list[dict]:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    _path().write_text(json.dumps(items, indent=1, ensure_ascii=False), encoding="utf-8")


def norm(q: str) -> str:
    q = re.sub(r"[*✱]|\(required\)|\(optional\)", " ", q.lower())
    q = re.sub(r"[^a-z0-9.+# ]", " ", q)
    return " ".join(w for w in q.split() if w not in STOP)


def _keys(q: str) -> set[str]:
    return {m.lower().rstrip(".") for m in KEY.findall(q)}


def all_items() -> list[dict]:
    return sorted(_load(), key=lambda x: -x.get("updated", 0))


def find(question: str, threshold: int = 88) -> dict | None:
    """Best saved answer for this question, or None. Needs high text similarity AND the same key words."""
    nq, kq = norm(question), _keys(question)
    if not nq:
        return None
    best, score = None, 0
    for it in _load():
        if _keys(it["q"]) != kq:
            continue
        ni = norm(it["q"])
        a, b = len(nq.split()), len(ni.split())
        if min(a, b) / max(a, b) < 0.5:
            continue
        s = 100 if ni == nq else fuzz.token_set_ratio(nq, ni)
        if s > score:
            best, score = it, s
    return best | {"score": score} if best and score >= threshold else None


def put(question: str, answer: str) -> dict:
    with _lock:
        items = _load()
        nq = norm(question)
        for it in items:
            if norm(it["q"]) == nq:
                it.update(a=answer, updated=time.time())
                _save(items)
                return it
        it = {"id": f"a{int(time.time() * 1000)}", "q": question.strip()[:400], "a": answer, "updated": time.time()}
        items.append(it)
        _save(items)
        return it


def update(aid: str, question: str | None, answer: str | None) -> dict | None:
    with _lock:
        items = _load()
        for it in items:
            if it["id"] == aid:
                if question is not None:
                    it["q"] = question.strip()[:400]
                if answer is not None:
                    it["a"] = answer
                it["updated"] = time.time()
                _save(items)
                return it
    return None


def delete(aid: str) -> None:
    with _lock:
        _save([it for it in _load() if it["id"] != aid])
