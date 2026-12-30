"""What all the samples share: people, digests, seals, shells, code, runs.

The story: Northwind Labs connected the plan "subscription-use" on 28 December 2026. Version 1
was agreed on 29 December. Version 2 and then version 3 were proposed the same day. Four runs of
version 1. Take a value from here and change it with ``dataclasses.replace``."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aiab.baked.bundle import file_digest
from markupsafe import Markup

from server.plan_view import pretty
from server.product import code, drawing, seal
from server.product import views as v
from server.product.pages import context

# ---------------------------------------------------------------- hostile texts

HOSTILE = '<script>alert(1)</script><b onclick="x">"quoted" & \'single\'</b>'
LONG = "An unreasonably long title that never ends and has to wrap somewhere, " * 6
LONG = LONG[:400]
TURNED = "abc\u202etxt.exe"  # a character that turns the reading direction
HOSTILE_BODY = Markup("<p>{}</p>").format(HOSTILE)

# ---------------------------------------------------------------- people and the plan

LAB, AUDITOR = "Northwind Labs", "Halden Assurance"
ALICE, BOB, CAROL = "alice", "bob", "carol"  # the lab's, the auditor's, a second auditor
ORG = {
    "lab": v.Org("lab", LAB, "Lab", "NL"),
    "auditor": v.Org("auditor", AUDITOR, "Auditor", "HA"),
}
PERSON: dict[v.Party, str] = {"lab": ALICE, "auditor": BOB}

ID = "subscription-use"
SHORT = "Subscription use"
PLAN = f"/plans/{ID}"
QUESTION = "Is the assistant subscription used for company work?"
SHOWN = "git.example/northwind/subscription-use"  # a reserved name: no such host

# ---------------------------------------------------------------- the example's three versions

_EXAMPLE = Path(__file__).resolve().parents[1] / "fixtures" / "example"
FILES = ("plan.yaml", "steps/sessions.py", "steps/summary.py")
SOURCE = {
    n: {name: (_EXAMPLE / f"v{n}" / name).read_bytes().decode() for name in FILES}
    for n in (1, 2, 3)
}
RAW = {n: (_EXAMPLE / f"v{n}" / "plan.json").read_bytes() for n in (1, 2, 3)}
DIGEST = {n: file_digest({"plan.json": raw}) for n, raw in RAW.items()}
SIZE = {n: f"{len(raw):,} bytes" for n, raw in RAW.items()}
BUILT = {1: "2026-12-28T09:12:03Z", 2: "2026-12-29T09:02:00Z", 3: "2026-12-29T09:41:00Z"}
COMMIT = {
    1: "1c7d2e94b0a6f3582d1c97e60ab54f38e12d7c09",
    2: "e91b0c427fd83a1650be94c3d72f1a80c6e5b394",
    3: "a41c9e290d7be5341f286ca7e0b93d5f4182c6a7",
}
BAD = "52779bec3e81f40a95d672b0f1ce8a4d93b7605f"  # the commit that did not build
SUBJECT = {
    1: "Measure the use of the assistant subscription",
    2: "Release the count of unsure sessions, raise the threshold to 0.8",
    3: "Count the share over labelled sessions",
}
BAD_SUBJECT = "Match customer names before the model reads them"
SHA = {n: sha[:7] for n, sha in COMMIT.items()} | {0: BAD[:7]}
VALUES = {1: 3, 2: 4, 3: 4}
BITS = {1: 98, 2: 131, 3: 131}

# ---------------------------------------------------------------- objects


def mark(n: int, signed: v.Signed = "none") -> v.Seal:
    """The seal of version ``n``."""
    return v.Seal(seal.bare(DIGEST[n]), signed)


NO_SEAL = v.Seal(None)  # nothing agreed yet
AGREED_SEAL = mark(1, "both")


def version(n: int, signed: v.Signed | None = None, tab: str = "", linked: bool = True) -> v.Obj:
    """Version 1 is agreed unless ``signed`` says otherwise. ``tab``: "code", "discussion"."""
    text, href = f"Version {n}", f"{PLAN}/versions/{n}"
    if tab:
        text, href = f"{text}, {tab.capitalize()}", f"{href}/{tab}"
    held = signed if signed is not None else "both" if n == 1 else "none"
    return v.Obj("version", text, href if linked else None, seal=mark(n, held))


def face(state: str, simulated: bool = True, still: bool = True) -> v.BoxFace:
    """idle, verify, attest, data, wait, software, done, failed."""
    return context.face(state, simulated, still)


def run(n: int, state: str = "done", simulated: bool = True) -> v.Obj:
    moves = state not in ("done", "failed")
    return v.Obj("run", f"Run {n}", f"{PLAN}/runs/{n}", face=face(state, simulated, not moves))


PLAN_OBJ = v.Obj("plan", SHORT, PLAN, seal=AGREED_SEAL)
PLAN_OBJ_NEW = replace(PLAN_OBJ, seal=NO_SEAL)
COMMIT_OBJ = v.Obj("commit", f"Commit {BAD[:7]}", f"{PLAN}/commits/{BAD}")
SETTINGS_OBJ = v.Obj("settings", f"Settings of {SHORT}", f"{PLAN}/settings")

# ---------------------------------------------------------------- the shell and the frame

NO_BOX = v.BoxLine("none", "No box connected. Runs are simulated.")
UNATTESTED = v.BoxLine("unattested", "Box connected. Not attested yet.")
ATTESTED = v.BoxLine("attested", "Box release 0.0.32, attested in a run on 15 Dec 2026.")


def shell(
    party: v.Party, active: str = "", needs: int = 0, running: int = 0, box: bool = False
) -> v.Shell:
    """``box``: a server with a box, real keys and real data. Else a demo server."""
    person = PERSON[party]
    return v.Shell(
        org=ORG[party],
        other=ORG["auditor" if party == "lab" else "lab"],
        person=person,
        initials=context.initials(person),
        active=active,
        needs=needs,
        running=running,
        running_face=face("data", simulated=not box, still=False) if running else None,
        box=ATTESTED if box else NO_BOX,
        demo=not box,
        test_keys=not box,
        synthetic=not box,
        theme="dark",
        assets=1,
    )


HOSTILE_SHELL = replace(
    shell("auditor", "plans", needs=999, running=12),
    org=v.Org("auditor", LONG, "Auditor", "<b"),
    other=v.Org("lab", HOSTILE, "Lab", "\u202eX"),
    person=HOSTILE,
    initials="<i",
    box=v.BoxLine("none", HOSTILE),
)


def frame(
    *title: str, crumbs: tuple[v.Link, ...] = (), refresh: int = 30, reload: int | None = None
) -> v.Frame:
    """``title``: the parts before "Snoopy", the nearest first."""
    return context.frame(title, crumbs, refresh, reload)


def crumbs(*last: str, tab: str = "") -> tuple[v.Link, ...]:
    """Plans / Subscription use / last. With no ``last``, a page of the plan itself. ``tab``:
    the tab the plan's crumb opens."""
    first = v.Link("Plans", "/plans")
    if not last:
        return first, v.Link(SHORT)
    return first, v.Link(SHORT, f"{PLAN}/{tab}" if tab else PLAN), v.Link(last[0])


