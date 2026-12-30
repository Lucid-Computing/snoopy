"""What the Runs pages show, worked out from what a run recorded: nothing here decides an
outcome (runs.outcome) or contacts anything. A run that is over never shows a step as
running, and what a run did not record is said to be not known, never guessed."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from itertools import groupby
from typing import Any

from server import released
from server.display import bare, day_time, duration, moment, month, number, plural
from server.runs import INCLUDED_KEYS

ALL_CLEAR = "Do not interpret this as an all-clear."
DRAWN = 224  # px: the width of a drawing in the report
MARKS = 56  # more items than this are drawn on a scale, not as one mark each
RECORDS_SHOWN = 12  # released records before the rest goes in a fold
SPANS = (5, 10, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 28800, 86400)
TICKS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 28800, 86400)
KINDS = {
    "request": ("request", "requests"),
    "response": ("response", "responses"),
    "tool_call": ("tool call", "tool calls"),
    "tool_result": ("tool result", "tool results"),
}


# --------------------------------------------------------------------------- the steps


def at_step(run: dict) -> int | None:
    """The number, from 1, of the step a run is at, or was at when it was cut off or failed."""
    for i, step in enumerate(run["steps"], 1):
        if step.get("status") in ("running", "failed"):
            return i
    return None


def step_states(run: dict) -> list[str]:
    """Each step as the page may show it. A saved ``running`` counts only while the run is
    going: after a restart it was ``cut`` off, and the steps behind it were ``not run``."""
    live = run["status"] == "running"
    saved = {
        "done": "done",
        "failed": "failed",
        "running": "running" if live else "cut",
    }
    after = "waiting" if live else "not run"
    return [saved.get(step.get("status"), after) for step in run["steps"]]


def _axis(total: float) -> list[dict]:
    """Marks at round seconds, five at most; none so far right that its word would leave
    the drawing."""
    every = next((t for t in TICKS if total / t < 5), TICKS[-1])
    at = [n * every for n in range(int(total // every) + 1)]
    return [{"at": round(100 * t / total, 2), "text": duration(t)} for t in at if t <= total * 0.92]


def timeline(run: dict, now: datetime | None = None) -> dict:
    """The steps with how long each took, on one scale from the run's start."""
    now = now or datetime.now(UTC)
    states = step_states(run)
    zero = moment(run.get("started")) or next(
        (t for s in run["steps"] if (t := moment(s.get("started")))), None
    )

    def since(value: Any) -> float | None:
        found = moment(value)
        return max(0.0, (found - zero).total_seconds()) if found and zero else None

    rows, end, open_from = [], 0.0, None
    for i, (step, state) in enumerate(zip(run["steps"], states, strict=True), 1):
        start, stop = since(step.get("started")), since(step.get("finished"))
        if state == "running" and start is not None:
            stop = max(start, since(now) or 0.0)
        if state in ("waiting", "not run"):
            start = stop = None
        if state == "cut":
            stop, open_from = None, start
        end = max(end, start or 0.0, stop or 0.0)
        rows.append(
            {
                "n": i,
                "key": step.get("key"),
                "title": step.get("title") or step.get("key"),
                "explain": step.get("explain", ""),
                "error": step.get("error"),
                "output": step.get("output"),
                "state": state,
                "ended": step.get("finished"),
                "took": stop - start if start is not None and stop is not None else None,
                "_span": (start, stop),
            }
        )
    # While it runs the scale is a round length, so the bars do not shift at every refresh.
    # When it was cut off, the scale runs on past the last known moment.
    if run["status"] == "running":
        total = next((s for s in SPANS if s > end), end * 1.25)
    else:
        total = end * 1.5 if open_from is not None else end
    total = total or 1.0
    for row in rows:
        start, stop = row.pop("_span")
        if start is None:
            continue
        row["left"] = round(100 * start / total, 2)
        if row["state"] == "cut":
            row["width"] = round(100 - row["left"], 2)
        elif stop is not None:
            row["width"] = round(100 * (stop - start) / total, 2)
    return {"steps": rows, "axis": _axis(total), "known": end if zero else None}


