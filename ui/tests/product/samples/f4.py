"""New run, and a run in all its states. Lane R (third round: one page a run, the data source
chosen with the period)."""

from __future__ import annotations

from dataclasses import replace

from samples import add
from samples import common as c
from server.product import drawing
from server.product import views as v

L, A = c.shell("lab", "plans"), c.shell("auditor", "plans")
RUNNING = c.shell("auditor", "plans", running=1)
BOX_L, BOX_A = c.shell("lab", "plans", box=True), c.shell("auditor", "plans", box=True)
NEW_RUN = f"{c.PLAN}/runs/new"


def bars(counts: tuple[int | None, ...], label: str) -> v.MonthDrawing:
    """A month as a card of New run draws it: small bars."""
    drawn, most = drawing.bars(counts, label)
    return v.MonthDrawing(drawn, drawing.bars_caption(most))


# ---------------------------------------------------------------- New run

START = v.Action(
    "post",
    "Start simulated run",
    NEW_RUN,
    look="main",
    busy="Starting",
    replace=True,
    off="Choose a month first.",
)
READY = replace(START, off=None)
DEC = v.PeriodCard(
    id="2026-12",
    year="2026",
    month="December",
    text=c.DEC,
    pill=c.pill("Not over yet"),
    sessions=28,
    records=1198,
    days=bars((*c.DEC_DAYS, None, None, None, None), f"{c.DEC}: 28 sessions"),
    chosen=False,
    details=("The plan reads 415 of the 1,198 records: requests only.",),
    covered=None,
)
NOV = v.PeriodCard(
    id="2026-11",
    year="2026",
    month="November",
    text=c.NOV,
    pill=None,
    sessions=31,
    records=713,
    days=bars((*(None,) * 8, *c.NOV_DAYS), f"{c.NOV}: 31 sessions"),
    chosen=False,
    details=("The plan reads 252 of the 713 records: requests only.",),
    covered=v.CoveredBy("Run 2 already covered this month.", c.run(2)),
)
PROD = v.SourceOption(
    "prod",
    "Prod Agent Logs",
    "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026",
    True,
    f"{NEW_RUN}?source=prod",
)
PLANT = v.SourceOption(
    "plant",
    "Plant Agent Logs",
    "13 sessions, 828 records, 1 to 22 Dec 2026",
    False,
    f"{NEW_RUN}?source=plant",
)
SIMULATED_KIND = (
    "No box is connected. Nothing is encrypted or sent. The values are sample values written by"
    f" {c.LAB}, not measured."
)
REAL_KIND = (
    f"{c.LAB}' logger encrypts these records for the box. The box runs version 1 and signs a"
    f" report with 3 values. {c.AUDITOR} never receives the data."
)
NEW = v.NewRunPage(
    frame=c.frame("New run", c.SHORT, crumbs=c.crumbs("New run", tab="runs")),
    plan=c.PLAN_OBJ,
    blocked=None,
    blocked_obj=None,
    version=c.version(1),
    tag=(1, c.DIGEST[1]),
    agreed="Agreed on 29 Dec 2026.",
    proposed=None,
    sources=(PROD,),
    source="prod",
    periods=(DEC, NOV),
    period_help=v.HelpLink("Period", "data"),
    fields=tuple(v.ExitField(x.name, x.type) for x in c.values_of(1)),
    simulated=True,
    kind_text=SIMULATED_KIND,
    kind_help=v.HelpLink("Simulated", "demo"),
    start=START,
    start_names=None,
    cancel=v.Action("link", "Cancel", f"{c.PLAN}/runs", look="quiet"),
    error=None,
)


def new(name: str, shell: v.Shell, state: str, **more) -> None:
    add(name, "new_run.html", shell, replace(NEW, **more), state)


def blocked(name: str, shell: v.Shell, state: str, sentence: str, **more) -> None:
    """A run that cannot start: the sentence stands in the place of the months."""
    more = {"blocked": sentence, "periods": (), "fields": ()} | more
    new(name, shell, state, start=replace(START, off=sentence), **more)


