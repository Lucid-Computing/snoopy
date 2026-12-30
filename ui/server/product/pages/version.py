"""The review of a version: its header, on both tabs, and the tab that was asked for."""

from __future__ import annotations

from dataclasses import replace

from server.product import prose, views, words_version
from server.product.models import Person
from server.product.pages import (
    code_tab,
    context,
    discussion,
    plan_settings,
    signing_block,
    summary,
)
from server.product.pages.context import Context, Typed
from server.product.pages.plan import pill, subject_of
from server.product.pages.reading import Reading
from server.product.pages.signing_block import DISCARD, FINISH
from server.product.prose import visible

SEEN = ("proposed", "changes")  # what a page drawn while signing was on sends as ?seen=
TITLES = {"changes": "", "discussion": "Discussion"}


def version(
    ctx: Context,
    person: Person,
    plan_id: str,
    n: int,
    tab: str,
    *,
    base: int | None = None,
    show: str | None = None,
    dialog: str = "",
    seen: str | None = None,
    typed: Typed | None = None,
) -> views.VersionPage | None:
    """``tab``: changes or discussion. ``typed``: what a refused form held. ``seen``: the state
    in which the open page was drawn."""
    plan = context.open_plan(ctx, person, plan_id)
    if plan is None or plan.ref(n) is None:
        return None
    at = Reading(ctx, person, plan, n, typed)
    if at.problem is not None or tab not in TITLES:
        tab = "discussion"
    name = f"Version {n}"
    parts = [part for part in (TITLES[tab], name, plan.short) if part]
    against = at.base(base) if tab == "changes" else None
    return views.VersionPage(
        frame=context.frame(parts, context.plan_crumbs(plan, "versions", name)),
        head=_head(at, tab, dialog, seen),
        tab=tab,  # type: ignore[arg-type]
        summary=summary.tab(at, against) if against is not None else None,
        code=code_tab.tab(at, against, show) if against is not None else None,
        discussion=discussion.tab(at) if tab == "discussion" else None,
    )


# ---------------------------------------------------------------- the header


def _head(at: Reading, tab: str, dialog: str, seen: str | None) -> views.VersionHead:
    ctx, plan, n, state = at.ctx, at.plan, at.n, at.state
    pending = at.pending if not at.lab else None
    off = seen in SEEN and state.kind == "replaced"
    status = at.problem or words_version.version_status(
        state,
        n,
        at.signed,
        at.person,
        ctx.config.names,
        branch=plan.record.repository.branch,
        current=plan.record.current,
        pending=len(pending.comments) if pending is not None and at.takes else None,
        off=at.off,
    )
    yours, action = _move(at, tab)
    signs = action is not None and action.dialog == "sign"
    drawn = seen if off else state.kind if at.takes else "other"
    return views.VersionHead(
        plan_id=plan.id,
        n=n,
        title=f"Version {n}",
        seal=context.seal_of(ctx, plan, n),
        pill=pill("damaged" if at.problem else state.kind),
        subject=subject_of(plan.commit_of(n)),
        status=status,
        yours=yours,
        action=action,
        signatures=signing_block.signature_line(at),
        notices=_notices(at, off),
        request=_request(at),
        tabs=_tabs(at, tab),
        seen=drawn or "other",
        off=off,
        sign=signing_block.dialog(at, dialog == "sign") if signs else None,
        finish=signing_block.finish(at, dialog == "finish") if pending is not None else None,
        discard=signing_block.discard(at, dialog == "discard") if pending is not None else None,
        digest=ref.digest if (ref := plan.ref(n)) is not None else "",
        browse=None if at.problem else _browse(at),
        own_signature=signing_block.own_signature(at),
    )


def _browse(at: Reading) -> views.Link:
    """The way to the Plan tab at this version: the one link out of a review."""
    plan, n = at.plan, at.n
    return views.Link(
        f"Browse the plan at version {n}", plan.href if n == plan.shown else f"{plan.href}?v={n}"
    )


def _tabs(at: Reading, tab: str) -> tuple[views.Tab, views.Tab]:
    talk = words_version.discussion_tab(at.still_open)
    return (
        views.Tab("changes", "Changes", at.href, tab == "changes"),
        views.Tab("discussion", talk, f"{at.href}/discussion", tab == "discussion"),
    )