HOSTILE_FRAME = v.Frame(f"{HOSTILE}, {TURNED}, Snoopy", (v.Link(HOSTILE, "/plans"), v.Link(LONG)))

# ---------------------------------------------------------------- actions seen on many pages

NEW_RUN = v.Action("link", "New run", f"{PLAN}/runs/new")
FIRST_RUN = replace(NEW_RUN, look="main", beam=True)
CONNECT = v.Action("link", "Connect a repository", "/connect", look="main", beam=True)
COPY_LINK = v.Action(
    "copy",
    "Copy link",
    f"{PLAN}/versions/2",
    note="Snoopy sends no e-mail. Send them this page.",
)
CHECK = v.Action(
    "post", "Check for new commits", f"{PLAN}/check", look="quiet", busy="Checking", replace=True
)


def check_line(text: str = "Checked 08:45 UTC.", answer: v.Message | None = None) -> v.CheckLine:
    return v.CheckLine(text, CHECK, answer)


NO_NEWS = v.Message("ok", f"No new commit on main since {COMMIT[3][:7]}.")


def ok(text: str, obj: v.Obj | None = None) -> v.Message:
    return v.Message("ok", text, obj)


def error(text: str, obj: v.Obj | None = None) -> v.Message:
    return v.Message("error", text, obj)


def pill(text: str) -> v.Pill:
    """A pill of the product, with the tone it always has."""
    return v.Pill(text, _TONES[text])