CHOSEN = replace(DEC, chosen=True)
COVERED = (DEC, replace(NOV, chosen=True))
BOX = {
    "simulated": False,
    "kind_text": REAL_KIND,
    "kind_help": None,
    "start_names": "Start run over ",
}
new("new-run-demo-l", L, "Lab. A demo server, one data source, no month chosen.")
new("new-run-demo-a", A, "Auditor. A demo server, one data source, no month chosen.")
new(
    "new-run-chosen-a",
    A,
    "Auditor. December is chosen. It is not over.",
    periods=(CHOSEN, NOV),
    start=READY,
)
new(
    "new-run-covered-l",
    L,
    "Lab. A month that a run covered already is chosen.",
    periods=COVERED,
    start=READY,
)
new(
    "new-run-box-l",
    BOX_L,
    "Lab. A server with a box: a real run.",
    periods=(CHOSEN, replace(NOV, covered=None)),
    start=replace(READY, text="Start run over December 2026"),
    **BOX,
)
new(
    "new-run-newer-a",
    A,
    "Auditor. A newer version is proposed and does not run yet.",
    proposed="Version 2 is proposed and does not run yet.",
)
new(
    "new-run-refused-a",
    BOX_A,
    "Auditor. The box could not be reached.",
    periods=(CHOSEN, NOV),
    start=READY,
    error="The run could not start: this server cannot reach a box. Nothing was sent.",
)
new(
    "new-run-choose-l",
    L,
    "Lab. Two data sources: prod is chosen, as in the plan's last run.",
    sources=(PROD, PLANT),
    periods=(CHOSEN, NOV),
    start=READY,
)
new(
    "new-run-choose-a",
    A,
    "Auditor. Two data sources: plant was chosen, it holds one month.",
    sources=(replace(PROD, chosen=False), replace(PLANT, chosen=True)),
    source="plant",
    periods=(
        replace(
            DEC,
            sessions=13,
            records=828,
            days=bars((*(None,) * 7, 1, 0, 2, 1, 0, 0, 3, 1, 1, 0, 2, 0, 0, 1, 1), "13 sessions"),
            details=("The plan reads 301 of the 828 records: requests only.",),
        ),
    ),
)
blocked(
    "new-run-not-agreed-a",
    A,
    "Auditor. No version is agreed.",
    "Runs start once both organisations have signed a version. Version 2 has 1 of 2 signatures.",
    blocked_obj=c.version(2, "lab"),
    version=None,
    tag=None,
    agreed="",
    sources=(),
    source="",
)
blocked(
    "new-run-signature-l",
    L,
    "Lab. Its signature no longer verifies.",
    f"Version 1 cannot run. {c.LAB}' signature no longer verifies with this server's root keys.",
    blocked_obj=c.version(1, "auditor"),
    version=c.version(1, "auditor"),
)
blocked(
    "new-run-damaged-a",
    A,
    "Auditor. The stored version is damaged.",
    "Version 1 does not match its plan digest. It cannot be signed or run.",
)
blocked(
    "new-run-empty-l",
    L,
    "Lab. The one data source is empty.",
    "prod holds no records. There is nothing to run on.",
)
blocked(
    "new-run-outside-a",
    A,
    "Auditor. Two sources, and the chosen one holds nothing of the plan's own period.",
    "The plan names its own period and senders. plant holds no records of them.",
    sources=(replace(PROD, chosen=False), replace(PLANT, chosen=True)),
    source="plant",
    fields=NEW.fields,
)
blocked(
    "new-run-unknown-l",
    L,
    "Lab. The counts are not known yet.",
    "Counts are not known yet. Try again in a few minutes.",
)
blocked(
    "new-run-no-source-l",
    L,
    "Lab. The server holds no data source.",
    "This server holds no data that can be run.",
    sources=(),
    source="",
)
new(
    "new-run-hostile",
    c.HOSTILE_SHELL,
    "Markup in every text.",
    frame=c.HOSTILE_FRAME,
    plan=v.Obj("plan", c.HOSTILE, c.PLAN, seal=c.NO_SEAL),
    version=v.Obj("version", c.HOSTILE, c.PLAN, seal=c.NO_SEAL),
    tag=(1, c.HOSTILE),
    agreed=c.LONG,
    proposed=c.HOSTILE,
    sources=(
        v.SourceOption(c.HOSTILE, c.HOSTILE, c.LONG, True, NEW_RUN),
        v.SourceOption(c.TURNED, c.LONG, c.HOSTILE, False, NEW_RUN),
    ),
    source=c.HOSTILE,
    periods=(
        replace(
            CHOSEN,
            month=c.HOSTILE,
            text=c.HOSTILE,
            pill=v.Pill(c.HOSTILE, "quiet"),
            days=bars((0, 9, None), c.HOSTILE),
            details=(c.HOSTILE, c.LONG),
            covered=v.CoveredBy(c.HOSTILE, v.Obj("run", c.TURNED, None)),
        ),
    ),
    period_help=v.HelpLink(c.HOSTILE, "data"),
    fields=(v.ExitField(c.HOSTILE, c.TURNED),),
    kind_text=c.LONG,
    start=replace(READY, text=c.HOSTILE),
    error=c.HOSTILE,
)
new(
    "new-run-blocked-hostile",
    c.HOSTILE_SHELL,
    "Markup in every text, in a run that cannot start.",
    frame=c.HOSTILE_FRAME,
    blocked=c.HOSTILE,
    blocked_obj=v.Obj("version", c.HOSTILE, None, seal=c.NO_SEAL),
    agreed=c.HOSTILE,
    periods=(),
)