def _move(at: Reading, tab: str) -> tuple[bool, views.Action | None]:
    """Whether the version waits on the reader's organisation, and the one main action."""
    if at.problem is not None:
        return at.pending is not None and not at.lab, None
    if at.state.kind == "agreed":
        first = not at.plan.ran
        look = "main" if first else "plain"
        return first, views.Action("link", "New run", f"{at.plan.href}/runs/new", look=look)
    if not at.takes:
        return at.pending is not None and not at.lab, None
    if at.pending is not None and not at.lab:
        return True, FINISH
    if at.state.kind == "changes":
        return at.lab, None
    if at.person.party in at.signed:
        if len(at.signed) == 2:
            return False, None
        note = words_version.NO_MAIL
        return False, views.Action("copy", "Copy link", at.href, note=note)
    if not at.lab:
        return True, views.Action(
            "post",
            "Start review",
            f"{at.href}/review",
            look="main",
            busy="Starting",
            replace=tab == "changes",
        )
    if at.off is not None:
        return False, None
    return True, views.Action(
        "dialog", f"Sign version {at.n}", "?dialog=sign", look="main", dialog="sign"
    )


# ---------------------------------------------------------------- the notices


def _notices(at: Reading, off: bool) -> tuple[views.Notice, ...]:
    ctx, plan, n, state = at.ctx, at.plan, at.n, at.state
    names, later = ctx.config.names, state.replaced_by
    left = at.pending if not at.lab and not at.takes else None
    out = []
    if later is not None and (off or left is None):
        text = words_version.replaced_notice(later)
        if off:
            text = words_version.replaced_while_open(later, n, state.replaced_at or "")
        out.append(views.Notice("notice-replaced", text, context.version_obj(ctx, plan, later)))
    if left is not None:
        out.append(_left(at, len(left.comments)))
    before = at.replaces
    if at.takes and before is not None:
        came = any(one.record.open and one.record.n != n for one in at.threads)
        out.append(
            views.Notice(
                "notice-continues",
                words_version.continues(n, before, came),
                out=views.Link(
                    f"Show the changes since version {before}", f"{at.href}?base={before}"
                ),
            )
        )
        asked = plan.state(before).request
        if asked is not None and asked.answered_by == n:
            who = names["auditor"] if at.lab else "You"
            text = words_version.answers_request(who, before, n)
            obj = context.version_obj(ctx, plan, before)
            out.append(views.Notice("notice-request", text, obj))
    if at.lab and plan.failing is not None and n == plan.record.current:
        text = words_version.newest_failed(plan.failing, n)
        obj = context.commit_obj(plan, plan.failing.sha)
        out.append(views.Notice("notice-commit", text, obj))
    return tuple(out)


def _left(at: Reading, count: int) -> views.Notice:
    """A review in progress on a version that takes none any more."""
    later = at.state.replaced_by
    send = views.Action(
        "post",
        "Send comments",
        f"{at.href}/review/finish",
        fields=(("outcome", "comment"),),
        busy="Sending",
    )
    return views.Notice(
        "notice-review",
        at.problem or words_version.review_left(count),
        context.version_obj(at.ctx, at.plan, later) if later is not None else None,
        actions=(send, DISCARD) if count else (DISCARD,),
    )


# ---------------------------------------------------------------- the request for changes


def _request(at: Reading) -> views.RequestBlock | None:
    asked = at.state.request
    if asked is None:
        return None
    ctx, names = at.ctx, at.ctx.config.names
    review = next(
        (
            one
            for p in at.plan.proposals
            for one in p.reviews
            if one.id == asked.review and one.n == at.n
        ),
        None,
    )
    stands = asked.state == "open" and at.state.kind == "changes"
    count = at.still_open
    answered = asked.answered_by
    block = views.RequestBlock(
        id=asked.id,
        open=stands,
        title="Changes requested",
        who=f"{visible(asked.by.name)}, {names['auditor']}",
        at=asked.at,
        text=prose.html(review.body if review is not None else ""),
        comments=words_version.open_line(count) if stands else None,
        ended=None if stands else words_version.request_ended(asked),
        ended_obj=context.version_obj(ctx, at.plan, answered) if answered is not None else None,
        todo=None,
        check=None,
        out=None,
        withdraw=None,
        copy=None,
    )
    if not stands:
        return block
    if at.lab:
        following = max(ref.n for ref in at.plan.record.versions) + 1
        link = None
        if count:
            text = f"Open the {words_version.comments(count, 'open')} in Discussion"
            link = views.Link(text, f"{at.href}/discussion")
        return replace(
            block,
            todo=words_version.to_do(at.plan.record.repository.branch, following),
            check=plan_settings.check_line(ctx, at.plan),
            out=link,
        )
    address = f"{at.href}/requests/{asked.id}/withdraw"
    return replace(
        block,
        todo=words_version.waiting_for_push(names["lab"]),
        withdraw=views.Action("post", "Withdraw request", address, busy="Withdrawing"),
        copy=views.Action("copy", "Copy link", at.href),
    )
