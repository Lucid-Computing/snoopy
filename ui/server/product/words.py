"""The sentences about the server itself, connecting a repository, checking it, its data source
and its removal, and the small forms every words module uses. The sentences
of Home and Activity are in words_home.py, those of versions and runs in words_version.py and
words_run.py. meaning.py writes its own.

A function takes what its sentence names and gives text. Nothing here reads a file."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

from server.display import MONTH_NAMES, MONTHS, day, duration, number, plural
from server.product.models import (
    CommitRecord,
    Party,
    Person,
    PlanRecord,
    Repository,
    RunScope,
)
from server.product.raw import Message
from server.product.render import hm, moment

MAX_TITLE = 400  # characters of a title or a commit's subject inside a sentence
Names = Mapping[Party, str]
OTHER: dict[Party, Party] = {"lab": "auditor", "auditor": "lab"}
NOTHING_CONNECTED = "Nothing was connected."
NOTHING_SIGNED = "Nothing was signed."
TOKEN_VARIABLE = "AIAB_GIT_TOKEN"
KIND_NAMES = {
    "request": "requests",
    "response": "responses",
    "tool_call": "tool calls",
    "tool_result": "tool results",
}


# ---------------------------------------------------------------- small forms


def of(name: str) -> str:
    """Northwind Labs', Halden Assurance's"""
    return f"{name}'" if name.endswith("s") else f"{name}'s"


def both(items: Sequence[str]) -> str:
    """a, b and c"""
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def stop(text: str) -> str:
    """The text with a full stop, unless it ends a sentence already."""
    return text if text.endswith((".", "?", "!")) else f"{text}."


def short(sha: str) -> str:
    return sha[:7]


def box_release(tag: str | None) -> str:
    """box release 0.0.32: the tag is v0.0.32. "" for a run that recorded none."""
    return f"box release {re.sub(r'^v(?=[0-9])', '', tag)}" if tag else ""


def month(period_id: str) -> str:
    """December 2026"""
    year, number_of = period_id.split("-")
    return f"{MONTH_NAMES[int(number_of) - 1]} {year}"


def period(period_id: str, over: bool) -> str:
    """December 2026 (not over)"""
    return month(period_id) if over else f"{month(period_id)} (not over)"


def days(first: datetime, last: datetime) -> str:
    """9 Nov to 27 Dec 2026"""
    begin = f"{first.day} {MONTHS[first.month - 1]}"
    if first.year != last.year:
        begin += f" {first.year}"
    end = f"{last.day} {MONTHS[last.month - 1]} {last.year}"
    return end if first.date() == last.date() else f"{begin} to {end}"


def instant(seconds: float) -> datetime:
    """A log record's time."""
    return datetime.fromtimestamp(seconds, UTC)


def _time(text: str) -> datetime:
    return datetime.fromisoformat(text).astimezone(UTC)


def covered(scope: RunScope) -> str:
    """December 2026, or the days when the plan's own dates cut the month."""
    start, end = _time(scope.start), _time(scope.end)
    whole = start.day == 1 and not any((start.hour, start.minute, start.second))
    after = end - timedelta(microseconds=1)
    whole = whole and after.month == start.month and (end.day, end.hour, end.minute) == (1, 0, 0)
    return month(scope.period) if whole else days(start, after)


def spent(started: str, finished: str | None) -> str:
    """14 min 8 s, or: under 1 s"""
    seconds = (_time(finished) - _time(started)).total_seconds() if finished else 0
    return duration(int(seconds)) if seconds >= 1 else "under 1 s"


def polling(seconds: int) -> str:
    return f"Snoopy checks every {seconds} seconds." if seconds else UNPOLLED


UNPOLLED = "Snoopy checks when you ask it to."


# ---------------------------------------------------------------- the newest commit


def did_not_build(commit: CommitRecord) -> str:
    return f"Commit {short(commit.sha)} did not build"


def not_usable(commit: CommitRecord) -> str:
    """The newest commit, when it gave no version. "error": Snoopy failed, not the plan."""
    if commit.result == "error":
        return f"Commit {short(commit.sha)} could not be read"
    return did_not_build(commit)


