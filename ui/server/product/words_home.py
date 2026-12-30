"""The sentences of Home, Plans and Activity: headings, cards, waiting rows, the journey, the
state of a plan, and the sentence of each event."""

from __future__ import annotations

from collections.abc import Sequence

from server.display import day, plural
from server.product.activity import Happening
from server.product.meaning import inline, within
from server.product.models import CommitRecord, Party, Person, RequestRecord, Signature
from server.product.review import Standing
from server.product.views import Pill
from server.product.words import OTHER, Names, did_not_build, month, not_usable, place, short

# ---------------------------------------------------------------- Home

FIRST_LAB = "Connect your plan repository"
FIRST_AUDITOR = "Nothing to review yet"
READS_ONLY = "Snoopy only reads your repository."
NO_RUN = "No run yet. A run starts once both organisations have signed a version."
NO_DATA = "This server holds no data that can be run."
NO_EVENT = "Nothing has happened yet."
NO_EVENT_OF_THIS_KIND = "No event of this kind yet."
STOPS = (  # name, line, who
    ("Connect", "The lab connects a repository.", "Lab"),
    ("Propose", "Each change is a new version.", "Lab"),
    ("Review", "The auditor reads it and comments.", "Auditor"),
    ("Sign", "Both sign. The version is agreed.", "Both"),
    ("Run", "It runs over one month. Both read the result.", "Either"),
)


def heading(count: int) -> str:
    if not count:
        return "Nothing needs you"
    return "1 thing needs you" if count == 1 else f"{count} things need you"


def appears(lab: str) -> str:
    return f"A plan appears here when {within(lab)} connects a repository."


def no_plan(party: Party, names: Names) -> str:
    if party == "lab":
        return "No plan yet. A plan starts as a repository that holds plan.yaml."
    return f"No plan yet. {appears(names['lab'])}"


def unreadable(count: int) -> str | None:
    if not count:
        return None
    return (
        f"{plural(count, 'plan')} could not be read from this server's storage. See the server log."
    )


# ---------------------------------------------------------------- the cards of "Needs you"

Card = tuple[str, str]  # its title and its line


def commit_card(commit: CommitRecord, names: Names, polled: bool) -> Card:
    unseen = f"{names['auditor']} does not see this."
    if commit.result == "error":  # Snoopy failed: nothing in the plan is known to be wrong
        again = "Snoopy tries it again by itself." if polled else "Check for new commits again."
        return not_usable(commit), f"{again} {unseen}"
    file = inline(commit.reasons[0].file) if commit.reasons else "the plan"
    return did_not_build(commit), f"Fix {file} and push. {unseen}"


def request_card(n: int, branch: str, names: Names) -> Card:
    return (
        f"{names['auditor']} requested changes on version {n}",
        f"Change the plan and push to {branch}.",
    )


def unusable_card(n: int, branch: str) -> Card:
    """The proposed version cannot be shown: nobody can sign it."""
    return (
        f"Version {n} cannot be signed",
        f"This server can no longer use it. Push a new version to {branch}.",
    )


def sign_card(standing: Standing, names: Names) -> Card:
    other = names["auditor"]
    line = f"{other} can already read it."
    if standing.stale["lab"]:
        line = "Your organisation's signature no longer verifies. Sign it again."
    elif standing.signatures["auditor"] is not None:
        line = f"{other} has signed."
    return f"Version {standing.n} is yours to sign", line


def review_card(standing: Standing, names: Names) -> Card:
    lab, line = names["lab"], ""
    if standing.stale["auditor"]:
        line = "Your organisation's signature no longer verifies. Sign it again."
    elif standing.signatures["lab"] is not None:
        line = f"{lab} has signed."
    return f"{lab} proposes version {standing.n}", line


def own_review_card(n: int, comments: int) -> Card:
    title = f"Your review of version {n} is not finished"
    if not comments:
        return title, "No comment yet. Only you see this review."
    them = "it" if comments == 1 else "them"
    return title, f"{plural(comments, 'pending comment')}. Only you see {them}."


def run_card(n: int, tried: bool) -> Card:
    """``tried``: a run of it stopped before its end."""
    if tried:
        return f"Version {n} is agreed. No result yet.", "Either organisation can start a run."
    return f"Version {n} is agreed. No run yet.", "Either organisation can start one."


# ---------------------------------------------------------------- the rows that wait


def waiting_title(person: Person, names: Names) -> str:
    return f"Waiting for {within(names[OTHER[person.party]])}"


def _you(by: Person, person: Person) -> str:
    return "You" if by.username == person.username else inline(by.name)


def signed_row(n: int, given: Signature, person: Person, names: Names) -> str:
    """This organisation signed, and the other one did not."""
    does = "review" if person.party == "lab" else "sign"
    return (
        f"{_you(given.by, person)} signed version {n} on {day(given.at)}."
        f" {waiting_title(person, names)} to {does}."
    )


