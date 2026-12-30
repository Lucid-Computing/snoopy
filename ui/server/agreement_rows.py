"""What the Agreements list and an agreement's History show: which group a row stands in for the
person who reads it, and what each entry of the change log says. Nothing here reads a file or
decides who may do what; plan_view.py does."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Collection, Iterable
from typing import Any

from server.display import month, plural

SHOWN = 20  # rows of one group before "Show all", and entries of the History before the same

# Each group's key (used in ?all=) and its name for the reader, whose other party is {other}.
GROUPS = (
    ("yours", "Needs your signature"),
    ("waiting", "Waiting for the {other}"),
    ("signed", "Signed by both"),
    ("blocked", "Not ready to sign"),
)


def group_of(row: dict[str, Any], party: str) -> str:
    """The group of one row of plan_view.list_agreements for a reader of ``party``. A plan that
    does not load or that the box would reject is blocked whatever is signed; a held one is
    blocked until both have signed it all the same, which leaves nothing to wait for."""
    if row["error"] or row["issue"]:
        return "blocked"
    if row["signed"]:
        return "signed"
    if row["hold"]:
        return "blocked"
    return "waiting" if row["signatures"].get(party) == "ok" else "yours"


def note_of(row: dict[str, Any], party: str, keys_ready: bool) -> dict[str, str]:
    """The second line of a row: what stands in the way, on a marker when it is an error or an
    older signature of the reader's; otherwise the plan's title, unless it only repeats the
    name. The other party's older signature is said on its own line, not here again."""
    if row["error"]:
        return {"text": "Does not load", "mark": "bad", "code": row["error"]}
    if row["issue"]:
        return {"text": "The box would reject this plan", "mark": "bad", "code": ""}
    mark, text = "", row["title"] if row["title"] != row["plan_id"] else ""
    if row["signed"]:
        if not keys_ready:
            text = "The keys are not trusted on production yet"
    elif row["hold"]:
        text = row["hold"]
    elif row["signatures"].get(party) == "invalid":
        mark, text = "old", f"The {party} signed an older version"
    return {"text": text, "mark": mark, "code": ""}


def run_off(row: dict[str, Any], keys_ready: bool) -> str:
    """Why an agreement cannot be run now, or nothing when it can."""
    if row["error"] or row["issue"]:
        return "fix the plan first"
    if not row["signed"]:
        return "needs both signatures"
    if not keys_ready:
        return "the keys are not trusted on production yet"
    return "being edited" if row.get("editor") else ""


def groups(
    rows: Iterable[dict[str, Any]],
    party: str,
    keys_ready: bool,
    whole: Collection[str] = (),
) -> list[dict[str, Any]]:
    """The rows in the reader's order: what waits for them first. Rows keep their order inside a
    group, an empty group is left out, and a group in ``whole`` shows every row."""
    other = "auditor" if party == "lab" else "lab"
    found: dict[str, list] = {key: [] for key, _ in GROUPS}
    for row in rows:
        more = {"note": note_of(row, party, keys_ready), "run_off": run_off(row, keys_ready)}
        found[group_of(row, party)].append(row | more)
    open_groups = [key for key, _ in GROUPS if key in whole]
    out = []
    for key, name in GROUPS:
        of_group = found[key]
        if not of_group:
            continue
        toggled = [k for k in open_groups if k != key] + ([] if key in whole else [key])
        out.append(
            {
                "key": key,
                "name": name.format(other=other),
                "total": len(of_group),
                "rows": of_group if key in whole else of_group[:SHOWN],
                "long": len(of_group) > SHOWN,
                "whole": key in whole,
                # The address that opens or folds this group and leaves the others as they are.
                "query": "&".join(f"all={k}" for k in toggled),
            }
        )
    return out


# --------------------------------------------------------------------------- history

PLAN_KINDS = ("plan", "settings", "code", "prompt")
RECORDED = 4000  # characters of a detail that plan_view.record_change keeps


def _what(entry: dict[str, str]) -> str:
    """What happened, in a few words. The recorded words stand under it, unchanged."""
    kind, where, detail = (str(entry.get(k) or "") for k in ("kind", "where", "detail"))
    of = where.partition(": ")[2]
    if kind in PLAN_KINDS:
        return "Plan changed from the chat" if where.startswith("chat: ") else "Plan changed"
    if kind == "signature" and where == "signatures":
        return "Signatures removed"
    if kind == "signature" and of and detail.startswith("signed version"):
        # A signature by the server's key never looks like one by a person's own key.
        by_server = entry.get("user") == "server"
        return f"Signed by the server for the {of}" if by_server else f"Signed by the {of}"
    if kind == "signature" and of and detail.startswith("removed"):
        return f"Signature of the {of} removed"
    if kind == "key" and of:
        return f"Root key of the {of} submitted"
    if kind == "run":
        return "Run started"
    if kind == "created":
        return "Agreement created"
    text = where or kind or "Change"
    return text[:1].upper() + text[1:]


def _diff(detail: str) -> dict[str, Any]:
    """The lines of a recorded diff, each with its kind, and what they add up to. A detail that
    was cut when it was recorded gives lower bounds, and says so."""
    lines = []
    for line in detail.splitlines():
        kind = {"+": "add", "-": "cut"}.get(line[:1], "")
        lead = re.match(r"[+-]?\s*", line)[0]  # the sign and the indent
        lines.append({"lead": lead, "text": line[len(lead) :], "kind": kind})
    tally = Counter(line["kind"] for line in lines)
    parts = []
    if tally["add"]:
        parts.append(f"{plural(tally['add'], 'line')} added")
    if tally["cut"]:
        parts.append(
            f"{tally['cut']:,} removed" if parts else f"{plural(tally['cut'], 'line')} removed"
        )
    counted = ", ".join(parts)
    cut = len(detail) >= RECORDED
    keys = dict.fromkeys(re.findall(r'^[+-]\s*"([A-Za-z_]\w*)":', detail, flags=re.M))
    return {
        "lines": lines,
        "counted": f"at least {counted}" if cut and counted else counted,
        "keys": list(keys),
        "cut": cut,
    }


def history(entries: list[dict[str, str]], show: int | None = None) -> list[dict[str, Any]]:
    """The change log by month, the latest first: each month with its number of entries, and the
    rows of the first ``show`` entries (all of them when None)."""
    totals = Counter(month(e.get("at")) for e in entries)
    out: list[dict[str, Any]] = []
    for entry in entries[:show]:
        name = month(entry.get("at"))
        if not out or out[-1]["name"] != name:
            out.append({"name": name, "total": totals[name], "rows": []})
        detail = str(entry.get("detail") or "")
        run = re.match(r"run ([\w-]+) started", detail) if entry.get("kind") == "run" else None
        changed = entry.get("kind") in PLAN_KINDS or "\n" in detail
        opens = changed and bool(detail)  # a change of spacing alone is recorded with no line
        where = str(entry.get("where") or "")
        out[-1]["rows"].append(
            {
                "at": entry.get("at"),
                "what": _what(entry),
                "who": f"{entry.get('user') or '?'} ({entry.get('party') or '?'})",
                "detail": detail,
                "file": where.removeprefix("chat: ") if changed and where != "plan" else "",
                "run": run.group(1) if run else None,
                "diff": _diff(detail) if opens else None,
            }
        )
    return out