_TONES: dict[str, str] = {
    "Needs you": "you",
    "Proposed": "now",
    "Changes requested": "you",
    "Agreed": "ok",
    "Replaced": "quiet",
    "Not agreed": "quiet",
    "Cannot be shown": "bad",
    "Did not build": "bad",
    "Could not be read": "bad",
    "Not over yet": "quiet",
    "Simulated": "sim",
    "Running": "now",
    "Failed": "bad",
    "Interrupted": "bad",
    "Synthetic data": "sim",
    "Commented": "quiet",
    "Approved and signed": "ok",
}

# ---------------------------------------------------------------- code, as product/code.py gives it


def lines(
    text: str, path: str, first: int = 1, marked: int | None = None, comment: bool = False
) -> tuple[v.CodeLine, ...]:
    """``text`` numbered from ``first``, coloured as ``path`` says. ``comment``: its line
    numbers are buttons."""
    drawn = code.excerpt(code.split(text), first, marked, path)
    return tuple(replace(line, can_comment=comment) for line in drawn)


def diff(
    old: str,
    new: str,
    path: str,
    threads: dict[int, tuple[v.Thread, ...]] | None = None,
    pending: dict[int, tuple[v.Pending, ...]] | None = None,
    comment: bool = False,
) -> tuple[v.Hunk, ...]:
    """``threads`` and ``pending``: what stands under a line of the new file."""

    def drawn(line: v.CodeLine) -> v.CodeLine:
        if line.new is None:
            return line
        return replace(
            line,
            can_comment=comment,
            threads=(threads or {}).get(line.new, ()),
            pending=(pending or {}).get(line.new, ()),
        )

    return tuple(
        replace(hunk, lines=tuple(map(drawn, hunk.lines))) for hunk in code.diff(old, new, path)
    )


def line_of(n: int, path: str, holds: str) -> int:
    """The number of the first line of a file of version ``n`` that holds these words."""
    return next(i for i, line in enumerate(SOURCE[n][path].splitlines(), 1) if holds in line)


def excerpt(n: int, path: str, holds: str, around: int = 2) -> v.Excerpt:
    """The line that holds these words, marked, with its neighbours."""
    at = line_of(n, path, holds)
    every = code.split(SOURCE[n][path])
    first = max(1, at - around)
    found = code.excerpt(every[first - 1 : at + around], first, at, path)
    return v.Excerpt(path, f"{path}, line {at}", False, (v.Hunk(None, tuple(found)),))


def changed(old: int, new: int, path: str, holds: str) -> v.Excerpt:
    """The part of a diff that holds the line, 12 lines at most, the line marked."""
    at = line_of(new, path, holds)
    for hunk in code.diff(SOURCE[old][path], SOURCE[new][path], path):
        where = next((i for i, line in enumerate(hunk.lines) if line.new == at), None)
        if where is None:
            continue
        first = max(0, min(where - 5, len(hunk.lines) - 12))
        kept = tuple(replace(x, marked=x.new == at) for x in hunk.lines[first : first + 12])
        return v.Excerpt(path, f"{path}, line {at}", True, (v.Hunk(None, kept),))
    raise ValueError(f"line {at} of {path} did not change")


def whole_file(
    n: int, path: str, note: str = "", open: bool = True, comment: bool = False
) -> v.FileView:
    text = SOURCE[n][path]
    return v.FileView(
        path=path,
        anchor=code.anchor(path),
        kind="source",
        note=note or f"{len(text.splitlines())} lines",
        added=0,
        removed=0,
        changed=False,
        open=open,
        diff=False,
        hunks=(v.Hunk(None, lines(text, path, comment=comment)),),
        text=text,
        download=None,
    )


def changed_file(
    old: int,
    new: int,
    path: str,
    threads: dict[int, tuple[v.Thread, ...]] | None = None,
    pending: dict[int, tuple[v.Pending, ...]] | None = None,
    comment: bool = False,
) -> v.FileView:
    before, after = SOURCE[old][path], SOURCE[new][path]
    added, removed = code.counts(before, after)
    return replace(
        whole_file(new, path),
        note=f"{added} added, {removed} removed",
        added=added,
        removed=removed,
        changed=True,
        diff=True,
        hunks=diff(before, after, path, threads, pending, comment),
    )


def built_file(n: int, agreed: bool = False) -> v.FileView:
    text = pretty(RAW[n])
    sentence = (
        "This is the file both organisations signed." if agreed else "This is the file you sign."
    )
    return v.FileView(
        path="plan.json",
        anchor="file-plan-json",
        kind="built",
        note=f"Built by Snoopy, {SIZE[n]}. {sentence}",
        added=0,
        removed=0,
        changed=False,
        open=False,
        diff=False,
        hunks=(v.Hunk(None, lines(text, "plan.json")),),
        text=text,
        download=download_plan(n),
    )