# ---------------------------------------------------------------- the band of a run

DOWNLOAD = v.Action("download", "Download report", f"{c.PLAN}/runs/3/report.json")
PRINT = v.Action("print", "Print", look="quiet")
AGAIN = v.Action(
    "link", "New run on the same period", f"{NEW_RUN}?source=prod&period=2026-12", look="main"
)
COMPLETED, FAILED_PILL = v.Pill("Done", "ok"), v.Pill("Failed", "bad")
RUNNING_PILL, INTERRUPTED = v.Pill("Running", "now"), v.Pill("Interrupted", "bad")
SIM_PILL = v.Pill("Simulated", "sim")
SIMULATED = "Simulated. No box is contacted. The signature check and the counts are real."
WROTE = (
    f"Simulated. No box was contacted. {c.LAB} wrote these values in advance: the plan did not"
    " run. They are not measured from the data."
)
MADE_UP = (
    "Simulated. No box was contacted. This server made up these values. They may contradict each"
    " other."
)


def facts(n: int, took: str, over: bool = False) -> tuple[v.Fact, ...]:
    return (
        v.Fact("Data source", ("prod",), code=True, note="assistant-prod in the plan"),
        v.Fact("Period", (c.DEC,), note="" if over else "Not over yet"),
        v.Fact("Sessions", ("28",)),
        v.Fact("Records", ("1,198",), note="415 read by the plan"),
        v.Fact("Started by", (f"bob, {c.AUDITOR}",), note=f"29 Dec 2026, {c.RAN[n][11:16]} UTC"),
        v.Fact("Duration", (took,)),
    )


def head(n: int, state: v.Pill, status: str, simulated: str | None, took: str = "", **more):
    made = v.RunHead(
        title=f"Run {n}",
        plan=c.PLAN_OBJ,
        question=c.QUESTION,
        state=state,
        pills=(SIM_PILL,) if simulated else (),
        version=c.version(1),
        tag=(1, c.DIGEST[1]),
        facts=facts(n, took),
        status=status,
        simulated=simulated,
        simulated_help=v.HelpLink("Simulated", "demo") if simulated else None,
        actions=(),
    )
    return replace(made, **more)


def frame(n: int, live: bool = False, simulated: bool = True) -> v.Frame:
    return c.frame(
        *(["Simulated"] if simulated else []),
        f"Run {n}",
        c.SHORT,
        crumbs=c.crumbs(f"Run {n}", tab="runs"),
        refresh=1 if live else 30,
        reload=2 if live else None,
    )


# ---------------------------------------------------------------- the five stages

