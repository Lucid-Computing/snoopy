"""A run, on one page from its first second to its values: the band, the output, the five
stages, the record."""

from __future__ import annotations

from server.display import number
from server.product import meaning, views, words, words_run
from server.product.models import Party, Person, RunRecord
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan
from server.product.pages.runs import DONE, SIMULATED, STATE_PILLS, values
from server.product.render import moment
from server.product.runs import Claims, claims

HELP_SIMULATED = views.HelpLink("Simulated", "demo")
HELP_OUTPUT = views.HelpLink("Output of a run", "run-output")
HELP_LIMITS = views.HelpLink("Limits", "limits")
HELP_STAGES = views.HelpLink("Stages of a run", "run")


def run(
    ctx: Context, person: Person, plan_id: str, number: int, tab: str = ""
) -> views.RunPage | None:
    """The run's id: ``ctx.store.run_of(plan_id, number)``. ``tab`` is not read: a run has one
    page, and the address of its old second tab leads here."""
    plan = context.open_plan(ctx, person, plan_id)
    run_id = ctx.store.run_of(plan_id, number)
    found = ctx.runs.run(run_id) if run_id else None
    if plan is None or found is None or found.plan.plan_id != plan_id:
        return None
    live = found.status == "running"
    said, side = claims(found), context.run_side(ctx, found)
    title = [f"Run {number}", plan.short]
    if said.simulated:
        title.insert(0, "Simulated")
    finished = context.reported(found)
    return views.RunPage(
        frame=context.frame(
            title,
            context.plan_crumbs(plan, "runs", f"Run {number}"),
            refresh=1 if live else 30,
            reload=2 if live else None,
        ),
        head=_head(ctx, plan, found, said),
        live=live,
        output=_output(ctx, found, said, side) if finished else None,
        failed=None if finished or live else _failed(ctx, found, side),
        stages=_stages(ctx, found, said),
        details=_details(ctx, found),
        digest=found.plan.digest,
        copy_digest=views.Action("copy", "Copy", found.plan.digest),
        about=words_run.ABOUT,
    )


# ---------------------------------------------------------------- the band


def _head(ctx: Context, plan: SeenPlan, run: RunRecord, said: Claims) -> views.RunHead:
    here, scope, names = f"{plan.href}/runs/{run.number}", run.scope, ctx.config.names
    actions: tuple[views.Action, ...] = ()
    if context.reported(run):
        actions = (
            views.Action("download", "Download report", f"{here}/report.json"),
            views.Action("print", "Print", look="quiet"),
        )
    elif run.status != "running":
        again = f"{plan.href}/runs/new?source={scope.source_id}&period={scope.period}"
        actions = (views.Action("link", "New run on the same period", again, look="main"),)
    simulated = None
    if said.simulated:
        simulated = words_run.simulated_run(run)
        if context.reported(run) and run.report is not None:
            simulated = words_run.simulated_result(run.report.made, names)
    fact = views.Fact
    return views.RunHead(
        title=f"Run {run.number}",
        plan=context.plan_obj(ctx, plan),
        question=context.shown(run.plan.title),
        state=STATE_PILLS.get(run.status, DONE),
        pills=(SIMULATED,) if said.simulated else (),
        version=context.version_obj(ctx, plan, run.plan.n),
        tag=(run.plan.n, run.plan.digest),
        facts=(
            fact(
                "Data source",
                (context.shown(scope.source_id),),
                code=True,
                note=words_run.named_in_plan(context.shown(scope.source_in_plan)),
            ),
            fact("Period", (words.covered(scope),), note="" if scope.over else words_run.NOT_OVER),
            fact("Sessions", (number(scope.sessions),), note=words_run.sessions_kept(scope)),
            fact("Records", (number(scope.records),), note=words_run.records_kept(scope)),
            fact(
                "Started by",
                (f"{context.shown(run.by.name)}, {names[run.by.party]}",),
                note=moment(run.created),
            ),
            fact("Duration", (words.spent(run.created, run.finished) if run.finished else "",)),
        ),
        status=words_run.status(run),
        simulated=simulated,
        simulated_help=HELP_SIMULATED if said.simulated else None,
        actions=actions,
    )


# ---------------------------------------------------------------- the five stages


def _broken(ctx: Context, run: RunRecord) -> tuple[Party, ...]:
    """Whose signature stopped it. Read again only for a run that stopped at stage 1."""
    first = run.stages[0]
    if run.status != "failed" or first.state != "failed" or first.code == "damaged":
        return ()
    return ctx.runs.broken(run)


