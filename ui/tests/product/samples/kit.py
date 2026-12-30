"""The kit: every component of ``_ui.html`` in every state, for ``_kit.html``.

The gallery draws these, ``test_product_kit.py`` reads them. The page is made of the same view
models the real pages receive, so a macro that draws here draws there. Everything is invented;
the three digests and the code are those of ``fixtures/example``."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from markupsafe import Markup

from samples import add
from samples import common as c
from server.product import views as v


@dataclass(frozen=True)
class Named:  # one drawing of the kit with its caption
    title: str
    line: str
    seal: v.Seal | None = None
    face: v.BoxFace | None = None
    size: int = 96


@dataclass(frozen=True)
class Stage:  # the stage of a run, real or simulated
    simulated: bool
    seal: v.Seal
    face: v.BoxFace
    pills: tuple[v.Pill, ...]
    eyebrow: str
    title: str
    lead: str
    note: str | None
    edge: str | None
    goes_in: v.FlowSide
    comes_out: v.FlowSide


@dataclass(frozen=True)
class KitPage:  # _kit.html
    frame: v.Frame
    title: str
    lead: str
    drawn: Literal["sheet", "dialog", "panel"]  # what stands over the sheet
    beam: Literal["card", "button"]  # the one beam of the page
    digest: str  # with "sha256:"
    v1: v.Seal
    v2: v.Seal
    v3: v.Seal
    none: v.Seal
    states: tuple[Named, ...]  # one seal in its four states
    digests: tuple[Named, ...]  # nine digests
    faces: tuple[Named, ...]  # the box in its eight states
    hollow: tuple[Named, ...]  # the same, simulated
    small: tuple[Named, ...]  # the small face
    stages: tuple[Stage, Stage]  # real, simulated
    pills: tuple[v.Pill, ...]
    chips: tuple[str, ...]
    actions: tuple[v.Action, ...]
    main: v.Action  # the main action, with the beam when beam is "button"
    off: v.Action
    objs: tuple[v.Obj, ...]
    help: v.HelpLink
    out: v.Link
    check: v.CheckLine
    checked: v.CheckLine
    crumbs: tuple[v.Link, ...]
    tabs: tuple[v.Tab, ...]
    filters: tuple[v.FilterChoice, ...]
    bases: tuple[v.FilterChoice, ...]
    rows: tuple[tuple[str, str, str, v.Seal, v.Pill], ...]  # href, title, line, seal, pill
    runs: tuple[tuple[v.Obj, str, v.Pill | None], ...]
    run_rows: tuple[v.RunRow, ...]  # the table of runs: each state, simulated and real
    run_stages: v.RunStages  # a simulated run at its third stage
    output: v.RunOutput  # four sample values: a table
    confirm: v.ConfirmDialog
    periods: tuple[v.PeriodCard, ...]
    month: v.MonthDrawing
    figures: tuple[v.Figure, ...]
    facts: tuple[v.Fact, ...]
    fields: tuple[v.ExitField, ...]
    quote: str
    excerpt: v.Excerpt
    changed: v.Excerpt
    file: v.FileView
    whole: v.FileView
    thread: v.Thread
    pending: v.Pending
    events: tuple[v.ActivityRow, ...]
    entries: tuple[v.Entry, ...]
    empty: v.Empty
    nothing: v.Empty
    words: tuple[str, ...]  # the sentences of the specimens, so that a hostile kit can turn them
    icons: tuple[str, ...]


ICONS = (  # every id of the sprite, at the top of _ui.html
    "home",
    "plans",
    "runs",
    "data",
    "activity",
    "how",
    "settings",
    "chevron-right",
    "chevron-down",
    "chevron-left",
    "chevron-up",
    "chevrons",
    "arrow-right",
    "arrow-left",
    "arrow-up-right",
    "external",
    "check",
    "check-disc",
    "x",
    "x-disc",
    "plus",
    "minus",
    "dot",
    "ring",
    "pending",
    "loader",
    "clock",
    "timer",
    "info",
    "alert",
    "flag",
    "box",
    "box-solid",
    "box-sim",
    "hatch",
    "leaves",
    "enters",
    "lock",
    "shield",
    "sign",
    "key",
    "eye",
    "review",
    "comment",
    "comment-plus",
    "changes",
    "request",
    "commit",
    "branch",
    "tag",
    "repo",
    "file",
    "folder",
    "code",
    "braces",
    "filter",
    "model",
    "count",
    "combine",
    "report",
    "hash",
    "calendar",
    "chart",
    "table",
    "list",
    "history",
    "play",
    "refresh",
    "undo",
    "trash",
    "link",
    "search",
    "download",
    "upload",
    "print",
    "copy",
    "org",
    "user",
    "sun",
    "moon",
    "panel",
    "more",
    "help",
    "menu",
)

INVENTED = (
    c.DIGEST[2].removeprefix("sha256:")[:-1] + "0",  # version 2 with its last byte changed
    "0" * 64,
    "3b1f9a6c2e7d4f80915ab3c6d7e8f9012a3b4c5d6e7f8091a2b3c4d5e6f70812",
    "c4a81d5e77f2093b6ad0e1f2c3b4a59687786950413223140a1b2c3d4e5f6071",
    "8e2d6b1a4f9c3e7d5a0b8c6f4e2d1a3b5c7e9f0a2b4c6d8e0f1a3b5c7d9e1f30",
    "17c0ffee5eedf00dbadc0de5ca1ab1e0decade00facade11c0c0a5e2d1ce5a17",
)
AT = "2026-12-29T09:20:00Z"


def _comment(party: v.Party, text: str, at: str = AT) -> v.Comment:
    who = c.PERSON[party]
    return v.Comment(who, who[:2].upper(), c.ORG[party].name, party, at, Markup(text))


def _post(text: str, href: str, look: str = "plain", **more: object) -> v.Action:
    return v.Action("post", text, href, look=look, **more)  # type: ignore[arg-type]


def _stage(simulated: bool) -> Stage:
    if simulated:
        return Stage(
            simulated=True,
            seal=c.mark(1, "both"),
            face=c.face("data", simulated=True, still=False),
            pills=(c.pill("Simulated"), c.pill("Running")),
            eyebrow="Stage 3 of 5",
            title="Seal and send the data",
            lead="A real run seals the records for the box here. This run sends nothing.",
            note="Not done. No box is connected.",
            edge="Simulated. No box is contacted. The values are sample values.",
            goes_in=v.FlowSide("Goes in", "28 sessions", "Not sent. This run is simulated.", False),
            comes_out=v.FlowSide("Comes out", "3 values", "Not yet.", False),
        )
    return Stage(
        simulated=False,
        seal=c.mark(1, "both"),
        face=c.face("wait", simulated=False, still=False),
        pills=(v.Pill("Running", "now"),),
        eyebrow="Design example, not a recorded run. Stage 4 of 5",
        title="Run the plan",
        lead="The plan runs inside the box. Only the agreed values come out.",
        note=None,
        edge=None,
        goes_in=v.FlowSide("Goes in", "28 sessions", "Sent, encrypted for the box.", True),
        comes_out=v.FlowSide("Comes out", "3 values", "Not yet.", False),
    )


def _thread() -> v.Thread:
    return v.Thread(
        id="t7",
        place="steps/summary.py, line 8",
        written_on=None,
        excerpt=None,
        open=True,
        folded=None,
        comments=(
            _comment("lab", "<p>This is the new count. It is released as <code>unsure</code>.</p>"),
            _comment("auditor", "<p>Does it include sessions with no label at all?</p>"),
        ),
        reply=_post("Reply", f"{c.PLAN}/versions/2/threads/7/replies", busy="Sending"),
        resolve=_post("Resolve", f"{c.PLAN}/versions/2/threads/7/resolve", "quiet"),
        code=None,
    )


def _pending() -> v.Pending:
    text = "Unsure sessions still count in the total here. Is that intended?"
    at = f"{c.PLAN}/versions/2/review/comments/1"
    return v.Pending(
        "c1",
        10,
        Markup("<p>{}</p>").format(text),
        text,
        _post("Save", at),
        _post("Delete", f"{at}/delete", "quiet"),
    )


def _periods() -> tuple[v.PeriodCard, ...]:
    return (
        v.PeriodCard(
            "2026-12",
            "2026",
            "December",
            c.DEC,
            c.pill("Not over yet"),
            28,
            1198,
            c.DEC_MONTH,
            True,
            (),
            None,
        ),
        v.PeriodCard(
            "2026-11", "2026", "November", c.NOV, None, 31, 713, c.NOV_MONTH, False, (), None
        ),
        v.PeriodCard(
            "2026-10", "2026", "October", "October 2026", None, 1, 1, None, False, (), None
        ),
    )


def _run_stages() -> v.RunStages:
    """A simulated run at its third stage: done, simulated, under way and still to come."""
    states = (
        ("done", "Done", "under 1 s", ("Both valid: ME6V, PM5K. Test keys.",)),
        ("simulated", "Simulated", "under 1 s", ()),
        ("running", "Under way", "", ()),
        ("next", "Next", "", ()),
        ("next", "Next", "", ()),
    )
    return v.RunStages(
        tuple(
            v.StageView(text.n, text.title, state, word, took, recorded, state == "running")
            for text, (state, word, took, recorded) in zip(c.STAGES, states, strict=True)
        ),  # type: ignore[arg-type]
        v.HelpLink("Stages of a run", "run"),
        None,
    )


def _output() -> v.RunOutput:
    return v.RunOutput(
        figures=(*c.figures("28", "0.071"), c.figure("unsure", "2")),
        line="A real run releases these 4 values and nothing else.",
        released=False,
        sample="Sample values",
        verified=None,
        alert=None,
        help=v.HelpLink("Output of a run", "run-output"),
        limits=v.HelpLink("Limits", "limits"),
    )


def _events() -> tuple[v.ActivityRow, ...]:
    def row(time: str, group: str, kind: str, text: str, obj: v.Obj | None, failed: bool = False):
        return v.ActivityRow(
            f"2026-12-29T{time}:00Z", f"{time} UTC", group, kind, text, c.SHORT, obj, failed
        )  # type: ignore[arg-type]

    return (
        row("09:41", "versions", "proposed", f"{c.LAB} proposed version 3.", c.version(3)),
        row(
            "09:30",
            "reviews",
            "requested",
            "bob requested changes on version 2.",
            c.version(2, tab="discussion"),
        ),
        row(
            "09:12",
            "versions",
            "not_built",
            f"Commit {c.BAD[:7]} did not build.",
            c.COMMIT_OBJ,
            True,
        ),
        row("08:31", "runs", "finished", "Run 2 finished with 3 values. Simulated.", c.run(2)),
        row(
            "08:27", "runs", "started", "bob started run 2 over December 2026. Simulated.", c.run(2)
        ),
        row("08:22", "signatures", "agreed", "Version 1 is agreed.", c.version(1)),
        row("08:20", "versions", "removed", "alice removed the plan Old pilot.", None),
    )


def _entries(thread: v.Thread) -> tuple[v.Entry, ...]:
    said = Markup(
        "<p>Two questions before I can sign. Both are on <code>steps/summary.py</code>.</p>"
    )
    return (
        v.Entry(
            "e1",
            "proposed",
            "2026-12-29T09:02:00Z",
            f"{c.LAB} proposed version 2",
            None,
            None,
            None,
            None,
            None,
            (),
            None,
        ),
        v.Entry(
            "e2",
            "signed",
            "2026-12-29T09:05:00Z",
            "alice signed version 2",
            "alice",
            "AL",
            "lab",
            None,
            None,
            (),
            None,
        ),
        v.Entry(
            "e3",
            "review",
            "2026-12-29T09:30:00Z",
            "bob reviewed version 2",
            "bob",
            "BO",
            "auditor",
            c.pill("Changes requested"),
            said,
            (thread,),
            None,
        ),
        v.Entry(
            "e4",
            "replaced",
            "2026-12-29T09:41:00Z",
            "Version 3 replaced version 2",
            None,
            None,
            None,
            None,
            None,
            (),
            c.version(3),
        ),
    )


def kit(
    party: v.Party = "auditor",
    drawn: Literal["sheet", "dialog", "panel"] = "sheet",
    beam: Literal["card", "button"] = "card",
) -> KitPage:
    thread = _thread()
    main = v.Action(
        "link", "Start review", f"{c.PLAN}/versions/2/code", look="main", beam=beam == "button"
    )
    return KitPage(
        frame=c.frame("Kit", crumbs=(v.Link("Design", "/"), v.Link("Kit"))),
        title="Kit",
        lead=(
            "Cold, flat, exact. Flat grounds and hairlines, one blue, a colour for each state, "
            "values in mono. No drawing stands for a version, a run or the box."
        ),
        drawn=drawn,
        beam=beam,
        digest=c.DIGEST[2],
        v1=c.mark(1, "both"),
        v2=c.mark(2, "lab"),
        v3=c.mark(3),
        none=c.NO_SEAL,
        states=(
            Named("None", "two dotted halves", c.mark(2)),
            Named("Lab", "left half solid", c.mark(2, "lab")),
            Named("Auditor", "right half solid", c.mark(2, "auditor")),
            Named("Both", "the ring is whole", c.mark(2, "both")),
            Named("No version", "nothing agreed yet", c.NO_SEAL),
        ),
        digests=(
            Named("Version 1", c.DIGEST[1][7:15], c.mark(1, "both")),
            Named("Version 2", c.DIGEST[2][7:15], c.mark(2, "lab")),
            Named("One byte off", INVENTED[0][-6:], v.Seal(INVENTED[0], "lab")),
            Named("Version 3", c.DIGEST[3][7:15], c.mark(3)),
            Named("All zeros", "00000000", v.Seal(INVENTED[1])),
            Named("Invented", INVENTED[2][:8], v.Seal(INVENTED[2], "auditor")),
            Named("Invented", INVENTED[3][:8], v.Seal(INVENTED[3], "both")),
            Named("Invented", INVENTED[4][:8], v.Seal(INVENTED[4], "lab")),
            Named("Invented", INVENTED[5][:8], v.Seal(INVENTED[5], "both")),
        ),
        faces=(
            Named("Idle", "Still", face=c.face("idle", False)),
            Named(
                "1 Check the signatures",
                "Two halves answer each other",
                face=c.face("verify", False, False),
            ),
            Named("2 Attest the box", "A scan runs down it", face=c.face("attest", False, False)),
            Named(
                "3 Seal and send the data",
                "Sealed records go in",
                face=c.face("data", False, False),
            ),
            Named(
                "4 Run the plan", "A slow wave, then the answer", face=c.face("wait", False, False)
            ),
            Named(
                "5 Verify the report",
                "Cells are compared in pairs",
                face=c.face("software", False, False),
            ),
            Named("Finished", "Solid. One small answer left", face=c.face("done", False)),
            Named("Failed", "Red, broken, still", face=c.face("failed", False)),
        ),
        hollow=(
            Named("Idle", "No box connected", face=c.face("idle", True)),
            Named("Under way", "Shown, not done", face=c.face("data", True, False)),
            Named("Under way", "Stage 4", face=c.face("wait", True, False)),
            Named("Finished", "Sample values", face=c.face("done", True)),
        ),
        small=(
            Named("Real, finished", "", face=c.face("done", False)),
            Named("Real, under way", "", face=c.face("wait", False, False)),
            Named("Real, failed", "", face=c.face("failed", False)),
            Named("Simulated, finished", "", face=c.face("done", True)),
            Named("Simulated, under way", "", face=c.face("data", True, False)),
        ),
        stages=(_stage(False), _stage(True)),
        pills=(
            c.pill("Agreed"),
            c.pill("Needs you"),
            c.pill("Proposed"),
            c.pill("Replaced"),
            c.pill("Failed"),
            c.pill("Simulated"),
            c.pill("Running"),
        ),
        chips=("New", "Changed", "Removed", "meaning changed", "Same"),
        actions=(
            _post("Check for new commits", f"{c.PLAN}/check", busy="Checking"),
            _post("Withdraw request", f"{c.PLAN}/versions/2/requests/1/withdraw", "quiet"),
            _post("Remove plan", f"{c.PLAN}/remove", "danger"),
            c.NEW_RUN,
            v.Action("dialog", "Sign version 2", "?dialog=kit-sign", dialog="kit-sign"),
            v.Action("dialog", "Forget this key", "?dialog=forget", look="danger", dialog="forget"),
            replace(c.COPY_LINK, note=None),
            v.Action("copy", "Copy digest", c.DIGEST[2]),
            c.download_plan(2),
            v.Action("print", "Print or save as PDF"),
        ),
        main=main,
        off=_post("Start run", f"{c.PLAN}/runs/new", "main", off="Choose a period first."),
        objs=(
            c.version(2, "lab"),
            c.version(2, "lab", tab="code"),
            c.run(3, "done", simulated=False),
            c.run(4, "data"),
            c.PLAN_OBJ,
            c.COMMIT_OBJ,
            c.SETTINGS_OBJ,
            replace(c.PLAN_OBJ, text="Old pilot", href=None, seal=None),
        ),
        help=v.HelpLink("What is a seal?", "seal"),
        out=c.in_code(2, "steps/summary.py", 8),
        check=c.check_line(),
        checked=c.check_line(answer=c.NO_NEWS),
        crumbs=c.crumbs("Version 2", tab="versions"),
        tabs=(
            v.Tab("summary", "Summary", f"{c.PLAN}/versions/2", True),
            v.Tab("code", "Code", f"{c.PLAN}/versions/2/code", False),
            v.Tab("discussion", "Discussion, 2 open", f"{c.PLAN}/versions/2/discussion", False),
        ),
        filters=(
            v.FilterChoice("All", "/activity", True),
            v.FilterChoice("Versions", "/activity?kind=versions", False),
            v.FilterChoice("Reviews", "/activity?kind=reviews", False),
            v.FilterChoice("Signatures", "/activity?kind=signatures", False),
            v.FilterChoice("Runs", "/activity?kind=runs", False),
        ),
        bases=(
            v.FilterChoice("Version 1, agreed", "?base=1", True),
            v.FilterChoice("Version 2", "?base=2", False),
        ),
        rows=(
            (
                f"{c.PLAN}/versions/2",
                "Version 2",
                f"Signed by {c.LAB}",
                c.mark(2, "lab"),
                c.pill("Needs you"),
            ),
            (
                f"{c.PLAN}/versions/1",
                "Version 1",
                "Agreed on 29 Dec 2026",
                c.mark(1, "both"),
                c.pill("Agreed"),
            ),
        ),
        runs=(
            (c.run(2), "December 2026, version 1", c.pill("Simulated")),
            (c.run(1), "November 2026, version 1", c.pill("Simulated")),
        ),
        run_rows=(
            c.run_row(4, c.NOV, "running", sentence=c.STAGE_3),
            c.run_row(3),
            c.REAL_FAILED,
        ),
        run_stages=_run_stages(),
        output=_output(),
        confirm=v.ConfirmDialog(
            "forget",
            "Forget this key?",
            "This browser will no longer sign for alice. Signatures already made stay valid.",
            _post("Forget this key", "/settings/forget", "danger"),
            drawn == "dialog",
        ),
        periods=_periods(),
        month=c.DEC_MONTH,
        figures=c.figures("28", "0.071"),
        facts=(
            v.Fact("Model", ("gpt-oss-safeguard-120b",), code=True, note="temperature 0"),
            v.Fact("Labels", ("work", "not_work"), code=True),
            v.Fact("Reads", ("The first 12 requests of a session",)),
        ),
        fields=tuple(v.ExitField(x.name, x.type, x.name == "unsure") for x in c.values_of(2)),
        quote=c.SUBJECT[2],
        excerpt=c.excerpt(2, "steps/summary.py", "LIMIT = 0.10"),
        changed=c.changed(1, 2, "plan.yaml", "threshold: 0.8"),
        file=c.changed_file(
            1, 2, "steps/summary.py", {8: (thread,)}, {10: (_pending(),)}, comment=True
        ),
        whole=replace(c.built_file(2), open=True),
        thread=thread,
        pending=_pending(),
        events=_events(),
        entries=_entries(replace(thread, id="t8")),
        empty=v.Empty("No runs yet.", replace(c.NEW_RUN, look="plain"), f"{c.SHORT}, version 1"),
        nothing=v.Empty("Nothing needs you."),
        words=(
            "The model gives each session a label and a confidence. "
            "Below 0.8 the session counts as unsure.",
            "A picture of the plan's exact bytes. "
            "If your seal matches theirs, you are both reading the same plan.",
            "It does not say the plan is good. It does not say anyone checked it.",
            "northwind/subscription-use",
            "Two questions before I can sign.",
            "The address must start with https:// or git@. Nothing was connected.",
        ),
        icons=ICONS,
    )


def hostile() -> KitPage:
    """Every text a stranger can write, as markup, far too long, turned, or empty."""
    base = kit()
    bad = Markup("<p>{}</p>").format(c.HOSTILE)
    comment = v.Comment(c.HOSTILE, "<i", c.LONG, "lab", AT, bad)
    thread = replace(base.thread, place=c.HOSTILE, comments=(comment,))
    return replace(
        base,
        frame=c.HOSTILE_FRAME,
        title=c.LONG,
        lead=c.HOSTILE,
        pills=tuple(replace(p, text=c.HOSTILE) for p in base.pills),
        chips=(c.HOSTILE, c.LONG, ""),
        actions=tuple(
            replace(a, text=c.HOSTILE, href=c.HOSTILE if a.kind == "copy" else a.href)
            for a in base.actions
        ),
        main=replace(base.main, text=c.TURNED),
        off=replace(base.off, text=c.HOSTILE, off=c.HOSTILE),
        objs=tuple(replace(o, text=c.HOSTILE) for o in base.objs),
        help=v.HelpLink(c.HOSTILE, "seal"),
        out=v.Link(c.HOSTILE, base.out.href),
        check=replace(base.check, text=c.HOSTILE),
        checked=replace(
            base.checked, answer=c.error(c.HOSTILE, replace(c.COMMIT_OBJ, text=c.LONG))
        ),
        crumbs=c.HOSTILE_FRAME.crumbs,
        tabs=tuple(replace(t, text=c.HOSTILE) for t in base.tabs),
        filters=tuple(replace(f, text=c.HOSTILE) for f in base.filters),
        bases=tuple(replace(f, text=c.LONG) for f in base.bases),
        rows=tuple(
            (href, c.HOSTILE, c.LONG, seal, replace(pill, text=c.TURNED))
            for href, _, _, seal, pill in base.rows
        ),
        runs=tuple((replace(o, text=c.HOSTILE), c.LONG, p) for o, _, p in base.runs),
        run_rows=(c.HOSTILE_ROW,),
        run_stages=replace(
            base.run_stages,
            stages=tuple(
                replace(s, title=c.HOSTILE, word=c.TURNED, recorded=(c.LONG,))
                for s in base.run_stages.stages
            ),
        ),
        output=replace(
            base.output,
            figures=tuple(
                replace(f, text=c.HOSTILE, meaning=c.LONG, name=c.HOSTILE, released_as=c.TURNED)
                for f in base.output.figures
            ),
            line=c.HOSTILE,
        ),
        confirm=replace(base.confirm, title=c.HOSTILE, text=c.LONG),
        periods=tuple(replace(p, month=c.HOSTILE, year=c.TURNED) for p in base.periods),
        figures=tuple(
            replace(f, text=c.HOSTILE, meaning=c.LONG, name=c.HOSTILE, released_as=c.TURNED)
            for f in base.figures
        ),
        facts=(
            v.Fact(c.HOSTILE, (c.HOSTILE, c.LONG), code=True, note=c.HOSTILE),
            v.Fact(c.LONG, ("",)),
        ),
        fields=(v.ExitField(c.HOSTILE, c.HOSTILE, True), v.ExitField(c.LONG, "")),
        quote=c.HOSTILE,
        excerpt=c.HOSTILE_EXCERPT,
        file=replace(base.file, path=c.HOSTILE, note=c.LONG, text=c.HOSTILE),
        thread=thread,
        pending=replace(base.pending, body=bad, text=c.HOSTILE),
        events=tuple(replace(e, text=c.HOSTILE, plan=c.LONG, time=c.TURNED) for e in base.events),
        entries=tuple(
            replace(
                e,
                text=c.HOSTILE,
                who=c.HOSTILE if e.who else None,
                body=bad if e.body else None,
                threads=(),
            )
            for e in base.entries
        ),
        empty=v.Empty(c.HOSTILE, replace(c.NEW_RUN, text=c.HOSTILE), c.LONG),
        nothing=v.Empty(""),
        stages=tuple(
            replace(
                s,
                title=c.HOSTILE,
                lead=c.LONG,
                eyebrow=c.HOSTILE,
                goes_in=v.FlowSide(c.HOSTILE, c.LONG, c.HOSTILE, s.goes_in.real),
                comes_out=v.FlowSide(c.TURNED, c.HOSTILE, "", False),
            )
            for s in base.stages
        ),  # type: ignore[arg-type]
        words=(c.HOSTILE, c.LONG, c.TURNED, c.HOSTILE, c.HOSTILE, c.HOSTILE),
    )


SAID = c.ok("Version 2 was built from commit e91b0c4.", c.version(2, "lab"))
REFUSED = c.error("The address must start with https:// or git@. Nothing was connected.")

add(
    "kit-a",
    "_kit.html",
    c.shell("auditor", "", needs=2, running=1),
    kit(),
    "Every component, in the auditor's shell on a demo server: two things need them, one run"
    " is in progress, no box. The beam is on a card.",
    SAID,
)
add(
    "kit-l",
    "_kit.html",
    c.shell("lab", "plans", box=True),
    kit("lab", beam="button"),
    "The same in the lab's shell, on a server with an attested box. The beam is on the main"
    " button. The last action was refused.",
    REFUSED,
)
add(
    "kit-dialog-a",
    "_kit.html",
    c.shell("auditor", "settings"),
    kit(drawn="dialog"),
    "A dialog drawn open by the server (?dialog=forget).",
)
add(
    "kit-panel-a",
    "_kit.html",
    c.shell("auditor", "plans"),
    kit(drawn="panel"),
    "The side panel drawn by the server, as a reader without a script gets it.",
)
add(
    "kit-bare",
    "_kit.html",
    None,
    kit(),
    "The same components on a page without the shell (bare.html).",
)
add(
    "kit-hostile",
    "_kit.html",
    c.HOSTILE_SHELL,
    hostile(),
    "Markup, a 400 character title, a turning character and empty texts in every component.",
    c.error(c.HOSTILE, replace(c.COMMIT_OBJ, text=c.HOSTILE)),
)