WORDS = {
    "done": "Done",
    "running": "Under way",
    "next": "Next",
    "not_done": "Not done",
    "simulated": "Simulated",
    "failed": "Failed",
}
SIM_RECORD = (
    ("Both valid: ME6V, PM5K. Test keys.",),
    (),
    ("1,198 records counted, 415 the plan reads.",),
    ("The 3 values come from demo/results.json.",),
    (),
)
BOX_RECORD = (
    ("Both valid: ME6V, PM5K.",),
    ("Box release 0.0.32, as recorded.",),
    (f"1,198 records encrypted and signed by {c.LAB}' logger.", "Accepted by the box."),
    ("Report received.",),
    ("Signature valid.",),
)
FAILED_RECORD = (
    (f"{c.LAB}' signature is not valid with this server's root keys.",),
    ("The box did not prove which software it runs. Nothing was sent.",),
    ("The box refused the data: a record lies outside the period.",),
    ("The box got no answer from the model.",),
    ("This server could not verify the signature of the box's report.",),
)
BOX_TOOK = ("2 s", "41 s", "1 min 12 s", "11 min 50 s", "3 s")
HELP_STAGES = v.HelpLink("Stages of a run", "run")
LEAVE = "You can leave this page. The run continues on the server."


def stages(*states: str, simulated: bool = True, at: int = 0, live: bool = False) -> v.RunStages:
    """``states``: of stages 1 to 5. ``at``: the one a run in progress is at. ``live``: the run
    is in progress, at a stage or before the first."""
    record = SIM_RECORD if simulated else BOX_RECORD
    out = []
    for i, (text, state) in enumerate(zip(c.STAGES, states, strict=True)):
        ended = state in ("done", "simulated") or simulated and state == "not_done"
        if at == i + 1:
            ended = False  # the run is at it: nothing of it is written down yet
        timed = state in ("done", "failed") or state == "simulated" and ended
        took = ("under 1 s" if simulated else BOX_TOOK[i]) if timed else ""
        out.append(
            v.StageView(
                n=i + 1,
                title=text.title,
                state=state,
                word=WORDS[state],
                took=took,
                recorded=FAILED_RECORD[i] if state == "failed" else record[i] if ended else (),
                current=at == i + 1,
            )
        )
    return v.RunStages(tuple(out), HELP_STAGES, LEAVE if live and not simulated else None)


SIM_ENDED = ("done", "not_done", "not_done", "simulated", "not_done")
ALL_DONE = ("done",) * 5


def running(n: int, simulated: bool = True) -> v.RunStages:
    """A run whose stage ``n`` is under way. 0: it is starting. A simulated run does the first
    stage only, so at another it says "Simulated"."""
    ended, now = SIM_ENDED if simulated else ALL_DONE, max(n, 1)
    states = [ended[i] if i + 1 < now else "next" for i in range(5)]
    states[now - 1] = "next" if not n else "simulated" if simulated and n > 1 else "running"
    return stages(*states, simulated=simulated, at=n, live=True)


# ---------------------------------------------------------------- the record

SIGNED = (
    f"alice signed for {c.LAB} on 28 Dec 2026, 16:40 UTC, with key ME6V.",
    f"bob signed for {c.AUDITOR} on 29 Dec 2026, 08:51 UTC, with key PM5K.",
)
DETAILS = (
    v.Fact("Run", ("20261229T101200Z-a1b2c3",), code=True),
    v.Fact("Commit", (c.SHA[1],), code=True),
    v.Fact(
        "Period",
        ("1 Dec 2026, 00:00 UTC, to 1 Jan 2027, 00:00 UTC",),
        note="The period was not over: later records are not in this run.",
    ),
    v.Fact("Signed by", SIGNED, note="test keys"),
    v.Fact("Started", ("29 Dec 2026, 10:12 UTC",)),
    v.Fact("Ended", ("29 Dec 2026, 10:12 UTC",)),
)
BOX_DETAILS = (
    *DETAILS[:3],
    v.Fact("Signed by", SIGNED),
    v.Fact("Started", ("29 Dec 2026, 10:12 UTC",)),
    v.Fact("Ended", ("29 Dec 2026, 10:26 UTC",)),
    v.Fact("Image", ("sha256:" + "4f2a9c1e" * 8,), code=True),
    v.Fact("Report key", ("B" * 43 + "=",), code=True),
    v.Fact("Fingerprint of the records", ("sha256:" + "7d10c5b2" * 8,), code=True),
)
ABOUT = (
    "Snoopy runs an audit plan that two organisations signed. Only the values the plan names come"
    " out."
)


