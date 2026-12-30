"""The sentences about a plan's versions: where a plan and a version
stand, what waits on whom, reviews and requests for changes, why a commit did not build, signing,
and every refusal of those acts.

A function takes what its sentence names and gives text. Nothing here reads a file."""

from __future__ import annotations

import re
from collections.abc import Sequence

from server.display import day, number, plural
from server.product.meaning import quoted
from server.product.models import (
    CommitRecord,
    Event,
    Party,
    Person,
    PlanRecord,
    ProposalRecord,
    Repository,
    RequestRecord,
    ReviewPass,
    Signature,
    ThreadRecord,
)
from server.product.prose import visible
from server.product.raw import Link, Message
from server.product.render import hm, moment
from server.product.review import Standing, VersionState
from server.product.words import (
    MAX_TITLE,
    NOTHING_SIGNED,
    OTHER,
    Names,
    did_not_build,
    lines,
    place,
    polling,
    short,
)

NO_MAIL = "Snoopy sends no e-mail. Send them this page."
REVIEW_KEPT = "Your review is still in progress."


def comments(count: int, kind: str = "") -> str:
    """3 comments, or: 1 pending comment."""
    return plural(count, f"{kind} comment".strip())


# ---------------------------------------------------------------- where a plan stands


STATUS_WORDS = 14  # at most, in a status line


def plan_status(
    record: PlanRecord,
    standing: Standing | None,
    person: Person,
    names: Names,
    *,
    failing: CommitRecord | None = None,
    ran: bool = False,
    damaged: bool = False,
    seconds: int = 60,
) -> str:
    """The status line of a plan. ``standing``: of the open proposal, None without
    one. ``failing``: the newest commit, when it did not build; the lab's pages only. ``ran``:
    the agreed version has a result. ``damaged``: it cannot be shown."""
    if failing is not None and person.party == "lab":
        return commit_status(failing, seconds)
    agreed = record.agreed[-1] if record.agreed else None
    move = plan_move(standing, person, names, record.repository.branch) if standing else ""
    if agreed is None:
        return move or "No version is agreed yet."
    if damaged:
        first = f"Version {agreed.n} cannot run."
    elif move:
        first = f"Version {agreed.n} is agreed and still runs."
        if standing is not None and standing.state == "requested":  # two facts, no order
            move = move.partition(". ")[0].rstrip(".") + "."
        if len(f"{first} {move}".split()) > STATUS_WORDS:
            first = f"Version {agreed.n} still runs."
    elif ran:
        first = f"Version {agreed.n} agreed on {day(agreed.at)}."
    else:
        first = f"Version {agreed.n} is agreed. Either organisation can start a run."
    return f"{first} {move}".strip()


def plan_move(standing: Standing, person: Person, names: Names, branch: str) -> str:
    """What waits on whom, of the proposed version, on a page of the plan."""
    n, lab, auditor = standing.n, names["lab"], names["auditor"]
    if standing.state == "requested":
        if person.party == "lab":
            return f"{auditor} requested changes on version {n}. Push a new version to {branch}."
        return f"You requested changes on version {n}. Waiting for {lab}."
    if standing.state == "agreed":  # both signed, and the server stopped before it wrote it down
        return BOTH_SIGNED
    if standing.signatures[person.party] is not None:
        if person.party == "lab":
            return f"Waiting for {auditor} to review version {n}."
        return f"Waiting for {lab} to sign version {n}."
    other = names[OTHER[person.party]]
    act = "sign" if person.party == "lab" else "review"
    signed = f" {other} has signed." if standing.signatures[OTHER[person.party]] else ""
    return f"Version {n} is yours to {act}.{signed}"


BOTH_SIGNED = "Both organisations signed it. Snoopy completes the agreement at the next check."


def commit_status(failing: CommitRecord, seconds: int) -> str:
    if failing.result == "error" or not failing.reasons:
        again = "Snoopy tries it again by itself." if seconds else "Check again to try it again."
        return f"Commit {short(failing.sha)} could not be read. {again}"
    return f"{did_not_build(failing)}. Fix {failing.reasons[0].file or 'it'} and push."


