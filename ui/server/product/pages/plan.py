"""A plan, read like a repository: the head of its four tabs, the tab Plan (the explorer), the
tab Reviews (every version), and a commit that did not build."""

from __future__ import annotations

from collections.abc import Sequence

from server.product import code, models, views, words, words_version
from server.product.meaning import inline
from server.product.models import CommitRecord, Party, Person
from server.product.pages import context, plan_settings, works
from server.product.pages.context import Context, SeenPlan
from server.product.prose import visible
from server.product.words import MAX_TITLE

CHECK_COMMAND = "uv run --locked python -m server.product.check <folder>"
TABS = (
    ("plan", "Plan", ""),
    ("reviews", "Reviews", "/versions"),
    ("runs", "Runs", "/runs"),
)
SETTINGS = ("settings", "Settings", "/settings")
TONES = {  # the state of a version to the colour of its row's bar
    "agreed": "ok",
    "changes": "amber",
    "proposed": "now",
    "damaged": "bad",
}


# ---------------------------------------------------------------- what the version pages use too


def signed_parties(plan: SeenPlan, n: int) -> tuple[Party, ...]:
    """The parties whose signature on this version verifies now, the lab first."""
    held = plan.signed(n)
    return tuple(party for party in ("lab", "auditor") if held.get(party) is not None)


def pill(kind: str) -> views.Pill:
    """``kind``: of a VersionState, or "damaged"."""
    return views.Pill(*words_version.PILLS[kind])  # type: ignore[arg-type]


def subject_of(commit: CommitRecord | None) -> str:
    """The lab's words: a page prints them in quotes."""
    return inline(commit.subject, MAX_TITLE) if commit is not None else ""


def cannot_show(ctx: Context, plan: SeenPlan, n: int | None) -> str | None:
    """Why a version cannot be shown. None: it can."""
    return context.side(ctx, plan.id, n)[1] if n is not None else None


# ---------------------------------------------------------------- the head


def head(
    ctx: Context, person: Person, plan: SeenPlan, tab: str, shown: int | None = None
) -> views.PlanHead:
    """``tab``: plan, reviews, runs or settings. ``shown``: the version the Plan tab shows, when
    the reader chose one."""
    lab, record = person.party == "lab", plan.record
    damaged = cannot_show(ctx, plan, plan.agreed) is not None
    status = words_version.plan_status(
        record,
        plan.standing,
        person,
        ctx.config.names,
        failing=plan.failing,
        ran=plan.ran,
        damaged=damaged,
        seconds=ctx.config.poll_seconds,
    )
    notice = None
    if lab and plan.open is None and plan.failing is None:  # what "the newest commit" gave
        last = plan.proposals[-1] if plan.proposals else None
        notice = words_version.came_back(record) or words_version.went_back(record, last)
    action = None
    if plan.agreed is not None and not damaged:
        # The one main action is on one thing: what waits for the reader comes before a first run.
        waits = plan.yours(person) or (lab and plan.failing is not None)
        first = not plan.ran and not waits
        action = views.Action(
            "link",
            "New run",
            f"{plan.href}/runs/new",
            look="main" if first else "plain",
            beam=first,
        )
    tabs = (*TABS, SETTINGS) if lab else TABS
    n = shown if shown is not None else plan.shown
    ref = plan.ref(n)
    return views.PlanHead(
        plan_id=plan.id,
        short=plan.short,
        title=plan.title,
        seal=context.agreed_seal(ctx, plan),
        status=status,
        notice=notice,
        action=action,
        tabs=tuple(views.Tab(k, text, plan.href + end, k == tab) for k, text, end in tabs),
        shown=n,
        digest=ref.digest if ref is not None else "",
        pill=pill("damaged" if cannot_show(ctx, plan, n) else plan.state(n).kind) if ref else None,
        choices=tuple(
            views.VersionChoice(
                one.n,
                words_version.base_name(one.n, plan.state(one.n)),
                plan.href if one.n == plan.shown else f"{plan.href}?v={one.n}",
                one.n == n,
            )
            for one in reversed(record.versions)
        ),
    )