def page(
    n: int,
    top: v.RunHead,
    five: v.RunStages,
    output: v.RunOutput | None = None,
    failed: v.RunFailed | None = None,
    live: bool = False,
    simulated: bool = True,
) -> v.RunPage:
    return v.RunPage(
        frame=frame(n, live, simulated),
        head=top,
        live=live,
        output=output,
        failed=failed,
        stages=five,
        details=(DETAILS if simulated else BOX_DETAILS)[: 5 if live else None],
        digest=c.DIGEST[1],
        copy_digest=v.Action("copy", "Copy", c.DIGEST[1]),
        about=ABOUT,
    )


# ---------------------------------------------------------------- in progress


def live(name: str, shell: v.Shell, n: int, state: str, simulated: bool = True) -> None:
    said = f"Stage {n} of 5. {c.STAGES[n - 1].title}." if n else "Starting."
    top = head(4, RUNNING_PILL, said, SIMULATED if simulated else None)
    found = page(4, top, running(n, simulated), live=True, simulated=simulated)
    add(name, "run.html", shell, found, state)


live("run-starting-a", RUNNING, 0, "Auditor. The run is starting.")
for i, party in enumerate(("l", "a", "l", "a", "a"), 1):
    live(
        f"run-stage-{i}-{party}",
        c.shell("lab" if party == "l" else "auditor", "plans", running=1),
        i,
        f"{'Lab' if party == 'l' else 'Auditor'}. A simulated run at stage {i} of 5.",
    )
live(
    "run-real-starting-l",
    c.shell("lab", "plans", running=1, box=True),
    0,
    "Lab. A real run is starting.",
    simulated=False,
)
live(
    "run-real-stage-3-l",
    c.shell("lab", "plans", running=1, box=True),
    3,
    "Lab. A real run: the data is being sent.",
    simulated=False,
)
live(
    "run-real-stage-4-a",
    c.shell("auditor", "plans", running=1, box=True),
    4,
    "Auditor. A real run: the box runs the plan.",
    simulated=False,
)

# ---------------------------------------------------------------- finished

VALUES = (
    c.figure("sessions", "28"),
    c.figure("not_work_share", "0.071"),
    c.figure("over_threshold", "No", released_as="released as false"),
)
OUTPUT = v.RunOutput(
    figures=VALUES,
    line="A real run releases these 3 values and nothing else.",
    released=False,
    sample="Sample values",
    verified=None,
    alert=None,
    help=v.HelpLink("Output of a run", "run-output"),
    limits=v.HelpLink("Limits", "limits"),
)
VERIFIED = "29 Dec 2026, 10:26 UTC"
REAL = replace(
    OUTPUT,
    line="These 3 values are everything that left the box.",
    released=True,
    sample=None,
    verified=f"Signature verified by this server on {VERIFIED}.",
)


def done(n: int, simulated: str | None = WROTE) -> v.RunHead:
    took = "under 1 s" if simulated else "14 min 8 s"
    status = f"Simulated run finished in {took}." if simulated else f"Finished in {took}."
    actions = (replace(DOWNLOAD, href=f"{c.PLAN}/runs/{n}/report.json"), PRINT)
    return head(n, COMPLETED, status, simulated, took, actions=actions)


def result(
    name: str, shell: v.Shell, n: int, found: v.RunOutput, state: str, said: str | None = WROTE
) -> None:
    simulated = found.sample is not None
    five = stages(*(SIM_ENDED if simulated else ALL_DONE), simulated=simulated)
    made = page(n, done(n, said if simulated else None), five, found, simulated=simulated)
    add(name, "run.html", shell, made, state)


