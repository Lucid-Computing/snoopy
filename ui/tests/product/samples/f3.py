"""The review of a version: its header, its two tabs (Changes, Discussion), its dialogs.

Version 2 against version 1 (agreed) unless a sample says otherwise. ``page`` puts a head and a
tab together."""

from __future__ import annotations

from dataclasses import replace

from markupsafe import Markup

from samples import add
from samples import common as c
from server.product import views as v
from server.product.pages.context import initials

L, A = c.shell("lab", "plans"), c.shell("auditor", "plans")
L1, A1 = c.shell("lab", "plans", needs=1), c.shell("auditor", "plans", needs=1)


def here(n: int, tab: str = "", query: str = "") -> str:
    return f"{c.PLAN}/versions/{n}{'/' + tab if tab else ''}{query}"


# ---------------------------------------------------------------- the header


def tabs(n: int, current: str, open_comments: int = 0) -> tuple[v.Tab, v.Tab]:
    said = f"Discussion, {open_comments} open" if open_comments else "Discussion"
    return (
        v.Tab("changes", "Changes", here(n), current == "changes"),
        v.Tab("discussion", said, here(n, "discussion"), current == "discussion"),
    )


def browse(n: int) -> v.Link:
    """The one link out of a review. Version 1 is the agreed one in most samples."""
    return v.Link(f"Browse the plan at version {n}", c.PLAN if n == 1 else f"{c.PLAN}?v={n}")


SIGNED_AT = {"lab": "29 Dec 2026", "auditor": "29 Dec 2026"}  # the hour is in Discussion


def who_signed(signed: v.Signed) -> str:
    def one(party: v.Party) -> str:
        held = signed in (party, "both")
        return f"{c.PERSON[party]}, {SIGNED_AT[party]}" if held else "not signed"

    return f"{c.LAB}: {one('lab')}. {c.AUDITOR}: {one('auditor')}."


def sign_action(n: int) -> v.Action:
    return v.Action("dialog", f"Sign version {n}", "?dialog=sign", look="main", dialog="sign")


def start_review(n: int) -> v.Action:
    return v.Action(
        "post",
        "Start review",
        here(n, "review"),
        look="main",
        busy="Starting",
        replace=True,
    )


FINISH = v.Action("dialog", "Finish review", "?dialog=finish", look="main", dialog="finish")
DISCARD = v.Action("dialog", "Discard review", "?dialog=discard", look="quiet", dialog="discard")
COPY = c.COPY_LINK


def head(n: int, status: str, pill: str = "Proposed", signed: v.Signed = "none", **more):
    """``more``: other fields. ``yours`` True unless told: it waits on the reader. The head then
    carries the beam, so its action never does."""
    made = v.VersionHead(
        plan_id=c.ID,
        n=n,
        title=f"Version {n}",
        seal=c.mark(n, signed),
        pill=c.pill(pill),
        subject=c.SUBJECT[n],
        status=status,
        yours=True,
        action=None,
        signatures=who_signed(signed),
        notices=(),
        request=None,
        tabs=tabs(n, "changes"),
        seen=f"{n}:{pill}:{signed}".lower().replace(" ", "-"),
        off=False,
        sign=None,
        finish=None,
        discard=None,
        digest=c.DIGEST[n],
        browse=browse(n),
        own_signature=None,
    )
    return replace(made, **more)


# ---------------------------------------------------------------- exactly what is signed


def exact(n: int) -> v.Exact:
    day = "28 Dec 2026, 09:12 UTC" if n == 1 else "29 Dec 2026, " + c.BUILT[n][11:16] + " UTC"
    return v.Exact(
        line=f"plan.json, {c.SIZE[n]}. Built on {day}, from commit {c.SHA[n]}.",
        digest=c.DIGEST[n],
        bits_label="Drawn as bits, to compare with the other organisation's screen.",
        copy=v.Action("copy", "Copy digest", c.DIGEST[n]),
        download=c.download_plan(n),
        help=v.HelpLink("How to check it yourself", "check-seal"),
        check=c.CHECK_SEAL,
    )


def sign_dialog(
    party: v.Party, n: int, other_signed: bool, open_line: str | None = None, open: bool = False
) -> v.SignDialog:
    me, other = c.ORG[party].name, c.LAB if party == "auditor" else c.AUDITOR
    first = (
        f"Version {n} becomes the agreed version at once. {other} has signed."
        if other_signed
        else f"Version {n} becomes the agreed version when {other} also signs."
    )
    return v.SignDialog(
        title=f"Sign version {n}",
        seal=c.mark(n, ("lab" if party == "auditor" else "auditor") if other_signed else "none"),
        under=f"Version {n} of {c.SHORT}",
        who=f"You sign as {c.PERSON[party]} for {me}.",
        lines=(
            first,
            "Either organisation can then run it on any month of assistant-prod.",
            "A signature cannot be withdrawn. A newer agreed version replaces it.",
            *(["Version 1 stays valid for the results already made."] if n > 1 else []),
        ),
        open_line=open_line,
        test_keys="Test keys. A real box would refuse this signature.",
        button=f"Sign version {n}",
        exact=exact(n),
        open=open,
        party=party,
        member=c.PERSON[party],
        digest=c.DIGEST[n],
        trusted="A" * 43 + "=",
        upload=here(n, "signatures"),
        org=me,
        review=party == "auditor",
    )


# ---------------------------------------------------------------- what changes


def claim(key: str, icon: str, title: str, *means: str, **more) -> v.Claim:
    made = v.Claim(key, icon, title, "", means, None, None, None, None, None)
    return replace(made, **more)


