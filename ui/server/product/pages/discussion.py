"""The Discussion tab: everything said about a proposal, in order. What was said on the versions
before this one is folded above it."""

from __future__ import annotations

from dataclasses import replace

from server.product import prose, views, words_version
from server.product.models import Event, ReviewPass, ThreadRecord
from server.product.pages import context
from server.product.pages.reading import Placed, Reading
from server.product.prose import visible

KINDS = {  # an event to the kind of its entry
    "version": "proposed",
    "back": "back",
    "reviewed": "review",
    "comment": "comment",
    "thread": "line",
    "signed": "signed",
    "withdrew": "withdrew",
    "agreed": "agreed",
    "reverted": "ended",
    "resolved": "resolved",
}


def tab(at: Reading) -> views.DiscussionTab:
    typed = at.typed if at.typed and at.typed.form == "comment" else None
    placed = {one.record.id: one for one in at.threads}
    # A comment of a version before, whose line is not in this one, has a list of its own while
    # it is open. Resolved here, it stays in its place as one line.
    events = at.proposal.events if at.proposal else ()
    here = {event.thread for event in events if event.kind == "resolved" and event.n == at.n}
    moved = [
        one
        for one in at.threads
        if one.line is None and one.record.n != at.n and (one.record.open or one.record.id in here)
    ]
    for one in moved:
        placed.pop(one.record.id)
    entries = _entries(at, at.n, placed)
    earlier = [entry for n in at.before for entry in _entries(at, n, placed)]
    comment = closed = None
    if at.takes:
        comment = views.Action("post", "Comment", f"{at.href}/comments", busy="Sending")
    else:
        closed = at.problem or words_version.discussion_closed(at.state, at.n)
    alone = all(entry.kind in ("proposed", "back") for entry in entries)
    return views.DiscussionTab(
        earlier=words_version.earlier(at.before, len(earlier)) if earlier else None,
        earlier_entries=tuple(earlier),
        entries=tuple(entries),
        empty=words_version.nothing_said(at.n) if alone and not moved else None,
        moved=tuple(at.thread(one, in_code=False) for one in moved),
        comment=comment,
        draft=typed.text if typed else "",
        error=typed.error if typed else None,
        closed=closed,
    )


def _entries(at: Reading, n: int, placed: dict[str, Placed]) -> list[views.Entry]:
    """What happened on version ``n`` of this proposal, oldest first. ``placed``: the threads
    that are not listed elsewhere."""
    proposal = at.proposal
    if proposal is None:
        return []
    out, later = [], None
    for event in proposal.events:
        if event.kind in ("version", "back"):
            if event.n == n:
                later = None
            elif event.replaces == n:
                later = event
        if event.kind == "reverted":  # its ``n`` is the version gone back to
            mine = n == proposal.current
        else:
            mine = event.n == n
        if mine and (entry := _entry(at, event, placed)):
            out.append(entry)
    if later is not None and n == at.n:
        out.append(_replaced(at, later))
    return out


def _entry(at: Reading, event: Event, placed: dict[str, Placed]) -> views.Entry | None:
    kind = KINDS.get(event.kind)
    if kind is None or (event.kind == "signed" and event.review):
        return None  # the review it finished tells it: "Approved and signed"
    names, review = at.ctx.config.names, _review(at, event)
    who = visible(event.by.name) if event.by else None
    entry = views.Entry(
        id=event.id,
        kind=kind,  # type: ignore[arg-type]
        at=event.at,
        text=words_version.told(event, names, review, _thread(at, event)),
        who=who,
        initials=context.initials(who) if who else None,
        party=event.by.party if event.by else None,
        pill=None,
        body=prose.html(event.body) if event.body.strip() else None,
        threads=(),
        obj=None,
        org=names[event.by.party] if event.by else "",
    )
    if event.kind == "thread":
        found = placed.get(event.thread or "")
        return replace(entry, threads=(at.thread(found, in_code=False),)) if found else entry
    if review is not None:
        text, tone = words_version.OUTCOMES[review.outcome]
        return replace(
            entry,
            pill=views.Pill(text, tone),  # type: ignore[arg-type]
            body=prose.html(review.body) if review.body.strip() else None,
            threads=tuple(
                at.thread(placed[one], in_code=False) for one in review.threads if one in placed
            ),
        )
    return entry


def _thread(at: Reading, event: Event) -> ThreadRecord | None:
    threads = at.proposal.threads if at.proposal else ()
    return next((one for one in threads if one.id == event.thread), None)


def _review(at: Reading, event: Event) -> ReviewPass | None:
    if event.kind != "reviewed" or at.proposal is None:
        return None
    return next((one for one in at.proposal.reviews if one.id == event.review), None)


def _replaced(at: Reading, event: Event) -> views.Entry:
    later = event.n or 0
    return views.Entry(
        id=event.id,
        kind="replaced",
        at=event.at,
        text=words_version.replaced_entry(later, at.n),
        who=None,
        initials=None,
        party=None,
        pill=None,
        body=None,
        threads=(),
        obj=context.version_obj(at.ctx, at.plan, later, tab="discussion"),
    )
