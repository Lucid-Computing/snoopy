"""A plan: its header and four tabs (Plan, Reviews, Runs, Settings), the explorer of the Plan
tab, and a commit that did not build."""

from __future__ import annotations

from dataclasses import replace

from samples import add
from samples import common as c
from server.product import views as v

L, A = c.shell("lab", "plans"), c.shell("auditor", "plans")
L1, A1 = c.shell("lab", "plans", needs=1), c.shell("auditor", "plans", needs=1)
BOX_L, BOX_A = c.shell("lab", "plans", box=True), c.shell("auditor", "plans", box=True)

# ---------------------------------------------------------------- the header of the four tabs

TAB_NAMES = {"plan": "Plan", "versions": "Reviews", "runs": "Runs", "settings": "Settings"}
STATE = {1: "agreed", 2: "proposed", 3: "proposed"}


def tabs(current: str, lab: bool) -> tuple[v.Tab, ...]:
    names = ["plan", "versions", "runs", *(["settings"] if lab else [])]
    return tuple(
        v.Tab(
            "reviews" if key == "versions" else key,
            TAB_NAMES[key],
            c.PLAN if key == "plan" else f"{c.PLAN}/{key}",
            key == current,
        )
        for key in names
    )


def choices(shown: int, most: int, agreed: bool = True) -> tuple[v.VersionChoice, ...]:
    """The version selector: ``most`` versions, newest first, version ``shown`` chosen."""
    default = 1 if agreed else most
    return tuple(
        v.VersionChoice(
            n,
            f"Version {n}, {'agreed' if agreed and n == 1 else 'proposed'}",
            c.PLAN if n == default else f"{c.PLAN}?v={n}",
            n == shown,
        )
        for n in range(most, 0, -1)
    )


def head(
    status: str,
    tab: str = "plan",
    lab: bool = True,
    agreed: bool = True,
    shown: int = 1,
    most: int = 1,
    **more,
):
    """``more``: other fields of the head, such as ``action``. ``most``: how many versions the
    plan has; ``shown``: the one the Plan tab reads."""
    made = v.PlanHead(
        plan_id=c.ID,
        short=c.SHORT,
        title=c.QUESTION,
        seal=c.AGREED_SEAL if agreed else c.NO_SEAL,
        status=status,
        notice=None,
        action=c.NEW_RUN if agreed else None,
        tabs=tabs(tab, lab),
        shown=shown,
        digest=c.DIGEST[shown],
        choices=choices(shown, max(most, shown), agreed),
        pill=c.pill("Agreed" if agreed and shown == 1 else "Proposed"),
    )
    return replace(made, **more)


AGREED_ON = "Version 1 agreed on 29 Dec 2026."
CAN_RUN = "Version 1 is agreed. Either organisation can start a run."
RUNS_STILL = "Version 1 is agreed and still runs."
STILL = "Version 1 still runs."  # a status line holds 14 words at most
SIGNED_L, SIGNED_A = f"Signed by {c.LAB}.", f"Signed by {c.AUDITOR}."

# ---------------------------------------------------------------- Plan

CHANGE = "To change this plan, edit plan.yaml in your repository and push to main."
COMMIT_LINE = v.PlanLine(
    "line-commit",
    "bad",
    f"Commit {c.BAD[:7]} did not build. steps/match.py, line 2: import os is not allowed.",
    c.COMMIT_OBJ,
)


def proposed(n: int, yours: str = "", asked: bool = False) -> v.PlanLine:
    """The line of the proposed version. ``yours``: "sign" or "review" when it waits on the
    reader. ``asked``: changes are requested on it."""
    text = f"Version {n} is proposed."
    if asked:
        text = f"Changes are requested on version {n}."
    elif yours:
        text = f"{text} Yours to {yours}."
    return v.PlanLine("line-proposed", "you" if yours else "quiet", text, c.version(n))


def plan(
    status: str,
    *lines: v.PlanLine,
    lab: bool = True,
    agreed: bool = True,
    shown: int = 1,
    most: int = 0,
    item: str = "",
    **more,
) -> v.PlanPage:
    """The Plan tab. ``shown``: the version it reads. ``item``: the selected item."""
    kept = {k: more.pop(k) for k in ("action", "notice") if k in more}
    asked = shown != (1 if agreed else max(most, shown))
    made = v.PlanPage(
        frame=c.frame(c.SHORT, crumbs=c.crumbs()),
        head=head(status, "plan", lab, agreed, shown, most or shown, **kept),
        lines=lines,
        explorer=c.explorer(shown, item, asked),
        problem=None,
        change_note=CHANGE if lab else None,
    )
    return replace(made, **more)