def claims(n: int) -> dict[str, v.Claim]:
    """The claims of Summary on a version of the example."""
    py = "steps/sessions.py"
    summary = "steps/summary.py"
    length = len(c.SOURCE[n][summary].splitlines())
    cut = "0.7" if n == 1 else "0.8"
    return {
        "kinds": claim(
            "kinds-logs",
            "data",
            "The plan reads requests only.",
            "Responses, tool calls and tool results are never read.",
            excerpt=c.excerpt(n, "plan.yaml", "filter: { kinds"),
            out=c.in_code(n, "plan.yaml", c.line_of(n, "plan.yaml", "filter: { kinds")),
        ),
        "logs": claim(
            "logs",
            "data",
            "A run can read any month of assistant-prod, from every sender.",
            "The plan sets no dates and no list of senders.",
            "The month is chosen at each run.",
            excerpt=c.excerpt(n, "plan.yaml", "input_scope:"),
            out=c.in_code(n, "plan.yaml", c.line_of(n, "plan.yaml", "input_scope:")),
        ),
        "sessions": claim(
            "python-sessions",
            "code",
            "sessions.py rewrites the records before the model reads them.",
            "Snoopy does not summarise Python. Read the 20 lines.",
            "They set MAX_REQUESTS = 12 and MAX_CHARS = 2000.",
            lab_words=c.DESCRIBED["sessions"],
            excerpt=c.excerpt(n, py, "MAX_REQUESTS = 12"),
            out=c.in_code(n, py, 1),
        ),
        "cutoff": claim(
            "cutoff-work-related",
            "model",
            f"The model is unsure below a confidence of {cut}.",
            "An unsure session gets no label.",
            excerpt=c.excerpt(n, "plan.yaml", "threshold:"),
            out=c.in_code(n, "plan.yaml", c.line_of(n, "plan.yaml", "threshold:")),
        ),
        "labels": claim(
            "labels-work-related",
            "model",
            "The model sorts sessions into work and not_work.",
            "Its 7 lines of instructions define what counts. Read them.",
            excerpt=c.excerpt(n, "plan.yaml", "Is the session related", around=5),
            out=c.in_code(n, "plan.yaml", c.line_of(n, "plan.yaml", "instructions:")),
        ),
        "summary": claim(
            "python-summary",
            "code",
            f"summary.py turns the labels into the {c.VALUES[n]} values.",
            f"Snoopy does not summarise Python. Read the {length} lines. They set LIMIT = 0.10.",
            lab_words=c.DESCRIBED["summary"],
            excerpt=c.excerpt(n, summary, "def run"),
            out=c.in_code(n, summary, 1),
        ),
        "minimum": claim(
            "minimum",
            "count",
            "A count below 5 is reported as 0.",
            "Only whole numbers are covered. not_work_share is exact.",
            excerpt=c.excerpt(n, "plan.yaml", "min_count"),
            out=c.in_code(n, "plan.yaml", c.line_of(n, "plan.yaml", "min_count")),
        ),
    }


CUT_CHANGED = replace(
    claims(2)["cutoff"],
    title="The model is unsure below 0.8. Was 0.7.",
    chip="Changed",
    means=("An unsure session gets no label.", "Expect more unsure sessions."),
    was="0.7",
    now="0.8",
    excerpt=c.changed(1, 2, "plan.yaml", "threshold: 0.8"),
)
CODE_CHANGED = replace(
    claims(2)["summary"],
    title="summary.py changed: 2 lines added.",
    chip="Changed",
    means=("Snoopy does not summarise Python. Read the change.",),
    excerpt=c.changed(1, 2, "steps/summary.py", "unsure = sum"),
)


def bases(n: int, base: int, tab: str = "") -> tuple[v.BaseChoice, ...]:
    said = {1: "Version 1, agreed", 2: "Version 2, replaced by version 3"}
    return tuple(
        v.BaseChoice(k, said[k], here(n, tab, f"?base={k}"), k == base) for k in range(n - 1, 0, -1)
    )


NEW_FIELDS = (
    "lead",
    "compared",
    "bases",
    "bits",
    "bits_help",
    "first",
    "values",
    "claims",
    "unchanged",
)


def summary(n: int, signed: v.Signed = "none", **more) -> v.SummaryTab:
    """What version ``n`` changes against version 1, or what a first version does."""
    first = n == 1
    new = c.value(n, "unsure", "new") if not first else None
    if n == 3:
        share = c.value(
            3, "not_work_share", "meaning changed", "Share of sessions not related to work, 0 to 1"
        )
    every = claims(n)
    changed = () if first else (CUT_CHANGED, CODE_CHANGED)
    if n == 3:
        changed = (
            replace(changed[0], out=every["cutoff"].out),
            replace(
                changed[1],
                title="summary.py changed: 4 lines added, 1 removed.",
                excerpt=c.changed(1, 3, "steps/summary.py", "labelled = sessions"),
                out=every["summary"].out,
            ),
        )
    made = v.SummaryTab(
        lead=f"Version {n} lets {c.VALUES[n]} values leave the box."
        + ("" if first else " 1 is new.")
        + " No free text, no records.",
        compared=None if first else "Compared with",
        bases=() if first else bases(n, 1),
        bits=f"At most {c.BITS[n]} bits per run." + ("" if first else " Was 98."),
        bits_help=v.HelpLink("Bits", "words", "bits"),
        first=first,
        values=c.values_of(1) if first else (new, share) if n == 3 else (new,),
        claims=tuple(every.values()) if first else changed,
        unchanged="" if first else "Unchanged: 3 values, 5 other facts.",
    )
    return replace(made, **{key: value for key, value in more.items() if key in NEW_FIELDS})


def own(n: int, party: v.Party) -> v.Action:
    return v.Action("download", "Download your signature", here(n, f"signatures/{party}"))


# ---------------------------------------------------------------- threads and comments


def comment(party: v.Party, at: str, *paragraphs: str) -> v.Comment:
    who = c.PERSON[party]
    body = Markup("").join(Markup("<p>{}</p>").format(text) for text in paragraphs)
    return v.Comment(who, initials(who), c.ORG[party].name, party, f"2026-12-29T{at}:00Z", body)