def cut_off(run: dict) -> str:
    """Where a run was cut off by a restart, in words."""
    at = at_step(run)
    if at:
        return f"the run was cut off during step {at}"
    done = sum(s.get("status") == "done" for s in run["steps"])
    return f"the run was cut off before step {min(done + 1, len(run['steps']))}"


# --------------------------------------------------------------------------- the title block


def first_sentence(text: str) -> str:
    return re.split(r"(?<=\.)\s+(?=[A-Z])", text.strip(), maxsplit=1)[0]


def _ints(*values: Any) -> bool:
    return all(isinstance(v, int) and not isinstance(v, bool) for v in values)


def finding(fields: list[dict], result: dict | None, min_count: int) -> str:
    """One sentence from released fields only: how many of the items judged got the label.
    Empty when the report does not hold both counts, when a minimum count may have turned
    one of them into 0, or when the plan does not say which label counts."""
    if not isinstance(result, dict):
        return ""
    paths = {f.get("name"): str(f.get("from", f.get("name"))) for f in fields}
    labels = {p.partition(".")[2]: n for n, p in paths.items() if p.startswith("count.")}
    flag = paths.get("flagged", "").partition(".")
    label = flag[2] if flag[0] == "any" and flag[2] else next(iter(labels), "")
    if label not in labels or (len(labels) > 1 and flag[2] != label):
        return ""
    total = next((n for n, p in paths.items() if p == "count"), None)
    some, every = result.get(labels[label]), result.get(total)
    if not _ints(some, every) or not 0 <= some <= every or not every:
        return ""
    if min_count > 1 and (some < min_count or every < min_count):
        return ""
    verb = "was" if some == 1 else "were"
    return f"{number(some)} of {plural(every, 'item')} {verb} labelled {label}."


def lead(run: dict, said: str) -> str:
    """The sentence under the title: what is happening, what was found, or what is not known."""
    at = at_step(run)
    if run["status"] == "running":
        step = run["steps"][at - 1] if at else {}
        return first_sentence(step.get("explain", ""))
    if run["outcome"].get("execution") == "failed":
        return f"No verdict was produced. {ALL_CLEAR}"
    if run["status"] == "interrupted":
        words = cut_off(run)
        return f"{words[0].upper()}{words[1:]}. {ALL_CLEAR}"
    if run["status"] == "failed":
        return f"The run stopped at step {at}. {ALL_CLEAR}" if at else ALL_CLEAR
    return said


def reason(error: str | None) -> dict:
    """A failed step's error for a reader: a sentence, and the code it came with. The words
    are the step's own."""
    text = str(error or "").strip()
    if not text:
        return {"text": "No reason was recorded.", "code": None}
    code = None
    if found := re.fullmatch(r"([a-z]+(?:_[a-z]+)+) \((.+)\)", text, flags=re.S):
        code, text = found[1], found[2]
    # A sentence, unless it starts with a name (a file, a code, an exception).
    if re.match(r"[a-z]+[ ,]", text):
        text = text[0].upper() + text[1:]
    return {"text": text if text[-1] in ".!?" else text + ".", "code": code}


def synthetic(run: dict, manifest: dict) -> str:
    """What a demo run says of itself. Empty for every other run."""
    note = str(manifest.get("note") or "")
    if note.lower().startswith("synthetic"):
        return note[0].upper() + note[1:].rstrip(".") + "."
    if str(run.get("transcript", "")).endswith("(synthetic demo run)"):
        return "Synthetic demo run."
    return ""


# --------------------------------------------------------------------------- the report


def value_text(name: str, value: Any, records_report: bool = False) -> str:
    """A released value as a person reads it. Never rounded."""
    if value is True or value is False:
        return "yes" if value else "no"
    if records_report:
        if name == "kind_counts" and isinstance(value, dict):
            said = (
                f"{number(v)} {KINDS[k][v != 1] if k in KINDS else k}" for k, v in value.items()
            )
            return ", ".join(pair.replace(" ", "\u00a0") for pair in said)  # wraps between pairs
        if name in ("first_ts", "last_ts"):
            return f"{day_time(value)} UTC" if moment(value) else str(value) or "none"
    if isinstance(value, list):
        return ", ".join(map(str, value)) or "none"
    return number(value, "none")