def came_back(plan: PlanRecord) -> str | None:
    """The newest commit gives a version that cannot be proposed again. For the lab."""
    if not plan.agreed or plan.current == plan.agreed[-1].n:
        return None
    return (
        f"The newest commit gives version {plan.current} again. The agreed version stays version"
        f" {plan.agreed[-1].n}."
    )


def went_back(plan: PlanRecord, last: ProposalRecord | None) -> str | None:
    """The newest commit gives the agreed version again, and that ended a proposal."""
    if last is None or last.closed is None or last.closed.why != "reverted":
        return None
    if plan.agreed and plan.current == plan.agreed[-1].n == last.closed.n:
        return (
            f"The newest commit gives version {plan.current} again. The proposal of version"
            f" {last.current} ended."
        )
    return None


def change_note(branch: str) -> str:
    return f"To change this plan, edit plan.yaml in your repository and push to {branch}."


def proposed_line(n: int, state: VersionState, person: Person, yours: bool) -> str:
    """One line above the explorer of a plan: the version that is proposed, and whose move."""
    if state.kind == "changes":
        return f"Changes are requested on version {n}."
    act = "sign" if person.party == "lab" else "review"
    return f"Version {n} is proposed. Yours to {act}." if yours else f"Version {n} is proposed."


UNCHANGED_MAKES_NONE = "A commit that leaves plan.json unchanged makes no version."


def following(where: Repository, seconds: int) -> str:
    folder = f", folder {where.folder}" if where.folder.strip("/") else ""
    return f"Following {where.branch} at {where.shown}{folder}. {polling(seconds)}"


# ---------------------------------------------------------------- a version in a list


PILLS: dict[str, tuple[str, str]] = {  # the word of a state, and its tone
    "proposed": ("Proposed", "now"),
    "changes": ("Changes requested", "you"),
    "agreed": ("Agreed", "ok"),
    "was_agreed": ("Replaced", "quiet"),
    "replaced": ("Replaced", "quiet"),
    "ended": ("Not agreed", "quiet"),
    "damaged": ("Cannot be shown", "bad"),
}
OUTCOMES: dict[str, tuple[str, str]] = {  # of a review
    "comment": ("Commented", "quiet"),
    "changes": ("Changes requested", "you"),
    "approved": ("Approved and signed", "ok"),
}
COMMIT_PILLS = {"failed": ("Did not build", "bad"), "error": ("Could not be read", "bad")}


def signed_by(signed: Sequence[Party], names: Names) -> str:
    """Signed by Northwind Labs"""
    if len(signed) == 2:
        return "Signed by both"
    return f"Signed by {names[signed[0]]}" if signed else ""


def row_line(state: VersionState, signed: Sequence[Party], names: Names) -> str:
    """The second line of a version in a list. "" when its pill says it all."""
    if state.kind == "changes" and state.request is not None:
        return f"Requested by {names['auditor']} on {day(state.request.at)}"
    if state.kind == "agreed":
        return f"Agreed on {day(state.agreed_at)}"
    by = f"by version {state.replaced_by}" if state.replaced_by else ""
    on = f"on {day(state.replaced_at)}" if state.replaced_at else ""
    replaced = " ".join(part for part in ("Replaced", by, on) if part)
    if state.kind == "was_agreed":
        return f"Agreed on {day(state.agreed_at)}. {replaced}"
    if state.kind == "replaced":
        return replaced if by else ""
    if state.kind == "ended":
        return f"{names['lab']} went back to version {state.back_to} on {day(state.ended_at)}"
    return signed_by(signed, names)


# ---------------------------------------------------------------- the head of a version


def damaged(n: int) -> str:
    return f"Version {n} does not match its plan digest. It cannot be signed or run."


def no_longer_accepted(n: int) -> str:
    return f"The box would no longer accept version {n}. It cannot be signed or run."


def cannot_sign(why: str | None, org: str) -> str | None:
    """``why``: Signing.available."""
    if why is None:
        return None
    if why == "other_root":
        return (
            f"Signing is not set up on this server. Its root key for {org} is not the one in its"
            " trust file."
        )
    return f"This server has no root key for {org}. Nobody can sign for it."