def download_plan(n: int) -> v.Action:
    return v.Action("download", "Download plan.json", f"{PLAN}/versions/{n}/plan.json")


def in_code(n: int, path: str, line: int | None = None) -> v.Link:
    """A link to a line of the files of the Changes tab."""
    at = f"-L{line}" if line else ""
    text = f"{path}:{line}" if line else path
    return v.Link(text, f"{PLAN}/versions/{n}#{code.anchor(path)}{at}")


# ---------------------------------------------------------------- what leaves the box

_MEANING = {
    "sessions": "Sessions examined",
    "unsure": "Sessions the model could not label",
    "not_work_share": "Share of sessions not related to work, 0 to 1",
    "over_threshold": "The share is above 0.10",
}
_SHARE_3 = "Share of labelled sessions not related to work, 0 to 1"
_TYPE = {
    "sessions": ("integer", 33),
    "unsure": ("integer", 33),
    "not_work_share": ("number", 64),
    "over_threshold": ("boolean", 1),
}


def value(n: int, name: str, chip: str = "", was: str | None = None) -> v.ReleasedValue:
    """One value version ``n`` releases, with its line in plan.yaml."""
    type_, bits = _TYPE[name]
    holds = f"name: {name}, type"
    return v.ReleasedValue(
        key=f"value-{name.replace('_', '-')}",
        meaning=_SHARE_3 if n == 3 and name == "not_work_share" else _MEANING[name],
        has_meaning=True,
        name=name,
        type=type_,
        chip=chip,
        source="Read from step 4, Count the labels",
        was=was,
        bits=f"{bits} bit{'s' if bits > 1 else ''} at most",
        excerpt=excerpt(n, "plan.yaml", holds, around=1),
        out=in_code(n, "plan.yaml", line_of(n, "plan.yaml", holds)),
    )


def values_of(n: int) -> tuple[v.ReleasedValue, ...]:
    names = [name for name in _MEANING if n > 1 or name != "unsure"]
    return tuple(value(n, name) for name in names)


# ---------------------------------------------------------------- the diagram and its steps

STEPS = {  # id: title, icon, kind, file
    "logs": ("Assistant sessions", "data", "Data source", None),
    "sessions": ("One text per session", "code", "Python", "steps/sessions.py"),
    "work_related": ("Related to company work?", "model", "Model step", None),
    "summary": ("Count the labels", "code", "Python", "steps/summary.py"),
    "report": ("Report", "report", "Report", None),
}


def diagram(n: int, address: str, open: str = "", chips: dict[str, str] | None = None) -> v.Diagram:
    """``address``: the page it is drawn on. ``chips``: a step to "Changed" or "New"."""
    facts = {
        "logs": "Requests only",
        "sessions": "20 lines",
        "work_related": f"2 labels, cut-off {'0.7' if n == 1 else '0.8'}",
        "summary": f"{len(SOURCE[n]['steps/summary.py'].splitlines())} lines",
        "report": f"{VALUES[n]} values",
    }
    return v.Diagram(
        form="line",
        source="assistant-prod",
        source_lines=("One month of usage logs", f"Encrypted for the box by {LAB}' logger"),
        steps=tuple(
            v.DiagramStep(
                n=i,
                id=step,
                title=title,
                icon=icon,
                kind=kind,
                fact=facts[step],
                href=f"{address}?item=step-{step}",
                open=step == open,
                chip=(chips or {}).get(step, ""),
            )
            for i, (step, (title, icon, kind, _)) in enumerate(STEPS.items(), 1)
        ),
        lanes=None,
        fields=tuple(
            v.ExitField(x.name, x.type, new=bool(chips) and x.name == "unsure")
            for x in values_of(n)
        ),
        exit_title=f"{VALUES[n]} values",
        exit_line="No free text, no records.",
    )


NOT_RUN = (
    "Snoopy reads this code and does not run it. The box runs it in a sandbox with no network"
    " and no files."
)
DESCRIBED = {
    "sessions": "One item per session: what the employee asked, with addresses and keys masked.",
    "summary": "Turn the labels into the numbers the report releases.",
}
INSTRUCTIONS = "\n".join(
    line[8:]
    for line in SOURCE[1]["plan.yaml"].splitlines()[
        line_of(1, "plan.yaml", "instructions:") : line_of(1, "plan.yaml", "labels:") - 1
    ]
)