def page(name: str, shell: v.Shell, made: v.PlanPage, state: str) -> None:
    add(name, "plan.html", shell, made, state)


page(
    "plan-proposed-l",
    L1,
    plan("Version 1 is yours to sign.", proposed(1, "sign"), agreed=False),
    "Lab. The first version, not signed. Step 1 is selected.",
)
page(
    "plan-proposed-a",
    A1,
    plan("Version 1 is yours to review.", proposed(1, "review"), lab=False, agreed=False),
    "Auditor. The first version, not signed.",
)
page(
    "plan-lab-signed-l",
    L,
    plan(f"Waiting for {c.AUDITOR} to review version 1.", proposed(1), agreed=False),
    "Lab. It has signed; the auditor has not.",
)
page(
    "plan-changes-l",
    L1,
    plan(
        f"{c.AUDITOR} requested changes on version 1. Push a new version to main.",
        proposed(1, asked=True),
        agreed=False,
    ),
    "Lab. The auditor requested changes.",
)
page(
    "plan-changes-a",
    A,
    plan(
        f"You requested changes on version 1. Waiting for {c.LAB}.",
        proposed(1, asked=True),
        lab=False,
        agreed=False,
    ),
    "Auditor. Its request stands.",
)
page(
    "plan-agreed-new-l",
    L1,
    plan(CAN_RUN, action=c.FIRST_RUN),
    "Lab. Agreed, never run: New run is the main action.",
)
page(
    "plan-agreed-new-a",
    A1,
    plan(CAN_RUN, lab=False, action=c.FIRST_RUN),
    "Auditor. Agreed, never run: New run is the main action.",
)
page("plan-agreed-runs-a", A, plan(AGREED_ON, lab=False), "Auditor. Agreed, with runs.")
page("plan-agreed-runs-l", L, plan(AGREED_ON), "Lab. Agreed, with runs. Nothing is waiting.")
page(
    "plan-newer-l",
    L1,
    plan(f"{RUNS_STILL} Version 2 is yours to sign.", proposed(2, "sign"), most=2),
    "Lab. A newer version is proposed: one line above the explorer leads to its review.",
)
page(
    "plan-newer-a",
    A1,
    plan(f"{RUNS_STILL} Version 2 is yours to review.", proposed(2, "review"), lab=False, most=2),
    "Auditor. A newer version is proposed.",
)
page(
    "plan-version-2-a",
    A1,
    plan(
        f"{RUNS_STILL} Version 2 is yours to review.",
        proposed(2, "review"),
        lab=False,
        shown=2,
        most=2,
        item="step-summary",
    ),
    "Auditor. The selector shows version 2, which is proposed; a Python step is selected.",
)
page(
    "plan-failed-commit-l",
    L1,
    plan(f"Commit {c.BAD[:7]} did not build. Fix steps/match.py and push.", COMMIT_LINE),
    "Lab. The newest commit did not build.",
)
page(
    "plan-went-back-l",
    L,
    plan(
        AGREED_ON,
        notice="The newest commit gives version 1 again. The proposal of version 2 ended.",
    ),
    "Lab. The newest commit goes back to the agreed version.",
)
DAMAGED = "Version 1 does not match its plan digest. It cannot be signed or run."
page(
    "plan-damaged-a",
    A,
    plan("Version 1 cannot run.", lab=False, explorer=None, problem=DAMAGED, action=None),
    "Auditor. The stored version is damaged: no explorer, the reason in its place.",
)
for name, who, shell, item in (
    ("plan-item-data-a", "Auditor", A, "data"),
    ("plan-item-python-a", "Auditor", A, "step-sessions"),
    ("plan-item-model-l", "Lab", L, "step-work_related"),
    ("plan-item-report-a", "Auditor", A, "step-report"),
    ("plan-item-value-a", "Auditor", A, "value-not_work_share"),
    ("plan-item-file-l", "Lab", L, "file-plan-yaml"),
    ("plan-item-built-a", "Auditor", A, "file-plan-json"),
):
    page(
        name,
        shell,
        plan(AGREED_ON, lab=who == "Lab", item=item),
        f"{who}. The explorer with {item} selected.",
    )

