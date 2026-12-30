"""What ``meaning.py`` and ``diagram.py`` must say of the example, word for word: the first
round's texts, in the records of ``server/product/raw.py``. Version 1 whole, and version 3
against version 1. The sentences a page shows are those of ``pages/claims.py``."""
# ruff: noqa: E501  (each text stays on one line, to be read as it is shown)

from __future__ import annotations

from dataclasses import replace

from samples.common import AUDITOR, LAB, PLAN, SOURCE

from server.product import code, views
from server.product import raw as v
from server.product.views import CodeLine, Hunk


def lines(
    text: str, path: str, first: int = 1, marked: int | None = None, comment: bool = False
) -> tuple[CodeLine, ...]:
    return tuple(
        replace(line, can_comment=comment)
        for line in code.excerpt(code.split(text), first, marked, path)
    )


def _threads_action(version: int) -> str:
    return f"{PLAN}/reviews/{1 if version == 1 else 2}/threads?version={version}"


def whole_file(
    n: int, path: str, *, note: str | None = None, open: bool = True, comment: bool = False
) -> v.FileView:
    text = SOURCE[n][path]
    return v.FileView(
        path=path,
        anchor=code.anchor(path),
        kind="source",
        note=note or f"{len(text.splitlines())} lines",
        changed=False,
        open=open,
        diff=False,
        hunks=(Hunk(None, lines(text, path, comment=comment)),),
        text=text,
        download=None,
        comment_action=_threads_action(n) if comment else None,
    )


def leave(
    name: str, type: str, bits: int, meaning: str, chip: str = "", was: str | None = None
) -> v.LeaveRow:
    return v.LeaveRow(meaning, True, name, type, bits, chip, was)


SESSIONS = leave("sessions", "integer", 33, "Sessions examined")
UNSURE = leave("unsure", "integer", 33, "Sessions the model could not label")
SHARE = leave("not_work_share", "number", 64, "Share of sessions not related to work, 0 to 1")
SHARE_3 = replace(SHARE, meaning="Share of labelled sessions not related to work, 0 to 1")
OVER = leave("over_threshold", "boolean", 1, "The share is above 0.10")
LEAVES_1 = (SESSIONS, SHARE, OVER)
LEAVES_3 = (SESSIONS, UNSURE, SHARE_3, OVER)
STEP_NAMES = {
    "logs": ("Assistant sessions", "Data source"),
    "sessions": ("One text per session", "Python"),
    "work_related": ("Related to company work?", "Model step"),
    "summary": ("Count the labels", "Python"),
    "report": ("Report", "Report"),
}


ICONS = {
    "logs": "data",
    "sessions": "code",
    "work_related": "model",
    "summary": "count",
    "report": "report",
}


def diagram(n: int, open_step: str | None = None) -> v.Diagram:
    rows = LEAVES_1 if n == 1 else LEAVES_3
    facts = {
        "logs": "Requests only",
        "sessions": "20 lines",
        "work_related": f"2 labels, cut-off {'0.7' if n == 1 else '0.8'}",
        "summary": f"{len(SOURCE[n]['steps/summary.py'].splitlines())} lines",
        "report": f"{len(rows)} values",
    }
    version = "" if n == 1 else f"version={n}&"
    return views.Diagram(
        form="line",
        source="assistant-prod",
        source_lines=(
            "One month of usage logs",
            f"Encrypted for the box by {LAB}' logger",
        ),
        steps=tuple(
            views.DiagramStep(
                i,
                step,
                title,
                ICONS[step],
                kind,
                facts[step],
                f"{PLAN}?{version}step={step}",
                step == open_step,
            )
            for i, (step, (title, kind)) in enumerate(STEP_NAMES.items(), 1)
        ),
        lanes=None,
        fields=tuple(views.ExitField(r.name, r.type) for r in rows),
        exit_title=f"{len(rows)} values",
        exit_line="No free text, no records.",
    )


EXACT = "The minimum covers whole-number values only: not_work_share is exact."