def _step_facts(n: int, step: str) -> tuple[v.Fact, ...]:
    if step == "logs":
        return (
            v.Fact("Source", ("assistant-prod",), code=True),
            v.Fact("Reads", ("Requests only",)),
            v.Fact("Keywords", ("None",)),
            v.Fact("Sessions", ("Every session",)),
            v.Fact("Period", ("Chosen for each run",)),
        )
    if step == "sessions":
        return (
            v.Fact("Reads", ("records",), code=True, note="from step 1"),
            v.Fact("Returns", ("items",), code=True),
            v.Fact("Constants", ("MAX_REQUESTS = 12", "MAX_CHARS = 2000"), code=True),
        )
    if step == "work_related":
        return (
            v.Fact("Model", ("gpt-oss-safeguard-120b",), code=True, note="temperature 0"),
            v.Fact("Reads", ("items",), code=True, note="from step 2"),
            v.Fact(
                "Confidence cut-off",
                ("0.7" if n == 1 else "0.8",),
                note="Below it a session is unsure (abstain in the code).",
            ),
        )
    if step == "summary":
        return (
            v.Fact("Reads", ("labels",), code=True, note="from step 3"),
            v.Fact("Returns", tuple(f"{x.name} {x.type}" for x in values_of(n)), code=True),
            v.Fact("Constants", ("LIMIT = 0.10",), code=True),
        )
    return (v.Fact("Releases", tuple(x.name for x in values_of(n)), code=True),)


PANE = "pane-code"  # the id of the code in the explorer's pane


def _pane_file(found: v.FileView | v.Excerpt, note: str = "") -> v.FileView:
    """A file or some lines of one, as the pane of the explorer draws them."""
    if isinstance(found, v.FileView):
        return replace(found, anchor=PANE, open=True)
    rows = [row for hunk in found.hunks for row in hunk.lines]
    said = note or f"lines {rows[0].new} to {rows[-1].new}"
    return v.FileView(
        found.path, PANE, "source", said, 0, 0, False, True, False, found.hunks, "", None
    )


def _pane(key: str, kind: str, eyebrow: str, title: str, **more) -> v.ExplorerPane:
    given = {
        "mono": False,
        "amber": False,
        "facts": (),
        "described_by": None,
        "description": None,
        "instructions": None,
        "labels": (),
        "examples": (),
        "file": None,
        "notes": (),
        "help": None,
    } | more
    return v.ExplorerPane(key=key, kind=kind, eyebrow=eyebrow, title=title, **given)


def explorer_pane(n: int, key: str) -> v.ExplorerPane:
    """The right pane of the explorer for one item of version ``n``."""
    if key == "data":
        return _pane(
            key,
            "data",
            "Data in",
            "assistant-prod",
            mono=True,
            facts=(
                v.Fact("Source", ("assistant-prod",), code=True),
                v.Fact("Period", ("Chosen for each run",)),
            ),
            notes=("One month of usage logs", f"Encrypted for the box by {LAB}' logger"),
            help=v.HelpLink("Reading a plan", "plan-tab"),
        )
    if key.startswith("value-"):
        found = value(n, key.removeprefix("value-"))
        return _pane(
            key,
            "value",
            "Leaves the box",
            found.name,
            mono=True,
            amber=True,
            facts=(
                v.Fact("Meaning", (found.meaning,)),
                v.Fact("Type", (found.type,), code=True),
                v.Fact("Size", (found.bits,)),
                v.Fact("Source", (found.source,)),
            ),
            file=_pane_file(found.excerpt) if found.excerpt else None,
            help=v.HelpLink("Reading a plan", "plan-tab"),
        )
    if key.startswith("file-"):
        if key == "file-plan-json":
            return _pane(
                key, "file", "File", "plan.json", mono=True, file=_pane_file(built_file(n))
            )
        path = next(path for path in FILES if code.anchor(path) == key)
        return _pane(key, "file", "File", path, mono=True, file=_pane_file(whole_file(n, path)))
    step = key.removeprefix("step-")
    order = list(STEPS)
    title, _, kind, path = STEPS[step]
    model = step == "work_related"
    if path:
        file = _pane_file(whole_file(n, path))
    else:
        file = _pane_file(excerpt(n, "plan.yaml", f"id: {step}", around=4))
    return _pane(
        key,
        "step",
        f"Step {order.index(step) + 1} of {len(order)}, {kind.lower()}",
        title,
        facts=_step_facts(n, step),
        described_by=f"{LAB} describes it:" if step in DESCRIBED else None,
        description=DESCRIBED.get(step),
        instructions=INSTRUCTIONS if model else None,
        labels=(
            v.Fact("work", ("the session is related to the company's work",)),
            v.Fact("not_work", ("the session is private and unrelated to the company",)),
        )
        if model
        else (),
        examples=(
            v.Fact(
                "Example of not_work",
                ("request: Write a cover letter for a job at another company.",),
            ),
            v.Fact(
                "Example of work",
                ("request: Why does the billing service time out when the invoice queue is full?",),
            ),
        )
        if model
        else (),
        file=file,
        notes=()
        if path
        else ("The box builds the prompt itself from these instructions and labels.",)
        if model
        else ("A count below 5 is reported as 0. Only whole numbers are covered.",)
        if step == "report"
        else (),
        help=v.HelpLink("Reading a plan", "plan-tab"),
    )