BAD_HEAD = v.PlanHead(
    plan_id=c.ID,
    short=c.HOSTILE,
    title=c.LONG,
    seal=c.NO_SEAL,
    status=c.HOSTILE,
    notice=c.HOSTILE,
    action=replace(c.NEW_RUN, text=c.HOSTILE),
    tabs=tabs("plan", True),
    shown=1,
    digest=c.DIGEST[1],
    choices=(
        v.VersionChoice(1, c.HOSTILE, c.PLAN, True),
        v.VersionChoice(2, c.LONG, c.PLAN, False),
    ),
    pill=v.Pill(c.HOSTILE, "ok"),
)
page(
    "plan-hostile",
    c.HOSTILE_SHELL,
    v.PlanPage(
        frame=c.HOSTILE_FRAME,
        head=BAD_HEAD,
        lines=(
            v.PlanLine("line-commit", "bad", c.HOSTILE, None),
            v.PlanLine("line-proposed", "you", c.LONG, v.Obj("version", c.HOSTILE, c.PLAN)),
        ),
        explorer=c.HOSTILE_EXPLORER,
        problem=None,
        change_note=c.HOSTILE,
    ),
    "Markup, a long title and turned text in every field.",
)

# ---------------------------------------------------------------- Reviews

TONE = {
    "Proposed": "now",
    "Changes requested": "amber",
    "Agreed": "ok",
    "Cannot be shown": "bad",
}
SIGNERS = {"none": (), "lab": ("lab",), "auditor": ("auditor",), "both": ("lab", "auditor")}


def row(
    n: int,
    pill: str,
    line: str,
    signed: v.Signed = "none",
    at: str = "",
    yours: bool = False,
) -> v.VersionRow:
    shown = min(n, 3)  # the example has three versions: an older one lends its digest
    return v.VersionRow(
        kind="version",
        href=f"{c.PLAN}/versions/{n}",
        title=f"Version {n}",
        seal=c.mark(shown, signed),
        pill=c.pill(pill),
        line=line,
        commit=f"commit {c.SHA[shown]}",
        at=at or c.BUILT[shown],
        n=n,
        digest=c.DIGEST[shown],
        subject=c.SUBJECT[shown],
        signed=tuple((c.ORG[party].name, party in SIGNERS[signed]) for party in ("lab", "auditor")),
        tone="you" if yours else TONE.get(pill, "quiet"),
    )


def commit_row(sha: str, pill: str, at: str) -> v.VersionRow:
    return v.VersionRow(
        "commit",
        f"{c.PLAN}/commits/{sha}",
        f"Commit {sha[:7]}",
        None,
        c.pill(pill),
        "",
        None,
        at,
        subject=c.BAD_SUBJECT,
        tone="bad",
    )


