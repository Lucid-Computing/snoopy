"""The list of plans, and a plan as a card, for Home too."""

from __future__ import annotations

from server.product import counts, meaning, views, words, words_home
from server.product.models import Person
from server.product.pages import context, shell
from server.product.pages.context import Context, SeenPlan


def connect_action(first: bool) -> views.Action:
    """ "Connect a repository": the page's main action while there is no plan."""
    look = "main" if first else "plain"
    return views.Action("link", "Connect a repository", "/connect", look=look, beam=first)


def plans(ctx: Context, person: Person) -> views.PlansPage:
    found, unread, _ = context.all_plans(ctx, person)
    lab, nothing = person.party == "lab", not found and not unread
    empty = None
    if nothing:
        text = words_home.no_plan(person.party, ctx.config.names)
        empty = views.Empty(text, connect_action(True) if lab else None)
    return views.PlansPage(
        frame=context.frame(["Plans"]),
        connect=connect_action(False) if lab and not nothing else None,
        unreadable=words_home.unreadable(unread),
        cards=tuple(card(ctx, person, plan) for plan in found),
        empty=empty,
    )


def card(ctx: Context, person: Person, plan: SeenPlan) -> views.PlanCard:
    """``steps`` 0: the version cannot be read, so its steps are not known."""
    side = context.side(ctx, plan.id, plan.shown)[0]
    stands = plan.standing
    proposed = stands.n if stands is not None and stands.waits_on else None
    changes = stands is not None and stands.state == "requested"
    seal = context.seal_of(ctx, plan, plan.shown)
    return views.PlanCard(
        obj=context.plan_obj(ctx, plan),
        title=plan.title,
        seal=context.agreed_seal(ctx, plan),
        state=words_home.plan_state(plan.agreed, side is not None, proposed, changes),
        pills=words_home.plan_pills(
            plan.agreed, side is not None, proposed, changes, plan.yours(person)
        ),
        n=plan.shown,
        digest=seal.digest or "",
        failed=words.not_usable(plan.failing) if plan.failing is not None else None,
        needs=bool(shell.needs(ctx, person, plan)),
        changed_at=context.changed_at(plan),
        steps=len(side.plan["nodes"]) if side is not None else 0,
        leaves=(
            words.values(len(meaning.leaves(side).values))
            if side is not None
            else words_home.NO_VALUES
        ),
        reads=(
            context.shown(counts.log_step(side.plan)["config"]["source"])
            if side is not None
            else None
        ),
    )