def _stages(ctx: Context, run: RunRecord, said: Claims) -> views.RunStages:
    """What was "Evidence" is here: stage 1 says the signatures, stage 2 the attestation,
    stage 5 the verification, each by its state and by what it recorded."""
    names, broken, at = ctx.config.names, _broken(ctx, run), words_run.reached(run)
    live, found = run.status == "running", []
    for text, stage in zip(words_run.STAGES, words_run.five(run), strict=True):
        state, word = stage.state, stage.word
        recorded = words_run.recorded(run, stage, names, broken, said.box_release, said.attested)
        if _unproved(run, stage.n, state, said):
            # The stage ended, and the record does not hold what it should have left: the
            # page does not say "Done" for an attestation or a verification it cannot show.
            state, word = "not_done", words_run.STATE_WORDS["not_done"]
            recorded = (words_run.NOT_ATTESTED if stage.n == 2 else words_run.NOT_CHECKED,)
        found.append(
            views.StageView(
                n=stage.n,
                title=text.title,
                state=state,
                word=word,
                took=words_run.took(run, stage.n),
                recorded=recorded,
                current=live and stage.n == at,
            )
        )
    return views.RunStages(
        stages=tuple(found),
        help=HELP_STAGES,
        leave_note=words_run.YOU_CAN_LEAVE if live and not said.simulated else None,
    )


def _unproved(run: RunRecord, n: int, state: str, said: Claims) -> bool:
    if run.mode != "box" or state != "done" or run.status == "running":
        return False
    return (n == 2 and not said.attested) or (n == 5 and not said.verified)


# ---------------------------------------------------------------- the output


def _failed(ctx: Context, run: RunRecord, side: meaning.Side | None) -> views.RunFailed | None:
    why = words_run.failure(run, ctx.config.names, _broken(ctx, run))
    if why is None:
        return None
    # Values of a box. Those of a simulated run have no signature that could be verified.
    there = run.mode == "box" and run.report is not None and run.report.result is not None
    return views.RunFailed(
        title=words_run.no_result(run),
        happened=why.happened,
        code=why.code,
        came_out=why.came_out,
        to_do=f"{words_run.NOT_TO_USE} {why.to_do}" if there else why.to_do,
        unverified=words_run.UNVERIFIED if there else None,
        figures=values(ctx, run, side) if there else (),
    )


def _output(
    ctx: Context, run: RunRecord, said: Claims, side: meaning.Side | None
) -> views.RunOutput:
    """The values in the plan's order, as a table. Amber only when a box released them and
    this server verified its signature."""
    found = values(ctx, run, side)
    checked = (run.verification or {}).get("at")
    alert = None
    if not said.simulated and not said.verified:
        alert = words_run.alert(any(s.state == "failed" for s in run.stages))
    return views.RunOutput(
        figures=found,
        line=words_run.result_line(len(found), said.simulated, said.verified),
        released=said.verified,
        sample=words_run.SAMPLE_VALUES if said.simulated else None,
        verified=words_run.verified_here(checked) if said.verified else None,
        alert=alert,
        help=HELP_OUTPUT,
        limits=HELP_LIMITS,
    )


# ---------------------------------------------------------------- the record


def _details(ctx: Context, run: RunRecord) -> tuple[views.Fact, ...]:
    """What the run wrote down, for whoever checks it: ids, times, signatures, keys."""
    fact, box, scope, names = views.Fact, run.box or {}, run.scope, ctx.config.names
    given = run.signatures
    details = [
        fact("Run", (run.id,), code=True),
        fact("Commit", (words.short(run.plan.commit),), code=True),
        fact(
            "Period",
            (f"{moment(scope.start)}, to {moment(scope.end)}",),
            note=words_run.END_EXCLUDED if scope.over else words_run.LATER,
        ),
        fact(
            "Signed by",
            (
                words_run.signed_by(given.lab, names["lab"]),
                words_run.signed_by(given.auditor, names["auditor"]),
            ),
            note=words_run.TEST_KEYS if given.test_keys else "",
        ),
        fact("Started", (moment(run.created),)),
    ]
    if run.finished:
        details.append(fact("Ended", (moment(run.finished),)))
    if run.mode == "box":
        held = (
            ("Image", box.get("image_digest")),
            ("Report key", box.get("report_key")),
            ("Fingerprint of the records", (run.input or {}).get("commitment")),
        )
        details += [fact(label, (str(value),), code=True) for label, value in held if value]
    return tuple(details)
