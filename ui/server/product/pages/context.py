"""What every page builder uses: a plan as one person may see it, and the names, seals, faces and
object links of the things in it."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal

from aiab.audit.protocol import AuditError, decode

from server.config import Settings
from server.product import access, build, counts, meaning, prose, raw, seal, views, words_version
from server.product.activity import STAGE_OF, Activity
from server.product.config import Config
from server.product.models import (
    CommitRecord,
    Party,
    PendingReview,
    Person,
    PlanRecord,
    ProposalRecord,
    RunRecord,
    Signature,
    VersionRef,
)
from server.product.review import Reviews, Standing, VersionState, standing, version_state
from server.product.runs import Runs
from server.product.signing import Signing
from server.product.store import Damaged, Store
from server.product.sync import Sync

ROLES: dict[Party, str] = {"lab": "Lab", "auditor": "Auditor"}
FACES = {  # a stage of five to the state of the drawing, and what the drawing shows
    1: ("verify", "checking the signatures"),
    2: ("attest", "proving which software it runs"),
    3: ("data", "sealing the data"),
    4: ("wait", "running the plan"),
    5: ("software", "its report being verified"),
}
SAYS = {state: said for state, said in FACES.values()} | {
    "idle": "at rest",
    "done": "finished",
    "failed": "stopped",
}


@dataclass(frozen=True)
class Context:
    store: Store
    sync: Sync
    reviews: Reviews
    signing: Signing
    runs: Runs
    config: Config
    settings: Settings
    trust: dict
    activity: Activity


class Moved(Exception):
    """This page is at ``href``. ``permanent``: it has moved there for good."""

    def __init__(self, href: str, permanent: bool = False) -> None:
        super().__init__(href)
        self.href, self.permanent = href, permanent


@dataclass(frozen=True)
class Typed:
    """What a refused form of a version held, so that the page is drawn with the text still in
    its field and the reason beside it."""

    form: Literal["comment", "line", "reply", "review", "pending", "finish", "resolve", "withdraw"]
    text: str = ""
    file: str = ""
    line: int | None = None
    thread: str = ""  # a thread's id for "reply" and "resolve", "c1" for "pending"
    outcome: str = ""
    error: str = ""  # the sentence
    first: int | None = None  # of a range that ends at ``line``


# ---------------------------------------------------------------- one plan


@dataclass(frozen=True)
class SeenPlan:
    """One plan as this person may see it."""

    record: PlanRecord
    commits: list[CommitRecord]  # newest first
    proposals: list[ProposalRecord]  # oldest first
    open: ProposalRecord | None
    standing: Standing | None  # of the open one
    failing: CommitRecord | None  # the newest commit, when it did not build; lab only
    pending: dict[int, PendingReview]  # this person's own, by version
    title: str
    short: str
    runs: list[RunRecord]  # newest first
    _signatures: Callable[[int], dict[Party, Signature | None]] = field(repr=False)

    @property
    def id(self) -> str:
        return self.record.plan_id

    @property
    def href(self) -> str:
        return f"/plans/{self.id}"

    @property
    def agreed(self) -> int | None:
        """The version that runs."""
        return self.record.agreed[-1].n if self.record.agreed else None

    @property
    def shown(self) -> int:
        """The version a page shows when none is asked for."""
        return self.agreed or self.record.current

    @property
    def ran(self) -> bool:
        """The agreed version has a result."""
        return any(run.plan.n == self.agreed and reported(run) for run in self.runs)

    def yours(self, person: Person) -> bool:
        """The proposed version waits on this person's organisation."""
        return self.standing is not None and person.party in self.standing.waits_on

    def ref(self, n: int) -> VersionRef | None:
        return next((ref for ref in self.record.versions if ref.n == n), None)

    def state(self, n: int) -> VersionState:
        return version_state(self.record, self.proposals, n)

    def signed(self, n: int) -> dict[Party, Signature | None]:
        """The signatures on this version that verify now."""
        return self._signatures(n)

    def commit_of(self, n: int) -> CommitRecord | None:
        """The commit this version was built from first."""
        ref = self.ref(n)
        return next((c for c in self.commits if ref is not None and c.sha == ref.commit), None)


def reported(run: RunRecord) -> bool:
    """It ended with a result that this server could check, or with a simulated one."""
    return run.status == "completed" and run.report is not None and run.report.result is not None


def shown(text: str) -> str:
    """Text from a repository or a person: a hidden character is shown as one."""
    return prose.visible(text)


@lru_cache(maxsize=128)
def document(raw_plan: bytes) -> dict:
    """The content of a plan.json. Nobody changes what this returns."""
    return json.loads(raw_plan)


