"""Connect a repository: the form and the four checks. Once connected, the page is the plan's."""

from __future__ import annotations

from server.product import build, raw, views, words
from server.product.models import Person
from server.product.pages import context
from server.product.pages import plan as plan_pages
from server.product.pages.context import Context
from server.product.sync import STAGES, Job

MAIN = "main"  # the branch a form starts with


def connect(
    ctx: Context,
    person: Person,
    job: Job | None,
    typed: tuple[str, str, str] = ("", "", ""),
    said: raw.Message | None = None,
    field: str = "",
    cancel: str = "/plans",
) -> views.ConnectPage:
    """``typed`` (address, branch, folder), ``said`` and ``field``: the form again, with what was
    refused before any check. ``cancel``: the page the form was opened from. Once connected:
    ``context.Moved`` to the plan, which says so."""
    state = "form"
    if job is not None:
        typed = (job.url, job.branch, job.folder)
        if job.plan_id is not None and job.error is None:
            raise context.Moved(_connected(ctx, person, job.plan_id))
        elif job.error is None:
            state = "checking"
        elif any(stage.state == "failed" for stage in job.stages):
            state = "failed"
        else:  # it ended before its first check: the server restarted
            said = words.not_connected(job.error, job.info)
    url, branch, folder = typed
    branch = branch or MAIN
    auditor = ctx.config.names["auditor"]
    checking = state == "checking"
    return views.ConnectPage(
        frame=context.frame(
            ["Connect a repository"],
            (views.Link("Plans", "/plans"), views.Link("Connect a repository")),
            refresh=1 if checking else 30,
            reload=2 if checking else None,
        ),
        state=state,  # type: ignore[arg-type]
        lead=words.lead(auditor),
        url=url,
        branch=branch,
        folder=folder,
        hint=words.address_hint(bool(ctx.config.file_roots)),
        private_help=words.PRIVATE,
        auditor=f"Auditor: {auditor}",
        submit=(
            views.Action(
                "post",
                "Connect repository",
                "/connect",
                look="main",
                beam=True,
                busy="Connecting",
                replace=True,
            )
            if state in ("form", "failed")
            else None
        ),
        cancel=views.Action("link", "Cancel", cancel, look="quiet"),
        checks=_checks(ctx, person, job, branch),
        error=context.message(said),
        error_field=field,  # type: ignore[arg-type]
        reasons=plan_pages.reasons(job.reasons) if job is not None and job.reasons else (),
    )


def _connected(ctx: Context, person: Person, plan_id: str) -> str:
    """Where a connection that ended well leads: its plan, with the answer "Connected"."""
    plan = context.open_plan(ctx, person, plan_id)
    return f"{plan.href}?m=connected" if plan is not None else "/plans"  # None: removed since


def _checks(ctx: Context, person: Person, job: Job | None, branch: str) -> tuple:
    """The four lines, there from the start. After a failed one nothing more is checked: the
    others stay ``waiting``, and the page's state says that they are not done."""
    states = {stage.key: stage for stage in job.stages} if job is not None else {}
    lines = []
    for n, key in enumerate(STAGES, 1):
        stage = states.get(key)
        state = stage.state if stage is not None else "waiting"
        info = stage.info if stage is not None else {}
        failed = job is not None and state == "failed"
        lines.append(
            views.CheckStep(
                n,
                context.shown(words.connect_stage(key, state, info, branch)),
                state,
                _why(job) if failed else None,
                _taken(ctx, person, job) if failed else None,
            )
        )
    return tuple(lines)


def _why(job: Job) -> str:
    """Why this check failed. A build or a box that refused gives its reasons apart."""
    files = [reason.file for reason in job.reasons if reason.message != build.MORE]
    if job.error in ("build", "box") and files:
        refused = "The box would refuse this plan. " if job.error == "box" else ""
        found = words.to_fix(files, more=len(files) < len(job.reasons))
        return context.shown(f"{refused}{found} {words.NOTHING_CONNECTED}")
    return context.shown(words.not_connected(job.error or "", job.info).text)


def _taken(ctx: Context, person: Person, job: Job) -> views.Obj | None:
    """The plan that has this id already."""
    if job.error != "taken":
        return None
    plan = context.open_plan(ctx, person, job.info.get("plan_id", ""))
    return context.plan_obj(ctx, plan) if plan is not None else None