# ---------------------------------------------------------------- Plan


def explorer(
    ctx: Context,
    person: Person,
    plan_id: str,
    item: str | None = None,
    version: int | None = None,
) -> views.PlanPage | None:
    """``version``: the one the reader chose; without it, or with one the plan does not have,
    the agreed version, else the newest. ``item``: what the right pane shows; step 1 at first."""
    plan = context.open_plan(ctx, person, plan_id)
    if plan is None:
        return None
    asked = version is not None and plan.ref(version) is not None and version != plan.shown
    n = version if asked and version is not None else plan.shown
    problem = cannot_show(ctx, plan, n)
    found = None if problem else works.explorer(ctx, plan, n, item, plan.href, asked)
    return views.PlanPage(
        frame=context.frame([plan.short], context.plan_crumbs(plan, "", "")),
        head=head(ctx, person, plan, "plan", n),
        lines=_lines(ctx, person, plan, n),
        explorer=found,
        problem=problem,
        change_note=words_version.change_note(plan.record.repository.branch)
        if person.party == "lab"
        else None,
    )


def _lines(ctx: Context, person: Person, plan: SeenPlan, n: int) -> tuple[views.PlanLine, ...]:
    """What is new, above the explorer: the commit that failed, then the proposed version."""
    lines = []
    if plan.failing is not None and person.party == "lab":
        why = visible(words_version.first_reason(plan.failing))
        text = f"{words_version.commit_title(plan.failing)}. {why}".strip()
        lines.append(
            views.PlanLine("line-commit", "bad", text, context.commit_obj(plan, plan.failing.sha))
        )
    proposed = plan.open.current if plan.open is not None else None
    if proposed is None and plan.agreed is None:
        proposed = plan.record.current
    if proposed is not None and proposed != plan.agreed:
        yours = plan.yours(person) and cannot_show(ctx, plan, proposed) is None
        text = words_version.proposed_line(proposed, plan.state(proposed), person, yours)
        obj = context.version_obj(ctx, plan, proposed)
        lines.append(views.PlanLine("line-proposed", "you" if yours else "quiet", text, obj))
    return tuple(lines)


# ---------------------------------------------------------------- Reviews


def versions(ctx: Context, person: Person, plan_id: str) -> views.VersionsPage | None:
    plan = context.open_plan(ctx, person, plan_id)
    if plan is None:
        return None
    lab, repository = person.party == "lab", plan.record.repository
    rows = [
        (ref.built, ref.n, _version_row(ctx, person, plan, ref)) for ref in plan.record.versions
    ]
    if lab:  # the auditor's commits hold none of these: access.view_of
        rows += [
            (one.seen, 0, _commit_row(plan, one))
            for one in plan.commits
            if one.result in words_version.COMMIT_PILLS
        ]
    rows.sort(key=lambda row: row[:2], reverse=True)
    following = None
    if lab:
        following = words_version.following(repository, ctx.config.poll_seconds)
    return views.VersionsPage(
        frame=context.frame(["Reviews", plan.short], context.plan_crumbs(plan, "", "")),
        head=head(ctx, person, plan, "reviews"),
        following=following,
        check=plan_settings.check_line(ctx, plan) if lab else None,
        rows=tuple(row for _, _, row in rows),
        note=words_version.UNCHANGED_MAKES_NONE,
    )