def title_of(ctx: Context, plan_id: str, n: int) -> str:
    """The title the lab wrote in this version, or the plan's id when it cannot be read."""
    try:
        return shown(document(ctx.store.plan_bytes(plan_id, n))["title"])
    except (Damaged, ValueError, KeyError, TypeError):
        return plan_id


def _see(
    ctx: Context, person: Person, record: PlanRecord | None, runs: Sequence[RunRecord]
) -> SeenPlan | None:
    """None without a plan, and for one whose connection has not made its first version."""
    if record is None or not record.versions:
        return None
    record, commits = access.view_of(record, ctx.store.commits(record.plan_id), person)
    plan_id = record.plan_id
    proposals = ctx.store.proposals(plan_id)
    last = proposals[-1] if proposals and proposals[-1].n == record.proposals[-1] else None
    now = last if last is not None and last.closed is None else None
    stands = None
    if now is not None:
        stands = standing(record, now, ctx.signing.signatures(plan_id, now.current))
    own = (ctx.store.pending(plan_id, ref.n, person) for ref in record.versions)
    return SeenPlan(
        record=record,
        commits=commits,
        proposals=proposals,
        open=now,
        standing=stands,
        failing=next((c for c in commits if c.sha == record.failing), None),
        pending={one.n: one for one in own if one is not None},
        title=title_of(ctx, plan_id, record.agreed[-1].n if record.agreed else record.current),
        short=short_name(plan_id),
        runs=[run for run in runs if run.plan.plan_id == plan_id],
        _signatures=lru_cache(maxsize=None)(lambda n: ctx.signing.signatures(plan_id, n)),
    )


def open_plan(ctx: Context, person: Person, plan_id: str) -> SeenPlan | None:
    record = ctx.store.plan(plan_id)
    return _see(ctx, person, record, ctx.runs.list(plan_id)) if record is not None else None


def all_plans(ctx: Context, person: Person) -> tuple[list[SeenPlan], int, list[RunRecord]]:
    """Every plan, last changed first, the count of those that cannot be read, and every run,
    newest first."""
    records, unreadable = ctx.store.plans()
    runs = ctx.runs.list()
    seen = [_see(ctx, person, record, runs) for record in records]
    found = [plan for plan in seen if plan is not None]
    return sorted(found, key=changed_at, reverse=True), unreadable, runs


def changed_at(plan: SeenPlan) -> str:
    """The time of the last version, signature or comment. Never that of a commit that did not
    build: an auditor would learn that one arrived."""
    times = [ref.built for ref in plan.record.versions]
    if plan.proposals:
        last = plan.proposals[-1]
        times += [event.at for event in last.events]
        times += [comment.at for thread in last.threads for comment in thread.comments]
    return max(times)


def source_name(ctx: Context, plan: PlanRecord) -> str:
    """The plan's own name for its data: of the version that runs, else of the newest."""
    n = plan.agreed[-1].n if plan.agreed else plan.current
    try:
        config = counts.log_step(document(ctx.store.plan_bytes(plan.plan_id, n)))["config"]
        return shown(config["source"])
    except (Damaged, ValueError, KeyError, TypeError, StopIteration):
        return plan.plan_id


# ---------------------------------------------------------------- what a version holds


@lru_cache(maxsize=32)
def _bundle(raw_plan: bytes, trust: str) -> Any:
    """The box's reading of these bytes, or None when it refuses them. One request reads the
    same version several times."""
    return build.box_check(raw_plan, json.loads(trust))[0]


def side(
    ctx: Context, plan_id: str, n: int, trust: Mapping[str, Any] | None = None
) -> tuple[meaning.Side | None, str | None]:
    """A version with everything read, or the sentence that says why it cannot be shown."""
    record = ctx.store.version(plan_id, n)
    try:
        raw_plan, source = ctx.store.plan_bytes(plan_id, n), ctx.store.source(plan_id, n)
    except Damaged:
        record = None
    if record is None:
        return None, words_version.damaged(n)
    used = json.dumps(trust if trust is not None else ctx.trust, sort_keys=True)
    bundle = _bundle(raw_plan, used)
    if bundle is None:
        return None, words_version.no_longer_accepted(n)
    return meaning.Side(bundle.plan, bundle, record, source, dict(ctx.config.names)), None


def run_side(ctx: Context, run: RunRecord) -> meaning.Side | None:
    """The version as it ran, read with the trust file of that day: a model that left the
    box's list since does not take the words from an old result. None when the stored version
    is not the one that ran."""
    try:
        trust = decode((ctx.runs.folder(run.id) / "trust.json").read_bytes())
    except (OSError, AuditError):
        trust = None
    found = side(ctx, run.plan.plan_id, run.plan.n, trust)[0]
    return found if found is not None and found.version.digest == run.plan.digest else None


