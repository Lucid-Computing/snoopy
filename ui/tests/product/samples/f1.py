"""The pages around the plan: sign in, Home, Plans, Connect, Runs, Data, Activity, Settings,
How it works, the help topics, and the plain pages. Lane F1."""

from __future__ import annotations

from dataclasses import replace

from markupsafe import Markup

from samples import add
from samples import common as c
from server.product import drawing, words
from server.product import views as v

L, A = c.shell("lab"), c.shell("auditor")


def at(active: str, party: str = "auditor", **more) -> v.Shell:
    return c.shell(party, active, **more)


# ---------------------------------------------------------------- sign in

LOGIN = v.LoginPage(
    frame=c.frame("Sign in"),
    next="/",
    error=None,
    username="",
    password_form=True,
    provider=None,
    start_href="/login/start?next=/",
    swap=None,
    demo="This server is a demo: test keys, synthetic data, simulated runs.",
)
add("login", "login.html", None, LOGIN, "A demo server. Nobody is signed in.")
add(
    "login-refused",
    "login.html",
    None,
    replace(LOGIN, error="Unknown account or wrong password.", username="bob"),
    "The password was wrong. The username is kept.",
)
add(
    "login-sso",
    "login.html",
    None,
    replace(
        LOGIN,
        password_form=False,
        provider="WorkOS",
        swap=v.Link("Sign in with a password", "/login/local"),
        demo=None,
    ),
    "A server with single sign-on and a box.",
)
add(
    "login-hostile",
    "login.html",
    None,
    replace(
        LOGIN,
        frame=c.HOSTILE_FRAME,
        next=f"/plans?x={c.HOSTILE}",
        error=c.HOSTILE,
        username=c.HOSTILE,
        demo=c.LONG,
        swap=v.Link(c.HOSTILE, "/login"),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Home

PLAN_CARD = v.PlanCard(
    obj=c.PLAN_OBJ,
    title=c.QUESTION,
    seal=c.AGREED_SEAL,
    state="Version 1 agreed",
    failed=None,
    needs=False,
    changed_at="2026-12-29T10:12:00Z",
    steps=5,
    leaves="3 values",
    reads="assistant-prod",
    pills=(v.Pill("v1 agreed", "ok"),),
    n=1,
    digest=c.DIGEST[1].removeprefix("sha256:"),
)
NOT_AGREED = v.Pill("No agreed version", "quiet")
CARD_NEWER = replace(
    PLAN_CARD,
    state="Version 1 agreed. Version 2 proposed.",
    needs=True,
    pills=(v.Pill("v1 agreed", "ok"), v.Pill("v2 proposed", "you")),
)
CARD_NEW = replace(
    PLAN_CARD,
    obj=c.PLAN_OBJ_NEW,
    seal=c.NO_SEAL,
    state="No agreed version yet. Version 1 proposed.",
    needs=True,
    changed_at=c.BUILT[1],
    pills=(NOT_AGREED, v.Pill("v1 proposed", "you")),
)
TOOLS_CARD = v.PlanCard(
    obj=v.Obj("plan", "Tool use review", "/plans/tool-use-review", seal=c.NO_SEAL),
    title="Which tools do the agents call, and how often do they fail?",
    seal=c.NO_SEAL,
    state="No agreed version yet. Version 1 proposed.",
    failed=None,
    needs=False,
    changed_at="2026-12-27T15:30:00Z",
    steps=7,
    leaves="6 values",
    reads="assistant-prod",
    pills=(NOT_AGREED, v.Pill("v1 proposed", "quiet")),
    n=1,
    digest=c.DIGEST[3].removeprefix("sha256:"),
)

# The sessions of each day from 9 Nov to 27 Dec 2026: 31 in November, 28 in December.
PER_DAY = (
    *(2, 1, 0, 3, 1, 2, 0, 0, 2, 1, 3, 1, 2, 0, 0, 1, 2, 4, 1, 2, 0, 0),
    *(2, 1, 3, 0, 1, 0, 0, 2, 1, 2, 0, 3, 0, 0, 1, 2, 1, 3, 0, 0, 0, 2, 1, 0, 1, 2, 0),
)


def _day(i: int, count: int) -> v.DataDay:
    month, number = ("Nov", 9 + i) if i < 22 else ("Dec", i - 21)
    said = f"{number} {month} 2026: {count} session{'' if count == 1 else 's'}"
    return v.DataDay(
        f"2026-{11 if i < 22 else 12}-{number:02}",
        said,
        count,
        round(100 * count / 4),
        month if i in (0, 22) else "",
    )


BLOCK = v.DataBlock(
    id="prod",
    line="59 sessions, 1,911 records, 9 Nov to 27 Dec 2026",
    months=(
        v.DataMonth("Nov", c.NOV, 31, 100, True, True),
        v.DataMonth("Dec", c.DEC, 28, 90, True, False),
    ),
    days=tuple(_day(i, count) for i, count in enumerate(PER_DAY)),
    most=4,
)
BLOCK_NOT_RUN = replace(BLOCK, months=tuple(replace(m, covered=False) for m in BLOCK.months))
NO_DATA = v.Empty("This server holds no data that can be run.")


def event(
    when: str,
    kind: str,
    text: str,
    obj: v.Obj | None,
    group: str = "versions",
    failed: bool = False,
    plan: str = c.SHORT,
) -> v.ActivityRow:
    return v.ActivityRow(when, f"{when[11:16]} UTC", group, kind, text, plan, obj, failed)


V2, V3 = c.version(2), c.version(3)
TODAY = (
    event(
        "2026-12-29T10:12:01Z",
        "finished",
        "Simulated run 3 finished with 3 values.",
        c.run(3),
        "runs",
    ),
    event(
        "2026-12-29T10:12:00Z",
        "started",
        "bob started run 3 over December 2026.",
        c.run(3),
        "runs",
    ),
    event(
        "2026-12-29T09:41:00Z",
        "proposed",
        f"{c.LAB} proposed version 3. It replaces version 2.",
        V3,
    ),
    event(
        "2026-12-29T09:22:00Z",
        "requested",
        "bob requested changes on version 2.",
        V2,
        "reviews",
    ),
    event("2026-12-29T09:02:00Z", "proposed", f"{c.LAB} proposed version 2.", V2),
    event(
        "2026-12-29T08:51:01Z",
        "agreed",
        "Version 1 is agreed. Both organisations signed it.",
        c.version(1),
        "signatures",
    ),
    event(
        "2026-12-29T08:51:00Z",
        "approved",
        f"bob approved and signed version 1 for {c.AUDITOR}.",
        c.version(1),
        "signatures",
    ),
)
NOT_BUILT = event(
    "2026-12-29T09:12:00Z",
    "not_built",
    f"Commit {c.BAD[:7]} did not build.",
    c.COMMIT_OBJ,
    failed=True,
)
YESTERDAY = (
    event(
        "2026-12-28T16:40:00Z",
        "signed",
        f"alice signed version 1 for {c.LAB}.",
        c.version(1),
        "signatures",
    ),
    event(
        "2026-12-28T09:20:00Z",
        "source",
        f"alice chose prod as the data for {c.SHORT}.",
        c.PLAN_OBJ,
    ),
    event("2026-12-28T09:12:03Z", "proposed", f"{c.LAB} proposed version 1.", c.version(1)),
    event("2026-12-28T09:12:00Z", "connected", f"alice connected {c.SHORT}.", c.PLAN_OBJ),
)
NOTHING = v.Empty("Nothing has happened yet.")

STOPS = tuple(
    v.Stop(i, name, line, who)
    for i, (name, line, who) in enumerate(
        (
            ("Connect", "The lab connects a repository.", "Lab"),
            ("Propose", "Each change is a new version.", "Lab"),
            ("Review", "The auditor reads it and comments.", "Auditor"),
            ("Sign", "Both sign. The version is agreed.", "Both"),
            ("Run", "It runs over one month. Both read the result.", "Either"),
        ),
        1,
    )
)
HOME = v.HomePage(
    frame=c.frame("Home"),
    h1="Nothing needs you",
    line=None,
    first=False,
    stops=(),
    connect=None,
    help=None,
    unreadable=None,
    needs=(),
    waiting_title=f"Waiting for {c.LAB}",
    waiting=(),
    plans=(PLAN_CARD,),
    runs=c.RUNS,
    data=(BLOCK,),
    data_empty=None,
    activity=TODAY[:6],
    activity_empty=None,
    days=(v.DayGroup("Today", TODAY[:6]),),
)
FIRST = replace(
    HOME,
    h1="Connect your plan repository",
    line="Snoopy only reads your repository.",
    first=True,
    stops=(replace(STOPS[0], who="You"), *STOPS[1:]),
    connect=c.CONNECT,
    help=v.HelpLink("How Snoopy works", "journey"),
    waiting_title=f"Waiting for {c.AUDITOR}",
    plans=(),
    runs=c.NO_RUNS,
    data=(BLOCK_NOT_RUN,),
    activity=(),
    activity_empty=NOTHING,
    days=(),
)
SIGN_2 = v.NeedCard(
    key="need-subscription-use-sign-2",
    title="Version 2 is yours to sign",
    line=f"{c.AUDITOR} can already read it.",
    quote=None,
    failed=False,
    obj=V2,
    beam=False,
    n=2,
    digest=V2.seal.digest,
)
FAILED_CARD = v.NeedCard(
    key="need-subscription-use-commit",
    title=f"Commit {c.BAD[:7]} did not build",
    line=f"Fix steps/match.py and push. {c.AUDITOR} does not see this.",
    quote=None,
    failed=True,
    obj=c.COMMIT_OBJ,
    beam=True,
)
RUN_CARD = v.NeedCard(
    key="need-tool-use-review-run",
    title="Version 1 is agreed. No run yet.",
    line="Either organisation can start one.",
    quote=None,
    failed=False,
    obj=v.Obj("plan", "Tool use review", "/plans/tool-use-review", seal=c.mark(3, "both")),
    beam=False,
    n=1,
    digest=c.mark(3).digest,
)
READ_2 = v.NeedCard(
    key="need-subscription-use-read-2",
    title=f"{c.LAB} proposes version 2",
    line=f"{c.LAB} has signed.",
    quote=c.SUBJECT[2],
    failed=False,
    obj=c.version(2, "lab"),
    beam=True,
    n=2,
    digest=V2.seal.digest,
)
add("home-first-l", "home.html", at("home", "lab"), FIRST, "Lab. No plan yet.")
add(
    "home-first-a",
    "home.html",
    at("home"),
    replace(
        FIRST,
        h1="Nothing to review yet",
        line=f"A plan appears here when {c.LAB} connects a repository.",
        stops=STOPS,
        connect=None,
        waiting_title=f"Waiting for {c.LAB}",
        data=(),
        data_empty=NO_DATA,
    ),
    "Auditor. No plan yet, and a server that holds no data.",
)
add(
    "home-needs-l",
    "home.html",
    at("home", "lab", needs=3),
    replace(
        HOME,
        h1="3 things need you",
        waiting_title=f"Waiting for {c.AUDITOR}",
        needs=(
            replace(FAILED_CARD, plan=c.SHORT),
            replace(SIGN_2, plan=c.SHORT),
            replace(RUN_CARD, plan="Tool use review"),
        ),
        plans=(
            replace(CARD_NEWER, failed=f"Commit {c.BAD[:7]} did not build"),
            replace(
                TOOLS_CARD,
                obj=replace(TOOLS_CARD.obj, seal=c.mark(3, "both")),
                seal=c.mark(3, "both"),
                state="Version 1 agreed",
                needs=True,
                pills=(v.Pill("v1 agreed", "ok"),),
            ),
        ),
        activity=(TODAY[0], TODAY[1], NOT_BUILT, *TODAY[3:6]),
        days=(v.DayGroup("Today", (TODAY[0], TODAY[1], NOT_BUILT, *TODAY[3:6])),),
    ),
    "Lab. Three cards, the first a commit that did not build.",
)
add(
    "home-needs-a",
    "home.html",
    at("home", needs=1),
    replace(HOME, h1="1 thing needs you", needs=(READ_2,), plans=(CARD_NEWER,)),
    "Auditor. A version to review, signed by the lab.",
)
add(
    "home-reviewing-a",
    "home.html",
    at("home", needs=1),
    replace(
        HOME,
        h1="1 thing needs you",
        needs=(
            replace(
                READ_2,
                key="need-subscription-use-review-2",
                title="Your review of version 2 is not finished",
                line="3 pending comments. Only you see them.",
                quote=None,
                obj=c.version(2, "lab", tab="code"),
            ),
        ),
        plans=(CARD_NEWER,),
    ),
    "Auditor. A review in progress, private to this person.",
)
add(
    "home-nothing-l",
    "home.html",
    at("home", "lab"),
    replace(
        HOME,
        waiting_title=f"Waiting for {c.AUDITOR}",
        waiting=(
            v.WaitRow(
                f"You signed version 2 on 29 Dec 2026. Waiting for {c.AUDITOR} to review.",
                c.version(2, "lab"),
            ),
        ),
        plans=(
            replace(
                CARD_NEWER,
                needs=False,
                pills=(v.Pill("v1 agreed", "ok"), v.Pill("v2 proposed", "quiet")),
            ),
        ),
    ),
    "Lab. Everything waits for the auditor.",
)
add("home-nothing-a", "home.html", at("home"), HOME, "Auditor. Nothing to do. Three runs.")
add(
    "home-running-a",
    "home.html",
    at("home", running=1),
    replace(HOME, runs=v.RunList(c.ALL_SIMULATED, (c.ROW_RUNNING, c.ROW_3, c.ROW_2), None)),
    "Auditor. A simulated run is in progress.",
)
add(
    "home-unreadable-l",
    "home.html",
    at("home", "lab"),
    replace(
        HOME, unreadable="1 plan could not be read from this server's storage. See the server log."
    ),
    "Lab. A stored plan is damaged.",
)
BAD_CARD = v.PlanCard(
    obj=v.Obj("plan", c.HOSTILE, c.PLAN, seal=c.NO_SEAL),
    title=c.LONG,
    seal=c.NO_SEAL,
    state=c.HOSTILE,
    failed=c.HOSTILE,
    needs=True,
    changed_at="2026-12-29T09:41:00Z",
    steps=40,
    leaves=c.HOSTILE,
    reads=c.TURNED,
    pills=(v.Pill(c.HOSTILE, "you"), v.Pill(c.LONG, "quiet")),
    n=40,
    digest="",
)
BAD_EVENT = event(
    "2026-12-29T09:41:00Z", "commented", c.HOSTILE, v.Obj("version", c.LONG, None), "reviews"
)
add(
    "home-hostile",
    "home.html",
    c.HOSTILE_SHELL,
    replace(
        HOME,
        frame=c.HOSTILE_FRAME,
        h1=c.HOSTILE,
        line=c.LONG,
        unreadable=c.HOSTILE,
        needs=(
            v.NeedCard(
                "need-x", c.LONG, c.HOSTILE, c.HOSTILE, False, v.Obj("version", "", "/"), True
            ),
        ),
        waiting_title=c.HOSTILE,
        waiting=(v.WaitRow(c.LONG, v.Obj("version", c.HOSTILE, "/", seal=c.NO_SEAL)),),
        plans=(BAD_CARD,),
        runs=v.RunList(c.HOSTILE, (c.HOSTILE_ROW,), None),
        data=(v.DataBlock(c.HOSTILE, c.LONG, (v.DataMonth("", c.HOSTILE, 1, 100, False, True),)),),
        activity=(replace(BAD_EVENT, plan=c.HOSTILE),),
        days=(v.DayGroup(c.HOSTILE, (replace(BAD_EVENT, plan=c.HOSTILE),)),),
    ),
    "Markup, a long title and turned text in every field.",
)

# ---------------------------------------------------------------- Plans

PLANS = v.PlansPage(c.frame("Plans"), None, None, (CARD_NEWER, TOOLS_CARD), None)
CONNECT_PLAIN = replace(c.CONNECT, look="plain", beam=False)
add(
    "plans-l",
    "plans.html",
    at("plans", "lab"),
    replace(
        PLANS,
        connect=CONNECT_PLAIN,
        cards=(
            replace(CARD_NEWER, failed=f"Commit {c.BAD[:7]} did not build"),
            replace(TOOLS_CARD, needs=True),
        ),
    ),
    "Lab. Two plans, one with a commit that did not build.",
)
add("plans-a", "plans.html", at("plans", needs=1), PLANS, "Auditor. Two plans, one to review.")
add(
    "plans-empty-l",
    "plans.html",
    at("plans", "lab"),
    replace(
        PLANS,
        connect=None,
        cards=(),
        empty=v.Empty(
            "No plan yet. A plan starts as a repository that holds plan.yaml.", c.CONNECT
        ),
    ),
    "Lab. No plan.",
)
add(
    "plans-empty-a",
    "plans.html",
    at("plans"),
    replace(
        PLANS,
        cards=(),
        empty=v.Empty(f"No plan yet. A plan appears here when {c.LAB} connects a repository."),
    ),
    "Auditor. No plan.",
)
add(
    "plans-hostile",
    "plans.html",
    c.HOSTILE_SHELL,
    v.PlansPage(
        c.HOSTILE_FRAME, replace(CONNECT_PLAIN, text=c.HOSTILE), c.HOSTILE, (BAD_CARD,), None
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Connect a repository

SUBMIT = v.Action(
    "post",
    "Connect repository",
    "/connect",
    look="main",
    beam=True,
    busy="Connecting",
    replace=True,
)


def checks(*states: str, reason: str | None = None, obj: v.Obj | None = None, sha: str = ""):
    """The four lines. ``states``: of the lines that have one; the others wait."""
    done = (
        f"Reached {c.SHOWN}",
        f"Found plan.yaml at commit {sha or c.SHA[1]}",
        f"Built plan.json, {c.SIZE[1]}",
        "The box would accept this plan: 5 steps",
    )
    todo = (
        "Reach the repository",
        "Find plan.yaml on main",
        "Build plan.json",
        "Check that the box would accept the plan",
    )
    out = []
    for i in range(4):
        state = states[i] if i < len(states) else "waiting"
        failed = state == "failed"
        out.append(
            v.CheckStep(
                i + 1,
                done[i] if state == "done" else todo[i],
                state,
                reason if failed else None,
                obj if failed else None,
            )
        )
    return tuple(out)


FORM = v.ConnectPage(
    frame=c.frame(
        "Connect a repository",
        crumbs=(v.Link("Plans", "/plans"), v.Link("Connect a repository")),
    ),
    state="form",
    lead=f"Read only. {c.AUDITOR} sees the plan files of each version, nothing else.",
    url="",
    branch="main",
    folder="",
    hint="An https address, as you would clone it.",
    private_help="A private repository needs a read token on the server (AIAB_GIT_TOKEN).",
    auditor=f"Auditor: {c.AUDITOR}",
    submit=SUBMIT,
    cancel=v.Action("link", "Cancel", "/plans", look="quiet"),
    checks=checks(),
    error=None,
    error_field="",
    reasons=(),
)
TYPED = replace(FORM, url=f"https://{c.SHOWN}.git", state="failed")
LAB_PLANS = at("plans", "lab")
add("connect-form", "connect.html", LAB_PLANS, FORM, "Lab. The empty form.")
add(
    "connect-refused",
    "connect.html",
    LAB_PLANS,
    replace(
        TYPED,
        state="form",
        url="git@host:northwind/plan.git",
        error=c.error("Use an https address. Nothing was connected."),
        error_field="url",
    ),
    "Lab. The address was refused before any check.",
)
add(
    "connect-checking",
    "connect.html",
    LAB_PLANS,
    replace(
        TYPED,
        frame=replace(FORM.frame, refresh=1, reload=2),
        state="checking",
        submit=None,
        checks=checks("done", "running"),
    ),
    "Lab. The second of four checks is under way.",
)
add(
    "connect-failed-reach",
    "connect.html",
    LAB_PLANS,
    replace(
        TYPED,
        checks=checks(
            "failed",
            reason="The server did not answer in 20 seconds. Nothing was connected.",
        ),
    ),
    "Lab. The repository could not be reached.",
)
add(
    "connect-failed-build",
    "connect.html",
    LAB_PLANS,
    replace(
        TYPED,
        checks=checks(
            "done",
            "done",
            "failed",
            reason="1 thing to fix in steps/match.py. Nothing was connected.",
            sha=c.BAD[:7],
        ),
        reasons=(c.MATCH_REASON,),
    ),
    "Lab. The plan did not build.",
)
add(
    "connect-taken",
    "connect.html",
    LAB_PLANS,
    replace(
        TYPED,
        checks=checks(
            "done",
            "done",
            "failed",
            reason="A plan with the id subscription-use is already connected. Nothing was"
            " connected.",
            obj=c.PLAN_OBJ,
        ),
    ),
    "Lab. The plan is connected already.",
)
add(
    "connect-hostile",
    "connect.html",
    replace(c.HOSTILE_SHELL, org=c.ORG["lab"]),
    v.ConnectPage(
        frame=c.HOSTILE_FRAME,
        state="failed",
        lead=c.HOSTILE,
        url=c.HOSTILE,
        branch=c.TURNED,
        folder=c.HOSTILE,
        hint=c.HOSTILE,
        private_help=c.LONG,
        auditor=c.HOSTILE,
        submit=SUBMIT,
        cancel=FORM.cancel,
        checks=(
            v.CheckStep(1, c.HOSTILE, "done", None, None),
            v.CheckStep(2, c.LONG, "failed", c.HOSTILE, v.Obj("plan", c.HOSTILE, None)),
            v.CheckStep(3, "", "waiting", None, None),
            v.CheckStep(4, "", "waiting", None, None),
        ),
        error=c.error(c.HOSTILE),
        error_field="folder",
        reasons=(c.HOSTILE_REASON,),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Runs

RUNS = v.RunsPage(c.frame("Runs"), (), c.RUNS)
add("runs-a", "runs.html", at("runs"), RUNS, "Auditor. Three simulated runs of one plan.")
add(
    "runs-two-plans-l",
    "runs.html",
    at("runs", "lab", running=1),
    replace(
        RUNS,
        plans=(
            v.FilterChoice("All plans", "/runs", True),
            v.FilterChoice(c.SHORT, f"/runs?plan={c.ID}", False),
            v.FilterChoice("Tool use review", "/runs?plan=tool-use-review", False),
        ),
        runs=v.RunList(
            None,
            (
                c.run_row(4, c.NOV, "running", sentence=c.STAGE_3),
                c.run_row(3),
                replace(c.REAL_ROW, plan="Tool use review"),
            ),
            None,
        ),
    ),
    "Lab. Two plans, simulated and real runs, one in progress.",
)
add(
    "runs-real-a",
    "runs.html",
    at("runs", box=True),
    replace(RUNS, runs=v.RunList(None, (c.REAL_ROW, c.REAL_FAILED), None)),
    "Auditor. A server with a box.",
)
add(
    "runs-empty-l",
    "runs.html",
    at("runs", "lab"),
    replace(
        RUNS,
        runs=v.RunList(
            None,
            (),
            v.Empty(
                "No run yet. A run starts from a plan once both organisations have signed a"
                " version.",
                c.FIRST_RUN,
                f"{c.SHORT}, version 1",
            ),
        ),
    ),
    "Lab. No run, and one plan that can run.",
)
add(
    "runs-hostile",
    "runs.html",
    c.HOSTILE_SHELL,
    v.RunsPage(
        c.HOSTILE_FRAME,
        (v.FilterChoice(c.HOSTILE, "/runs", True), v.FilterChoice(c.LONG, "/runs?plan=x", False)),
        v.RunList(c.HOSTILE, (c.HOSTILE_ROW,), None),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Data

RUN_DEC = v.Action("link", "New run", f"{c.PLAN}/runs/new?source=prod&period=2026-12")


def bars(counts: tuple[int | None, ...], label: str) -> v.MonthDrawing:
    """A month as the Data page draws it: bars, with the scale."""
    drawn, most = drawing.bars(counts, label, "l")
    return v.MonthDrawing(drawn, drawing.bars_caption(most))


PROD = v.DataSource(
    id="prod",
    label="Prod Agent Logs",
    sessions="59",
    records="1,911",
    dates="9 Nov to 27 Dec 2026",
    unknown=None,
    without_time=None,
    periods=(
        v.PeriodRow(
            id="prod-2026-12",
            text=c.DEC,
            pill=c.pill("Not over yet"),
            sessions=28,
            records=1198,
            share=100,
            days=bars((*c.DEC_DAYS, None, None, None, None), f"{c.DEC}: 28 sessions"),
            runs=(c.ROW_3,),
            new_runs=(RUN_DEC,),
        ),
        v.PeriodRow(
            id="prod-2026-11",
            text=c.NOV,
            pill=None,
            sessions=31,
            records=713,
            share=60,
            days=bars((*(None,) * 8, *c.NOV_DAYS), f"{c.NOV}: 31 sessions"),
            runs=(c.ROW_2, c.ROW_1),
            new_runs=(
                replace(
                    RUN_DEC, href=f"{c.PLAN}/runs/new?source=prod&period=2026-11", note=c.SHORT
                ),
                replace(
                    RUN_DEC,
                    href="/plans/tool-use-review/runs/new?source=prod&period=2026-11",
                    note="Tool use review",
                ),
            ),
        ),
    ),
)
PLANT = v.DataSource(
    id="plant",
    label="Plant Agent Logs",
    sessions="13",
    records="828",
    dates="1 to 22 Dec 2026",
    unknown=None,
    without_time="3 records say no usable time and are not counted.",
    periods=(
        v.PeriodRow(
            id="plant-2026-12",
            text=c.DEC,
            pill=c.pill("Not over yet"),
            sessions=13,
            records=828,
            share=69,
            days=None,
            runs=(),
            new_runs=(replace(RUN_DEC, href=f"{c.PLAN}/runs/new?source=plant&period=2026-12"),),
        ),
    ),
)
DATA = v.DataPage(
    frame=c.frame("Data"),
    lead="Usage logs on this server, by source and by month. Counts only.",
    help=v.HelpLink("Data and periods", "data"),
    synthetic=c.pill("Synthetic data"),
    sources=(PROD, PLANT),
    empty=None,
)
add("data-l", "data.html", at("data", "lab"), DATA, "Lab. Two data sources, three months.")
add(
    "data-a",
    "data.html",
    at("data", box=True),
    replace(DATA, synthetic=None, sources=(PROD,)),
    "Auditor, a server with real data. Runs of a plan over two months.",
)
add(
    "data-empty-a",
    "data.html",
    at("data"),
    replace(DATA, sources=(), empty=NO_DATA),
    "Auditor. The server holds no data.",
)
add(
    "data-hostile",
    "data.html",
    c.HOSTILE_SHELL,
    v.DataPage(
        frame=c.HOSTILE_FRAME,
        lead=c.HOSTILE,
        help=v.HelpLink(c.HOSTILE, "data"),
        synthetic=v.Pill(c.HOSTILE, "sim"),
        sources=(
            v.DataSource(
                id="bad",
                label=c.HOSTILE,
                sessions=c.HOSTILE,
                records="9" * 40,
                dates=c.LONG,
                unknown=None,
                without_time=c.HOSTILE,
                periods=(
                    v.PeriodRow(
                        id="bad-2026-12",
                        text=c.HOSTILE,
                        pill=v.Pill(c.HOSTILE, "quiet"),
                        sessions=0,
                        records=10**40,
                        share=0,
                        days=bars((0, 40, None), c.HOSTILE),
                        runs=(c.HOSTILE_ROW,),
                        new_runs=(replace(RUN_DEC, text=c.HOSTILE, note=c.LONG),),
                    ),
                ),
            ),
            replace(PLANT, sessions="", records="", dates="", unknown=c.HOSTILE, periods=()),
        ),
        empty=None,
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Activity

KIND_NAMES = {
    "": "All",
    "versions": "Versions",
    "reviews": "Reviews",
    "signatures": "Signatures",
    "runs": "Runs",
}


def kinds(chosen: str = "") -> tuple[v.FilterChoice, ...]:
    return tuple(
        v.FilterChoice(text, f"/activity?kind={key}" if key else "/activity", key == chosen)
        for key, text in KIND_NAMES.items()
    )


ACTIVITY = v.ActivityPage(
    frame=c.frame("Activity"),
    kinds=kinds(),
    plans=(),
    days=(v.DayGroup("Today", TODAY), v.DayGroup("Yesterday", YESTERDAY)),
    empty=None,
    earlier=None,
)
add(
    "activity-l",
    "activity.html",
    at("activity", "lab"),
    replace(
        ACTIVITY,
        plans=(
            v.FilterChoice("All plans", "/activity", True),
            v.FilterChoice(c.SHORT, f"/activity?plan={c.ID}", False),
            v.FilterChoice("Tool use review", "/activity?plan=tool-use-review", False),
        ),
        days=(
            v.DayGroup("Today", (*TODAY[:3], NOT_BUILT, *TODAY[3:])),
            v.DayGroup("Yesterday", YESTERDAY),
            v.DayGroup(
                "27 Dec 2026",
                (
                    event(
                        "2026-12-27T15:30:00Z",
                        "removed",
                        "alice removed Night shift.",
                        None,
                        plan="Night shift",
                    ),
                ),
            ),
        ),
        earlier=v.Link("Show earlier", "/activity?before=2026-12-27T15:30:00Z"),
    ),
    "Lab. Two plans, a failed commit, a removed plan, older events to load.",
)
add("activity-a", "activity.html", at("activity"), ACTIVITY, "Auditor. Two days of one plan.")
add(
    "activity-filter-empty-a",
    "activity.html",
    at("activity"),
    replace(ACTIVITY, kinds=kinds("reviews"), days=(), empty=v.Empty("No event of this kind yet.")),
    "Auditor. The filter Reviews finds nothing.",
)
add(
    "activity-empty-l",
    "activity.html",
    at("activity", "lab"),
    replace(ACTIVITY, days=(), empty=NOTHING),
    "Lab. Nothing has happened.",
)
add(
    "activity-hostile",
    "activity.html",
    c.HOSTILE_SHELL,
    v.ActivityPage(
        frame=c.HOSTILE_FRAME,
        kinds=kinds(),
        plans=(v.FilterChoice(c.HOSTILE, "/activity", True),),
        days=(v.DayGroup(c.HOSTILE, (BAD_EVENT, replace(BAD_EVENT, text=c.LONG, obj=None))),),
        empty=None,
        earlier=v.Link(c.HOSTILE, "/activity?before=x"),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- Settings

FORGET = v.ConfirmDialog(
    id="forget",
    title="Forget this key?",
    text=(
        "This browser will not be able to sign with it again. Signatures already made stay valid."
    ),
    confirm=v.Action("dialog", "Forget key", "?dialog=forget", look="danger", dialog="forget"),
    open=False,
)
LAB_ORG = v.SettingsOrg(c.ORG["lab"], True, (c.ALICE, "ines"), None, None, None)
AUDITOR_ORG = v.SettingsOrg(
    c.ORG["auditor"],
    False,
    (c.BOB, c.CAROL),
    "1a3a7644",
    f"The first 8 characters. Compare them with the key {c.AUDITOR} gave you outside Snoopy.",
    v.HelpLink("Root key", "signing"),
)
SETTINGS = v.SettingsPage(
    frame=c.frame("Settings"),
    orgs=(LAB_ORG, AUDITOR_ORG),
    members_note="Accounts are made on the server, from the command line.",
    key_help=(
        v.HelpLink("Signing key", "signing"),
        v.HelpLink("Test keys", "words", "test-keys"),
    ),
    party="lab",
    member=c.ALICE,
    trusted="A" * 43 + "=",
    test_keys=True,
    forget=FORGET,
    plans=(
        c.SETTINGS_OBJ,
        v.Obj("settings", "Settings of Tool use review", "/plans/tool-use-review/settings"),
    ),
)
add("settings-l", "settings.html", at("settings", "lab"), SETTINGS, "Lab. Two plans.")
add(
    "settings-a",
    "settings.html",
    at("settings", box=True),
    replace(
        SETTINGS,
        orgs=(
            replace(AUDITOR_ORG, yours=True, root_note=None),
            replace(
                LAB_ORG,
                yours=False,
                root="77e0aa12",
                root_note=f"The first 8 characters. Compare them with the key {c.LAB} gave you"
                " outside Snoopy.",
                root_help=v.HelpLink("Root key", "signing"),
            ),
        ),
        key_help=(v.HelpLink("Signing key", "signing"),),
        party="auditor",
        member=c.BOB,
        test_keys=False,
        plans=(),
    ),
    "Auditor, a server with real keys.",
)
add(
    "settings-forget-l",
    "settings.html",
    at("settings", "lab"),
    replace(SETTINGS, forget=replace(FORGET, title="Forget key ME6V?", open=True)),
    "Lab. The dialog that forgets this browser's key.",
)
add(
    "settings-hostile",
    "settings.html",
    c.HOSTILE_SHELL,
    v.SettingsPage(
        frame=c.HOSTILE_FRAME,
        orgs=(
            v.SettingsOrg(
                c.HOSTILE_SHELL.org,
                True,
                (c.HOSTILE, c.LONG, c.TURNED),
                "<b>1a3a7",
                c.HOSTILE,
                v.HelpLink(c.HOSTILE, "signing"),
            ),
            v.SettingsOrg(c.HOSTILE_SHELL.other, False, (), None, None, None),
        ),
        members_note=c.HOSTILE,
        key_help=(v.HelpLink(c.HOSTILE, "signing"),),
        party="auditor",
        member=c.HOSTILE,
        trusted=c.HOSTILE,
        test_keys=True,
        forget=replace(FORGET, title=c.HOSTILE, text=c.LONG),
        plans=(v.Obj("settings", c.HOSTILE, c.PLAN),),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- How it works and its topics


def html(*texts: str) -> tuple[Markup, ...]:
    """Texts of "How it works", which are ours: <code> and <strong> only."""
    return tuple(Markup(text) for text in texts)


def term(key: str, word: str, text: str) -> v.Term:
    return v.Term(key, word, Markup(text))


CAPTIONS = (
    "Data goes in, encrypted.",
    "The box runs the agreed plan.",
    "Only the agreed values come out.",
)
CHECK = replace(
    c.CHECK_SEAL,
    title="Check a digest yourself",
    paragraphs=(
        Markup("The plan digest is the box's fingerprint of <code>plan.json</code>."),
        *c.CHECK_SEAL.paragraphs[1:],
    ),
)
TOPICS = {
    topic.key: topic
    for topic in (
        v.HelpTopic(
            "journey",
            "In five steps",
            None,
            html(
                f"Lab: the organisation whose data is audited. Here, {c.LAB}.",
                "Auditor: the organisation that reviews the plan and reads the result. Here,"
                f" {c.AUDITOR}.",
            ),
            steps=(
                term("connect", "Connect.", "The lab connects a repository. Snoopy only reads it."),
                term("propose", "Propose.", "Each change to the plan is a new version."),
                term("review", "Review.", "The auditor reads the version and comments on it."),
                term("sign", "Sign.", "Both organisations sign. The version is then agreed."),
                term(
                    "run",
                    "Run.",
                    "The agreed version runs over one month of data. Both read the result.",
                ),
            ),
        ),
        v.HelpTopic(
            "plan",
            "The plan",
            None,
            html(
                "A plan is a small folder in the lab's repository: <code>plan.yaml</code> and its"
                " Python files.",
                "Nobody edits a plan in Snoopy. The lab pushes to change it.",
            ),
        ),
        v.HelpTopic(
            "seal",
            "Versions and digests",
            None,
            html(
                "Snoopy builds the plan into one file, <code>plan.json</code>. Each change to it"
                " is a new version.",
                "A version is named by its number and the start of its plan digest:"
                " <code>v2 f795ebca</code>. Same digest, same plan.",
                "A digest says which bytes. It does not say they are good.",
            ),
            check=CHECK.paragraphs,
            command=c.CHECK_COMMAND,
        ),
        v.HelpTopic(
            "signing",
            "Review and signing",
            None,
            html(
                "The auditor reviews a version: comment, request changes, or approve and sign.",
                "The lab signs too. A version signed by both is agreed.",
                "A signature cannot be withdrawn. A newer agreed version replaces it.",
            ),
        ),
        v.HelpTopic(
            "box",
            "The box",
            c.NO_BOX.text,
            html(
                "The box is a confidential VM. Its host cannot read its memory.",
                "Before any data is sent, Snoopy checks which software the box runs. That is"
                ' "attested".',
                "The data is encrypted for the box. Only the values the plan names come out.",
            ),
            captions=CAPTIONS,
        ),
        v.HelpTopic(
            "run",
            "A run and its result",
            None,
            html(
                "A run reads one period of one data source, in five stages.",
                "Its page shows the released values and the state of each stage.",
            ),
            stages=c.STAGES,
        ),
        v.HelpTopic(
            "data",
            "Data and periods",
            None,
            html(
                "Data is the usage logs a plan runs over. Snoopy shows counts only.",
                "A period is one calendar month, in UTC.",
                "The data source and the period are chosen when a run starts.",
            ),
        ),
        v.HelpTopic(
            "limits",
            "What a result does not show",
            None,
            (),
            points=html(
                "Whether the lab's logger recorded every session.",
                "Whether each label the model gave is right.",
                "Anything about one person or one session.",
            ),
        ),
        v.HelpTopic(
            "demo",
            "This demo",
            None,
            html(
                "This server has no box. Its runs are simulated.",
                "The signature check and the counts are real. The values are sample values.",
                "Its keys are test keys. Its data is synthetic.",
            ),
        ),
        v.HelpTopic(
            "words",
            "Words",
            None,
            (),
            terms=(
                term(
                    "plan-digest-word",
                    "Plan digest",
                    "The box's fingerprint of <code>plan.json</code>. Same digest, same plan. It is"
                    " not the output of <code>shasum</code>.",
                ),
                term("agreed", "Agreed", "Signed by both organisations."),
                term(
                    "bits",
                    "At most N bits per run",
                    "The most one run can reveal. A boolean is 1 bit, an integer 33, a number 64.",
                ),
                term(
                    "cut-off",
                    "Confidence cut-off",
                    "The model gives each session a label and a confidence from 0 to 1. Below the"
                    " cut-off, the session is unsure.",
                ),
                term(
                    "attested",
                    "Attested",
                    "The box's hardware reported the software it runs, and that matched the"
                    " expected release.",
                ),
                term(
                    "simulated",
                    "Simulated",
                    "Done without a box. Nothing is encrypted, sent or measured.",
                ),
                term("test-keys", "Test keys", "Made by this server. A real box refuses them."),
            ),
        ),
        CHECK,
    )
}
ON_PAGE = tuple(replace(t, lead=None) for key, t in TOPICS.items() if key != "check-seal")
HOW = v.HowPage(
    frame=c.frame("How it works"),
    lead="Private data goes into a sealed box. Only a small, agreed answer comes out.",
    captions=CAPTIONS,
    topics=ON_PAGE,
    old_ids=(("the-box", "box"), ("plan-digest", "check-seal")),
)
add("how-demo-a", "how.html", at("how"), HOW, "Auditor. A demo server.")
add(
    "how-box-l",
    "how.html",
    at("how", "lab", box=True),
    replace(HOW, topics=tuple(t for t in ON_PAGE if t.key != "demo")),
    "Lab. A server with a box: no section This demo.",
)
BAD_TERM = v.Term("x", c.HOSTILE, c.HOSTILE_BODY)
BAD_TOPIC = v.HelpTopic(
    key="seal",
    title=c.HOSTILE,
    lead=c.LONG,
    paragraphs=(c.HOSTILE_BODY,),
    steps=(replace(BAD_TERM, key="x-step"),),
    stages=(v.RunStageText(1, c.HOSTILE, c.LONG, c.HOSTILE),),
    terms=(BAD_TERM,),
    check=(c.HOSTILE_BODY,),
    command=c.HOSTILE,
    captions=(c.HOSTILE, c.LONG, ""),
    points=(c.HOSTILE_BODY, c.HOSTILE_BODY),
)
add(
    "how-hostile",
    "how.html",
    c.HOSTILE_SHELL,
    replace(
        HOW,
        frame=c.HOSTILE_FRAME,
        lead=c.HOSTILE,
        captions=(c.HOSTILE, c.LONG, ""),
        topics=(BAD_TOPIC,),
        old_ids=(),
    ),
    "Markup in every text. An organisation's name can hold it.",
)
for key, topic in TOPICS.items():
    add(f"help-{key}", "help.html", None, topic, f"What the panel shows for {topic.title}.")
add(
    "help-words-bits",
    "help.html",
    None,
    replace(TOPICS["words"], open="bits"),
    "The panel, asked for one entry of Words.",
)
add("help-hostile", "help.html", None, BAD_TOPIC, "Markup in every text.")

# ---------------------------------------------------------------- plain pages

HOME_LINK = v.Link("Home", "/")


def plain(what: tuple[str, str], home: v.Link | None = None) -> v.PlainPage:
    return v.PlainPage(c.frame(what[0]), *what, home)


add("not-found-a", "plain.html", at(""), plain(words.NOT_FOUND), "Auditor. No such address.")
add(
    "not-found-out",
    "plain.html",
    None,
    plain(words.NOT_FOUND, HOME_LINK),
    "Nobody is signed in: no shell.",
)
add("went-wrong-l", "plain.html", at("", "lab"), plain(words.WENT_WRONG), "Lab. A failure.")
add(
    "not-sent-here-a",
    "plain.html",
    at(""),
    plain(words.NOT_SENT_HERE),
    "Auditor. A form from another site.",
)
add(
    "locked",
    "plain.html",
    None,
    plain((words.WENT_WRONG[0], words.LOCKED)),
    "Another process holds the storage. No shell, and Home would say the same.",
)
add(
    "plain-hostile",
    "plain.html",
    c.HOSTILE_SHELL,
    v.PlainPage(c.HOSTILE_FRAME, c.HOSTILE, c.LONG, v.Link(c.HOSTILE, "/")),
    "Markup in every text.",
)

# ---------------------------------------------------------------- more states of F1's pages

add(
    "login-sso-refused",
    "login.html",
    None,
    replace(
        LOGIN,
        password_form=False,
        provider="WorkOS",
        swap=v.Link("Sign in with a password", "/login/local"),
        demo=None,
        error="WorkOS does not say sam@else.example is verified.",
    ),
    "Single sign-on came back with a refusal.",
)

CHANGES_CARD = v.NeedCard(
    key="need-subscription-use-changes-2",
    title=f"{c.AUDITOR} requested changes on version 2",
    line="Change the plan and push to main.",
    quote=None,
    failed=False,
    obj=c.version(2),
    beam=True,
    n=2,
    digest=V2.seal.digest,
)
AGREED_CARD = v.NeedCard(
    key="need-subscription-use-run",
    title="Version 1 is agreed. No run yet.",
    line="Either organisation can start one.",
    quote=None,
    failed=False,
    obj=c.PLAN_OBJ,
    beam=True,
    n=1,
    digest=c.AGREED_SEAL.digest,
)
LAB_HOME = replace(HOME, waiting_title=f"Waiting for {c.AUDITOR}")
add(
    "home-changes-l",
    "home.html",
    at("home", "lab", needs=1),
    replace(
        LAB_HOME,
        h1="1 thing needs you",
        needs=(CHANGES_CARD,),
        plans=(
            replace(
                PLAN_CARD,
                state="Version 1 agreed. Changes requested on version 2.",
                needs=True,
                pills=(v.Pill("v1 agreed", "ok"), v.Pill("v2 changes requested", "you")),
            ),
        ),
    ),
    "Lab. The auditor requested changes on the proposed version.",
)
add(
    "home-agreed-a",
    "home.html",
    at("home", needs=1),
    replace(
        HOME,
        h1="1 thing needs you",
        needs=(AGREED_CARD,),
        runs=c.NO_RUNS,
        data=(BLOCK_NOT_RUN,),
        activity=TODAY[5:],
        days=(v.DayGroup("Today", TODAY[5:]),),
    ),
    "Auditor. Version 1 is agreed, no run yet.",
)
add(
    "home-first-version-a",
    "home.html",
    at("home", needs=1),
    replace(
        HOME,
        h1="1 thing needs you",
        needs=(
            replace(
                READ_2,
                key="need-subscription-use-read-1",
                title=f"{c.LAB} proposes version 1",
                line="",
                quote=c.SUBJECT[1],
                obj=c.version(1, "none"),
                n=1,
                digest=c.mark(1).digest,
            ),
        ),
        plans=(CARD_NEW,),
        runs=c.NO_RUNS,
        data=(BLOCK_NOT_RUN,),
        activity=YESTERDAY[2:],
        days=(v.DayGroup("Yesterday", YESTERDAY[2:]),),
    ),
    "Auditor. A first version that nobody has signed, and no agreed version yet.",
)
NIGHT_CARD = v.PlanCard(
    obj=v.Obj("plan", "Night shift", "/plans/night-shift", seal=c.mark(2, "both")),
    title="How much of the night shift's use is automated?",
    seal=c.mark(2, "both"),
    state="Version 2 agreed. Changes requested on version 3.",
    failed=None,
    needs=False,
    changed_at="2026-12-20T11:05:00Z",
    steps=4,
    leaves="2 values",
    reads="assistant-prod",
    pills=(v.Pill("v2 agreed", "ok"), v.Pill("v3 changes requested", "quiet")),
    n=2,
    digest=c.mark(2).digest,
)
add(
    "home-many-a",
    "home.html",
    at("home", needs=1),
    replace(
        HOME,
        h1="1 thing needs you",
        needs=(READ_2,),
        waiting=(
            v.WaitRow(
                f"You requested changes on version 3. Waiting for {c.LAB} to push.",
                v.Obj("version", "Version 3", "/plans/night-shift/versions/3", seal=c.mark(3)),
            ),
        ),
        plans=(
            CARD_NEWER,
            replace(TOOLS_CARD, needs=True),
            NIGHT_CARD,
            replace(
                NIGHT_CARD,
                obj=v.Obj("plan", "Exports", "/plans/exports", seal=c.NO_SEAL),
                title="How many sessions export a file?",
                seal=c.NO_SEAL,
                state="No agreed version yet.",
                reads=None,
                pills=(NOT_AGREED,),
                n=1,
                digest=c.mark(3).digest,
            ),
        ),
    ),
    "Auditor. Four plans in four states, one thing to do, one thing waited for.",
)
add(
    "home-real-l",
    "home.html",
    at("home", "lab", running=1, box=True),
    replace(
        LAB_HOME,
        runs=v.RunList(
            None,
            (
                c.run_row(4, c.NOV, "running", simulated=False, sentence=c.STAGE_3),
                c.REAL_ROW,
                c.REAL_FAILED,
            ),
            None,
        ),
        activity=TODAY[2:],
        days=(v.DayGroup("Today", TODAY[2:]),),
    ),
    "Lab, a server with a box. A real run in progress, one finished, one failed.",
)

add(
    "plans-states-a",
    "plans.html",
    at("plans"),
    replace(
        PLANS,
        cards=(
            PLAN_CARD,
            CARD_NEWER,
            replace(
                NIGHT_CARD,
                state="Changes requested on version 3",
                changed_at="2026-12-28T08:00:00Z",
            ),
            replace(TOOLS_CARD, state="No agreed version yet", pills=(NOT_AGREED,)),
        ),
    ),
    "Auditor. Four plans: agreed, a newer proposal, changes requested, nothing agreed.",
)

add(
    "runs-empty-a",
    "runs.html",
    at("runs"),
    replace(
        RUNS,
        runs=v.RunList(
            None,
            (),
            v.Empty(
                "No run yet. A run starts from a plan once both organisations have signed a"
                " version."
            ),
        ),
    ),
    "Auditor. No run, and no plan that can run.",
)
add(
    "runs-stopped-l",
    "runs.html",
    at("runs", "lab", box=True),
    replace(
        RUNS,
        runs=v.RunList(
            None,
            (
                c.run_row(
                    4,
                    c.DEC,
                    "interrupted",
                    simulated=False,
                    sentence="Interrupted at stage 3 of 5.",
                ),
                c.REAL_FAILED,
                c.REAL_ROW,
            ),
            None,
        ),
    ),
    "Lab, a server with a box. An interrupted run, a failed one, a finished one.",
)