def _version_row(
    ctx: Context, person: Person, plan: SeenPlan, ref: models.VersionRef
) -> views.VersionRow:
    n, state = ref.n, plan.state(ref.n)
    problem, names = cannot_show(ctx, plan, n), ctx.config.names
    held = signed_parties(plan, n)
    kind = "damaged" if problem else state.kind
    tone = TONES.get(kind, "quiet")
    if tone == "now" and plan.yours(person) and n == plan.record.current:
        tone = "you"
    return views.VersionRow(
        kind="version",
        href=f"{plan.href}/versions/{n}",
        title=f"Version {n}",
        seal=context.seal_of(ctx, plan, n),
        pill=pill(kind),
        line=words_version.row_line(state, held, names),
        commit=f"commit {words.short(ref.commit)}",
        at=ref.built,
        n=n,
        digest=ref.digest,
        subject=subject_of(plan.commit_of(n)),
        signed=tuple((names[party], party in held) for party in ("lab", "auditor")),
        tone=tone,  # type: ignore[arg-type]
    )


def _commit_row(plan: SeenPlan, commit: CommitRecord) -> views.VersionRow:
    return views.VersionRow(
        kind="commit",
        href=f"{plan.href}/commits/{commit.sha}",
        title=f"Commit {words.short(commit.sha)}",
        seal=None,
        pill=views.Pill(*words_version.COMMIT_PILLS[commit.result]),  # type: ignore[arg-type]
        line="",
        commit=None,
        at=commit.seen,
        subject=subject_of(commit),
        tone="bad",
    )


# ---------------------------------------------------------------- a commit that did not build


def commit(ctx: Context, person: Person, plan_id: str, sha: str) -> views.CommitPage | None:
    """A commit that did not build. The route sends one that gave a version to that version."""
    plan = context.open_plan(ctx, person, plan_id)
    found = next((c for c in plan.commits if c.sha == sha), None) if plan else None
    if plan is None or found is None or person.party != "lab":
        return None
    names, title = ctx.config.names, words_version.commit_title(found)
    newest = plan.record.failing == sha
    if newest:
        status = words_version.fix_and_push(found, names, ctx.config.poll_seconds)
    else:
        status = words_version.newer_came(names)
    still = plan.open.current if plan.open is not None else plan.agreed
    kind = "proposed" if plan.open is not None else "agreed"
    return views.CommitPage(
        frame=context.frame(
            [title, plan.short],
            context.plan_crumbs(plan, "versions", f"Commit {words.short(sha)}"),
        ),
        title=title,
        status=status,
        found=words_version.found_on(plan.record.repository.branch, found),
        subject=subject_of(found),
        check=plan_settings.check_line(ctx, plan),
        still=words_version.still(still, kind, newest) if still is not None else None,
        still_obj=context.version_obj(ctx, plan, still) if still is not None else None,
        why=words_version.why_not_built(found),
        reasons=reasons(found.reasons),
        stages_note=words_version.STAGES_NOTE if found.stage == "box" else None,
        command=CHECK_COMMAND,
    )


def reasons(found: Sequence[models.Reason]) -> tuple[views.Reason, ...]:
    """Why a build or the box refused. For Connect too. The build ends a long list with "More
    follow.", which is no reason: the last one says it."""
    listed = [_reason(one) for one in found if one.message != words_version.MORE_REASONS]
    if listed and len(listed) < len(found):
        last = listed[-1]
        more = words_version.MORE_THAN_SHOWN
        listed[-1] = views.Reason(
            last.place,
            last.message,
            f"{last.rule} {more}" if last.rule else more,
            last.code,
            last.excerpt,
        )
    return tuple(listed)


def _reason(one: models.Reason) -> views.Reason:
    excerpt = None
    if one.excerpt:
        lines = code.excerpt(one.excerpt, one.excerpt_from, one.line, one.file)
        place = words.place(one.file, one.line)
        excerpt = views.Excerpt(
            visible(one.file), visible(place), False, (views.Hunk(None, lines),)
        )
    return views.Reason(
        place=visible(words.place(one.file, one.line, one.path)),
        message=visible(one.message),
        rule=words_version.rule(one.message),
        code=one.code,
        excerpt=excerpt,
    )