def explorer(n: int, item: str = "", asked: bool = False) -> v.Explorer:
    """The Plan tab at version ``n``. ``item``: the key of the selected item, step 1 without
    one. ``asked``: the reader chose the version, so the links keep it."""
    there = item or "step-logs"

    def one(key: str, text: str, **more) -> v.ExplorerItem:
        query = f"?v={n}&item={key}" if asked else f"?item={key}"
        return v.ExplorerItem(key, text, f"{PLAN}{query}", key == there, **more)

    groups = (
        v.ExplorerGroup("Data in", (one("data", "assistant-prod", mark="data", mono=True),)),
        v.ExplorerGroup(
            "Steps",
            tuple(
                one(f"step-{step}", title, n=str(i), meta=kind)
                for i, (step, (title, _, kind, _)) in enumerate(STEPS.items(), 1)
            ),
        ),
        v.ExplorerGroup(
            "Values out",
            tuple(
                one(f"value-{x.name}", x.name, mono=True, meta=x.type, tone="amber")
                for x in values_of(n)
            ),
        ),
        v.ExplorerGroup(
            "Files",
            tuple(
                one(code.anchor(path), path, mark="file", mono=True)
                for path in (*FILES, "plan.json")
            ),
        ),
    )
    return v.Explorer(n=n, digest=DIGEST[n], groups=groups, pane=explorer_pane(n, there))


HOSTILE_VALUE = replace(
    value(1, "sessions"), meaning=HOSTILE, name=HOSTILE, type=TURNED, source=LONG, was=HOSTILE
)
_BAD_CODE = f"# {HOSTILE}\nx = '{TURNED}'\n"
HOSTILE_EXCERPT = v.Excerpt(HOSTILE, HOSTILE, False, (v.Hunk(None, lines(_BAD_CODE, "x.py")),))
HOSTILE_FILE = replace(
    whole_file(1, "steps/summary.py"),
    path=HOSTILE,
    anchor="file-hostile",
    note=LONG,
    hunks=(v.Hunk(HOSTILE, lines(_BAD_CODE, "x.py")),),
    text=_BAD_CODE,
)
HOSTILE_EXPLORER = v.Explorer(
    n=1,
    digest=DIGEST[1],
    groups=(
        v.ExplorerGroup(HOSTILE, (v.ExplorerItem("data", HOSTILE, PLAN, False, mark="data"),)),
        v.ExplorerGroup(
            LONG,
            (
                v.ExplorerItem("step-x", HOSTILE, f"{PLAN}?item=step-x", True, n="1", meta=LONG),
                v.ExplorerItem("step-y", LONG, f"{PLAN}?item=step-y", False, n="2", meta=TURNED),
            ),
        ),
        v.ExplorerGroup(
            TURNED,
            (
                v.ExplorerItem(
                    "value-x", HOSTILE, PLAN, False, meta=TURNED, mono=True, tone="amber"
                ),
            ),
        ),
        v.ExplorerGroup("Files", (v.ExplorerItem("file-x", TURNED, PLAN, False, mark="file"),)),
    ),
    pane=v.ExplorerPane(
        key="step-x",
        kind="step",
        eyebrow=HOSTILE,
        title=HOSTILE,
        mono=False,
        amber=False,
        facts=(v.Fact(HOSTILE, (HOSTILE, LONG), code=True, note=HOSTILE),),
        described_by=HOSTILE,
        description=HOSTILE,
        instructions=HOSTILE,
        labels=(v.Fact(HOSTILE, (HOSTILE,)),),
        examples=(v.Fact(HOSTILE, (TURNED,)),),
        file=replace(HOSTILE_FILE, anchor=PANE),
        notes=(HOSTILE,),
        help=v.HelpLink(HOSTILE, "plan"),
    ),
)