def reply(n: int, thread: str) -> v.Action:
    return v.Action("post", "Reply", here(n, f"threads/{thread}/replies"), busy="Sending")


def resolve(n: int, thread: str) -> v.Action:
    return v.Action("post", "Resolve", here(n, f"threads/{thread}/resolve"), look="quiet")


T1 = v.Thread(
    id="t1",
    place="steps/summary.py, line 10",
    written_on=None,
    excerpt=c.excerpt(2, "steps/summary.py", "not_work = sum", around=1),
    open=True,
    folded=None,
    comments=(
        comment(
            "auditor",
            "09:20",
            "Unsure sessions sit in the denominator, so more doubt lowers the share.",
            "Count the share over labelled sessions, and say so in the meaning.",
        ),
        comment("lab", "09:33", "Agreed. The next version divides by labelled sessions."),
    ),
    reply=reply(2, "t1"),
    resolve=resolve(2, "t1"),
    code=v.Link("Open in Changes", here(2) + "#file-steps-summary-py-L10"),
)
T2 = v.Thread(
    id="t2",
    place="steps/summary.py, line 8",
    written_on=None,
    excerpt=c.excerpt(2, "steps/summary.py", "sessions = len", around=1),
    open=False,
    folded="Resolved, 2 comments",
    comments=(
        comment("auditor", "09:22", "Does this count sessions with no request in them?"),
        comment("lab", "09:36", "No. sessions.py gives an item only when there is a request."),
    ),
    reply=reply(2, "t2"),
    resolve=None,
    code=v.Link("Open in Changes", here(2) + "#file-steps-summary-py-L8"),
)


def in_file(thread: v.Thread) -> v.Thread:
    """The same thread as Code draws it: under its line, without the lines around it."""
    return replace(thread, excerpt=None, code=None)


def pending(id: str, line: int, text: str) -> v.Pending:
    where = here(2, f"pending/{id}")
    return v.Pending(
        id,
        line,
        Markup("<p>{}</p>").format(text),
        text,
        v.Action("post", "Save", where, busy="Saving"),
        v.Action("post", "Delete", f"{where}/delete", look="quiet"),
    )


# ---------------------------------------------------------------- the request for changes

REQUEST = v.RequestBlock(
    id="q1",
    open=True,
    title="Changes requested",
    who=f"{c.BOB}, {c.AUDITOR}",
    at="2026-12-29T09:25:00Z",
    text=Markup("<p>Count the share over labelled sessions, and say so in the meaning.</p>"),
    comments="1 comment is open.",
    ended=None,
    ended_obj=None,
    todo=(
        "Change the files and push to main. Snoopy builds version 3 and the review continues there."
    ),
    check=c.check_line(),
    out=v.Link("Open the 1 open comment in Discussion", here(2, "discussion")),
    withdraw=None,
    copy=None,
)
REQUEST_A = replace(
    REQUEST,
    todo=f"Waiting for {c.LAB} to push a new version.",
    check=None,
    out=None,
    withdraw=v.Action(
        "post", "Withdraw request", here(2, "requests/q1/withdraw"), busy="Withdrawing"
    ),
    copy=replace(COPY, note=None),
)

# ---------------------------------------------------------------- finishing a review


def finish(
    text: str = "",
    chosen: str = "comment",
    comments: int = 3,
    error: str | None = None,
    off: dict[str, str] | None = None,
    open: bool = True,
) -> v.FinishDialog:
    off = off or {}
    return v.FinishDialog(
        title="Finish your review of version 2",
        pending=f"Your {comments} pending comments are sent with it." if comments else None,
        outcomes=(
            v.Outcome(
                "comment",
                "Comment",
                "Send your comments. Nothing is decided.",
                "Send comments",
                "Overall comment",
                off.get("comment"),
                not comments,
            ),
            v.Outcome(
                "changes",
                "Request changes",
                f"Version 2 cannot be agreed until {c.LAB} pushes a new version. You can withdraw"
                " the request.",
                "Request changes",
                "What must change before you can sign?",
                off.get("changes"),
                True,
            ),
            v.Outcome(
                "approve",
                "Approve and sign",
                f"You sign version 2 for {c.AUDITOR}. A signature cannot be withdrawn.",
                "Continue to sign",
                "Overall comment",
                off.get("approve"),
                False,
            ),
        ),
        chosen=chosen,
        action=here(2, "review/finish"),
        text=text,
        error=error,
        sign=None
        if "approve" in off
        else sign_dialog(
            "auditor", 2, True, "1 comment is still open. Signing does not resolve it."
        ),
        open=open,
    )


DISCARD_DIALOG = v.ConfirmDialog(
    "discard",
    "Discard your review?",
    "Your 3 pending comments will be deleted.",
    v.Action(
        "post",
        "Discard review",
        here(2, "review/discard"),
        look="danger",
        busy="Discarding",
        replace=True,
    ),
    False,
)

# ---------------------------------------------------------------- a whole page


def filters(n: int, every: bool) -> tuple[v.FilterChoice, ...]:
    return (
        v.FilterChoice("Changed", here(n), not every),
        v.FilterChoice("All files", here(n, "", "?show=all"), every),
    )


HINT = "Select a line number to comment on that line."
FORM_L = v.LineForm(here(2, "threads"), "Comment")
FORM_START = v.LineForm(here(2, "review"), "Start review")
FORM_ADD = v.LineForm(here(2, "pending"), "Add to review")