# ---------------------------------------------------------------- answers in the address


def _changed(commit: CommitRecord) -> str:
    count = len(commit.changed) + commit.changed_more
    if not count:
        return ""
    if count <= 2 and not commit.changed_more:
        return f" ({both(commit.changed)} only)"
    return f" ({plural(count, 'file')} changed)"


def _place_of(repository: Repository) -> str:
    """The host for people. A file address has none."""
    shown = repository.shown
    return "the repository" if shown.startswith("file:") else shown.split("/")[0]


def unreached(plan: PlanRecord) -> Message:
    """Why the last check did not get the newest commit."""
    where, branch = _place_of(plan.repository), plan.repository.branch
    reached = plan.check.reached
    last = f" Last reached {moment(reached)}." if reached else ""
    found = {
        "refused": "The repository refused access.",
        "no_branch": f"Branch {branch} does not exist any more.",
        "moved": "The repository answers with another address. Connect it at its new address.",
        "too_large": "The repository is larger than Snoopy reads.",
        "git_missing": "Git is not installed on this server.",
        "timeout": f"{where[:1].upper()}{where[1:]} took too long to answer.",
        "failed": "Snoopy could not finish the last check.",
        "host_not_allowed": "This server may not reach the repository's host.",
        "file_not_allowed": "This server may not read the repository's folder.",
        "not_bare": "The repository's folder is not a bare repository any more.",
        "too_many_versions": "This plan has as many versions as Snoopy keeps. Connect it again"
        " under another plan_id.",
    }.get(plan.check.error or "", f"Could not reach {where}.")
    return Message("error", f"{found}{last}")


def message(
    code: str,
    person: Person | None,
    plan: PlanRecord | None = None,
    commit: CommitRecord | None = None,
    source: tuple[str, str] | None = None,
) -> Message | None:
    """The sentence for ``?m=<code>``. ``commit`` is the plan's newest one, ``source`` the
    plan's name for its logs and the source on this server. None for an unknown code, for a
    code that does not fit what is stored, and for a ``check-*`` code that anyone but the lab
    asks for: those sentences name the newest commit."""
    if code == "sso-off":
        return Message("error", "Single sign-on is not configured on this server.")
    if person is None or person.party != "lab":
        return None
    if code.startswith("check-"):
        return _checked(code, plan, commit) if plan is not None else None
    if code == "connected":
        return Message("ok", CONNECTED) if plan is not None else None
    if code == "removed":
        return Message("ok", "The plan was removed. Your repository was not touched.")
    if code == "remove-refused":
        return Message("error", KEPT)
    if code == "remove-busy":
        return Message(
            "error",
            "The plan was not removed: Snoopy is reading its repository now. Try again in a"
            " minute.",
        )
    if code == "source-missing":
        return Message("error", "Choose a data source. Nothing was saved.")
    if code == "source-saved" and source is not None:
        return Message("ok", f"Saved. {read_from(*source)}")
    return None


def read_from(named: str, source: str) -> str:
    """The plan's own name for its logs, and the source on this server that stands for it."""
    return f"{named} is read from {source} on this server."


KEPT = (
    "This plan has signed versions. It stays, so that its signatures and results remain readable."
)


def _checked(code: str, plan: PlanRecord, commit: CommitRecord | None) -> Message | None:
    if code == "check-busy":
        return Message("ok", "A check is already running.")
    if code == "check-unreachable":
        return None if plan.check.ok else unreached(plan)
    if code == "check-none":
        return Message("ok", f"No new commit on {plan.repository.branch} since {short(plan.head)}.")
    if commit is None:
        return None
    sha, result = short(commit.sha), commit.result
    if code == "check-failed" and result == "failed":
        return Message("error", f"Commit {sha} did not build.")
    if code == "check-failed" and result == "error":
        return Message("error", f"Snoopy could not finish reading commit {sha}. It tries again.")
    if code == "check-back" and result == "same" and commit.version is not None:
        return Message(
            "ok", f"Commit {sha} gives version {commit.version} again. It is proposed again."
        )
    if code == "check-built" and result == "built":
        return Message("ok", f"New commit {sha}. Built version {commit.version}.")
    if code == "check-same" and result in ("same", "built"):
        return Message(
            "ok",
            f"Commit {sha} does not change the plan{_changed(commit)}. No new version.",
        )
    if code == "check-reverted" and result == "same":
        return Message("ok", f"Commit {sha} gives version {plan.current} again. No new version.")
    return None


