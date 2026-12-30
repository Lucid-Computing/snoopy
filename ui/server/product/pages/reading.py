"""One version as one person reads it: its state, who signed, the comments at their lines, and the
version it is compared with. The parts of the page (header, tabs, dialogs) are built from this."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from aiab.baked.plan_ir import is_model_node, model_settings

from server.product import code, prose, views, words, words_version
from server.product.meaning import Side
from server.product.models import (
    Party,
    PendingReview,
    Person,
    ProposalRecord,
    ThreadRecord,
)
from server.product.pages import context
from server.product.pages.context import Context, SeenPlan, Typed
from server.product.pages.evidence import Evidence
from server.product.pages.plan import cannot_show, signed_parties
from server.product.prose import visible
from server.product.review import VersionState, proposal_of
from server.product.store import Damaged

AROUND = 1  # lines before and after a comment's line, in Discussion
MOST = 12  # lines of a range drawn there: the last ones


@dataclass(frozen=True)
class Placed:
    """A thread, and its line in the version shown. None: that line is not there any more."""

    record: ThreadRecord
    line: int | None
    first: int | None = None  # of a range that ends at ``line``


@dataclass(frozen=True)
class Base:
    """What the version is compared with. ``side`` None with a number: there is a version and it
    cannot be read. That is never told as a first version."""

    n: int | None
    side: Side | None
    sentence: str | None
    asked: bool  # the reader chose it
    choices: tuple[int, ...]  # every version it can be compared with, newest first


@dataclass(frozen=True)
class Reading:
    ctx: Context
    person: Person
    plan: SeenPlan
    n: int
    typed: Typed | None = None

    # ---- the version

    @property
    def href(self) -> str:
        return f"{self.plan.href}/versions/{self.n}"

    @property
    def lab(self) -> bool:
        return self.person.party == "lab"

    @cached_property
    def _read(self) -> tuple[Side | None, str | None]:
        return context.side(self.ctx, self.plan.id, self.n)

    @property
    def side(self) -> Side | None:
        return self._read[0]

    @property
    def problem(self) -> str | None:
        """Why the version cannot be shown."""
        return self._read[1]

    @cached_property
    def state(self) -> VersionState:
        return self.plan.state(self.n)

    @cached_property
    def signed(self) -> tuple[Party, ...]:
        """The parties whose signature verifies now."""
        return signed_parties(self.plan, self.n)

    @cached_property
    def proposal(self) -> ProposalRecord | None:
        return proposal_of(self.plan.proposals, self.n)

    @property
    def takes(self) -> bool:
        """People may comment, review and sign: it is the version proposed now."""
        proposal = self.proposal
        return (
            self.problem is None
            and self.state.kind in ("proposed", "changes")
            and proposal is not None
            and proposal.closed is None
            and proposal.current == self.n == self.plan.record.current
        )

    @property
    def pending(self) -> PendingReview | None:
        return self.plan.pending.get(self.n)

    @property
    def off(self) -> str | None:
        """Why this server cannot sign for the reader's organisation."""
        party = self.person.party
        return words_version.cannot_sign(
            self.ctx.signing.available(party), self.ctx.config.names[party]
        )

    # ---- the versions of the same proposal

    @cached_property
    def before(self) -> tuple[int, ...]:
        """The versions of the proposal that came before this one, oldest first."""
        came = {e.n: i for i, e in enumerate(self.arrivals) if e.n is not None}
        here = came.get(self.n, -1)
        return tuple(sorted((n for n, i in came.items() if i < here), key=came.__getitem__))

    @cached_property
    def arrivals(self) -> tuple:
        events = self.proposal.events if self.proposal else ()
        return tuple(e for e in events if e.kind in ("version", "back"))

    @property
    def replaces(self) -> int | None:
        """The version of the same proposal that this one took the place of."""
        own = [e for e in self.arrivals if e.n == self.n]
        return own[-1].replaces if own else None

    # ---- the comments

    def source(self, n: int) -> dict[str, str]:
        """The files of a version, or none of them when it cannot be read."""
        try:
            return self.ctx.store.source(self.plan.id, n)
        except (Damaged, OSError):
            return {}

    @cached_property
    def threads(self) -> tuple[Placed, ...]:
        """Those written on this version or on one before it, in the order they were written."""
        there = {self.n, *self.before}
        found = [t for t in (self.proposal.threads if self.proposal else ()) if t.n in there]
        now = self.side.source if self.side is not None else {}
        then = {n: self.source(n) for n in {t.n for t in found} - {self.n}}
        out = []
        for thread in found:
            new, line, first = now.get(thread.file), None, None
            if thread.n == self.n:
                line = thread.line if new is not None else None
                first = thread.first
            elif new is not None and (old := then[thread.n].get(thread.file)) is not None:
                line, first = _follow(code.follow(old, new), thread)
            out.append(Placed(thread, line, first))
        return tuple(out)

    @property
    def still_open(self) -> int:
        """Comments someone can still resolve: none once the discussion is closed."""
        return sum(placed.record.open for placed in self.threads) if self.takes else 0

    def comment(self, who: Person, at: str, body: str) -> views.Comment:
        org = self.ctx.config.names[who.party]
        return views.Comment(
            visible(who.name), context.initials(who.name), org, who.party, at, prose.html(body)
        )

    def thread(self, placed: Placed, in_code: bool) -> views.Thread:
        """``in_code``: it stands under its line, so it needs no lines of its own."""
        record, line = placed.record, placed.line
        first = placed.first if line is not None else record.first
        address = f"{self.href}/threads/{record.id}"
        written = None
        if record.n != self.n:
            written = f"Written on version {record.n}, {words.lines(record.line, record.first)}."
        reply = resolve = None
        if self.takes:
            reply = views.Action("post", "Reply", f"{address}/replies", busy="Sending")
        if self.takes and record.open:
            resolve = views.Action("post", "Resolve", f"{address}/resolve", look="quiet")
        count = len(record.comments)
        folded = f"Resolved, {words_version.comments(count)}" if not record.open else None
        typed = self.typed
        draft = typed.text if typed and (typed.form, typed.thread) == ("reply", record.id) else ""
        link = None
        if line is not None and not in_code:
            where = f"{self.href}#{code.anchor(record.file)}-L{line}"
            link = views.Link("Open in Changes", where)
        return views.Thread(
            id=record.id,
            place=words.place(visible(record.file), line or record.line, first=first),
            written_on=written,
            excerpt=None if in_code else self._around(placed),
            open=record.open,
            folded=folded,
            comments=tuple(self.comment(c.by, c.at, c.body) for c in record.comments),
            reply=reply,
            resolve=resolve,
            code=link,
            draft=draft,
            lines=words.lines(line or record.line, first).capitalize(),
        )

    def _around(self, placed: Placed) -> views.Excerpt:
        """The line, or the lines of its range, and their neighbours: of this version, or of
        the one it was written on when the line is gone. The line itself is kept with the
        comment, so it is always there."""
        record, at = placed.record, placed.line or placed.record.line
        n = self.n if placed.line is not None else record.n
        lines = code.split(self.source(n).get(record.file, ""))
        since = placed.first if placed.line is not None else record.first
        first, title = max(1, (since or at) - AROUND), None
        if since is not None and at - since >= MOST:
            first, title = at - MOST + 1, f"The last {MOST} of {at - since + 1} lines"
        text = lines[first - 1 : at + AROUND]
        if at > len(lines) or lines[at - 1] != record.text:
            text, first = [record.text], at
        rows = code.excerpt(text, first, at, record.file, since)
        place = words.place(visible(record.file), at, first=since)
        return views.Excerpt(visible(record.file), place, False, (views.Hunk(title, rows),))

    # ---- what it is compared with

    def base(self, asked: int | None) -> Base:
        """The version asked for, else the agreed one this proposal starts from, else the last
        one the reader's organisation signed or reviewed, else the one this version replaced."""
        proposal, party = self.proposal, self.person.party
        acts = [
            e.n
            for e in (proposal.events if proposal else ())
            if e.kind in ("signed", "reviewed") and e.by and e.by.party == party
        ]
        read = next((n for n in reversed(acts) if n in self.before), None)
        found = {
            "asked": asked,
            "agreed": proposal.base if proposal else None,
            "read": read,
            "replaced": self.replaces,
        }
        choices = tuple(
            ref.n
            for ref in reversed(self.plan.record.versions)
            if ref.n != self.n and (ref.n < self.n or ref.n in (*list(found.values())[1:],))
        )
        why, n = next(((why, n) for why, n in found.items() if n in choices), ("", None))
        if n is None:
            return Base(None, None, None, False, choices)
        side = earlier_side(self.ctx, self.plan.id, n)
        sentence = words_version.compared_with(n, why)
        if side is None:
            sentence = words_version.no_comparison(n)
        return Base(n, side, sentence, why == "asked", choices)

    def evidence(self, base: Base) -> Evidence:
        assert self.side is not None
        return Evidence(self.side, self.href, base.side, base.n if base.asked else None)

    def choices(self, base: Base, address: str, **kept: str) -> tuple[views.BaseChoice, ...]:
        more = "".join(f"&{key}={value}" for key, value in kept.items())
        out = []
        for n in base.choices:
            text = words_version.base_name(n, self.plan.state(n))
            if cannot_show(self.ctx, self.plan, n):
                text = f"Version {n}, cannot be shown"
            out.append(views.BaseChoice(n, text, f"{address}?base={n}{more}", n == base.n))
        return tuple(out)