# ---------------------------------------------------------------- names


def initials(name: str) -> str:
    """NL for Northwind Labs, A for alice."""
    words = re.findall(r"\w+", name)
    if words and words[0].lower() == "the" and len(words) > 1:
        words = words[1:]
    return "".join(word[0] for word in words[:2]).upper()


def org(ctx: Context, party: Party) -> views.Org:
    name = ctx.config.names[party]
    return views.Org(party, name, ROLES[party], initials(name))


def short_name(plan_id: str) -> str:
    """Subscription use, for subscription-use."""
    text = re.sub(r"[-_]+", " ", plan_id).strip() or plan_id
    return text[:1].upper() + text[1:]


def frame(
    title: Sequence[str],
    crumbs: Sequence[views.Link] = (),
    refresh: int = 30,
    reload: int | None = None,
) -> views.Frame:
    """``title``: the parts before "Snoopy", the nearest first: ("Code", "Version 2", ...)."""
    return views.Frame(", ".join([*title, "Snoopy"]), tuple(crumbs), refresh, reload)


def plan_crumbs(plan: SeenPlan, tab: str, last: str) -> tuple[views.Link, ...]:
    """Plans / Subscription use / ``last``. ``tab`` is the one the plan's crumb opens, that
    lists what the page shows: "versions" for a version and a commit, "runs" for a run and New
    run. ``last`` "": a page of the plan itself, whose crumb is the last."""
    first = views.Link("Plans", "/plans")
    if not last:
        return first, views.Link(plan.short)
    return (
        first,
        views.Link(plan.short, f"{plan.href}/{tab}" if tab else plan.href),
        views.Link(last),
    )


def message(found: raw.Message | None) -> views.Message | None:
    """A message of the words modules, for a template. Its link goes: a template draws an
    ``Obj``, and only the caller knows which one."""
    return views.Message(found.tone, found.text) if found is not None else None


# ---------------------------------------------------------------- seals, faces, object links


def seal_of(ctx: Context, plan: SeenPlan, n: int) -> views.Seal:
    """The seal of a version, with the halves of the signatures that verify now. The outline
    when the plan has no such version."""
    ref = plan.ref(n)
    if ref is None:
        return views.Seal(None)
    held = {party for party, one in plan.signed(n).items() if one is not None}
    return views.Seal(seal.bare(ref.digest), seal.signed(held))


def agreed_seal(ctx: Context, plan: SeenPlan) -> views.Seal:
    return seal_of(ctx, plan, plan.agreed) if plan.agreed else views.Seal(None)


def face(state: str, simulated: bool, still: bool = True) -> views.BoxFace:
    """``state``: a state of the drawing. ``FACES`` gives the one of a stage."""
    label = f"The box, {SAYS[state]}{' (simulated)' if simulated else ''}"
    return views.BoxFace(state, simulated, still, label)  # type: ignore[arg-type]


def run_face(run: RunRecord) -> views.BoxFace:
    """The small box of a run: where it is, and whether it moves."""
    if run.status != "running":
        return face("done" if run.status == "completed" else "failed", run.mode == "demo")
    left = (s.key for s in run.stages if s.state in ("running", "waiting"))
    stage = STAGE_OF[next(left, "offline")]
    return face(FACES[stage][0], run.mode == "demo", still=False)


def plan_obj(ctx: Context, plan: SeenPlan) -> views.Obj:
    return views.Obj("plan", plan.short, plan.href, seal=agreed_seal(ctx, plan))


def version_obj(
    ctx: Context, plan: SeenPlan, n: int, tab: str = "", linked: bool = True
) -> views.Obj:
    """``tab``: "code" or "discussion". It is named after the version then."""
    text, href = f"Version {n}", f"{plan.href}/versions/{n}"
    if tab:
        text, href = f"{text}, {tab.capitalize()}", f"{href}/{tab}"
    there = linked and plan.ref(n) is not None
    return views.Obj("version", text, href if there else None, seal=seal_of(ctx, plan, n))


def run_obj(ctx: Context, plan: SeenPlan, run: RunRecord) -> views.Obj:
    href = f"{plan.href}/runs/{run.number}"
    return views.Obj("run", f"Run {run.number}", href, face=run_face(run))


def commit_obj(plan: SeenPlan, sha: str) -> views.Obj:
    return views.Obj("commit", f"Commit {sha[:7]}", f"{plan.href}/commits/{sha}")


def settings_obj(plan: SeenPlan) -> views.Obj:
    return views.Obj("settings", f"Settings of {plan.short}", f"{plan.href}/settings")