def version_status(
    state: VersionState,
    n: int,
    signed: Sequence[Party],
    person: Person,
    names: Names,
    *,
    branch: str,
    current: int,
    pending: int | None = None,
    off: str | None = None,
) -> str:
    """The status line of a version. ``signed``: the parties whose signature
    verifies now. ``current``: the version of the newest commit. ``pending``: how many comments
    the reader's own review in progress holds, None without one. ``off``: why this server cannot
    sign for the reader."""
    lab, auditor = names["lab"], names["auditor"]
    if state.kind == "agreed":
        return f"Agreed on {day(state.agreed_at)}. Signed by both."
    if state.kind == "was_agreed":
        return (
            f"Agreed on {day(state.agreed_at)}. Version {state.replaced_by} replaced it on"
            f" {day(state.replaced_at)}."
        )
    if state.kind == "replaced":
        if state.replaced_by is None:
            return "A newer version replaced this version."
        return f"Version {state.replaced_by} replaced this version on {day(state.replaced_at)}."
    if state.kind == "ended":
        if current == state.back_to:
            back = f"The lab's newest commit goes back to version {state.back_to}."
        else:
            back = f"{lab} went back to version {state.back_to} on {day(state.ended_at)}."
        return f"{back} This proposal ended."
    if pending is not None:
        held = comments(pending, "pending") if pending else "No comment yet"
        return f"Your review is in progress. {held}."
    if state.kind == "changes":
        if person.party == "lab":
            return f"{auditor} requested changes. Push a new version to {branch}."
        return f"You requested changes. Waiting for {lab}."
    if len(signed) == 2:
        return BOTH_SIGNED
    if person.party in signed:
        if person.party == "lab":
            return f"Waiting for {auditor} to review."
        return f"Waiting for {lab} to sign."
    if off:
        return off
    if person.party == "lab":
        if "auditor" in signed:
            return f"Yours to sign. {auditor} has signed."
        return f"Yours to sign. {auditor} can already read it."
    return f"Yours to review. {lab} has signed." if "lab" in signed else "Yours to review."


def signature_line(org: str, one: Signature | None, stale: bool) -> str:
    if one is not None:
        return f"{org}: {one.by.name}, {day(one.at)}."  # the hour is in Discussion
    return f"{org}: a signature that no longer verifies." if stale else f"{org}: not signed."


# ---------------------------------------------------------------- notices


def replaced_notice(later: int) -> str:
    return f"Version {later} replaced this version."


def replaced_while_open(later: int, n: int, at: str) -> str:
    return f"Version {later} replaced version {n} at {hm(at)}. Signing is off on this page."


def continues(n: int, before: int, came: bool) -> str:
    """``came``: comments on the version before are still open."""
    carried = " The open comments came with it." if came else ""
    return f"Version {n} replaces version {before}.{carried}"


def answers_request(auditor: str, before: int, n: int) -> str:
    """``auditor``: its name, or "You" for its members."""
    return f"{auditor} requested changes on version {before}. Check that version {n} answers them."


def newest_failed(commit: CommitRecord, n: int) -> str:
    what = did_not_build(commit)
    if commit.result == "error" or not commit.reasons:
        what = f"Commit {short(commit.sha)} could not be read"
    return f"{what}. This page shows version {n}."


def review_left(pending: int) -> str:
    """A review in progress on a version that takes none any more. What happened to the version
    is the status line of the header, just above."""
    if not pending:
        return "Your review holds no pending comment."
    kept = "is" if pending == 1 else "are"
    return f"Your {comments(pending, 'pending')} {kept} kept here."


# ---------------------------------------------------------------- a request for changes


def open_line(count: int) -> str | None:
    if not count:
        return None
    return f"{comments(count)} {'is' if count == 1 else 'are'} open."


def to_do(branch: str, n: int) -> str:
    """For the lab. ``n``: the number the next version gets."""
    return (
        f"Change the files and push to {branch}. Snoopy builds version {n}."
        " The review continues there."
    )


def waiting_for_push(lab: str) -> str:
    return f"Waiting for {lab} to push a new version."