def code_tab(
    threads: dict | None = None,
    waiting: dict | None = None,
    comment: bool = True,
    every: bool = False,
    n: int = 2,
    **more,
) -> v.CodeTab:
    """Version ``n`` against version 1."""
    files = [
        c.changed_file(1, n, "plan.yaml", comment=comment),
        c.changed_file(1, n, "steps/summary.py", threads, waiting, comment),
    ]
    if every:
        files += [
            c.whole_file(n, "steps/sessions.py", "Unchanged, 20 lines", False, comment),
            c.built_file(n, agreed=not comment),
        ]
    made = v.CodeTab(
        lead="2 files changed, 1 unchanged.",
        filter=filters(n, every),
        compared="Compared with version 1, agreed before this proposal.",
        bases=bases(n, 1),
        bar=None,
        hint=None if threads or waiting else HINT,
        form=FORM_L if comment else None,
        files=tuple(files),
    )
    return replace(made, **more)


def added_file(n: int, path: str, comment: bool = True) -> v.FileView:
    """A file of a first version: every line is added."""
    text = c.SOURCE[n][path]
    count = len(text.splitlines())
    return replace(
        c.whole_file(n, path),
        note=f"New, {count} lines",
        added=count,
        changed=True,
        diff=True,
        hunks=c.diff("", text, path, comment=comment),
    )


def first_files(comment: bool = True) -> v.CodeTab:
    """The files of a first version, each one added."""
    return v.CodeTab(
        lead="3 files, all new.",
        filter=(),
        compared=None,
        bases=(),
        bar=None,
        hint=HINT if comment else None,
        form=v.LineForm(here(1, "threads"), "Comment") if comment else None,
        files=(*(added_file(1, path, comment) for path in c.FILES), c.built_file(1)),
    )


TITLES = {"changes": "", "discussion": "Discussion"}


def page(made: v.VersionHead, tab: v.SummaryTab | v.CodeTab | v.DiscussionTab, open_comments=0):
    """A head and a tab. Changes holds what changes and the files: given one of the two, the
    other is the plain one of that version."""
    kind = "discussion" if isinstance(tab, v.DiscussionTab) else "changes"
    parts = [TITLES[kind], made.title, c.SHORT]
    said = files = None
    if kind == "changes":
        n = min(made.n, 3)
        said = tab if isinstance(tab, v.SummaryTab) else summary(n)
        if isinstance(tab, v.CodeTab):
            files = tab
        else:
            files = first_files() if n == 1 else code_tab(n=n)
    return v.VersionPage(
        frame=c.frame(*[p for p in parts if p], crumbs=c.crumbs(made.title, tab="versions")),
        head=replace(made, tabs=tabs(made.n, kind, open_comments)),
        tab=kind,
        summary=said,
        code=files,
        discussion=tab if kind == "discussion" else None,
    )


def show(name: str, shell: v.Shell, made: v.VersionPage, state: str, message=None) -> None:
    add(name, "version.html", shell, made, state, message)


# ---------------------------------------------------------------- the states, on Changes