def drawing(path: str, value: Any, total: Any, threshold: Any, min_count: int) -> dict | None:
    """The quantity beside a value: one mark per item for a count with a known total, a
    scale for a value from 0 to 1. None when the range is not known."""
    head, _, label = path.partition(".")
    if head == "count" and label and _ints(value, total) and 0 <= value <= total and total:
        if min_count > 1 and value == 0:
            return None  # 0 may stand for a small count
        words = f"{number(value)} of {number(total)}"
        if total > MARKS:
            return {
                "kind": "scale",
                "words": words,
                "at": _place(value / total),
                "end": number(total),
            }
        step = (DRAWN - 1.5) / max(1, total - 1)
        marks = [
            {"x": 1 if i == 0 else round(i * step) + 0.5, "on": i < value} for i in range(total)
        ]
        return {"kind": "marks", "words": words, "marks": marks}
    known = isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= 1
    if head in ("proportion", "max_score") and known:
        out = {
            "kind": "scale",
            "words": f"{number(value)} on a scale from 0 to 1",
            "at": _place(value),
            "end": "1",
        }
        if head == "max_score" and isinstance(threshold, int | float) and 0 < threshold < 1:
            at = round(DRAWN * threshold, 1)
            # Its words stand on the side with room, clear of the 0 and the 1.
            out["limit"] = {
                "at": at,
                "text": f"abstain below {threshold:g}",
                "x": at + 1 if at > 130 else max(at - 1, 16),
                "anchor": "end" if at > 130 else "start",
            }
        return out
    return None


def _place(share: float) -> float:
    return round(min(max(DRAWN * share, 1.5), DRAWN - 1.5), 1)


def _plan_report(plan: dict) -> tuple[dict, dict | None]:
    """The plan's Report block and the Auditor LLM block it reads, if it reads one."""
    nodes = {n.get("id"): n for n in plan.get("nodes") or () if isinstance(n, dict)}
    found = next(
        (n for n in nodes.values() if n.get("type") in ("final_report", "records_report")), {}
    )
    ref = str(next(iter((found.get("inputs") or {}).values()), ""))
    source = nodes.get(ref.partition(".")[0])
    return found, source if source and source.get("type") == "classifier" else None


def report(run: dict, result: dict | None, plan: dict) -> dict:
    """The report's fields: their values once it is verified; while the run is going, the
    fields the plan releases, still without a value, so nothing moves when they arrive."""
    block, classifier = _plan_report(plan)
    cfg = block.get("config") or {}
    records_report = block.get("type") == "records_report"
    fields = [f for f in cfg.get("fields") or () if isinstance(f, dict)]
    min_count = (cfg if records_report else cfg.get("privacy") or {}).get("min_count") or 1
    threshold = ((classifier or {}).get("config") or {}).get("threshold")
    paths = {f.get("name"): str(f.get("from", f.get("name"))) for f in fields} if classifier else {}
    values = run["outcome"].get("result") if run["outcome"].get("verified") else None
    values = values if isinstance(values, dict) else {}
    total = values.get(next((n for n, p in paths.items() if p == "count"), None))
    rows = []
    for row in (result or {}).get("rows") or ():
        raw = values.get(row["name"], row["value"])
        text = value_text(row["name"], raw, records_report)
        at = moment(raw) if row["name"] in ("first_ts", "last_ts") else None
        rows.append(
            {
                **row,
                "text": text,
                "exact": str(raw) if at else None,
                "wide": len(text) > 9,
                "draw": drawing(paths.get(row["name"], ""), raw, total, threshold, min_count),
            }
        )
    notes = list((result or {}).get("notes") or ())
    if run["status"] == "running":
        described = {f.get("name"): f.get("description", "") for f in fields}
        leaves = released.released(plan) or {"fields": [], "notes": []}
        notes = leaves["notes"]
        rows = [
            {**f, "description": described.get(f["name"], ""), "text": None}
            for f in leaves["fields"]
            if "problem" not in f and f["name"] not in INCLUDED_KEYS
        ]
    # The whole rule, as the run page has always said it: not only what an item is called.
    notes = [
        n.removesuffix(".") + " and counted under no other label." if n.endswith("abstain.") else n
        for n in notes
    ]
    judged = any(p.partition(".")[0] == "count" for p in paths.values())
    if rows and block and not records_report and not judged:
        notes.append("This plan's report has no count of judged items.")
    return {
        "rows": rows,
        "wide": any(r.get("wide") for r in rows) or records_report,
        "notes": notes,
        "said": finding(fields if classifier else [], values, min_count),
    }