def request_ended(request: RequestRecord) -> str | None:
    """How it ended. None while it is open."""
    if request.state == "open":
        return None
    who = request.ended_by.name if request.ended_by else None
    on = f" on {day(request.ended_at)}" if request.ended_at else ""
    if request.ended_how == "signed":
        return f"{who or 'The auditor'} signed this version{on}. The request counts as withdrawn."
    if request.ended_how == "newer_request":
        return "A later request replaced this one."
    if request.state == "withdrawn":
        return f"Withdrawn by {who}{on}." if who else f"Withdrawn{on}."
    if request.state == "answered" and request.answered_by is not None:
        return f"Answered by version {request.answered_by}."
    return "This proposal ended."


# ---------------------------------------------------------------- finishing a review


def finish_pending(count: int) -> str | None:
    if not count:
        return None
    are = "is" if count == 1 else "are"
    return f"Your {comments(count, 'pending')} {are} sent with it."


def discard_text(count: int) -> str:
    if not count:
        return "It holds no pending comment."
    return f"Your {comments(count, 'pending')} will be deleted."


def reviewing(n: int, count: int) -> str:
    held = comments(count, "pending") if count else "No comment yet"
    return f"Reviewing version {n}. {held}."


SEND_TEXT = "Send your comments. Nothing is decided."
OVERALL = "Overall comment"
MUST_CHANGE = "What must change before you can sign?"
WRITE_FIRST = "Write a comment first."
WITHDRAW_FIRST = "Withdraw your request for changes first."


def request_text(n: int, lab: str) -> str:
    return (
        f"Version {n} cannot be agreed until {lab} pushes a new version. You can withdraw the"
        " request."
    )


def approve_text(n: int, auditor: str) -> str:
    return f"You sign version {n} for {auditor}. A signature cannot be withdrawn."


def request_is_open(n: int) -> str:
    return f"A request for changes is already open on version {n}."


def has_signed(org: str, n: int) -> str:
    return f"{org} has signed version {n}."


# ---------------------------------------------------------------- the discussion


def told(
    event: Event,
    names: Names,
    review: ReviewPass | None = None,
    thread: ThreadRecord | None = None,
) -> str:
    """The sentence of an entry of Discussion. ``thread``: the one the event is about."""
    who = event.by.name if event.by else "Someone"
    n = event.n
    if event.kind in ("version", "back"):
        again = "" if event.kind == "version" else " again"
        by = f" Git names {quoted(event.author)} as its author." if event.author else ""
        return (
            f"{names['lab']} proposed version {n}{again}. Commit {short(event.commit or '')}.{by}"
        )
    if event.kind == "reviewed":
        if review is not None and review.old:  # the first round had requests and no reviews
            return f"{who} requested changes on version {n}"
        return f"{who} reviewed version {n}"
    if event.kind == "comment":
        return f"{who} commented"
    if event.kind == "thread":
        where = lines(thread.line, thread.first) if thread is not None else "a line"
        return f"{who} commented on {where}"
    if event.kind == "resolved":
        return f"{who} resolved a comment{f' on {visible(thread.file)}' if thread else ''}."
    if event.kind == "signed":
        org = names[event.party] if event.party else "the organisation"
        return f"{who} signed version {n} for {org}."
    if event.kind == "withdrew":
        return f"{who} withdrew the request for changes."
    if event.kind == "agreed":
        return f"Version {n} is agreed. Both organisations signed it."
    return f"The newest commit gave version {n} again. This proposal ended."


def replaced_entry(later: int, n: int) -> str:
    return f"Version {later} replaced version {n}. The discussion continues there."


def discussion_closed(state: VersionState, n: int) -> str:
    """In place of the form."""
    if state.kind == "agreed":
        return f"Version {n} is agreed. The discussion is closed."
    if state.kind == "was_agreed":
        return f"Version {n} was agreed. The discussion is closed."
    if state.kind == "replaced" and state.replaced_by is not None:
        return replaced_entry(state.replaced_by, n)
    if state.kind == "ended":
        return "This proposal ended. The discussion is closed."
    return "The discussion is closed."


