"""A plan's tabs Plan and Reviews, a commit that did not build, and everything about a version's
review: its two tabs, its comments, requests for changes, and signatures."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

from server import plan_view as pv
from server.product import access, views, words, words_version
from server.product.activity import comments_of
from server.product.code import anchor
from server.product.models import Person
from server.product.pages import plan as plan_pages
from server.product.pages import plan_settings
from server.product.pages import version as version_page
from server.product.pages.context import Moved, Typed
from server.product.review import version_state
from server.product.routes import old
from server.product.routes.base import (
    Auditor,
    Both,
    Lab,
    Number,
    PendingId,
    PlanId,
    RequestId,
    Sha,
    Text,
    ThreadId,
    address,
    answer,
    asked_from,
    back,
    download,
    go,
    has_version,
    known,
    number,
    plain,
    said,
)
from server.product.signing import key_name
from server.product.store import Damaged, Refused

if TYPE_CHECKING:
    from server.product import Product

NO_SUCH = ("no_thread", "no_comment", "no_request")  # what the address names is not there
TABS = {"discussion": "discussion"}
ACTS = (  # the codes of ``?m=`` that ``acted`` knows
    "review-started",
    "review-sent",
    "changes-requested",
    "review-discarded",
    "request-withdrawn",
    "comment-added",
    "signed",
    "agreed",
)


def acted(product: Product, person: Person, plan_id: str, n: int, code: str) -> str | None:
    """What an act on this version did. The address says which one; the sentence is given only
    when what is stored agrees, since anybody can write an address or keep one."""
    plan, proposals = product.store.plan(plan_id), product.store.proposals(plan_id)
    if plan is None:
        return None
    names, state = product.config.names, version_state(plan, proposals, n)
    if code in ("signed", "agreed"):
        held = product.signing.signatures(plan_id, n)
        if state.kind == "agreed" and code == "agreed":
            return words_version.signed_answer(True, n, names, person.party)
        waits = state.kind == "proposed" and sum(1 for one in held.values() if one) == 1
        if code == "signed" and waits and held[person.party]:
            return words_version.signed_answer(False, n, names, person.party)
        return None
    if code == "comment-added":
        said_here = (
            event.kind == "comment" and (event.n, event.by) == (n, person)
            for proposal in proposals
            for event in proposal.events
        )
        return words_version.COMMENT_ADDED if any(said_here) else None
    if person.party != "auditor":
        return None
    if code == "request-withdrawn":
        ended = state.request is not None and state.request.ended_how == "withdrew"
        return words_version.request_withdrawn(n) if ended and state.kind == "proposed" else None
    if code == "changes-requested":
        if state.kind != "changes":
            return None
        return words_version.changes_requested(n, names["lab"])
    pending = product.store.pending(plan_id, n, person)
    if code == "review-started":
        return words_version.review_started() if pending is not None else None
    if pending is not None:
        return None
    if code == "review-discarded":
        return words_version.REVIEW_DISCARDED
    mine = [
        review
        for proposal in proposals
        for review in proposal.reviews
        if (review.n, review.by) == (n, person)
    ]
    if not mine or mine[-1].outcome != "comment":
        return None
    return words_version.review_sent(comments_of(mine[-1]))


def _beside(page: views.VersionPage, typed: Typed) -> bool:
    """Does the page say the reason of a refusal in the form itself? A version that takes no more
    comments has no form, and a line that is not drawn has none under it."""
    if typed.form == "comment":
        return page.discussion is not None and page.discussion.comment is not None
    if typed.form == "finish":
        return page.head.finish is not None
    form = page.code.form if page.code is not None else None
    if typed.form != "line" or form is None:
        return False
    return any(
        row.new == form.line
        for file in page.code.files
        if file.path == form.file
        for hunk in file.hunks
        for row in hunk.lines
        if row.new is not None
    )


def _tab_of(request: Request, default: str) -> str:
    """The tab of a version the button was pressed on."""
    path, _ = asked_from(request) or ("", [])
    if "/versions/" not in path:
        return default
    return TABS.get(path.rsplit("/", 1)[-1], "changes")


def add(routes: APIRouter, product: Product) -> None:
    # -------------------------------- the plan

    def of_a_check(person: Person, plan_id: str):
        """What the lab's buttons did. The answer of a check ends with its version."""
        told = said(product, person, plan_id)

        def say(code: str) -> views.Message | None:
            ctx = product.context()
            return plan_settings.with_its_version(ctx, person, plan_id, code, told(code))

        return say

    @routes.get("/plans/{plan_id}")
    def explorer(
        request: Request,
        person: Both,
        plan_id: PlanId,
        item: str | None = None,
        v: str | None = None,
        step: str | None = None,
    ) -> Response:
        """The tab Plan. ``item``: what the right pane shows. ``v``: the version."""
        old.plan_query(product, request, plan_id)
        known(product, plan_id)
        if step:  # the side panel of a step, before the explorer
            raise Moved(address(f"/plans/{plan_id}", ("item", f"step-{step}")), permanent=True)
        page = plan_pages.explorer(product.context(), person, plan_id, item, number(v))
        return answer(request, person, "plan.html", page, say=of_a_check(person, plan_id))

    @routes.get("/plans/{plan_id}/versions")
    def versions(request: Request, person: Both, plan_id: PlanId) -> Response:
        known(product, plan_id)
        page = plan_pages.versions(product.context(), person, plan_id)
        return answer(request, person, "versions.html", page, say=of_a_check(person, plan_id))

    @routes.get("/plans/{plan_id}/commits/{sha}")
    def commit(request: Request, person: Lab, plan_id: PlanId, sha: Sha) -> Response:
        known(product, plan_id)
        found = product.store.commit(plan_id, sha)
        if found is None:
            raise access.NotFound
        if found.version is not None and found.result in ("built", "same"):
            return go(f"/plans/{plan_id}/versions/{found.version}")
        page = plan_pages.commit(product.context(), person, plan_id, sha)
        return answer(request, person, "commit.html", page, say=of_a_check(person, plan_id))

    # -------------------------------- the review of a version, on two tabs

    def drawn(
        request: Request,
        person: Person,
        plan_id: str,
        n: int,
        tab: str,
        *,
        status: int = 200,
        typed: Typed | None = None,
        **asked: Any,
    ) -> Response:
        """``said`` knows the answers of the lab's buttons, ``acted`` those of a review, a
        comment and a signature. ``typed``: a refused form. The reason stands beside its field
        when the page has it, and else under the title."""
        has_version(product, plan_id, n)
        page = version_page.version(
            product.context(), person, plan_id, n, tab, typed=typed, **asked
        )
        said_there = typed is None or page is None or _beside(page, typed)
        message = None if said_there else views.Message("error", typed.error)
        others = of_a_check(person, plan_id)

        def say(code: str) -> views.Message | None:
            if code not in ACTS:
                return others(code)
            text = acted(product, person, plan_id, n, code)
            return views.Message("ok", text) if text else None

        return answer(
            request, person, "version.html", page, status=status, message=message, say=say
        )

    @routes.get("/plans/{plan_id}/versions/{n}")
    def version(
        request: Request,
        person: Both,
        plan_id: PlanId,
        n: Number,
        step: str | None = None,
        base: str | None = None,
        show: str | None = None,
        dialog: str = "",
        seen: str | None = None,
    ) -> Response:
        """The tab Changes: what changes, then the files."""
        if step:  # a step is read on the Plan tab, at this version
            has_version(product, plan_id, n)
            asked = (("v", str(n)), ("item", f"step-{step}"))
            raise Moved(address(f"/plans/{plan_id}", *asked), permanent=True)
        asked = {"base": number(base), "show": show, "dialog": dialog, "seen": seen}
        return drawn(request, person, plan_id, n, "changes", **asked)

    @routes.get("/plans/{plan_id}/versions/{n}/code")
    def version_code(request: Request, person: Both, plan_id: PlanId, n: Number) -> Response:
        """The tab Code, before it joined Summary in Changes. A browser keeps the fragment."""
        has_version(product, plan_id, n)
        kept = [(key, value) for key, value in request.query_params.items() if key != "step"]
        raise Moved(address(f"/plans/{plan_id}/versions/{n}", *kept), permanent=True)

    @routes.get("/plans/{plan_id}/versions/{n}/discussion")
    def version_discussion(
        request: Request,
        person: Both,
        plan_id: PlanId,
        n: Number,
        dialog: str = "",
        seen: str | None = None,
    ) -> Response:
        return drawn(request, person, plan_id, n, "discussion", dialog=dialog, seen=seen)

    def refused(
        request: Request,
        person: Person,
        plan_id: str,
        n: int,
        tab: str,
        typed: Typed,
        dialog: str = "",
    ) -> Response:
        """The version again, 422: the text is still in its field and the reason beside it, when
        the version still has that field. What it was compared with stays."""
        query = dict((asked_from(request) or ("", []))[1])
        base, show = number(query.get("base")), query.get("show")
        asked = {"base": base, "show": show, "dialog": dialog, "typed": typed}
        return drawn(request, person, plan_id, n, tab, status=422, **asked)

    def why(error: Refused | Damaged, what: str) -> str:
        """The sentence of a refusal. "Not found" when the address named nothing."""
        code = getattr(error, "code", "damaged")
        if code in NO_SUCH:
            raise access.NotFound from None
        return words_version.not_saved(code, what).text

    def at_line(plan_id: str, n: int, file: str, line: int | None, **query: str) -> Response:
        fragment = f"{anchor(file)}-L{line}" if file and line else ""
        return go(f"/plans/{plan_id}/versions/{n}", fragment, **query)

    def first_of(text: str) -> int | None:
        """The first line of a range, from a form. Empty: one line. What is not a number is 0,
        which no range begins with: it is refused, never taken for one line."""
        return (number(text.strip()) or 0) if text.strip() else None

    def kept_base(request: Request) -> dict[str, str]:
        """The version the reader compares with, so that a comment does not change it."""
        query = dict((asked_from(request) or ("", []))[1])
        return {key: query[key] for key in ("base", "show") if query.get(key)}

    # -------------------------------- comments, posted at once

    @routes.post("/plans/{plan_id}/versions/{n}/comments")
    def comment(
        request: Request, person: Both, plan_id: PlanId, n: Number, body: Text = ""
    ) -> Response:
        has_version(product, plan_id, n)
        try:
            product.reviews.comment(plan_id, n, person, body)
        except Refused as error:
            typed = Typed("comment", body, error=why(error, "comment"))
            return refused(request, person, plan_id, n, "discussion", typed)
        # To the comment itself, as a reply goes to its thread: it may be far down the page.
        ids = [
            event.id
            for proposal in product.store.proposals(plan_id)
            for event in proposal.events
            if event.kind == "comment" and (event.n, event.by) == (n, person)
        ]
        there = f"/plans/{plan_id}/versions/{n}/discussion"
        return go(there, ids[-1] if ids else "", m="comment-added")

    @routes.post("/plans/{plan_id}/versions/{n}/lines")
    def line_comment(
        request: Request,
        person: Lab,
        plan_id: PlanId,
        n: Number,
        file: Text = "",
        line: Text = "",
        first: Text = "",
        body: Text = "",
    ) -> Response:
        has_version(product, plan_id, n)
        at, start = number(line), first_of(first)
        try:
            product.reviews.line(plan_id, n, person, file, at or 0, body, start)
        except (Refused, Damaged) as error:
            typed = Typed("line", body, file, at, error=why(error, "comment"), first=start)
            return refused(request, person, plan_id, n, "changes", typed)
        return at_line(plan_id, n, file, at, **kept_base(request))

    @routes.post("/plans/{plan_id}/versions/{n}/threads/{thread}/replies")
    def reply(
        request: Request,
        person: Both,
        plan_id: PlanId,
        n: Number,
        thread: ThreadId,
        body: Text = "",
    ) -> Response:
        has_version(product, plan_id, n)
        tab = _tab_of(request, "discussion")
        try:
            product.reviews.reply(plan_id, n, person, thread, body)
        except Refused as error:
            typed = Typed("reply", body, thread=thread, error=why(error, "reply"))
            return refused(request, person, plan_id, n, tab, typed)
        return the_thread(request, plan_id, n, tab, thread)

    @routes.post("/plans/{plan_id}/versions/{n}/threads/{thread}/resolve")
    def resolve(
        request: Request, person: Both, plan_id: PlanId, n: Number, thread: ThreadId
    ) -> Response:
        has_version(product, plan_id, n)
        tab = _tab_of(request, "discussion")
        try:
            product.reviews.resolve(plan_id, n, person, thread)
        except Refused as error:
            typed = Typed("resolve", thread=thread, error=why(error, "resolve"))
            return refused(request, person, plan_id, n, tab, typed)
        return the_thread(request, plan_id, n, tab, thread)

    def the_thread(request: Request, plan_id: str, n: int, tab: str, thread: str) -> Response:
        """Threads stand in Changes and in Discussion."""
        there = f"/plans/{plan_id}/versions/{n}"
        if tab == "changes":
            return go(there, thread, **kept_base(request))
        return go(f"{there}/discussion", thread)

    # -------------------------------- the auditor's review

    @routes.post("/plans/{plan_id}/versions/{n}/review")
    def start_review(
        request: Request,
        person: Auditor,
        plan_id: PlanId,
        n: Number,
        file: Text = "",
        line: Text = "",
        first: Text = "",
        body: Text = "",
    ) -> Response:
        has_version(product, plan_id, n)
        at, commented = number(line), bool(file or line or body)
        start = first_of(first) if commented else None
        given = (file, at or 0, body, start) if commented else ()
        try:
            product.reviews.start(plan_id, n, person, *given)
        except (Refused, Damaged) as error:
            form = "line" if commented else "review"
            what = "comment" if commented else "start"
            typed = Typed(form, body, file, at, error=why(error, what), first=start)
            return refused(request, person, plan_id, n, "changes", typed)
        return at_line(plan_id, n, file, at, **kept_base(request), m="review-started")

    @routes.post("/plans/{plan_id}/versions/{n}/review/comments")
    def add_pending(
        request: Request,
        person: Auditor,
        plan_id: PlanId,
        n: Number,
        file: Text = "",
        line: Text = "",
        first: Text = "",
        body: Text = "",
    ) -> Response:
        has_version(product, plan_id, n)
        at, start = number(line), first_of(first)
        try:
            product.reviews.add(plan_id, n, person, file, at or 0, body, start)
        except (Refused, Damaged) as error:
            typed = Typed("line", body, file, at, error=why(error, "comment"), first=start)
            return refused(request, person, plan_id, n, "changes", typed)
        return at_line(plan_id, n, file, at, **kept_base(request))

    def pending_at(person: Person, plan_id: str, n: int, comment_id: str) -> tuple[str, int]:
        """The file and line of a comment of this person's own review."""
        now = product.store.pending(plan_id, n, person)
        for one in now.comments if now is not None else ():
            if one.id == comment_id:
                return one.file, one.line
        raise access.NotFound

    @routes.post("/plans/{plan_id}/versions/{n}/review/comments/{comment}")
    def edit_pending(
        request: Request,
        person: Auditor,
        plan_id: PlanId,
        n: Number,
        comment: PendingId,
        body: Text = "",
    ) -> Response:
        has_version(product, plan_id, n)
        file, line = pending_at(person, plan_id, n, comment)
        try:
            product.reviews.edit(plan_id, n, person, comment, body)
        except Refused as error:
            typed = Typed("pending", body, file, line, comment, error=why(error, "pending"))
            return refused(request, person, plan_id, n, "changes", typed)
        return at_line(plan_id, n, file, line, **kept_base(request))

    @routes.post("/plans/{plan_id}/versions/{n}/review/comments/{comment}/delete")
    def delete_pending(
        request: Request, person: Auditor, plan_id: PlanId, n: Number, comment: PendingId
    ) -> Response:
        has_version(product, plan_id, n)
        file, line = pending_at(person, plan_id, n, comment)
        try:
            product.reviews.drop(plan_id, n, person, comment)
        except Refused as error:
            typed = Typed("pending", "", file, line, comment, error=why(error, "pending"))
            return refused(request, person, plan_id, n, "changes", typed)
        return at_line(plan_id, n, file, line, **kept_base(request))

    @routes.post("/plans/{plan_id}/versions/{n}/review/finish")
    def finish(
        request: Request,
        person: Auditor,
        plan_id: PlanId,
        n: Number,
        outcome: Text = "",
        body: Text = "",
    ) -> Response:
        """ "comment" and "changes". Approving is a signature, which the browser makes."""
        has_version(product, plan_id, n)
        tab = _tab_of(request, "changes")
        if outcome == "approve":
            typed = Typed("finish", body, outcome=outcome, error=words_version.APPROVE_NEEDS_SCRIPT)
            return refused(request, person, plan_id, n, tab, typed, "finish")
        if outcome not in ("comment", "changes"):
            return plain(request, words.NOT_UNDERSTOOD, 422)
        try:
            product.reviews.finish(plan_id, n, person, outcome, body)
        except Refused as error:
            what = "changes" if outcome == "changes" else "review"
            typed = Typed("finish", body, outcome=outcome, error=why(error, what))
            return refused(request, person, plan_id, n, tab, typed, "finish")
        code = "changes-requested" if outcome == "changes" else "review-sent"
        return back(request, f"/plans/{plan_id}/versions/{n}", m=code)

    @routes.post("/plans/{plan_id}/versions/{n}/review/discard")
    def discard(request: Request, person: Auditor, plan_id: PlanId, n: Number) -> Response:
        has_version(product, plan_id, n)
        try:
            product.reviews.discard(plan_id, n, person)
        except Refused as error:
            typed = Typed("review", error=why(error, "discard"))
            return refused(request, person, plan_id, n, _tab_of(request, "changes"), typed)
        return back(request, f"/plans/{plan_id}/versions/{n}", m="review-discarded")

    @routes.post("/plans/{plan_id}/versions/{n}/requests/{request_id}/withdraw")
    def withdraw(
        request: Request, person: Auditor, plan_id: PlanId, n: Number, request_id: RequestId
    ) -> Response:
        has_version(product, plan_id, n)
        try:
            product.reviews.withdraw(plan_id, n, person, request_id)
        except Refused as error:
            typed = Typed("withdraw", error=why(error, "request"))
            return refused(request, person, plan_id, n, _tab_of(request, "changes"), typed)
        return back(request, f"/plans/{plan_id}/versions/{n}", m="request-withdrawn")

    # -------------------------------- the signed file and the signatures

    @routes.get("/plans/{plan_id}/versions/{n}/plan.json")
    def plan_file(person: Both, plan_id: PlanId, n: Number) -> Response:
        has_version(product, plan_id, n)
        try:
            raw = product.store.plan_bytes(plan_id, n)
        except Damaged:
            return RedirectResponse(f"/plans/{plan_id}/versions/{n}", 303)
        return download("plan.json", raw, "application/json")

    @routes.get("/plans/{plan_id}/versions/{n}/signature")
    def own_signature(person: Both, plan_id: PlanId, n: Number) -> Response:
        has_version(product, plan_id, n)
        name = f"{person.party}.sig"
        try:
            raw = (product.store.version_dir(plan_id, n) / "signatures" / name).read_bytes()
        except OSError:
            raise access.NotFound from None
        return download(f"{plan_id}-v{n}-{name}", raw, "text/plain")

    @routes.post("/plans/{plan_id}/versions/{n}/signature")
    def sign(
        person: Both, plan_id: PlanId, n: Number, given: Annotated[Any, Body()] = None
    ) -> Response:
        """JSON in, JSON out. An auditor signs as the outcome of a review, so ``review`` is
        always there for one, with the overall comment. The lab never sends it."""
        has_version(product, plan_id, n)
        given = given if isinstance(given, dict) else {}
        certificate = given.get("certificate")
        if isinstance(certificate, dict):
            certificate = json.dumps(certificate)
        parts = (given.get("digest"), given.get("signature"), certificate)
        review = given.get("review")
        body = review.get("body") if isinstance(review, dict) else None
        if not all(isinstance(part, str) for part in parts) or (
            review is not None and not isinstance(body, str)
        ):
            return JSONResponse({"ok": False, "message": words.NOT_UNDERSTOOD[1]}, 422)
        digest, signature, certificate = parts
        try:
            if (review is None) is (person.party == "auditor"):
                raise Refused("not_this_way")
            done = product.signing.sign(
                plan_id, n, person, digest, signature, certificate, review=body
            )
        except Refused as error:
            return _not_signed(product, person, plan_id, n, error.code, certificate)
        text = words_version.signed_answer(done.agreed, n, product.config.names, person.party)
        return JSONResponse({"ok": True, "agreed": done.agreed, "message": text})


def _not_signed(
    product: Product, person: Person, plan_id: str, n: int, code: str, certificate: str
) -> Response:
    """409, with the sentence, and a link when there is something to open."""
    plan = product.store.plan(plan_id)
    now = product.store.proposal(plan_id, plan.proposals[-1]) if plan and plan.proposals else None
    if now is not None and now.closed:
        now = None
    key = ""
    if read := pv.parse_certificate(certificate):
        try:
            key = key_name(read["signing_key"])
        except (KeyError, TypeError, ValueError):
            key = ""
    names = product.config.names
    review = product.store.pending(plan_id, n, person) is not None
    said = words_version.not_signed(code, names, person.party, n, plan_id, now, key, review)
    link = {"text": said.link.text, "href": said.link.href} if said.link else None
    return JSONResponse({"ok": False, "code": code, "message": said.text, "link": link}, 409)