result("result-demo-a", A, 3, OUTPUT, "Auditor. Simulated, with values the lab wrote.")
result(
    "result-demo-generated-l",
    L,
    3,
    OUTPUT,
    "Lab. Simulated, with values this server made up.",
    MADE_UP,
)
result("result-real-l", BOX_L, 5, REAL, "Lab. A real run, verified.")
result("result-real-a", BOX_A, 5, REAL, "Auditor. A real run, verified.")
result(
    "result-unverified-a",
    BOX_A,
    5,
    replace(
        REAL,
        line="The report holds these 3 values.",
        released=False,
        verified=None,
        alert="Verification failed. Do not rely on the values below.",
    ),
    "Auditor. A later check of the report failed.",
)


def named(name: str, type_: str, text: str, meaning: str = "") -> v.Figure:
    return v.Figure(name, type_, meaning or name, bool(meaning), text)


result(
    "result-many-values-a",
    A,
    3,
    replace(
        OUTPUT,
        figures=(
            named("record_count", "integer", "1,204"),
            named("session_count", "integer", "31", "Sessions with at least one such call"),
            named("agent_count", "integer", "7"),
            named("kind_counts", "object", '{"request": 310, "tool_call": 894}'),
            named("failed_share", "number", "0.118", "Share of calls that failed, 0 to 1"),
            replace(
                named("over_threshold", "boolean", "Yes", "The share is above 0.10"),
                released_as="released as true",
            ),
            named("agent_ids", "list", ", ".join(f"agent-{i:02}" for i in range(1, 25))),
            named("first_ts", "string", "2026-12-01T00:04:11Z"),
            named("content_bytes", "integer", "48,120,337"),
        ),
        line="A real run releases these 9 values and nothing else.",
    ),
    "Auditor. Nine values, one of them a long list. An invented plan.",
)
result(
    "result-one-value-l",
    L,
    3,
    replace(
        OUTPUT,
        figures=VALUES[1:2],
        line="A real run releases this 1 value and nothing else.",
    ),
    "Lab. One value.",
)

# ---------------------------------------------------------------- failed or interrupted

FAILED = v.RunFailed(
    title="No result. Run 1 stopped at stage 1 of 5.",
    happened=f"{c.LAB}' signature on version 1 is not valid with this server's root keys.",
    code="signature",
    came_out="No report.",
    to_do="Sign the version again, or check the server's keys.",
    unverified=None,
    figures=(),
)


def failed(
    name: str,
    shell: v.Shell,
    n: int,
    stage: int,
    found: v.RunFailed,
    state: str,
    simulated: bool = False,
    pill: v.Pill = FAILED_PILL,
) -> None:
    said = "Interrupted" if pill is INTERRUPTED else "Stopped"
    line = "Simulated. No box is contacted. The counts are real." if simulated else None
    top = head(n, pill, f"{said} at stage {stage} of 5.", line, "12 s", actions=(AGAIN,))
    states = ["done"] * (stage - 1) + ["failed"] + ["not_done"] * (5 - stage)
    if pill is INTERRUPTED:
        states[stage - 1] = "not_done"
    five = stages(*states, simulated=simulated)
    made = page(n, top, five, failed=found, simulated=simulated)
    add(name, "run.html", shell, made, state)


failed(
    "run-failed-l",
    L,
    1,
    1,
    FAILED,
    "Lab. A simulated run stopped: a signature is not valid.",
    simulated=True,
)
REFUSED = replace(
    FAILED,
    title="No result. Run 1 stopped at stage 3 of 5.",
    happened="The box refused the data: a record lies outside the period.",
    code="scope_mismatch",
    to_do="Nothing in the plan needs to change. Run again.",
)
failed("run-failed-real-a", BOX_A, 1, 3, REFUSED, "Auditor. The box refused the data.")
failed(
    "run-failed-report-a",
    BOX_A,
    5,
    5,
    replace(
        FAILED,
        title="No result. Run 5 stopped at stage 5 of 5.",
        happened="This server could not verify the signature of the box's report.",
        code="report_signature",
        came_out="The box's report. Do not rely on its values.",
        to_do="Do not use these values. Tell the Snoopy team.",
        unverified=(
            "This server could not verify the report's signature. Do not rely on these values."
        ),
        figures=VALUES,
    ),
    "Auditor. A report came out and could not be verified.",
)
failed(
    "run-interrupted-l",
    BOX_L,
    3,
    4,
    replace(
        FAILED,
        title="No result. Run 3 was interrupted at stage 4 of 5.",
        happened="The server restarted while this run was in progress. It was not resumed.",
        code=None,
        to_do="Run again.",
    ),
    "Lab. The server restarted during the run.",
    pill=INTERRUPTED,
)