def earlier(versions: Sequence[int], entries: int) -> str:
    """Earlier in this proposal: version 2, 6 entries"""
    names = [str(n) for n in versions]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    counted = "1 entry" if entries == 1 else f"{number(entries)} entries"
    return f"Earlier in this proposal: version{'s' if len(names) > 1 else ''} {listed}, {counted}"


def nothing_said(n: int) -> str:
    return f"Nothing has been said about version {n} yet."


def discussion_tab(count: int) -> str:
    return f"Discussion, {number(count)} open" if count else "Discussion"


def files_lead(files: int, changed: int | None) -> str:
    """``changed`` None: a first version."""
    if changed is None:
        return f"{plural(files, 'file')}, {'new' if files == 1 else 'all new'}."
    return f"{plural(changed, 'file')} changed, {files - changed} unchanged."


LINE_HINT = "Select a line number to comment on that line."
RETRY = "Try again."


# ---------------------------------------------------------------- the answer of an act


def review_started() -> str:
    return "Review started. Your comments stay pending until you finish."


def review_sent(count: int) -> str:
    return f"Review sent. {comments(count)}."


def changes_requested(n: int, lab: str) -> str:
    return f"Changes requested on version {n}. {lab} sees it on its Home."


def request_withdrawn(n: int) -> str:
    return f"Request withdrawn. Version {n} can be signed again."


REVIEW_DISCARDED = "Review discarded. Nothing was sent."
COMMENT_ADDED = "Comment added."


def signed_answer(agreed: bool, n: int, names: Names, party: Party) -> str:
    if agreed:
        return f"Version {n} is agreed. Both organisations signed it. Runs use it from now on."
    return f"Signed. Waiting for {names[OTHER[party]]} to sign."


# ---------------------------------------------------------------- refusals


def not_signed(
    code: str,
    names: Names,
    party: Party,
    n: int,
    plan_id: str,
    now: ProposalRecord | None,
    key: str,
    review: bool = False,
) -> Message:
    """The server refused a signature. ``now``: the plan's open proposal. ``review``: it was to
    finish a review, which stays in progress."""
    nothing = f"{NOTHING_SIGNED} {REVIEW_KEPT}" if review else NOTHING_SIGNED
    who = names[party]
    if code in ("replaced", "closed") and now is not None and now.current != n:
        return Message(
            "error",
            f"Version {now.current} replaced version {n}. {nothing}",
            Link(f"Version {now.current}", f"/plans/{plan_id}/versions/{now.current}"),
        )
    name = f"Key {key}" if key else "This browser's key"
    text = {
        "closed": "This proposal has ended.",
        "replaced": f"Version {n} is not the proposed version any more. Reload this page.",
        "already": f"{who} has already signed version {n}.",
        "request_open": f"Version {n} cannot be signed while a request for changes is open.",
        "refused_by_box": f"The box would no longer accept version {n}.",
        "damaged": f"Version {n} on this server does not match its plan digest.",
        "not_this_way": "An auditor signs by finishing a review of the version."
        if party == "auditor"
        else "Sign from the version's page.",
        "no_review": "Your review is not in progress any more. It was sent or discarded.",
        "too_long": "The overall comment is longer than 8,000 characters.",
        "full": "This proposal holds as many comments as Snoopy keeps.",
        "invalid_signature": f"The signature does not verify with this browser's key. {RETRY}",
        "invalid_certificate": f"{name} is not certified for {who}. Forget it in Settings, then"
        " sign.",
        "other_member": f"{name} was certified for another member of {who}. Forget it in"
        " Settings, then sign.",
        "same_key": f"{name} signed for the other organisation too. Forget it in Settings, then"
        " sign.",
    }.get(code, f"The signature was refused ({code}).")
    if code == "no_review":
        nothing = NOTHING_SIGNED
    return Message("error", f"{text} {nothing}")