def request_row(request: RequestRecord, person: Person, names: Names) -> str:
    return (
        f"{_you(request.by, person)} requested changes on version {request.n} on"
        f" {day(request.at)}. {waiting_title(person, names)} to push a new version."
    )


def unusable_row(n: int, person: Person, names: Names) -> str:
    return f"Version {n} cannot be signed. {waiting_title(person, names)} to push a new version."


# ---------------------------------------------------------------- the state of a plan


def plan_state(agreed: int | None, readable: bool, proposed: int | None, changes: bool) -> str:
    """Version 1 agreed. Version 2 proposed. ``readable``: the version that runs can be shown;
    it cannot run otherwise."""
    said = [f"Version {agreed} agreed" if agreed else "No agreed version yet"]
    if agreed and not readable:
        said = [f"Version {agreed} agreed. This server can no longer use it"]
    if proposed is not None:
        of = "Changes requested on version {}" if changes else "Version {} proposed"
        said.append(of.format(proposed))
    if len(said) == 1 and ". " not in said[0]:
        return said[0]
    return " ".join(f"{one}." for one in said)


NO_VALUES = "Values not known"  # of a version that cannot be read


def plan_pills(
    agreed: int | None, readable: bool, proposed: int | None, changes: bool, yours: bool
) -> tuple[Pill, ...]:
    """The same state as ``plan_state``, in words and colour: green for what is agreed, blue for
    a proposal that waits on the reader, red where nothing can be done with it. ``yours``: the
    proposed version waits on the reader's organisation."""
    said = [Pill(f"v{agreed} agreed", "ok") if agreed else Pill("No agreed version", "quiet")]
    if agreed and not readable:
        said = [Pill(f"v{agreed} unusable", "bad")]
    if proposed is not None and changes:
        said.append(Pill(f"v{proposed} changes requested", "you" if yours else "quiet"))
    elif proposed is not None:
        said.append(Pill(f"v{proposed} proposed", "you" if yours else "quiet"))
    return tuple(said)


# ---------------------------------------------------------------- the sentence of an event


def event(one: Happening, plan: str, names: Names) -> str | None:
    """The sentence of an event in Activity. ``plan``: its short name. None: a kind this server
    does not know. The start of a simulated run says so too: no line of a list may read as a real
    run."""
    who = inline(one.by.name) if one.by else "Someone"
    lab, n = names["lab"], one.n
    file = inline(one.file or "")
    if one.kind == "connected":
        return f"{who} connected {plan}."
    if one.kind == "proposed":
        said = f"{lab} proposed version {n}."
        return f"{said} It replaces version {one.other}." if one.other else said
    if one.kind == "back":
        return f"{lab} went back to version {n}. It is proposed again."
    if one.kind == "reverted":
        said = f"{lab} went back to version {n}."
        return f"{said} The proposal of version {one.other} ended." if one.other else said
    if one.kind == "not_built":
        return f"Commit {short(one.commit or '')} did not build."
    if one.kind == "source":
        return f"{who} chose {inline(one.source or '')} as the data for {plan}."
    if one.kind == "removed":
        return f"{who} removed {plan}."
    if one.kind == "reviewed":
        said = f"{who} reviewed version {n}"
        return f"{said}: {plural(one.count, 'comment')}." if one.count else f"{said}."
    if one.kind == "requested":
        return f"{who} requested changes on version {n}."
    if one.kind == "withdrew":
        return f"{who} withdrew the request for changes on version {n}."
    if one.kind == "commented":
        return f"{who} commented on version {n}."
    if one.kind == "line":
        return f"{who} commented on {place(file, one.line, first=one.first)}."
    if one.kind == "resolved":
        return f"{who} resolved a comment on {file}."
    if one.kind in ("signed", "approved"):
        org = within(names[one.by.party]) if one.by else "their organisation"
        did = "approved and signed" if one.kind == "approved" else "signed"
        return f"{who} {did} version {n} for {org}."
    if one.kind == "agreed":
        return f"Version {n} is agreed. Both organisations signed it."
    return _of_run(one, who)


def _of_run(one: Happening, who: str) -> str | None:
    run = f"simulated run {one.run}" if one.simulated else f"run {one.run}"
    first = run[:1].upper() + run[1:]
    at = f" at stage {one.stage} of 5" if one.stage else ""
    if one.kind == "started":
        return f"{who} started {run}{f' over {month(one.period)}' if one.period else ''}."
    if one.kind == "finished":
        return f"{first} finished with {plural(one.count or 0, 'value')}."
    if one.kind == "stopped":
        return f"{first} stopped{at}."
    if one.kind == "interrupted":
        return f"{first} was interrupted{at}."
    return None


KINDS: Sequence[tuple[str, str]] = (  # the filter of Activity: a group and its name
    ("", "All"),
    ("versions", "Versions"),
    ("reviews", "Reviews"),
    ("signatures", "Signatures"),
    ("runs", "Runs"),
)
ALL_PLANS = "All plans"
EARLIER = "Show earlier"