TO_SIGN = f"Yours to sign. {c.AUDITOR} can already read it."
FIRST_L = head(1, TO_SIGN, action=sign_action(1), sign=sign_dialog("lab", 1, False))
show("version-first-l", L1, page(FIRST_L, summary(1)), "Lab. The first version, to sign.")
show(
    "version-first-a",
    A1,
    page(head(1, "Yours to review.", action=start_review(1)), summary(1)),
    "Auditor. The first version, to review.",
)
SECOND_L = head(2, TO_SIGN, action=sign_action(2), sign=sign_dialog("lab", 2, False))
LAB_SIGNED_L = head(
    2,
    f"Waiting for {c.AUDITOR} to review.",
    signed="lab",
    yours=False,
    action=COPY,
)
show(
    "version-lab-signed-l",
    L,
    page(LAB_SIGNED_L, summary(2, "lab", own_signature=own(2, "lab"))),
    "Lab. It has signed. The auditor reviews.",
    c.ok(f"Signed. Waiting for {c.AUDITOR} to sign."),
)
TO_REVIEW = head(2, f"Yours to review. {c.LAB} has signed.", signed="lab", action=start_review(2))
show("version-lab-signed-a", A1, page(TO_REVIEW, summary(2, "lab")), "Auditor. The lab signed.")
show(
    "version-auditor-signed-l",
    L1,
    page(
        head(
            2,
            f"Yours to sign. {c.AUDITOR} has signed.",
            signed="auditor",
            action=sign_action(2),
            sign=sign_dialog("lab", 2, True),
        ),
        summary(2, "auditor"),
    ),
    "Lab. The auditor signed first.",
)
show(
    "version-auditor-signed-a",
    A,
    page(
        head(2, f"Waiting for {c.LAB} to sign.", signed="auditor", yours=False, action=COPY),
        summary(2, "auditor", own_signature=own(2, "auditor")),
    ),
    "Auditor. It has signed. The lab has not.",
)
REVIEWING = head(
    2,
    "Your review is in progress. 3 pending comments.",
    signed="lab",
    action=FINISH,
    finish=finish(open=False),
    discard=DISCARD_DIALOG,
)
show(
    "version-reviewing-a",
    A1,
    page(REVIEWING, summary(2, "lab"), 1),
    "Auditor. Its review is in progress, on Summary.",
)
ASKED_L = head(
    2,
    f"{c.AUDITOR} requested changes. Push a new version to main.",
    "Changes requested",
    request=REQUEST,
)
ASKED_A = head(
    2,
    f"You requested changes. Waiting for {c.LAB}.",
    "Changes requested",
    yours=False,
    request=REQUEST_A,
)
show("version-changes-l", L1, page(ASKED_L, summary(2), 1), "Lab. Changes were requested.")
show(
    "version-changes-a",
    A,
    page(ASKED_A, summary(2), 1),
    "Auditor. Its request stands.",
    c.ok(f"Changes requested on version 2. {c.LAB} sees it on its Home."),
)
show(
    "version-withdrawn-a",
    A1,
    page(
        head(
            2,
            "Yours to review.",
            action=start_review(2),
            request=replace(
                REQUEST_A,
                open=False,
                ended="Withdrawn by bob on 29 Dec 2026.",
                comments=None,
                todo=None,
                withdraw=None,
                copy=None,
            ),
        ),
        summary(2),
        1,
    ),
    "Auditor. The request was withdrawn.",
    c.ok("Request withdrawn. Version 2 can be signed again."),
)
AGREED = "Agreed on 29 Dec 2026. Signed by both."
AGREED_2 = "Version 2 is agreed. Both organisations signed it. Runs use it from now on."
show(
    "version-agreed-new-l",
    L1,
    page(
        head(2, AGREED, "Agreed", "both", action=replace(c.FIRST_RUN, beam=False)),
        summary(2, "both", own_signature=own(2, "lab")),
    ),
    "Lab. Just agreed, never run.",
    c.ok(AGREED_2),
)
AGREED_A = head(2, AGREED, "Agreed", "both", yours=False, action=c.NEW_RUN)
show(
    "version-agreed-a",
    A,
    page(AGREED_A, summary(2, "both", own_signature=own(2, "auditor"))),
    "Auditor. Agreed, with runs.",
)
show(
    "version-was-agreed-l",
    L,
    page(
        head(
            1,
            "Agreed on 29 Dec 2026. Version 3 replaced it on 4 Jan 2027.",
            "Replaced",
            "both",
            yours=False,
            notices=(
                v.Notice(
                    "notice-replaced",
                    "Version 3 replaced this version.",
                    c.version(3, "both"),
                ),
            ),
        ),
        summary(1, "both", own_signature=own(1, "lab")),
    ),
    "Lab. A newer agreed version replaced it.",
)
REPLACED = v.Notice("notice-replaced", "Version 3 replaced this version.", c.version(3))
REPLACED_A = head(
    2,
    "Version 3 replaced this version on 29 Dec 2026.",
    "Replaced",
    "lab",
    yours=False,
    notices=(REPLACED,),
)
show(
    "version-replaced-a",
    A,
    page(REPLACED_A, summary(2, "lab")),
    "Auditor. Replaced before it was agreed.",
)
show(
    "version-replaced-open-l",
    L1,
    page(
        replace(
            REPLACED_A,
            seal=c.mark(2),
            signatures=who_signed("none"),
            off=True,
            notices=(
                v.Notice(
                    "notice-replaced",
                    "Version 3 replaced version 2 at 09:41 UTC. Signing is off on this page.",
                    c.version(3),
                ),
            ),
        ),
        summary(2),
    ),
    "Lab. A newer version arrived while the page was open.",
)
show(
    "version-replaced-reviewing-a",
    A1,
    page(
        replace(
            REPLACED_A,
            yours=True,
            notices=(
                v.Notice(
                    "notice-review",
                    "Your 3 pending comments are kept here.",
                    c.version(3),
                    actions=(
                        v.Action("post", "Send comments", here(2, "review/finish"), busy="Sending"),
                        DISCARD,
                    ),
                ),
            ),
            discard=DISCARD_DIALOG,
        ),
        summary(2, "lab"),
    ),
    "Auditor. A version arrived during its review.",
)
show(
    "version-ended-l",
    L,
    page(
        head(
            2,
            "The lab's newest commit goes back to version 1. This proposal ended.",
            "Not agreed",
            yours=False,
        ),
        summary(2),
    ),
    "Lab. The proposal ended without agreement.",
)
CLOSED = "Version 2 is agreed. The discussion is closed."


def entry(id: str, kind: str, at: str, text: str, party: v.Party | None = None, **more) -> v.Entry:
    who = c.PERSON[party] if party else None
    made = v.Entry(
        id=id,
        kind=kind,
        at=f"2026-12-29T{at}:00Z",
        text=text,
        who=who,
        initials=initials(who) if who else None,
        party=party,
        pill=None,
        body=None,
        threads=(),
        obj=None,
    )
    return replace(made, **more)


def proposed(n: int, at: str) -> v.Entry:
    return entry(
        "e1",
        "proposed",
        at,
        f'{c.LAB} proposed version {n}. Commit {c.SHA[n]}. Git names "ines" as its author.',
    )


ADD_COMMENT = v.Action("post", "Comment", here(2, "comments"), busy="Sending")
DISCUSSION = v.DiscussionTab(
    earlier=None,
    earlier_entries=(),
    entries=(proposed(2, "09:02"),),
    empty="Nothing has been said about version 2 yet.",
    moved=(),
    comment=ADD_COMMENT,
    draft="",
    error=None,
    closed=None,
)
DAMAGED = "Version 2 does not match its plan digest. It cannot be signed or run."
show(
    "version-damaged-a",
    A,
    page(
        head(2, DAMAGED, "Cannot be shown", yours=False),
        replace(DISCUSSION, comment=None, closed=DAMAGED),
    ),
    "Auditor. The stored file is damaged: only Discussion is drawn.",
)
show(
    "version-no-root-l",
    L1,
    page(
        head(
            2,
            f"This server has no root key for {c.LAB}. Nobody can sign for it.",
            yours=False,
        ),
        summary(2),
    ),
    "Lab. The server has no root key for it.",
)
ANSWERS = head(
    3,
    "Yours to review.",
    action=start_review(3),
    notices=(
        v.Notice(
            "notice-continues",
            "Version 3 replaces version 2. The open comments came with it.",
            out=v.Link("Show the changes since version 2", here(3, "", "?base=2")),
        ),
        v.Notice(
            "notice-request",
            f"{c.AUDITOR} requested changes on version 2. Check that version 3 answers them.",
            c.version(2),
        ),
    ),
)
show(
    "version-answers-a",
    A1,
    page(ANSWERS, summary(3), 1),
    "Auditor. It replaces a version with a request for changes.",
)
SAME = summary(
    2,
    lead="Version 2 lets the same 3 values leave the box. 2 things changed in how they are made.",
    bits="At most 98 bits per run.",
    values=(),
    unchanged="Unchanged: 3 values, 5 other facts.",
)
show(
    "version-same-values-a",
    A1,
    page(TO_REVIEW, SAME),
    "Auditor. The same values, made in another way. An invented case.",
)
show(
    "version-only-code-a",
    A1,
    page(
        TO_REVIEW,
        replace(
            SAME,
            lead="Version 2 lets the same 3 values leave the box. Only the code changed: read it.",
            claims=(CODE_CHANGED,),
            unchanged="Unchanged: 3 values, 6 other facts.",
        ),
    ),
    "Auditor. Only the Python changed. An invented case.",
)