def not_saved(code: str, what: str) -> Message:
    """An act that was not kept. ``what``: "comment", "reply", "resolve", "pending" (a comment
    of a review in progress), "start", "discard", "review", "changes" (a review that asks for
    them) or "request" (one withdrawn). The text stays in its field."""
    nothing = {
        "review": "Nothing was sent.",
        "changes": "Nothing was sent.",
        "pending": "Nothing was saved.",
        "start": "Your review was not started.",
        "discard": "Nothing was discarded.",
        "resolve": "The comment is still open.",
        "request": "The request was not withdrawn.",
    }.get(what, "Nothing was added.")
    if code == "nothing_said":
        why = "Write what must change before you can sign." if what == "changes" else WRITE_FIRST
    else:
        why = {
            "empty": "Write something first.",
            "too_long": "A comment holds 8,000 characters at most.",
            "full": "This proposal holds as many comments as Snoopy keeps.",
            "closed": "This proposal has ended.",
            "replaced": "A newer version replaced this one.",
            "unfinished": "Snoopy has not finished with this version. Try again after the next"
            " check of the repository.",
            "no_line": "That line is not in this version.",
            "no_range": "The first line cannot come after the last one.",
            "damaged": "The version on this server does not match its plan digest.",
            "no_review": "Your review is not in progress any more. It was sent or discarded.",
            "outcome_off": "Changes cannot be requested on this version now.",
        }.get(code, RETRY)
    return Message("error", f"{why} {nothing}")


APPROVE_NEEDS_SCRIPT = f"Signing needs JavaScript in this browser. {NOTHING_SIGNED} {REVIEW_KEPT}"


# ---------------------------------------------------------------- a commit that did not build


_RULES = (
    (
        r"\bimport\b.* is not allowed",
        "A step may import only re, math, collections, itertools, statistics and json.",
    ),
    (
        r"only imports, constants and functions at module level",
        "A step file holds imports, constants and functions. No code runs at import.",
    ),
    (
        r"define run\(",
        "Each step file defines run(), with one parameter per input in plan.yaml.",
    ),
)


def rule(message: str) -> str | None:
    """The rule under a reason. A message that says it all has none."""
    return next((text for pattern, text in _RULES if re.search(pattern, message)), None)


STAGES_NOTE = (
    "The box checks a plan in stages and stops at the first that fails. Other problems may show"
    " once these are fixed."
)
MORE_REASONS = "More follow."  # what build.py ends a long list with
MORE_THAN_SHOWN = "There are more reasons than these."


def first_reason(commit: CommitRecord) -> str:
    """The line of the commit's card: where, and what is wrong there."""
    if commit.result == "error" or not commit.reasons:
        return "Snoopy could not finish reading it."
    reason = commit.reasons[0]
    why = reason.message.rstrip(".")
    if not why.startswith(reason.file):  # "plan.yaml names ..." says where itself
        why = f"{place(reason.file, reason.line)}: {why}"
    return f"{why}."


def commit_title(commit: CommitRecord) -> str:
    if commit.result == "error":
        return f"Commit {short(commit.sha)} could not be read"
    return did_not_build(commit)


def fix_and_push(commit: CommitRecord, names: Names, seconds: int) -> str:
    """The status line of the commit's page. ``seconds`` between two checks: with none, nothing
    is built by itself."""
    unseen = f"{names['auditor']} does not see commits that did not build."
    if commit.result == "error":
        again = "Snoopy tries it again by itself." if seconds else "Check again to try it again."
        return f"{again} Push again if this stays. {unseen}"
    built = " Snoopy builds the next commit by itself." if seconds else ""
    return f"Fix it and push.{built} {unseen}"


def newer_came(names: Names) -> str:
    """The status line of a commit that is not the newest one any more."""
    unseen = f"{names['auditor']} does not see commits that did not build."
    return f"This commit made no version. A newer commit came after it. {unseen}"


def why_not_built(commit: CommitRecord) -> str:
    if commit.result == "error":
        return "Snoopy could not finish reading this commit."
    if commit.stage == "box":
        return "The box would refuse this plan."
    return "Snoopy could not build plan.json."


def found_on(branch: str, commit: CommitRecord) -> str:
    return f"On {branch}, {moment(commit.seen)}"


def still(n: int, kind: str, newest: bool) -> str:
    """``kind``: proposed or agreed. ``newest``: no commit after this one changed that."""
    return f"Version {n} is {'still ' if newest else ''}the {kind} version."


