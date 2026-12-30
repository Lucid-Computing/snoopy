"""The frame around every page: the sidebar, and what needs this person. The number beside Home
is the number of cards of ``needs``, over every plan."""

from __future__ import annotations

from dataclasses import replace

from server.product import views, words, words_home
from server.product.config import test_keys
from server.product.meaning import inline
from server.product.models import Person, RunRecord
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan, initials, org
from server.product.runs import claims


def shell(ctx: Context, person: Person, active: str, theme: str) -> views.Shell:
    """``assets`` is set by render.py."""
    plans, _, runs = context.all_plans(ctx, person)
    going = [run for run in runs if run.status == "running"]
    return views.Shell(
        org=org(ctx, person.party),
        other=org(ctx, words.OTHER[person.party]),
        person=person.name,
        initials=initials(person.name),
        active=active,  # type: ignore[arg-type]
        needs=sum(len(needs(ctx, person, plan)) for plan in plans),
        running=len(going),
        running_face=_running_face(going),
        box=_box_line(ctx, runs),
        demo=ctx.config.run_mode == "demo",
        test_keys=test_keys(ctx.settings, ctx.trust),
        synthetic=ctx.config.synthetic_logs,
        theme=theme,  # type: ignore[arg-type]
        assets=0,
    )


def _running_face(going: list[RunRecord]) -> views.BoxFace | None:
    """The face of the newest run in progress; an outline only when all of them are simulated."""
    if not going:
        return None
    simulated = all(run.mode == "demo" for run in going)
    newest = going[0] if simulated else next(run for run in going if run.mode != "demo")
    return context.run_face(newest)


def box_line(ctx: Context) -> views.BoxLine:
    return _box_line(ctx, ctx.runs.list())


def _box_line(ctx: Context, runs: list[RunRecord]) -> views.BoxLine:
    if ctx.config.run_mode == "demo":
        return views.BoxLine("none", words.NO_BOX)
    last = next((run for run in runs if claims(run).attested), None)
    if last is None:
        return views.BoxLine("unattested", words.NOT_ATTESTED)
    when = next(s.finished for s in last.stages if s.key == "attest") or last.created
    return views.BoxLine("attested", words.attested(claims(last).box_release, when))


def first_lit(cards: list[views.NeedCard]) -> tuple[views.NeedCard, ...]:
    """The cards of several plans as Home shows them: the first one has the beam."""
    return tuple(replace(card, beam=not i) for i, card in enumerate(cards))


# ---------------------------------------------------------------- what needs this person


def needs(ctx: Context, person: Person, plan: SeenPlan) -> tuple[views.NeedCard, ...]:
    """What this person has to do on this plan: Home's cards. Their own review in progress is
    one, for them alone."""
    found = _of_lab(ctx, person, plan) if person.party == "lab" else _of_auditor(ctx, person, plan)
    return first_lit([*found, *_to_run(ctx, plan)])


def _card(
    plan: SeenPlan,
    key: str,
    said: words_home.Card,
    obj: views.Obj,
    quote: str | None = None,
    failed: bool = False,
    n: int | None = None,
) -> views.NeedCard:
    """``n``: the version the card is about, named by its number and its digest."""
    digest = (obj.seal.digest if n and obj.seal else None) or ""
    key = f"need-{plan.id}-{key}"
    return views.NeedCard(key, *said, quote, failed, obj, False, n=n or 0, digest=digest)


def _of_lab(ctx: Context, person: Person, plan: SeenPlan) -> list[views.NeedCard]:
    names, branch, cards = ctx.config.names, plan.record.repository.branch, []
    if plan.failing is not None:
        said = words_home.commit_card(plan.failing, names, bool(ctx.config.poll_seconds))
        obj = context.commit_obj(plan, plan.failing.sha)
        cards.append(_card(plan, "commit", said, obj, failed=True))
    stands = plan.standing
    said = None
    if stands is not None and stands.waits_on:
        if stands.state == "requested":
            key, said = "changes", words_home.request_card(stands.n, branch, names)
        elif not usable(ctx, plan, stands.n):  # whoever has signed: it can never be agreed
            key, said = "replace", words_home.unusable_card(stands.n, branch)
        elif plan.yours(person):
            key, said = "sign", words_home.sign_card(stands, names)
    if said is not None and stands is not None:
        obj = context.version_obj(ctx, plan, stands.n)
        cards.append(_card(plan, f"{key}-{stands.n}", said, obj, n=stands.n))
    return cards


def _of_auditor(ctx: Context, person: Person, plan: SeenPlan) -> list[views.NeedCard]:
    cards, stands = [], plan.standing
    for n, own in sorted(plan.pending.items(), reverse=True):
        # An empty review of a version that is no longer proposed holds nothing to finish.
        if own.comments or (plan.yours(person) and stands is not None and stands.n == n):
            said = words_home.own_review_card(n, len(own.comments))
            obj = context.version_obj(ctx, plan, n, tab="code")
            cards.append(_card(plan, f"review-{n}", said, obj, n=n))
    if plan.yours(person) and stands is not None and stands.n not in plan.pending:
        n = stands.n
        if usable(ctx, plan, n):
            said = words_home.review_card(stands, ctx.config.names)
            commit = plan.commit_of(n)
            quote = inline(commit.subject, words.MAX_TITLE) if commit is not None else None
            obj = context.version_obj(ctx, plan, n)
            cards.append(_card(plan, f"read-{n}", said, obj, quote, n=n))
    return cards


def _to_run(ctx: Context, plan: SeenPlan) -> list[views.NeedCard]:
    """The agreed version has no result yet, and a run of it could start now. The data it runs
    over is chosen when the run starts, so nothing here waits for that choice."""
    if not plan.agreed or plan.ran:
        return []
    tried = [run for run in plan.runs if run.plan.n == plan.agreed]
    if any(run.status == "running" for run in tried):
        return []
    if ctx.runs.ready(plan.id) is not None:
        return []
    said = words_home.run_card(plan.agreed, bool(tried))
    return [_card(plan, "run", said, context.plan_obj(ctx, plan), n=plan.agreed)]


def usable(ctx: Context, plan: SeenPlan, n: int) -> bool:
    """Its stored files give its digest and the box accepts it: it can be read, signed, run."""
    return context.side(ctx, plan.id, n)[0] is not None


# ---------------------------------------------------------------- what waits on the others


def waits(ctx: Context, person: Person, plan: SeenPlan) -> tuple[views.WaitRow, ...]:
    """What this person's organisation did, and what it waits for."""
    names, stands = ctx.config.names, plan.standing
    if stands is None or not stands.waits_on:
        return ()
    n, given = stands.n, stands.signatures[person.party]
    if person.party == "auditor" and stands.request is not None:
        text = words_home.request_row(stands.request, person, names)
    elif not usable(ctx, plan, n):  # a new version is needed, and only the lab makes one
        if person.party == "lab":
            return ()
        text = words_home.unusable_row(n, person, names)
    elif given is not None and not plan.yours(person):
        text = words_home.signed_row(n, given, person, names)
    else:
        return ()
    return (views.WaitRow(text, context.version_obj(ctx, plan, n)),)