def _follow(where: dict[int, int], thread: ThreadRecord) -> tuple[int | None, int | None]:
    """The lines of a thread in a later text: its last one and, for a range, its first. A range
    is there only when each of its lines is, one after the other."""
    line = where.get(thread.line)
    if line is None or thread.first is None:
        return line, None
    length = thread.line - thread.first
    if any(where.get(thread.first + k) != line - length + k for k in range(length)):
        return None, None
    return line, line - length


def earlier_side(ctx: Context, plan_id: str, n: int) -> Side | None:
    """A version to compare with. It was read under the trust file of its day: a model the box
    dropped since must not hide what changed, and least of all a change of model."""
    side, _ = context.side(ctx, plan_id, n)
    if side is not None:
        return side
    try:
        nodes: Sequence[dict] = json.loads(ctx.store.plan_bytes(plan_id, n))["nodes"]
        asked = [model_settings(node)["id"] for node in nodes if is_model_node(node)]
        settings = dict(ctx.trust["model"])
    except (Damaged, ValueError, KeyError, TypeError):
        return None
    for name in dict.fromkeys(asked):
        trust = dict(ctx.trust) | {"model": {**settings, "id": name}}
        side, _ = context.side(ctx, plan_id, n, trust)
        if side is not None:
            return side
    return None