def records(disclosed: dict | None) -> dict | None:
    """The records a report released, by session, in the order the report holds them."""
    if not disclosed:
        return None
    items = []
    for r in disclosed["items"]:
        kind, content, length = r.get("kind"), r.get("content"), r.get("content_length")
        word = KINDS[kind][0] if kind in KINDS else str(kind or "record")
        cut = isinstance(content, str) and isinstance(length, int) and length > len(content)
        items.append(
            {
                "word": word[0].upper() + word[1:],
                "id": r.get("id"),
                "ts": r.get("ts"),
                "agent": r.get("agent_id"),
                "session": r.get("session_id"),
                "content": content,
                "cut": f"First {number(len(content))} of {number(length)} characters."
                if cut
                else None,
            }
        )
    groups = []
    for (agent, session), some in groupby(items, key=lambda r: (r["agent"], r["session"])):
        held = list(some)
        shown, rest = held[:RECORDS_SHOWN], held[RECORDS_SHOWN:]
        groups.append({"agent": agent, "session": session, "records": shown, "rest": rest})
    included, total = disclosed["included"], disclosed["total"]
    words = f"{number(included)} of {number(total)} records included"
    if _ints(included, total) and included < total:
        words += "; the plan's record or byte limit held back the rest"
    return {"words": words + ".", "groups": groups, "count": len(items)}


# --------------------------------------------------------------------------- the three checks


def checks(run: dict, image: str | None) -> list[dict]:
    """Plan, box and report, each read from its own step. A word stands on a solid line only
    where that step finished."""
    states = dict(zip((s.get("key") for s in run["steps"]), step_states(run), strict=True))
    numbers = {s.get("key"): i for i, s in enumerate(run["steps"], 1)}
    outputs = {s.get("key"): s.get("output") or {} for s in run["steps"]}
    plan = run.get("plan") or {}
    # An old run can hold a finished first step without what it found.
    if states.get("verify") == "done" and not (
        plan.get("signed") or outputs["verify"].get("signatures_verified")
    ):
        states["verify"] = "unrecorded"
    seats = (
        ("plan", "Plan", "verify", "Signed", "Not verified", "by both parties"),
        ("box", "Box", "attest", "Attested", "Not attested", "against the release pins"),
        (
            "report",
            "Report",
            "offline",
            "Verified",
            "Not verified",
            "signature and commitments match",
        ),
    )
    out = []
    for key, name, step, good, bad, how in seats:
        state, n = states.get(step, "unrecorded"), numbers.get(step)
        seat = {"key": key, "name": name, "state": "blank", "word": "", "how": ""}
        if state == "done":
            seat.update(state="ok", word=good, how=how)
        elif state == "failed":
            seat.update(state="bad", word=bad, how=f"the run stopped at step {n}")
        elif run["status"] == "interrupted":
            seat["how"] = f"Not known: {cut_off(run)}."
        elif state == "running":
            seat["how"] = f"step {n} is running"
        elif state == "waiting":
            seat["how"] = f"after step {n}"
        elif state == "unrecorded":
            seat["how"] = "not known" if key == "plan" else "not recorded for this run"
        else:
            seat["how"] = "not reached"
        out.append(seat)
    out[0]["digest"] = plan.get("digest")
    out[1]["image"] = image if out[1]["state"] == "ok" else None
    return out