# ---------------------------------------------------------------- the dialogs

show(
    "version-sign-l",
    L1,
    page(replace(FIRST_L, sign=sign_dialog("lab", 1, False, open=True)), summary(1)),
    "Lab. The signing dialog, first of two signatures.",
)
show(
    "version-sign-second-l",
    L1,
    page(
        replace(
            SECOND_L,
            sign=sign_dialog(
                "lab", 2, True, "2 comments are still open. Signing does not resolve them.", True
            ),
        ),
        summary(2, "auditor"),
        2,
    ),
    "Lab. The signing dialog, second signature, with open comments.",
)
show(
    "version-finish-a",
    A1,
    page(replace(REVIEWING, finish=finish()), summary(2, "lab"), 1),
    "Auditor. Finishing a review with 3 pending comments.",
)
show(
    "version-finish-off-a",
    A1,
    page(
        replace(
            ASKED_A,
            action=FINISH,
            status="Your review is in progress. No comment yet.",
            finish=finish(
                comments=0,
                off={
                    "changes": "A request for changes is already open on version 2.",
                    "approve": "Withdraw your request for changes first.",
                },
            ),
            discard=replace(DISCARD_DIALOG, text="It holds no pending comment."),
        ),
        summary(2),
        1,
    ),
    "Auditor. Two outcomes are off, the third needs a text.",
)
show(
    "version-finish-refused-a",
    A1,
    page(
        replace(
            REVIEWING,
            finish=finish(
                chosen="changes",
                error="Write what must change before you can sign. Nothing was sent.",
            ),
        ),
        summary(2, "lab"),
        1,
    ),
    "Auditor. The request had no text.",
)
show(
    "version-finish-sign-a",
    A1,
    page(
        replace(
            REVIEWING,
            finish=replace(
                finish("The share is now over labelled sessions. Good.", "approve"),
                sign=sign_dialog(
                    "auditor",
                    2,
                    True,
                    "1 comment is still open. Signing does not resolve it.",
                    True,
                ),
            ),
        ),
        summary(2, "lab"),
        1,
    ),
    "Auditor. The second step of the finish dialog: signing.",
)
show(
    "version-discard-a",
    A1,
    page(replace(REVIEWING, discard=replace(DISCARD_DIALOG, open=True)), summary(2, "lab"), 1),
    "Auditor. The dialog that discards a review.",
)

# ---------------------------------------------------------------- Code


ONE_THREAD = {10: (in_file(T1),)}
show("code-changed-l", L1, page(SECOND_L, code_tab()), "Lab. Two changed files, no comment yet.")
show(
    "code-changed-a",
    A1,
    page(TO_REVIEW, code_tab(ONE_THREAD, form=FORM_START), 1),
    "Auditor, not reviewing yet. One open thread.",
)
BAR = v.ReviewBar("Reviewing version 2. 3 pending comments.", FINISH, DISCARD)
TWO_PENDING = {
    9: (pending("c1", 9, "Say in the meaning what makes a session unsure."),),
    11: (pending("c2", 11, "Why round to 3 digits here?"),),
}
show(
    "code-reviewing-a",
    A1,
    page(
        replace(REVIEWING, status="Your review is in progress. 2 pending comments."),
        code_tab(
            ONE_THREAD,
            TWO_PENDING,
            form=FORM_ADD,
            bar=replace(BAR, text="Reviewing version 2. 2 pending comments."),
        ),
        1,
    ),
    "Auditor. A review in progress, two pending comments.",
    c.ok("Review started. Your comments stay pending until you finish."),
)
show(
    "code-all-a",
    A1,
    page(TO_REVIEW, code_tab(ONE_THREAD, every=True, form=FORM_START), 1),
    "Auditor. All files, the built one included.",
)
show(
    "code-first-l",
    L1,
    page(FIRST_L, first_files()),
    "Lab. A first version: every file is shown as added.",
)


def closed(thread: v.Thread) -> v.Thread:
    return replace(thread, reply=None, resolve=None)


show(
    "code-read-only-a",
    A,
    page(
        AGREED_A,
        code_tab({10: (closed(in_file(T1)),)}, comment=False, every=True),
    ),
    "Auditor. Agreed: the lines take no comment.",
)
show(
    "code-refused-l",
    L1,
    page(
        SECOND_L,
        code_tab(
            form=replace(
                FORM_L,
                file="steps/summary.py",
                line=9,
                text="x" * 40 + " (a text over the limit, kept in the field)",
                error="A comment holds 8,000 characters at most. Nothing was added.",
            )
        ),
    ),
    "Lab. A line comment was refused. The form is open again with its text.",
)

# ---------------------------------------------------------------- Discussion