# ---------------------------------------------------------------- connecting


def lead(auditor: str) -> str:
    return f"Read only. {auditor} sees the plan files of each version, nothing else."


PRIVATE = f"A private repository needs a read token on the server ({TOKEN_VARIABLE})."
CONNECT_FIELDS = {  # the code of a refusal before any check, and the field it is about
    "bad_address": "url",
    "scheme": "url",
    "token_in_address": "url",
    "host_not_allowed": "url",
    "file_not_allowed": "url",
    "not_bare": "url",
    "bad_branch": "branch",
    "bad_folder": "folder",
}


def address_hint(files: bool) -> str:
    """``files``: this server may read some of its own folders."""
    kind = "An https or file address" if files else "An https address"
    return f"{kind}, as you would clone it."


def connect_stage(key: str, state: str, info: Mapping[str, str], branch: str) -> str:
    """One of the four checks: what it does, or what it found."""
    if state != "done":
        return {
            "reach": "Reach the repository",
            "find": f"Find plan.yaml on {branch}",
            "build": "Build plan.json",
            "box": "Check that the box would accept the plan",
        }[key]
    if key == "reach":
        return f"Reached {_repository(info.get('shown', ''))}"
    if key == "find":
        return f"Found plan.yaml at commit {short(info.get('commit', ''))}"
    if key == "build":
        return f"Built plan.json, {number(int(info.get('bytes', 0)))} bytes"
    return f"The box would accept this plan: {plural(int(info.get('steps', 0)), 'step')}"


def to_fix(files: Sequence[str], more: bool) -> str:
    """1 thing to fix in steps/match.py. ``files``: the file of each reason. ``more``: the
    build stopped counting."""
    count, named = len(files), sorted(set(files))
    where = named[0] if len(named) == 1 else plural(len(named), "file")
    return f"{'At least ' if more else ''}{plural(count, 'thing')} to fix in {where}."


def _repository(shown: str) -> str:
    """A repository as a sentence names it. A local one is shown as "file: <name>"."""
    if shown.startswith("file: "):
        return f"the local repository {shown.removeprefix('file: ')}"
    return shown or "the repository"


def _not_connected(code: str, info: Mapping[str, str]) -> str | None:
    host = _repository(info.get("host") or "")
    branch = info.get("branch", "")
    folder = info.get("folder") or "/"
    if code == "no_branch":
        found = f" Found: {info['found']}." if info.get("found") else ""
        return f"Branch {branch} does not exist.{found}"
    if code == "no_plan":
        elsewhere = f" There is one in {info['found'].strip('/')}/." if info.get("found") else ""
        if info.get("found") in ("/", "."):
            elsewhere = " There is one in /."
        return f"No plan.yaml in {folder} on {branch}.{elsewhere}"
    if code == "too_large":
        limit = info.get("limit")
        size = f"larger than {limit}" if limit else "too large"
        return f"The repository is {size}. Connect a repository that holds only the plan."
    return {
        "bad_address": "Snoopy cannot use this address. Paste it as git remote -v shows it.",
        "scheme": "The address must start with https:// or file://.",
        "token_in_address": "Do not put a token in the address.",
        "host_not_allowed": f"This server may not reach {host}.",
        "file_not_allowed": "This server may not read that folder.",
        "not_bare": "Snoopy cannot read this folder. Make it with git clone --bare.",
        "bad_branch": "This is not the name of a branch.",
        "bad_folder": "This is not a folder of a repository. Write it as audit/plan, or / for"
        " the root.",
        "unreachable": f"Could not reach {host}. Check the address.",
        "timeout": f"{host[:1].upper()}{host[1:]} took too long to answer. Try again.",
        "refused": f"The repository refused access. Is it private? It needs {TOKEN_VARIABLE}.",
        "moved": "The repository answers with another address. Write that address here.",
        "git_missing": "Git is not installed on this server.",
        "failed": "Git could not read the repository.",
        "box": "The box would refuse this plan. Fix it, push, and connect again.",
        "build": "Snoopy could not build plan.json. Fix it, push, and connect again.",
        "taken": f"A plan with the id {info.get('plan_id', '')} is already connected.",
        "restarted": "The server restarted.",
        "busy": "Another connection is being checked. Wait for it to end.",
        "error": "Snoopy could not finish reading this commit.",
        "internal_error": "The server could not finish this. Try again.",
    }.get(code)


