"""One item per session: what the employee asked, with addresses and keys masked."""

import re

MAX_REQUESTS = 12  # the model reads the first 12 requests of a session
MAX_CHARS = 2000  # and the first 2,000 characters of each
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
KEY = re.compile(r"\b(?:sk|ghp|xoxb)[-_][A-Za-z0-9_-]{16,}")


def run(records):
    sessions = {}
    for r in records:
        s = sessions.setdefault(r["session_id"], {"id": r["session_id"], "text": "", "record_ids": []})
        if len(s["record_ids"]) == MAX_REQUESTS:
            continue
        text = KEY.sub("[key]", EMAIL.sub("[email]", r["content"]))
        s["text"] += "request: " + text[:MAX_CHARS] + "\n"
        s["record_ids"].append(r["id"])
    return list(sessions.values())