def step_panel(step: str) -> v.StepPanel:
    order = list(STEP_NAMES)
    at = order.index(step)

    def beside(i: int) -> v.Link | None:
        return (
            v.Link(STEP_NAMES[order[i]][0], f"{PLAN}?step={order[i]}")
            if 0 <= i < len(order)
            else None
        )

    title, kind = STEP_NAMES[step]
    empty = v.StepPanel(
        at + 1,
        len(order),
        title,
        kind,
        "source",
        None,
        None,
        (),
        None,
        (),
        (),
        (),
        None,
        (),
        beside(at - 1),
        beside(at + 1),
    )
    not_run = "Snoopy reads this code and does not run it. The box runs it in a sandbox with no network and no files."
    if step == "logs":
        return replace(
            empty,
            facts=(
                v.Fact("Source", ("assistant-prod",), code=True),
                v.Fact("Reads", ("Requests only",)),
                v.Fact("Keywords", ("None",)),
                v.Fact("Sessions", ("Every session",)),
                v.Fact("Period", ("Chosen for each run",)),
            ),
        )
    if step == "sessions":
        return replace(
            empty,
            body="python",
            described_by=f"{LAB} describes it:",
            description="One item per session: what the employee asked, with addresses and keys masked.",
            facts=(
                v.Fact("Reads", ("records",), code=True, note="from step 1"),
                v.Fact("Returns", ("items",), code=True),
                v.Fact(
                    "Constants",
                    ("MAX_REQUESTS = 12", "MAX_CHARS = 2000"),
                    code=True,
                    note="2 more are computed: read the code.",
                ),
            ),
            file=whole_file(1, "steps/sessions.py"),
            notes=(not_run,),
        )
    if step == "summary":
        return replace(
            empty,
            body="python",
            described_by=f"{LAB} describes it:",
            description="Turn the labels into the numbers the report releases.",
            facts=(
                v.Fact("Reads", ("labels",), code=True, note="from step 3"),
                v.Fact(
                    "Returns",
                    ("sessions integer", "not_work_share number", "over_threshold boolean"),
                    code=True,
                ),
                v.Fact("Constants", ("LIMIT = 0.10",), code=True),
            ),
            file=whole_file(1, "steps/summary.py"),
            notes=(not_run,),
        )
    if step == "work_related":
        return replace(
            empty,
            body="model",
            facts=(
                v.Fact("Model", ("gpt-oss-safeguard-120b",), code=True, note="temperature 0"),
                v.Fact("Reads", ("items",), code=True, note="from step 2"),
                v.Fact(
                    "Confidence cut-off",
                    ("0.7",),
                    note='Below it a session counts as unsure. The code calls it "abstain".',
                ),
            ),
            instructions="\n".join(line[8:] for line in SOURCE[1]["plan.yaml"].splitlines()[32:39]),
            labels=(
                v.Fact("work", ("the session is related to the company's work",)),
                v.Fact("not_work", ("the session is private and unrelated to the company",)),
            ),
            examples=(
                v.Fact(
                    "Example of not_work",
                    ("request: Write a cover letter for a job at another company.",),
                ),
                v.Fact(
                    "Example of work",
                    (
                        "request: Why does the billing service time out when the invoice queue is full?",
                    ),
                ),
            ),
            notes=(
                "The box builds the prompt itself from these instructions and labels.",
                "sessions.py decides what the model reads at a time. The plan calls it a session.",
            ),
        )
    return replace(
        empty,
        body="report",
        values=LEAVES_1,
        notes=("No free text. A count below 5 is reported as 0. At most 512 bytes.", EXACT),
    )


MEANINGS = f"Meanings are {LAB}' words, signed with the plan."
KINDS = v.LeftOut(
    "kinds",
    "The log source reads requests only.",
    "Responses, tool calls and tool results are not read.",
    None,
    "",
)
SESSIONS_PY = v.LeftOut(
    "python:sessions",
    "sessions.py rewrites the records before the model reads them.",
    f"Snoopy does not summarise Python: read the code (20 lines). Constants: MAX_REQUESTS = 12, MAX_CHARS = 2000. 2 more are computed: read the code. {LAB} describes it:",
    "One item per session: what the employee asked, with addresses and keys masked.",
    "",
)
SUMMARY_PY = v.LeftOut(
    "python:summary",
    "summary.py turns the labels into the released values.",
    f"Snoopy does not summarise Python: read the code (14 lines). Constants: LIMIT = 0.10. {LAB} describes it:",
    "Turn the labels into the numbers the report releases.",
    "",
)
CUTOFF = v.LeftOut(
    "cutoff:work_related",
    "Confidence cut-off 0.7.",
    "The model gives each session a label and a confidence from 0 to 1. Below 0.7 the session is unsure.",
    None,
    "",
)
LABELS = v.LeftOut(
    "labels:work_related",
    "The model's instructions: 7 lines, 2 labels (work, not_work).",
    "They define what counts. Read them.",
    None,
    "",
)
MINIMUM = v.LeftOut("minimum", "A count below 5 is reported as 0.", EXACT, None, "")
LOGS_ITEM = v.LeftOut(
    "logs", "Logs a run may read: any period of assistant-prod, every sender.", "", None, ""
)


MASKED = "One item per session: what the employee asked, with addresses and keys masked."
VALUE_NOTES = (
    f"A count below 5 is reported as 0. {EXACT}",
    "A session the model scores below 0.7 is unsure and gets no label.",
)
MEASURES = (
    "The plan reads requests only. Responses, tool calls and tool results are not read.",
    f'A Python step (sessions.py) rewrites the records before the model reads them. {LAB} describes it: "{MASKED}"',
    "A model (gpt-oss-safeguard-120b) labels each session work or not_work, following instructions both organisations signed.",
    f"No person labels the sessions. {AUDITOR} receives the result and never the data.",
)
# version 1, whole
LEAD_1 = "3 values per run. No free text, no records."
LEFT_OUT_1 = (KINDS, LOGS_ITEM, SESSIONS_PY, CUTOFF, LABELS, SUMMARY_PY, MINIMUM)
# version 3 against version 1
LEAD_3 = "4 values per run, 1 new. No free text, no records."
CHANGED_3 = (
    replace(UNSURE, chip="new"),
    replace(
        SHARE_3, chip="meaning changed", was="Was: Share of sessions not related to work, 0 to 1"
    ),
)
SAME_3 = (SESSIONS, OVER)
LEFT_OUT_3 = (
    replace(
        CUTOFF,
        text="Confidence cut-off 0.7, now 0.8.",
        detail="The model gives each session a label and a confidence from 0 to 1. Below 0.8 the session is unsure. Expect more unsure sessions.",
        chip="changed",
        change=("Expect more unsure sessions.",),
    ),
    replace(
        SUMMARY_PY,
        text="summary.py changed (4 lines added, 1 removed).",
        detail="Snoopy does not summarise Python: read the diff.",
        quote=None,
        chip="changed",
    ),
)