SIGNED_BY_LAB = entry("e2", "signed", "09:58", f"alice signed version 2 for {c.LAB}.", "lab")
REVIEW_ENTRY = entry(
    "e3",
    "review",
    "09:25",
    "bob reviewed version 2",
    "auditor",
    pill=c.pill("Changes requested"),
    body=Markup("<p>Count the share over labelled sessions, and say so in the meaning.</p>"),
    threads=(T1, T2),
)
LAB_COMMENT = entry(
    "e4",
    "comment",
    "09:36",
    "alice commented",
    "lab",
    body=Markup("<p>Version 3 follows today. It changes <code>steps/summary.py</code>.</p>"),
)
TALK = replace(
    DISCUSSION,
    entries=(proposed(2, "09:02"), REVIEW_ENTRY, LAB_COMMENT),
    empty=None,
)
show("discussion-l", L1, page(ASKED_L, TALK, 1), "Lab. A review that requested changes.")
show(
    "discussion-a",
    A,
    page(ASKED_A, TALK, 1),
    "Auditor. A review with two threads, one resolved.",
    c.ok("Comment added."),
)
AT_3 = replace(
    T1,
    id="t1",
    written_on="Written on version 2, line 10.",
    reply=reply(3, "t1"),
    resolve=resolve(3, "t1"),
    code=None,
)
TALK_3 = replace(
    DISCUSSION,
    earlier="Earlier in this proposal: version 2, 3 entries",
    earlier_entries=(
        replace(proposed(2, "09:02"), id="p1-e1"),
        replace(REVIEW_ENTRY, id="p1-e3", threads=(replace(closed(T2), id="p1-t2"),)),
        replace(LAB_COMMENT, id="p1-e4"),
    ),
    entries=(proposed(3, "09:41"),),
    empty="Nothing has been said about version 3 yet.",
    comment=replace(ADD_COMMENT, href=here(3, "comments")),
)
THIRD_L = head(3, TO_SIGN, action=sign_action(3), sign=sign_dialog("lab", 3, False))
show(
    "discussion-earlier-l",
    L1,
    page(THIRD_L, TALK_3),
    "Lab. What was said on the version before, folded.",
)
show(
    "discussion-moved-a",
    A1,
    page(ANSWERS, replace(TALK_3, moved=(AT_3,)), 1),
    "Auditor. A thread whose line is not in this version.",
)
show(
    "discussion-empty-l",
    L1,
    page(SECOND_L, DISCUSSION),
    "Lab. Nothing has been said.",
)
show(
    "discussion-closed-a",
    A,
    page(
        AGREED_A,
        replace(
            TALK,
            entries=(
                proposed(2, "09:02"),
                SIGNED_BY_LAB,
                replace(
                    REVIEW_ENTRY,
                    at="2026-12-29T10:14:00Z",
                    pill=c.pill("Approved and signed"),
                    body=None,
                    threads=(closed(T2),),
                ),
                entry(
                    "e5",
                    "agreed",
                    "10:14",
                    "Version 2 is agreed. Both organisations signed it.",
                ),
            ),
            comment=None,
            closed=CLOSED,
        ),
    ),
    "Auditor. Agreed: the discussion is closed.",
)

# ---------------------------------------------------------------- hostile

