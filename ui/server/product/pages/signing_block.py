"""Signing on a version's page: the two signatures, what exactly is signed, the signing dialog, and
the dialogs that finish and discard a review."""

from __future__ import annotations

from server.product import counts, views, words_version
from server.product.config import test_keys
from server.product.models import Party
from server.product.pages import context, help
from server.product.pages.reading import Reading
from server.product.prose import visible
from server.product.words import OTHER

PARTIES: tuple[Party, Party] = ("lab", "auditor")


# ---------------------------------------------------------------- the signatures


def signature_line(at: Reading) -> str:
    """One line under the title: who signed, when."""
    held, names = at.plan.signed(at.n), at.ctx.config.names
    return " ".join(
        words_version.signature_line(names[p], held[p], p in at.state.signed) for p in PARTIES
    )


def own_signature(at: Reading) -> views.Action | None:
    if at.person.party not in at.signed:
        return None
    return views.Action("download", "Download your signature", f"{at.href}/signature")


# ---------------------------------------------------------------- what is signed


def exact(at: Reading) -> views.Exact:
    assert at.side is not None
    version = at.side.version
    topic = help.topic(at.ctx, at.person, "check-seal")
    assert topic is not None
    return views.Exact(
        line=words_version.exact_line(version.bytes, version.built, version.commit),
        digest=version.digest,
        bits_label=words_version.BITS_LABEL,
        copy=views.Action("copy", "Copy digest", version.digest),
        download=views.Action("download", "Download plan.json", f"{at.href}/plan.json"),
        help=views.HelpLink("How to check it yourself", "check-seal"),
        check=topic,
    )


def dialog(at: Reading, open: bool) -> views.SignDialog:
    """The lab's dialog, and the auditor's second step. The caller has checked that this person
    may sign this version now."""
    assert at.side is not None
    ctx, me, other = at.ctx, at.person.party, OTHER[at.person.party]
    names, plan = ctx.config.names, at.side.plan
    return views.SignDialog(
        title=f"Sign version {at.n}",
        seal=context.seal_of(ctx, at.plan, at.n),
        under=f"Version {at.n} of {at.plan.short}",
        who=words_version.you_sign(visible(at.person.name), names[me]),
        lines=words_version.if_you_sign(
            at.n,
            names[other],
            other in at.signed,
            visible(counts.log_step(plan)["config"]["source"]),
            counts.senders(plan) is not None,
            at.plan.agreed,
        ),
        open_line=words_version.open_when_signing(at.still_open),
        test_keys=words_version.TEST_KEYS if test_keys(ctx.settings, ctx.trust) else None,
        button=f"Sign version {at.n}",
        exact=exact(at),
        open=open,
        party=me,
        member=at.person.username,
        digest=at.side.version.digest,
        trusted=str(ctx.trust.get(f"{me}_key", "")),
        upload=f"{at.href}/signature",
        org=names[me],
        review=me == "auditor",
    )


# ---------------------------------------------------------------- finishing a review


def finish(at: Reading, open: bool) -> views.FinishDialog:
    """An auditor with a review in progress. On a version that takes no review any more its
    comments can still be sent, and nothing else."""
    assert at.pending is not None
    names, count = at.ctx.config.names, len(at.pending.comments)
    lab, auditor = names["lab"], names["auditor"]
    typed = at.typed if at.typed and at.typed.form == "finish" else None
    outcomes = [
        views.Outcome(
            "comment",
            "Comment",
            words_version.SEND_TEXT,
            "Send comments",
            words_version.OVERALL,
            None,
            needs_text=not count,
        )
    ]
    sign = None
    if at.takes:
        asked = at.state.kind == "changes"
        signed = "auditor" in at.state.signed
        no_request = no_approval = None
        if asked:
            no_request = words_version.request_is_open(at.n)
            no_approval = words_version.WITHDRAW_FIRST
        elif signed:
            no_request = words_version.has_signed(auditor, at.n)
        if no_approval is None:
            no_approval = no_request if "auditor" in at.signed else at.off
        outcomes += [
            views.Outcome(
                "changes",
                "Request changes",
                words_version.request_text(at.n, lab),
                "Request changes",
                words_version.MUST_CHANGE,
                no_request,
                needs_text=True,
            ),
            views.Outcome(
                "approve",
                "Approve and sign",
                words_version.approve_text(at.n, auditor),
                "Continue to sign",
                words_version.OVERALL,
                no_approval,
                needs_text=False,
            ),
        ]
        sign = dialog(at, open=False) if no_approval is None else None
    can = [one.key for one in outcomes if one.off is None]
    chosen = typed.outcome if typed and typed.outcome in can else "comment"
    return views.FinishDialog(
        title=f"Finish your review of version {at.n}",
        pending=words_version.finish_pending(count),
        outcomes=tuple(outcomes),
        chosen=chosen,
        action=f"{at.href}/review/finish",
        text=typed.text if typed else "",
        error=typed.error if typed else None,
        sign=sign,
        open=open or typed is not None,
    )


def discard(at: Reading, open: bool) -> views.ConfirmDialog:
    assert at.pending is not None
    confirm = views.Action(
        "post",
        "Discard review",
        f"{at.href}/review/discard",
        look="danger",
        busy="Discarding",
        replace=True,
    )
    text = words_version.discard_text(len(at.pending.comments))
    return views.ConfirmDialog("discard", "Discard your review?", text, confirm, open)


FINISH = views.Action("dialog", "Finish review", "?dialog=finish", look="main", dialog="finish")
DISCARD = views.Action(
    "dialog", "Discard review", "?dialog=discard", look="quiet", dialog="discard"
)