# ---------------------------------------------------------------- what a version releases


def lead(n: int, count: int, new: int, removed: int, changed: int, first: bool, code: int) -> str:
    """The first sentence of Summary. ``new``, ``removed`` and ``changed``: of the released
    values. ``code``: how many other things changed that Snoopy can put in words; -1 when only
    code did; 0 when nothing did."""
    counted = plural(count, "value")
    if first:
        return f"Version {n} lets {counted} leave the box."
    if new or removed or changed:
        parts = []
        if new:
            parts.append(f"{new} {'is' if new == 1 else 'are'} new")
        if changed:
            parts.append(f"{changed} changed")
        if removed:
            parts.append(f"{removed} {'was' if removed == 1 else 'were'} removed")
        told = " and ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)
        return f"Version {n} lets {counted} leave the box. {told}."
    same = f"Version {n} lets the same {counted if count != 1 else 'value'} leave the box."
    if code < 0:
        return f"{same} Only the code changed: read it."
    if not code:
        return f"{same} Nothing changed in how they are made."
    things = "1 thing changed" if code == 1 else f"{code} things changed"
    return f"{same} {things} in how {'it is' if count == 1 else 'they are'} made."


def bits(count: int) -> str:
    return f"At most {number(count)} {'bit' if count == 1 else 'bits'}"


def bits_rest(count: int, was: int | None) -> str:
    return f"per run. Was {number(was)}." if was is not None and was != count else "per run."


def compared_with(n: int, why: str) -> str:
    """What a chip such as "Changed" is against. ``why``: how the base was chosen."""
    return {
        "agreed": f"Compared with version {n}, agreed before this proposal.",
        "read": f"Compared with version {n}, the last one your organisation signed or reviewed.",
        "replaced": f"Compared with version {n}, which this one replaced.",
    }.get(why, f"Compared with version {n}.")


def no_comparison(n: int) -> str:
    return (
        f"Version {n} on this server cannot be read, so Snoopy cannot say what changed. Read the"
        " whole plan."
    )


def base_name(n: int, state: VersionState) -> str:
    """Version 1, agreed"""
    how = {
        "agreed": "agreed",
        "was_agreed": "agreed before",
        "ended": "not agreed",
        "replaced": f"replaced by version {state.replaced_by}" if state.replaced_by else "replaced",
    }.get(state.kind, "proposed")
    return f"Version {n}, {how}"


def accepted(commit: str, steps: int, model: bool) -> str:
    named = ", a model on the box's list" if model else ""
    return (
        f"Built from commit {short(commit)}. The box would accept this plan:"
        f" {plural(steps, 'step')}{named}."
    )


# ---------------------------------------------------------------- signing


def exact_line(size: int, built: str, commit: str) -> str:
    return (
        f"plan.json, {number(size)} bytes. Built on {moment(built)}, from commit {short(commit)}."
    )


BITS_LABEL = "Drawn as bits, to compare with the other organisation's screen."
TEST_KEYS = "Test keys. A real box would refuse this signature."


def you_sign(who: str, org: str) -> str:
    return f"You sign as {who} for {org}."


def if_you_sign(
    n: int, other: str, other_signed: bool, source: str, pinned: bool, agreed: int | None
) -> tuple[str, ...]:
    """What a signature starts. ``pinned``: the plan names its own period."""
    first = (
        f"Version {n} becomes the agreed version at once. {other} has signed."
        if other_signed
        else f"Version {n} becomes the agreed version when {other} also signs."
    )
    data = "the period the plan names" if pinned else f"any month of {source}"
    valid = f"Version {agreed} stays valid for the results already made."
    return (
        first,
        f"Either organisation can then run it on {data}.",
        "A signature cannot be withdrawn. A newer agreed version replaces it.",
        *((valid,) if agreed is not None else ()),
    )


def open_when_signing(count: int) -> str | None:
    if not count:
        return None
    if count == 1:
        return "1 comment is still open. Signing does not resolve it."
    return f"{comments(count)} are still open. Signing does not resolve them."


def in_quotes(text: str) -> str:
    return quoted(text, MAX_TITLE)