def not_connected(code: str, info: Mapping[str, str]) -> Message:
    """Why a repository was not connected. A code without a sentence is shown as it is, with no
    invented explanation."""
    text = _not_connected(code, info) or f"Snoopy stopped with the code {code}."
    return Message("error", f"{text} {NOTHING_CONNECTED}")


CONNECTED = "Connected. Version 1 is built."


# ---------------------------------------------------------------- a plan's settings


def checked(at: str | None, seconds: int, long: bool) -> str:
    """The line beside "Check for new commits". ``seconds``: between two checks."""
    if not at:
        return f"Not checked yet. {polling(seconds)}" if long else "Not checked yet."
    return f"Checked {moment(at)}. {polling(seconds)}" if long else f"Checked {hm(at)}."


def source_note(auditor: str) -> str:
    return f"This choice is not part of the signed plan. {auditor} sees it on each run."


def remove_text(versions: int) -> str:
    gone = "unsigned version" if versions == 1 else f"{number(versions)} unsigned versions"
    return (
        f"Snoopy stops following the repository and deletes its {gone}. Your repository is not"
        " touched."
    )


# ---------------------------------------------------------------- reasons a plan was refused


def lines(line: int, first: int | None = None) -> str:
    """line 9, or for a range: lines 9 to 15"""
    return f"line {line}" if first is None else f"lines {first} to {line}"


def place(file: str, line: int | None, path: str | None = None, first: int | None = None) -> str:
    """steps/match.py, line 2"""
    parts = [file]
    if line is not None:
        parts.append(lines(line, first))
    if path:
        parts.append(path)
    return ", ".join(parts)


# ---------------------------------------------------------------- what a version releases


def values(count: int) -> str:
    return plural(count, "value")


# ---------------------------------------------------------------- the server itself


NO_BOX = "No box connected. Runs are simulated."
NOT_ATTESTED = "Box connected. Not attested yet."


def attested(release: str | None, at: str) -> str:
    named = box_release(release).capitalize() or "The box"
    return f"{named}, attested on {day(at)}."


def demo_login(test_keys: bool, synthetic: bool) -> str:
    """Only the parts that are true on this server."""
    parts = [
        *(["test keys"] if test_keys else []),
        *(["synthetic data"] if synthetic else []),
        "simulated runs",
    ]
    return f"This server is a demo: {', '.join(parts)}."


ACCOUNTS = "Accounts are made on the server, from the command line."


FORGET = "This browser will not be able to sign with it again. Signatures already made stay valid."


def root_note(org: str) -> str:
    return f"The first 8 characters. Compare them with the key {org} gave you outside Snoopy."


DIGEST_COMMAND = (
    "uv run --locked python -m auditor.baked --folder <folder with plan.json>"
    " --trust aiab/baked/trust.json digest"
)
LOCKED = (
    "Another Snoopy server uses this server's storage. Stop one of the two, then reload this page."
)
NOT_FOUND = ("Not found", "This page does not exist, or your organisation cannot see it.")
WENT_WRONG = (
    "Something went wrong",
    "The server could not finish this. Nothing was signed or sent. Try again, and tell the Snoopy"
    " team if it happens twice.",
)
NOT_UNDERSTOOD = (
    "Something went wrong",
    "The server could not read this request. Nothing was done. Open the page again.",
)
NOT_SENT_HERE = (
    "Something went wrong",
    "This request did not come from a page of this server. Nothing was done. Open the page again.",
)