# ---------------------------------------------------------------- why a commit gave no version

MATCH_PY = """import re
import os

NAMES = re.compile(r"\\b(?:customer|client)\\s+\\w+")


def run(records):
    home = os.environ.get("HOME", "")
    return [{"id": r["id"], "text": NAMES.sub("[name]", r["content"])} for r in records]
"""


def _broken(path: str, text: str, first: int, at: int) -> v.Excerpt:
    return v.Excerpt(
        path, f"{path}, line {at}", False, (v.Hunk(None, lines(text, path, first, at)),)
    )


MATCH_REASON = v.Reason(
    place="steps/match.py, line 2",
    message="import os is not allowed",
    rule="A step may import only re, math, collections, itertools, statistics and json.",
    code="invalid_plan",
    excerpt=_broken("steps/match.py", MATCH_PY, 1, 2),
)
_AT_31 = "".join(SOURCE[1]["plan.yaml"].splitlines(keepends=True)[27:34])
THRESHOLD_REASON = v.Reason(
    place="plan.yaml, line 31, nodes[2].config.threshold",
    message="7 is greater than the maximum of 1",
    rule=None,
    code="invalid_plan",
    excerpt=_broken("plan.yaml", _AT_31.replace("threshold: 0.7", "threshold: 7"), 28, 31),
)
HOSTILE_REASON = v.Reason(HOSTILE, LONG, HOSTILE, HOSTILE, HOSTILE_EXCERPT)

# ---------------------------------------------------------------- data

DEC, NOV = "December 2026", "November 2026"
DEC_DAYS = (2, 1, 1, 2, 0, 0, 1, 2, 1, 1, 1, 0, 0, 2, 1, 1, 2, 1, 0, 0, 3, 2, 1, 0, 0, 0, 3)
NOV_DAYS = (1, 2, 1, 2, 2, 0, 0, 2, 1, 2, 2, 1, 0, 0, 2, 2, 1, 3, 2, 0, 0, 5)


def month(counts: tuple[int | None, ...], label: str) -> v.MonthDrawing:
    drawn, each = drawing.month(counts, label)
    return v.MonthDrawing(drawn, drawing.caption(each))


DEC_MONTH = month((*DEC_DAYS, None, None, None, None), f"{DEC}: 28 sessions")
NOV_MONTH = month((*(None,) * 8, *NOV_DAYS), f"{NOV}: 31 sessions")

PROD = v.SourceChoice("prod", "Prod Agent Logs", "59 sessions, 9 Nov to 27 Dec 2026", False)
PLANT = v.SourceChoice("plant", "Plant Agent Logs", "13 sessions, 1 to 22 Dec 2026", False)
READ_FROM = "assistant-prod is read from prod on this server."
SAVE_SOURCE = v.Action(
    "post", "Save data source", f"{PLAN}/source", look="main", beam=True, busy="Saving"
)


def question(chosen: bool = False, save: v.Action = SAVE_SOURCE) -> v.DataQuestion:
    """Which data does this plan run over?"""
    return v.DataQuestion(
        in_plan="assistant-prod",
        choices=(replace(PROD, chosen=chosen), PLANT),
        save=replace(save, look="plain", beam=False) if chosen else save,
        saved=READ_FROM if chosen else None,
    )


# ---------------------------------------------------------------- runs in lists


def figure(
    name: str, text: str, headline: bool = False, released_as: str | None = None
) -> v.Figure:
    return v.Figure(name, _TYPE[name][0], _MEANING[name], True, text, released_as, headline)


def figures(sessions: str, share: str) -> tuple[v.Figure, ...]:
    return (
        figure("not_work_share", share, True),
        figure("sessions", sessions, True),
        figure("over_threshold", "No", True, "released as false"),
    )