FOLLOWING = f"Following main at {c.SHOWN}. Snoopy checks every 60 seconds."
VERSIONS = v.VersionsPage(
    frame=c.frame("Reviews", c.SHORT, crumbs=c.crumbs()),
    head=head(f"{RUNS_STILL} Version 8 is yours to sign.", "versions", most=3),
    following=FOLLOWING,
    check=c.check_line(),
    rows=(
        commit_row(c.BAD, "Did not build", "2026-12-29T10:20:00Z"),
        row(8, "Proposed", SIGNED_A, "auditor", "2026-12-29T10:10:00Z", yours=True),
        row(7, "Changes requested", f"Requested by {c.AUDITOR} on 29 Dec 2026", at=c.BUILT[3]),
        row(6, "Agreed", "Agreed on 29 Dec 2026", "both", "2026-12-29T09:20:00Z"),
        row(5, "Not agreed", "The lab went back to version 4 on 29 Dec 2026", at=c.BUILT[2]),
        row(
            4,
            "Replaced",
            "Agreed on 28 Dec 2026. Replaced by version 6 on 29 Dec 2026",
            "both",
            "2026-12-28T17:00:00Z",
        ),
        row(3, "Cannot be shown", "", at="2026-12-28T15:30:00Z"),
        commit_row(c.COMMIT[2], "Could not be read", "2026-12-28T15:00:00Z"),
        row(2, "Replaced", "Replaced by version 3 on 28 Dec 2026", at="2026-12-28T14:00:00Z"),
        row(1, "Proposed", "", at=c.BUILT[1]),
    ),
    note="A commit that leaves plan.json unchanged makes no version.",
)
add(
    "versions-l",
    "versions.html",
    L1,
    VERSIONS,
    "Lab. Every state a version or a commit can have, in one invented list.",
)
SHORT_LIST = (
    row(2, "Proposed", SIGNED_L, "lab", yours=True),
    row(1, "Agreed", "Agreed on 29 Dec 2026", "both"),
)
add(
    "versions-a",
    "versions.html",
    A1,
    replace(
        VERSIONS,
        head=head(f"{RUNS_STILL} Version 2 is yours to review.", "versions", lab=False, most=2),
        following=None,
        check=None,
        rows=SHORT_LIST,
    ),
    "Auditor. Two versions, and nothing about commits.",
)
add(
    "versions-checked-l",
    "versions.html",
    L1,
    replace(
        VERSIONS,
        head=head(f"{RUNS_STILL} Version 2 is yours to sign.", "versions", most=2),
        rows=(row(2, "Proposed", "", yours=True), SHORT_LIST[1]),
        check=c.check_line(answer=c.ok(f"New commit {c.SHA[2]}. Built version 2.", c.version(2))),
    ),
    "Lab. Check for new commits found one.",
)
add(
    "versions-first-a",
    "versions.html",
    A1,
    replace(
        VERSIONS,
        head=head("Version 1 is yours to review.", "versions", lab=False, agreed=False),
        following=None,
        check=None,
        rows=(row(1, "Proposed", "", yours=True),),
    ),
    "Auditor. One version, proposed.",
)
add(
    "versions-no-news-l",
    "versions.html",
    L,
    replace(
        VERSIONS,
        head=head(AGREED_ON, "versions"),
        rows=(SHORT_LIST[1],),
        check=c.check_line(answer=c.NO_NEWS),
    ),
    "Lab. Check for new commits found nothing.",
)
add(
    "versions-hostile",
    "versions.html",
    c.HOSTILE_SHELL,
    v.VersionsPage(
        frame=c.HOSTILE_FRAME,
        head=replace(BAD_HEAD, tabs=tabs("versions", True)),
        following=c.HOSTILE,
        check=v.CheckLine(c.HOSTILE, c.CHECK, c.error(c.HOSTILE)),
        rows=(
            v.VersionRow(
                "version",
                c.PLAN,
                c.LONG,
                c.mark(1),
                v.Pill(c.HOSTILE, "bad"),
                c.HOSTILE,
                c.TURNED,
                c.BUILT[1],
                n=1,
                digest=c.DIGEST[1],
                subject=c.HOSTILE,
                signed=((c.HOSTILE, True), (c.LONG, False)),
                tone="bad",
            ),
        ),
        note=c.HOSTILE,
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- the plan's runs


def plan_runs(runs: v.RunList, lab: bool = False, agreed: bool = True, **more) -> v.PlanRunsPage:
    status = AGREED_ON if agreed else "Version 1 is yours to review."
    return v.PlanRunsPage(
        frame=c.frame("Runs", c.SHORT, crumbs=c.crumbs()),
        head=head(status, "runs", lab, agreed, **more),
        runs=runs,
    )


add("plan-runs-a", "plan_runs.html", A, plan_runs(c.RUNS), "Auditor. Three simulated runs.")
add(
    "plan-runs-failed-l",
    "plan_runs.html",
    c.shell("lab", "plans", box=True),
    plan_runs(
        v.RunList(
            None,
            (
                c.run_row(4, c.NOV, "running", False, sentence=c.STAGE_3),
                c.run_row(3, c.DEC, "interrupted", False, sentence="Interrupted at stage 4 of 5."),
                c.REAL_FAILED,
            ),
            None,
        ),
        lab=True,
    ),
    "Lab, a server with a box. Running, interrupted, failed.",
)
add(
    "plan-runs-empty-a",
    "plan_runs.html",
    A1,
    replace(
        plan_runs(
            v.RunList(
                None,
                (),
                v.Empty("No run yet. A run reads one month of data and gives one result."),
            )
        ),
        head=head(CAN_RUN, "runs", lab=False, action=c.FIRST_RUN),
    ),
    "Auditor. Agreed, never run.",
)
add(
    "plan-runs-unsigned-l",
    "plan_runs.html",
    L1,
    replace(
        plan_runs(c.NO_RUNS, lab=True, agreed=False),
        head=head("Version 1 is yours to sign.", "runs", agreed=False),
    ),
    "Lab. No version is agreed.",
)
add(
    "plan-runs-hostile",
    "plan_runs.html",
    c.HOSTILE_SHELL,
    v.PlanRunsPage(
        c.HOSTILE_FRAME,
        replace(BAD_HEAD, tabs=tabs("runs", True)),
        v.RunList(c.HOSTILE, (c.HOSTILE_ROW,), None),
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- the plan's settings (lab)

REMOVE = v.ConfirmDialog(
    id="remove",
    title=f"Remove {c.ID}?",
    text=(
        "Snoopy stops following the repository and deletes its 2 unsigned versions. Your"
        " repository is not touched."
    ),
    confirm=v.Action(
        "post", "Remove plan", f"{c.PLAN}/remove", look="danger", busy="Removing", replace=True
    ),
    open=False,
)
SETTINGS = v.PlanSettingsPage(
    frame=c.frame("Settings", c.SHORT, crumbs=c.crumbs()),
    head=head(AGREED_ON, "settings"),
    repository=c.SHOWN,
    branch="main",
    folder="/",
    check=c.check_line("Checked 29 Dec 2026, 08:45 UTC. Snoopy checks every 60 seconds."),
    remove=None,
    kept=(
        "This plan has signed versions. It stays, so that its signatures and results remain"
        " readable."
    ),
)
add("plan-settings-l", "plan_settings.html", L, SETTINGS, "Lab. A signed plan stays.")
UNSIGNED = replace(
    SETTINGS,
    head=head("Version 2 is yours to sign.", "settings", agreed=False, shown=2),
    remove=REMOVE,
    kept=None,
)
add(
    "plan-settings-unsigned-l",
    "plan_settings.html",
    L1,
    UNSIGNED,
    "Lab. Nothing is signed: the plan can be removed.",
)
add(
    "plan-settings-remove-l",
    "plan_settings.html",
    L1,
    replace(UNSIGNED, remove=replace(REMOVE, open=True)),
    "Lab. The dialog that removes the plan.",
)
add(
    "plan-settings-refused-l",
    "plan_settings.html",
    L,
    SETTINGS,
    "Lab. Removal was refused: the plan has signed versions.",
    message=c.error("This plan has signed versions and stays. Nothing was removed."),
)
add(
    "plan-settings-checked-l",
    "plan_settings.html",
    L,
    replace(SETTINGS, check=c.check_line(answer=c.NO_NEWS)),
    "Lab. Check for new commits found nothing.",
)
add(
    "plan-settings-hostile",
    "plan_settings.html",
    replace(c.HOSTILE_SHELL, org=c.ORG["lab"]),
    v.PlanSettingsPage(
        frame=c.HOSTILE_FRAME,
        head=replace(BAD_HEAD, tabs=tabs("settings", True)),
        repository=c.HOSTILE,
        branch=c.TURNED,
        folder=c.LONG,
        check=v.CheckLine(c.HOSTILE, c.CHECK, c.error(c.HOSTILE)),
        remove=replace(REMOVE, title=c.HOSTILE, text=c.LONG),
        kept=None,
    ),
    "Markup in every text.",
)

# ---------------------------------------------------------------- a commit that did not build (lab)

COMMIT = v.CommitPage(
    frame=c.frame(
        f"Commit {c.BAD[:7]}", c.SHORT, crumbs=c.crumbs(f"Commit {c.BAD[:7]}", tab="versions")
    ),
    title=f"Commit {c.BAD[:7]} did not build",
    status=(
        "Fix it and push. Snoopy builds the next commit by itself."
        f" {c.AUDITOR} does not see commits that did not build."
    ),
    found="On main, 29 Dec 2026, 09:12 UTC",
    subject=c.BAD_SUBJECT,
    check=c.check_line(),
    still="Version 1 is still the agreed version.",
    still_obj=c.version(1),
    why="Snoopy could not build plan.json.",
    reasons=(
        v.Reason(
            place="plan.yaml, line 21",
            message="plan.yaml names steps/match.py, which is not in the repository.",
            rule=None,
            code=None,
            excerpt=c.excerpt(1, "plan.yaml", "$file: steps/sessions.py"),
        ),
    ),
    stages_note=None,
    command="uv run --locked python -m server.product.check <folder>",
)
add("commit-build-l", "commit.html", L1, COMMIT, "Lab. The build failed: a file is missing.")
add(
    "commit-box-l",
    "commit.html",
    L1,
    replace(
        COMMIT,
        still="Version 2 is still the proposed version.",
        still_obj=c.version(2),
        why="The box would refuse this plan.",
        reasons=(c.MATCH_REASON, c.THRESHOLD_REASON),
        stages_note=(
            "The box checks a plan in stages and stops at the first that fails. Other problems"
            " may show once these are fixed."
        ),
    ),
    "Lab. The box would refuse it, for two reasons.",
)
add(
    "commit-unread-l",
    "commit.html",
    L1,
    replace(
        COMMIT,
        title=f"Commit {c.BAD[:7]} could not be read",
        why="Snoopy could not read this commit.",
        reasons=(
            v.Reason(
                "steps/match.py",
                "The file is larger than 1 MB.",
                "A plan file holds 1 MB at most.",
                None,
                None,
            ),
        ),
        still=None,
        still_obj=None,
    ),
    "Lab. The commit could not be read, and no version exists.",
)
add(
    "commit-hostile",
    "commit.html",
    replace(c.HOSTILE_SHELL, org=c.ORG["lab"]),
    v.CommitPage(
        frame=c.HOSTILE_FRAME,
        title=c.HOSTILE,
        status=c.LONG,
        found=c.HOSTILE,
        subject=c.HOSTILE,
        check=v.CheckLine(c.HOSTILE, c.CHECK, c.error(c.HOSTILE)),
        still=c.HOSTILE,
        still_obj=v.Obj("version", c.TURNED, None, seal=c.NO_SEAL),
        why="",
        reasons=(c.HOSTILE_REASON, v.Reason("", c.HOSTILE, None, None, None)),
        stages_note=c.HOSTILE,
        command=c.HOSTILE,
    ),
    "Markup in every text.",
)


# ---------------------------------------------------------------- more runs


def _at(n: int, stage: int, state: str, name: str, simulated: bool) -> v.RunRow:
    made = c.run_row(n, c.NOV, "running", simulated, sentence=f"Stage {stage} of 5: {name}")
    return replace(made, obj=c.run(n, state, simulated))


add(
    "plan-runs-running-a",
    "plan_runs.html",
    c.shell("auditor", "plans", running=1),
    plan_runs(v.RunList(c.ALL_SIMULATED, (c.ROW_RUNNING, c.ROW_3, c.ROW_2, c.ROW_1), None)),
    "Auditor. A simulated run is in progress above three that ended.",
)
add(
    "plan-runs-starting-l",
    "plan_runs.html",
    c.shell("lab", "plans", running=1),
    plan_runs(
        v.RunList(
            c.ALL_SIMULATED,
            (replace(c.ROW_RUNNING, sentence="Starting", obj=c.run(4, "idle")), c.ROW_3),
            None,
        ),
        lab=True,
    ),
    "Lab. A run was started a moment ago and no stage has begun.",
)
add(
    "plan-runs-stages-l",
    "plan_runs.html",
    c.shell("lab", "plans", running=5, box=True),
    plan_runs(
        v.RunList(
            None,
            tuple(
                _at(n, stage, state, name, False)
                for n, (stage, state, name) in zip(
                    (5, 4, 3, 2, 1),
                    (
                        (5, "software", "Verify the report"),
                        (4, "wait", "Run the plan"),
                        (3, "data", "Seal and send the data"),
                        (2, "attest", "Attest the box"),
                        (1, "verify", "Check the signatures"),
                    ),
                    strict=True,
                )
            ),
            None,
        ),
        lab=True,
    ),
    "Lab, a server with a box. Invented: five runs, one at each stage, to see every row.",
)
add(
    "plan-runs-mixed-a",
    "plan_runs.html",
    BOX_A,
    plan_runs(
        v.RunList(None, (c.REAL_ROW, c.run_row(3), c.run_row(2, c.NOV), c.REAL_FAILED), None)
    ),
    "Auditor, a server with a box. Real and simulated runs: each simulated row says so.",
)
add(
    "plan-runs-empty-l",
    "plan_runs.html",
    L1,
    replace(
        plan_runs(
            v.RunList(
                None,
                (),
                v.Empty("No run yet. A run reads one month of data and gives one result."),
            ),
            lab=True,
        ),
        head=head(CAN_RUN, "runs", action=c.FIRST_RUN),
    ),
    "Lab. Agreed, never run.",
)

# A commit that did not build
add(
    "commit-checked-l",
    "commit.html",
    L1,
    replace(COMMIT, check=c.check_line(answer=c.NO_NEWS)),
    "Lab. Check for new commits found nothing newer.",
)
add(
    "commit-first-l",
    "commit.html",
    L1,
    replace(
        COMMIT,
        why="The box would refuse this plan.",
        reasons=(c.MATCH_REASON,),
        still=None,
        still_obj=None,
    ),
    "Lab. The first commit of a plan did not build: no version stands.",
)