# ---------------------------------------------------------------- hostile

BAD_FIGURES = c.HOSTILE_ROW.figures
BAD_HEAD = replace(
    done(3),
    title=c.HOSTILE,
    plan=v.Obj("plan", c.HOSTILE, None, seal=c.NO_SEAL),
    question=c.LONG,
    state=v.Pill(c.HOSTILE, "ok"),
    pills=(v.Pill(c.HOSTILE, "sim"),),
    version=v.Obj("version", c.HOSTILE, None, seal=c.NO_SEAL),
    tag=(3, c.HOSTILE),
    facts=(v.Fact(c.HOSTILE, (c.HOSTILE, c.TURNED), True, c.LONG), v.Fact(c.LONG, (c.LONG,))),
    status=c.HOSTILE,
    simulated=c.HOSTILE,
)
BAD_STAGES = v.RunStages(
    (
        v.StageView(1, c.HOSTILE, "failed", c.HOSTILE, c.HOSTILE, (c.HOSTILE, c.LONG), True),
        v.StageView(2, c.LONG, "simulated", c.TURNED, "", (), False),
    ),
    v.HelpLink(c.HOSTILE, "run"),
    c.HOSTILE,
)
BAD_PAGE = v.RunPage(
    frame=c.HOSTILE_FRAME,
    head=BAD_HEAD,
    live=False,
    output=replace(
        OUTPUT,
        figures=BAD_FIGURES,
        line=c.HOSTILE,
        sample=c.HOSTILE,
        verified=c.HOSTILE,
        alert=c.HOSTILE,
        help=v.HelpLink(c.HOSTILE, "run-output"),
        limits=v.HelpLink(c.HOSTILE, "limits"),
    ),
    failed=None,
    stages=BAD_STAGES,
    details=(v.Fact(c.HOSTILE, (c.LONG, c.HOSTILE), True, c.HOSTILE),),
    digest=c.HOSTILE,
    copy_digest=v.Action("copy", c.HOSTILE, c.HOSTILE),
    about=c.HOSTILE,
)
add(
    "run-hostile",
    "run.html",
    c.HOSTILE_SHELL,
    BAD_PAGE,
    "Markup, a long title and turned text in every field. A result.",
)
add(
    "run-failed-hostile",
    "run.html",
    c.HOSTILE_SHELL,
    replace(
        BAD_PAGE,
        head=replace(BAD_HEAD, actions=(AGAIN,)),
        output=None,
        failed=v.RunFailed(
            c.HOSTILE, c.LONG, c.HOSTILE, c.HOSTILE, c.HOSTILE, c.HOSTILE, BAD_FIGURES
        ),
    ),
    "The same, in a run that failed.",
)

# ---------------------------------------------------------------- more states of New run

OCT = v.PeriodCard(
    id="2026-10",
    year="2026",
    month="October",
    text="October 2026",
    pill=None,
    sessions=1,
    records=1,
    days=None,
    chosen=False,
    details=("The plan reads the 1 record: requests only.",),
    covered=None,
)
BUSY = bars((*(None,) * 8, *(n * 3 for n in c.NOV_DAYS)), f"{c.NOV}: 93 sessions")
new(
    "new-run-three-l",
    L,
    "Lab. Three months: a busy one is chosen, and one gives no days.",
    periods=(DEC, replace(NOV, chosen=True, sessions=93, records=2139, days=BUSY), OCT),
    start=READY,
)
new(
    "new-run-generated-a",
    A,
    "Auditor. A demo server where the lab wrote no sample values.",
    periods=(CHOSEN, NOV),
    kind_text="No box is connected. Nothing is encrypted or sent. This server makes up the values.",
    start=READY,
)
new(
    "new-run-box-a",
    BOX_A,
    "Auditor. A server with a box, no month chosen.",
    start=replace(START, text="Start run"),
    **BOX,
)