def run_row(
    n: int,
    period: str = DEC,
    state: str = "completed",
    simulated: bool = True,
    said_once: bool = False,
    sentence: str = "",
) -> v.RunRow:
    """``said_once``: the list says above its rows that every run is simulated."""
    at = {"completed": "done", "running": "data", "failed": "failed", "interrupted": "failed"}
    pills = [state.capitalize()] if state != "completed" else []
    if simulated and not said_once:
        pills.append("Simulated")
    made = figures("28", "0.071") if period == DEC else figures("31", "0.065")
    return v.RunRow(
        obj=run(n, at[state], simulated),
        plan=SHORT,
        period=period,
        version=version(1, linked=False),
        state=state,
        simulated=simulated,
        pills=tuple(pill(text) for text in pills),
        figures=made if state == "completed" else (),
        more=0,
        sentence=sentence,
        at=RAN[n],
        stage=("Stage 3 of 5", "Seal and send the data") if state == "running" else None,
        tag=(1, DIGEST[1]),
        source="prod",
        by="bob",
        took="" if state == "running" else "under 1 s" if simulated else "14 min 8 s",
    )


RAN = {
    1: "2026-12-29T09:20:00Z",
    2: "2026-12-29T09:40:00Z",
    3: "2026-12-29T10:12:00Z",
    4: "2026-12-29T10:25:40Z",
    5: "2026-12-29T10:26:05Z",
}
STAGE_3 = "Stage 3 of 5: Seal and send the data"
ALL_SIMULATED = "Simulated on synthetic data."
ROW_3 = run_row(3, said_once=True)
ROW_2 = run_row(2, NOV, said_once=True)
ROW_1 = run_row(
    1,
    NOV,
    "failed",
    said_once=True,
    sentence="Stopped at stage 1 of 5. A signature is not valid.",
)
ROW_RUNNING = run_row(4, NOV, "running", said_once=True, sentence=STAGE_3)
RUNS = v.RunList(ALL_SIMULATED, (ROW_3, ROW_2, ROW_1), None)
NO_RUNS = v.RunList(
    None, (), v.Empty("No run yet. A run starts once both organisations have signed a version.")
)
REAL_ROW = run_row(5, DEC, simulated=False)
REAL_FAILED = run_row(
    1,
    NOV,
    "failed",
    simulated=False,
    sentence="Stopped at stage 3 of 5. The box refused the data.",
)
HOSTILE_ROW = v.RunRow(
    obj=v.Obj("run", HOSTILE, f"{PLAN}/runs/9", face=face("done")),
    plan=LONG,
    period=HOSTILE,
    version=v.Obj("version", TURNED, None, seal=NO_SEAL),
    state="completed",
    simulated=True,
    pills=(v.Pill(HOSTILE, "sim"),),
    figures=(
        v.Figure(HOSTILE, TURNED, HOSTILE, True, "9" * 60, HOSTILE, True),
        v.Figure(HOSTILE, "text", LONG, False, HOSTILE),
    ),
    more=12,
    sentence="",
    at="2026-12-29T10:12:00Z",
    tag=(9, HOSTILE),
    source=HOSTILE,
    by=TURNED,
    took=HOSTILE,
)

# ---------------------------------------------------------------- help shown in place

CHECK_COMMAND = (
    "uv run --locked python -m auditor.baked --folder <folder with plan.json> --trust"
    " aiab/baked/trust.json digest"
)
CHECK_SEAL = v.HelpTopic(
    key="check-seal",
    title="Check a seal yourself",
    lead=None,
    paragraphs=(
        Markup(
            "The seal is drawn from the plan digest, the box's fingerprint of"
            " <code>plan.json</code>."
        ),
        Markup(
            "It is not what <code>shasum</code> prints. The box hashes the file's name and length"
            " with its bytes."
        ),
        Markup(
            "Download <code>plan.json</code> from the version. Then run this in"
            " <code>static/</code> of a Snoopy checkout:"
        ),
    ),
    command=CHECK_COMMAND,
)

# The five stages of a run, as the help page and New run say them.
STAGES = (
    v.RunStageText(
        1,
        "Check the signatures",
        "Snoopy checks that both organisations signed this exact version.",
        "Nothing runs unless both agreed to these bytes.",
    ),
    v.RunStageText(
        2,
        "Attest the box",
        "Snoopy checks which software the box runs, before any data is sent.",
        "Data only goes to software both organisations expect.",
    ),
    v.RunStageText(
        3,
        "Seal and send the data",
        "The lab's logger encrypts the month's records for the box and sends them.",
        "Only the box can read them. The auditor never receives them.",
    ),
    v.RunStageText(
        4,
        "Run the plan",
        "Inside the box, the plan reads the records and writes the agreed values.",
        "Only the values the plan names come out.",
    ),
    v.RunStageText(
        5,
        "Verify the report",
        "Snoopy checks the box's signature on the report.",
        "The result you read is the one the box produced.",
    ),
)
