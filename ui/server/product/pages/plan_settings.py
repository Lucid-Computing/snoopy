"""A plan's Settings tab: its repository and its removal. And the line of the last check, which
other pages show too. The data a run reads is chosen on New run, not here."""

from __future__ import annotations

from dataclasses import replace

from server.product import views, words
from server.product.models import Person
from server.product.pages import context
from server.product.pages import plan as plan_pages
from server.product.pages.context import Context, SeenPlan


def plan_settings(
    ctx: Context, person: Person, plan_id: str, dialog: str = ""
) -> views.PlanSettingsPage | None:
    plan = context.open_plan(ctx, person, plan_id)
    if plan is None or person.party != "lab":
        return None
    where, kept = plan.record.repository, bool(ctx.store.signed(plan.id))
    return views.PlanSettingsPage(
        frame=context.frame(["Settings", plan.short], context.plan_crumbs(plan, "", "")),
        head=plan_pages.head(ctx, person, plan, "settings"),
        repository=where.shown,
        branch=where.branch,
        folder=where.folder or "/",
        check=check_line(ctx, plan, long=True),
        remove=None if kept else _remove(plan, dialog == "remove"),
        kept=words.KEPT if kept else None,
    )


def _remove(plan: SeenPlan, open: bool) -> views.ConfirmDialog:
    return views.ConfirmDialog(
        id="remove",
        title=f"Remove {plan.id}?",
        text=words.remove_text(len(plan.record.versions)),
        confirm=views.Action(
            "post",
            "Remove plan",
            f"{plan.href}/remove",
            look="danger",
            busy="Removing",
            replace=True,
        ),
        open=open,
    )


def check_line(
    ctx: Context, plan: SeenPlan, answer: views.Message | None = None, long: bool = False
) -> views.CheckLine:
    """Lab only: the time of the last check and its button. ``long``: with the date, and how
    often Snoopy checks. ``routes.base`` puts the answer of the button in it. A last check that
    did not get the newest commit says so in place of its time."""
    check, seconds = plan.record.check, ctx.config.poll_seconds
    text = words.checked(check.at, seconds, long)
    if check.at and not check.ok:
        text = words.unreached(plan.record).text
        text = f"{text} {words.polling(seconds)}" if long else text
    action = views.Action(
        "post",
        "Check for new commits",
        f"{plan.href}/check",
        look="quiet",
        busy="Checking",
        replace=True,
    )
    return views.CheckLine(text, action, answer)


def with_its_version(
    ctx: Context, person: Person, plan_id: str, code: str, answer: views.Message | None
) -> views.Message | None:
    """The answer of "Check for new commits", ending with the version it is about."""
    if answer is None or answer.obj is not None or code not in ("check-built", "check-back"):
        return answer
    plan = context.open_plan(ctx, person, plan_id)
    newest = next((c for c in plan.commits if c.sha == plan.record.head), None) if plan else None
    if plan is None or newest is None or newest.version is None:
        return answer
    return replace(answer, obj=context.version_obj(ctx, plan, newest.version))