BAD_THREAD = v.Thread(
    id="t9",
    place=c.HOSTILE,
    written_on=c.HOSTILE,
    excerpt=c.HOSTILE_EXCERPT,
    open=True,
    folded=None,
    comments=(v.Comment(c.HOSTILE, "<i", c.LONG, "lab", "2026-12-29T09:33:00Z", c.HOSTILE_BODY),),
    reply=reply(2, "t9"),
    resolve=resolve(2, "t9"),
    code=v.Link(c.HOSTILE, here(2)),
    draft=c.HOSTILE,
)
BAD_REQUEST = replace(
    REQUEST_A,
    title=c.HOSTILE,
    who=c.HOSTILE,
    text=c.HOSTILE_BODY,
    comments=c.HOSTILE,
    todo=c.LONG,
)
BAD_EXACT = replace(exact(2), line=c.HOSTILE, bits_label=c.HOSTILE)
BAD_SIGN = replace(
    sign_dialog("auditor", 2, True),
    under=c.HOSTILE,
    who=c.HOSTILE,
    lines=(c.HOSTILE, c.LONG),
    open_line=c.HOSTILE,
    exact=BAD_EXACT,
    member=c.HOSTILE,
    org=c.HOSTILE,
    trusted=c.HOSTILE,
)
BAD_HEAD = head(
    2,
    c.HOSTILE,
    subject=c.LONG,
    signatures=c.HOSTILE,
    action=FINISH,
    notices=(v.Notice("notice-x", c.HOSTILE, v.Obj("version", c.TURNED, None)),),
    request=BAD_REQUEST,
    finish=replace(finish(c.HOSTILE, error=c.HOSTILE, open=False), title=c.HOSTILE, sign=BAD_SIGN),
    discard=replace(DISCARD_DIALOG, title=c.HOSTILE, text=c.LONG),
)
BAD_CLAIM = v.Claim(
    "x",
    "code",
    c.LONG,
    "Changed",
    (c.HOSTILE, ""),
    c.HOSTILE,
    c.HOSTILE,
    c.TURNED,
    c.HOSTILE_EXCERPT,
    v.Link(c.HOSTILE, here(2)),
)
BAD_SUMMARY = summary(
    2,
    lead=c.HOSTILE,
    compared=c.HOSTILE,
    bases=(v.BaseChoice(1, c.HOSTILE, here(2, "", "?base=1"), True),),
    bits=c.HOSTILE,
    bits_help=v.HelpLink(c.HOSTILE, "words", "bits"),
    values=(replace(c.HOSTILE_VALUE, key="value-hostile"),),
    claims=(BAD_CLAIM,),
    unchanged=c.LONG,
)
BAD_FRAME = c.HOSTILE_FRAME
show(
    "version-hostile",
    c.HOSTILE_SHELL,
    replace(page(BAD_HEAD, BAD_SUMMARY), frame=BAD_FRAME),
    "Markup, a long title and turned text in every field. What changes.",
)
show(
    "code-hostile",
    c.HOSTILE_SHELL,
    replace(
        page(
            BAD_HEAD,
            v.CodeTab(
                lead=c.HOSTILE,
                filter=filters(2, False),
                compared=c.HOSTILE,
                bases=(v.BaseChoice(1, c.HOSTILE, here(2, "", "?base=1"), True),),
                bar=replace(BAR, text=c.HOSTILE),
                hint=c.HOSTILE,
                form=replace(FORM_ADD, file=c.HOSTILE, line=1, text=c.HOSTILE, error=c.HOSTILE),
                files=(
                    replace(
                        c.HOSTILE_FILE,
                        hunks=(
                            v.Hunk(
                                c.HOSTILE,
                                tuple(
                                    replace(
                                        line,
                                        can_comment=True,
                                        threads=(replace(BAD_THREAD, excerpt=None, code=None),)
                                        if line.new == 1
                                        else (),
                                        pending=(
                                            replace(
                                                pending("c9", 1, c.HOSTILE), body=c.HOSTILE_BODY
                                            ),
                                        )
                                        if line.new == 1
                                        else (),
                                    )
                                    for line in c.HOSTILE_FILE.hunks[0].lines
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        ),
        frame=BAD_FRAME,
    ),
    "The same, in Code.",
)
show(
    "discussion-hostile",
    c.HOSTILE_SHELL,
    replace(
        page(
            BAD_HEAD,
            v.DiscussionTab(
                earlier=c.HOSTILE,
                earlier_entries=(entry("p1-e1", "proposed", "09:02", c.HOSTILE),),
                entries=(
                    entry(
                        "e1",
                        "review",
                        "09:25",
                        c.LONG,
                        "auditor",
                        who=c.HOSTILE,
                        initials="<i",
                        pill=v.Pill(c.HOSTILE, "you"),
                        body=c.HOSTILE_BODY,
                        threads=(BAD_THREAD,),
                    ),
                ),
                empty=None,
                moved=(replace(BAD_THREAD, id="t8", code=None),),
                comment=ADD_COMMENT,
                draft=c.HOSTILE,
                error=c.HOSTILE,
                closed=None,
            ),
        ),
        frame=BAD_FRAME,
    ),
    "The same, in Discussion.",
)

# ---------------------------------------------------------------- more states

show(
    "version-failed-commit-l",
    L1,
    page(
        replace(
            SECOND_L,
            notices=(
                v.Notice(
                    "notice-commit",
                    f"Commit {c.SHA[0]} did not build. This page shows version 2.",
                    c.COMMIT_OBJ,
                ),
            ),
        ),
        summary(2),
    ),
    "Lab. Its newest commit did not build: the page still shows version 2.",
)
show(
    "version-answered-l",
    L,
    page(
        replace(
            REPLACED_A,
            seal=c.mark(2),
            signatures=who_signed("none"),
            request=replace(
                REQUEST,
                open=False,
                ended="Answered by version 3.",
                ended_obj=c.version(3),
                comments=None,
                todo=None,
                check=None,
                out=None,
            ),
        ),
        summary(2),
    ),
    "Lab. Replaced: its request for changes was answered by version 3.",
    c.ok(f"New commit {c.SHA[3]}. Built version 3.", c.version(3)),
)
NO_ROOT_A = f"This server has no root key for {c.AUDITOR}. Nobody can sign for it."
show(
    "version-no-root-a",
    A1,
    page(head(2, NO_ROOT_A, action=start_review(2)), summary(2)),
    "Auditor. The server has no root key for it: it can review, not sign.",
)
show(
    "version-finish-no-root-a",
    A1,
    page(
        replace(
            REVIEWING,
            status="Your review is in progress. 3 pending comments.",
            finish=finish(off={"approve": NO_ROOT_A}),
        ),
        summary(2, "lab"),
        1,
    ),
    "Auditor. Finishing a review on a server where it cannot sign.",
)
show(
    "version-stale-signature-a",
    A,
    page(
        head(
            2,
            f"Waiting for {c.LAB} to sign.",
            signed="auditor",
            yours=False,
            action=COPY,
            signatures=(
                f"{c.LAB}: a signature that no longer verifies."
                f" {c.AUDITOR}: bob, {SIGNED_AT['auditor']}."
            ),
            own_signature=own(2, "auditor"),
        ),
        summary(2, "auditor"),
    ),
    "Auditor. The lab's signature no longer verifies with this server's root keys.",
)
show(
    "discussion-refused-l",
    L1,
    page(
        ASKED_L,
        replace(
            TALK,
            entries=(
                proposed(2, "09:02"),
                replace(
                    REVIEW_ENTRY,
                    threads=(replace(T1, draft="We will also rename the field."), T2),
                ),
                LAB_COMMENT,
            ),
            draft="x" * 40 + " (a text over the limit, kept in the field)",
            error="A comment holds 8,000 characters at most. Nothing was sent.",
        ),
        1,
    ),
    "Lab. A comment was refused: the form keeps its text and says why.",
)
show(
    "discussion-reviewing-a",
    A1,
    page(REVIEWING, replace(TALK, entries=(proposed(2, "09:02"), LAB_COMMENT)), 1),
    "Auditor. Its review is in progress, on Discussion.",
)
show(
    "code-first-reviewing-a",
    A1,
    page(
        head(
            1,
            "Your review is in progress. No comment yet.",
            action=FINISH,
            finish=replace(
                finish(comments=0, open=False),
                title="Finish your review of version 1",
                sign=sign_dialog("auditor", 1, False),
            ),
            discard=replace(DISCARD_DIALOG, text="It holds no pending comment."),
        ),
        v.CodeTab(
            lead="3 files, all new.",
            filter=(),
            compared=None,
            bases=(),
            bar=replace(BAR, text="Reviewing version 1. No comment yet."),
            hint=HINT,
            form=v.LineForm(here(1, "pending"), "Add to review"),
            files=first_files().files,
        ),
    ),
    "Auditor. A review just started on a first version: no comment yet.",
    c.ok("Review started. Your comments stay pending until you finish."),
)