# --------------------------------------------------------------------------- the sessions


def sessions(run: dict, counts: dict | None, starts: dict[str, float]) -> dict | None:
    """Who and when come from the recorded title and the log's index; a session the index no
    longer holds keeps what its title says."""
    if not counts:
        return None
    rows = []
    for s in counts["sessions"]:
        parts = str(s.get("title") or s["id"]).split(" · ")
        rows.append(
            {
                "id": s["id"],
                "name": parts[0],
                "started": starts.get(s["id"]),
                "said": parts[1] if len(parts) > 2 else "not recorded",
                "records": s["records"],
                "kept": s["kept"],
            }
        )
    kept = [r["kept"] for r in rows]
    return {
        "name": "Sessions sent" if counts["submitted"] else "Sessions chosen",
        "rows": rows,
        "records": counts["records"],
        "kept": None if None in kept else sum(kept),
        # Why a session has no number there: the box decides, or the plan did not load.
        "unkept": "decided in the box" if counts["filter"] == "keywords" else "not known",
        "notes": _sessions_notes(run, counts, kept),
        "source": counts["source"],
    }


def _sessions_notes(run: dict, c: dict, kept: list) -> list[str]:
    states = dict(zip((s.get("key") for s in run["steps"]), step_states(run), strict=True))
    if not c["submitted"]:
        state = states.get("submit")
        if run["status"] == "running":
            return ["Not submitted yet."]
        if state == "cut":  # it was being sent: whether the box took it is not recorded
            return [
                "Whether the box received them is not known: the run was cut off during step 4."
            ]
        if state == "failed":
            return ["Whether the box received them is not known: step 4 failed."]
        return ["Not submitted: the run stopped before step 4."]
    notes = []
    if c["filter"] == "metadata":
        dropped = c["dropped"]
        if dropped:
            them = "its" if len(dropped) == 1 else "their"
            notes.append(
                f"{plural(len(dropped), 'session')} dropped: the Log Source takes none of"
                f" {them} records."
            )
        if sum(kept) == c["records"]:
            notes.append("The Log Source keeps every record.")
        else:
            notes.append(
                f"The Log Source keeps {number(sum(kept))} of {number(c['records'])} records."
            )
    elif c["filter"] == "keywords":
        notes.append("What is dropped is decided in the box: the Log Source matches keywords.")
    else:
        notes.append("What is dropped is not known: the plan's Log Source did not load.")
    if c["records_report"]:
        return notes
    if c["reach"] is None:
        notes.append("What reaches the Auditor LLM is decided in the box.")
        return notes
    reach = f"{plural(c['reach'], 'session')} {'reaches' if c['reach'] == 1 else 'reach'}"
    if not c["direct"]:
        notes.append(
            f"{reach} the plan's steps; how many reach the Auditor LLM is decided in the box."
        )
        return notes
    as_items = f", as {plural(c['item_count'], 'item')}" if c["item_count"] is not None else ""
    if as_items and c["group_by"] == "session":
        as_items += f" (up to {plural(c['window'], 'record')} of one session each)"
    notes.append(f"{reach} the Auditor LLM{as_items}.")
    return notes


# --------------------------------------------------------------------------- the page


def build(
    run: dict,
    result: dict | None,
    counts: dict | None,
    plan: dict | None = None,
    starts: dict[str, float] | None = None,
    *,
    watched: bool = False,
    now: datetime | None = None,
) -> dict:
    """Everything run.html prints. ``watched`` says the page was open when the run ended."""
    outputs = {s.get("key"): s.get("output") or {} for s in run["steps"]}
    manifest = outputs.get("attest", {}).get("manifest") or {}
    # A run saved by an older version has no plan here, and a stand-in in tests has no result.
    shown = report(run, result, plan if isinstance(plan, dict) else {})
    line = timeline(run, now)
    live = run["status"] == "running"
    signed = outputs.get("report") or None
    ids = [
        ("Run", run["id"]),
        (
            "Executor run",
            (run.get("result") or {}).get("run_id") or outputs.get("submit", {}).get("run_id"),
        ),
        ("Model", (manifest.get("model_binding") or {}).get("id")),
        ("Plan digest", (run.get("plan") or {}).get("digest")),
        ("Box image", manifest.get("image_digest")),
        ("Input commitment", outputs.get("submit", {}).get("input_commitment")),
    ]
    sealed = outputs.get("export", {}).get("sealed")
    failed = next((s for s in line["steps"] if s["state"] == "failed"), None)
    took = (result or {}).get("seconds")
    if took is None and run["status"] == "failed":
        took = line["known"]
    help_text = str(run["outcome"].get("help") or "")
    return {
        "live": live,
        "watched": watched and not live,
        "over": run["status"] in ("failed", "interrupted")
        or (not live and run["outcome"].get("execution") == "failed"),
        "at": at_step(run),
        "lead": lead(run, shown["said"]),
        "took": took,
        "synthetic": synthetic(run, manifest),
        "report": shown,
        "signed": signed,
        # A report came back and the run ended before it was verified: its values are not shown.
        "unverified": bool(signed) and not live and not run["outcome"].get("verified"),
        "stopped": reason(failed["error"]) if failed else None,
        "help": help_text.removesuffix(ALL_CLEAR).strip(),  # the sentence under the title says it
        "records": records((result or {}).get("disclosed")),
        "checks": checks(run, manifest.get("image_digest")),
        "timeline": line,
        "states": {s["key"]: s["state"] for s in line["steps"]},
        "logs_word": "Sealed logs" if sealed else "Signed logs" if sealed is False else "Logs",
        "sessions": sessions(run, counts, starts or {}),
        "identifiers": [(k, v) for k, v in ids if v or k == "Plan digest"],
    }


# --------------------------------------------------------------------------- the list


FILES = ("lab.token in ", "logger.key in ", "release pins: ")


def readiness(
    pre: dict, chosen: dict | None, named: bool, sends: int, too_large: str | None
) -> dict:
    """Why a run cannot start, first what the reader can change, then what whoever runs this
    server must. ``files`` are the raw names and folders, for a fold."""
    files = [m for m in pre["missing"] if m.startswith(FILES)]
    reasons = []
    if chosen and not named:
        reasons.append(
            "The agreement's Log Source names no session. Tick the ones to send in the plan."
        )
    elif chosen and too_large:
        reasons.append(too_large)
    elif chosen and not sends:
        reasons.append("None of the agreement's sessions can be sent.")
    reasons += [m[0].upper() + m[1:] + "." for m in pre["missing"] if m not in files]
    if files:
        one = len(files) == 1
        reasons.append(
            f"{'A file is' if one else f'{len(files)} files are'} missing on this server."
            f" Whoever runs it can add {'it' if one else 'them'}."
        )
    return {"ok": pre["ok"] and not reasons, "reasons": reasons, "files": files}


def signed_by(signers: list[dict]) -> list[dict]:
    """Who signed the version a run sends. A signature by the server's key says so, and names
    who pressed Sign and who authorized it."""
    out = []
    for s in signers:
        text = "signed"
        if not s["ok"]:
            text = "not signed"
        elif s["auto"]:
            text = f"by the server, for the {s['party']}"
            if s["name"]:
                text += f", pressed by {s['name']}"
            if s["authorized"]:
                text += f", authorized by {s['authorized']}"
        elif s["name"]:
            text = s["name"]
        out.append({"party": s["party"].capitalize(), "text": text, "ok": s["ok"]})
    return out


def past_rows(shown: list[dict]) -> list[dict]:
    """The page's runs under their months, newest first, each with what its row says."""
    rows = []
    for r in shown:
        plan = r.get("plan") or {}
        rows.append(
            {
                **r,
                "name": r.get("agreement")
                or plan.get("agreement")
                or r.get("transcript")
                or r["id"],
                "at": at_step(r) if r["status"] == "running" else None,
                "digest": bare(plan.get("digest")),
            }
        )
    return [
        {"month": name, "runs": list(some)}
        for name, some in groupby(rows, key=lambda r: month(r.get("started")))
    ]
