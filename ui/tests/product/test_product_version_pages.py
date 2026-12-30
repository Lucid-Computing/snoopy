"""The review of a version as each organisation reads it: its header, Changes and Discussion,
from the first agreement to a review, a request for changes, a newer version and the choice of
what it is compared with. What the builders return, and what the server answers.

One test draws every page with its template; the others read the view-models."""

from __future__ import annotations

import json

import pytest
from conftest import INES, SAMIR
from test_product_contract import beams, problems, texts
from test_product_migrate import ID as OLD_ID
from test_product_migrate import old_folder

from server.product import prose, views, words_version
from server.product.pages import context
from server.product.pages import version as version_page
from server.product.pages.context import Typed
from server.product.pages.reading import Reading

HTML = {"accept": "text/html"}
SUMMARY_PY, PLAN_YAML = "steps/summary.py", "plan.yaml"
BOTH = (INES, SAMIR)
SECRET = "I am not sure this is worth a comment yet"


def look(j, person, n: int, tab: str = "changes", **asked) -> views.VersionPage:
    """The page a builder gives, after the rules every page keeps."""
    page = version_page.version(j.product.context(), person, j.id, n, tab, **asked)
    assert page is not None
    return checked(page)


def checked(page: views.VersionPage) -> views.VersionPage:
    assert not list(problems(page, type(page), "page"))
    assert len(list(beams(page))) <= 1
    # Changes holds what changes and the files; Discussion holds neither.
    assert (page.summary is not None) == (page.code is not None) == (page.tab == "changes")
    assert (page.discussion is not None) == (page.tab == "discussion")
    assert sum(tab.current for tab in page.head.tabs) == 1
    dialogs = [one for one in (page.head.sign, page.head.finish, page.head.discard) if one]
    assert sum(one.open for one in dialogs) <= 1
    return page


def lines_of(file: views.FileView) -> list[views.CodeLine]:
    return [line for hunk in file.hunks for line in hunk.lines]


def file_of(page: views.VersionPage, path: str) -> views.FileView:
    return next(file for file in page.code.files if file.path == path)


def comment(j, party: str, n: int, line: int = 8, body: str = "Why?", file: str = SUMMARY_PY):
    """A line comment: the lab's is sent at once, the auditor's waits in its review."""
    form = {"file": file, "line": str(line), "body": body}
    if party == "lab":
        return j.lab.post(f"{j.plan}/versions/{n}/lines", data=form)
    return j.auditor.post(f"{j.plan}/versions/{n}/review/comments", data=form)


@pytest.fixture
def proposed(journey):
    """Version 1 agreed, version 2 proposed after it."""
    j = journey.connect().agree(1)
    j.push(3)
    return j


# ---------------------------------------------------------------- the first agreement


def test_a_first_version_is_the_lab_s_to_sign_and_the_auditor_s_to_review(journey):
    j = journey.connect()
    lab, auditor = (look(j, person, 1) for person in BOTH)
    assert (lab.head.pill.text, lab.head.seal.signed) == ("Proposed", "none")
    assert lab.head.status == "Yours to sign. Halden Assurance can already read it."
    assert (lab.head.action.text, lab.head.action.dialog) == ("Sign version 1", "sign")
    assert lab.head.sign is not None and not lab.head.sign.open and not lab.head.sign.review
    assert auditor.head.status == "Yours to review."
    assert (auditor.head.action.kind, auditor.head.action.text) == ("post", "Start review")
    assert auditor.head.sign is auditor.head.finish is None
    for page in (lab, auditor):
        assert page.head.yours and page.head.notices == () and page.head.request is None
        said = "Version 1 lets 3 values leave the box. No free text, no records."
        assert page.summary.lead == said and page.summary.first
        assert page.summary.compared is None and page.summary.bases == ()
        assert page.summary.unchanged == "" and len(page.summary.values) == 3
        assert {value.chip for value in page.summary.values} == {""}
        assert {claim.chip for claim in page.summary.claims} == {""}
        # Every file of a first version is added, and the built one is listed after them.
        files = page.code.files
        assert [(f.path, f.diff, f.changed) for f in files[:-1]] == [
            ("plan.yaml", True, True),
            ("steps/sessions.py", True, True),
            ("steps/summary.py", True, True),
        ]
        assert all(line.sign == "+" for f in files[:-1] for line in lines_of(f))
        assert all(f.added == len(lines_of(f)) and f.removed == 0 for f in files[:-1])
        assert (files[-1].path, files[-1].kind, files[-1].open) == ("plan.json", "built", False)
        # The one link out: the Plan tab at this version.
        assert (page.head.browse.text, page.head.browse.href) == (
            "Browse the plan at version 1",
            j.plan,
        )
        assert page.head.digest == j.product.store.version(j.id, 1).digest
        assert page.frame.title == "Version 1, Subscription use, Snoopy"


def test_two_signatures_make_the_agreement(journey, pages):
    """The lab signs, the auditor reviews and approves. Both are on the record."""
    j = journey.connect()
    assert j.sign("lab", 1).json()["message"] == "Signed. Waiting for Halden Assurance to sign."
    lab, auditor = (look(j, person, 1) for person in BOTH)
    assert lab.head.status == "Waiting for Halden Assurance to review."
    assert (lab.head.action.kind, lab.head.action.note) == ("copy", words_version.NO_MAIL)
    assert not lab.head.yours and lab.head.sign is None
    assert auditor.head.status == "Yours to review. Northwind Labs has signed."
    assert auditor.head.signatures.endswith("Halden Assurance: not signed.")
    assert auditor.head.signatures.startswith("Northwind Labs: Ines Moreau, 29 Dec 2026")
    assert lab.head.own_signature is not None and auditor.head.own_signature is None

    answer = j.sign("auditor", 1, "Read in full.").json()
    assert answer["ok"] and answer["agreed"]
    assert answer["message"] == (
        "Version 1 is agreed. Both organisations signed it. Runs use it from now on."
    )
    for person in BOTH:
        head = look(j, person, 1).head
        assert (head.pill.text, head.seal.signed) == ("Agreed", "both")
        assert head.status == "Agreed on 29 Dec 2026. Signed by both."
        assert (head.action.text, head.action.beam) == ("New run", False)
        assert head.sign is head.finish is head.discard is None
    entries = look(j, INES, 1, "discussion").discussion.entries
    assert [entry.kind for entry in entries] == ["proposed", "signed", "review", "agreed"]
    review = entries[2]
    assert (review.pill.text, str(review.body)) == ("Approved and signed", "<p>Read in full.</p>")

    # The code in the address says so once, and only while it is true.
    j.auditor.get(f"{j.plan}/versions/1?m=agreed")
    assert pages.message == answer["message"]
    j.auditor.get(f"{j.plan}/versions/1?m=signed")
    assert pages.message is None


def test_the_signing_dialog_says_what_the_signature_starts(proposed):
    j = proposed
    comment(j, "lab", 2)
    dialog = look(j, INES, 2, dialog="sign").head.sign
    assert dialog.open and dialog.title == dialog.button == "Sign version 2"
    assert dialog.under == "Version 2 of Subscription use"
    assert dialog.who == "You sign as Ines Moreau for Northwind Labs."
    assert dialog.lines == (
        "Version 2 becomes the agreed version when Halden Assurance also signs.",
        "Either organisation can then run it on any month of assistant-prod.",
        "A signature cannot be withdrawn. A newer agreed version replaces it.",
        "Version 1 stays valid for the results already made.",
    )
    assert dialog.open_line == "1 comment is still open. Signing does not resolve it."
    assert dialog.digest == dialog.exact.digest == j.product.store.version(j.id, 2).digest
    assert dialog.upload == f"{j.plan}/versions/2/signature"
    j.sign("auditor", 2)
    dialog = look(j, INES, 2, dialog="sign").head.sign
    assert dialog.lines[0] == (
        "Version 2 becomes the agreed version at once. Halden Assurance has signed."
    )


# ---------------------------------------------------------------- a review


def test_a_comment_of_a_review_is_its_author_s_alone_until_it_is_sent(proposed, pages):
    """Not its text, not how many there are, nowhere the lab can look."""
    j = proposed
    lab_addresses = (
        "",
        "/versions",
        "/versions/2",
        "/versions/2?show=all",
        "/versions/2/discussion",
    )

    def seen_by_the_lab() -> list[str]:
        del pages[:]
        for end in lab_addresses:
            assert j.lab.get(f"{j.plan}{end}").status_code == 200
        for path in ("/", "/plans", "/activity"):
            j.lab.get(path)
        return [repr((one.template, one.page, one.message)) for one in pages]

    before = seen_by_the_lab()
    j.review(2, (SUMMARY_PY, 9, SECRET))
    assert seen_by_the_lab() == before
    assert SECRET not in json.dumps(j.lab.post(f"{j.plan}/versions/2/signature", json={}).json())
    assert SECRET not in j.product.store.activity.path.read_text()
    # Nobody else than its author reaches it by its address either.
    own = f"{j.plan}/versions/2/review/comments/c1"
    assert j.lab.post(own, data={"body": "x"}).status_code == 404
    assert j.lab.post(f"{own}/delete").status_code == 404

    auditor = look(j, SAMIR, 2, "changes")
    (row,) = [line for line in lines_of(file_of(auditor, SUMMARY_PY)) if line.pending]
    assert (row.new, row.pending[0].text) == (9, SECRET)
    assert auditor.head.status == "Your review is in progress. 1 pending comment."
    assert auditor.code.bar.text == "Reviewing version 2. 1 pending comment."
    assert auditor.code.form.button == "Add to review"
    assert auditor.head.tabs[1].text == "Discussion"  # it is not said yet

    assert j.finish(2).status_code == 303
    (thread,) = [
        t for ln in lines_of(file_of(look(j, INES, 2, "changes"), SUMMARY_PY)) for t in ln.threads
    ]
    assert str(thread.comments[0].body) == f"<p>{SECRET}</p>"
    assert seen_by_the_lab() != before


def test_the_review_goes_from_start_to_send(proposed, pages):
    j, at = proposed, f"{proposed.plan}/versions/2"
    answer = j.auditor.post(f"{at}/review")
    assert answer.headers["location"] == f"{at}?m=review-started"
    j.auditor.get(answer.headers["location"])
    assert pages.message == "Review started. Your comments stay pending until you finish."
    page = checked(pages.page)
    assert page.head.action.text == "Finish review" and page.head.yours
    assert page.head.discard.text == "It holds no pending comment."
    comment(j, "auditor", 2, 9, "One")
    comment(j, "auditor", 2, 11, "Two")
    page = look(j, SAMIR, 2, dialog="finish")
    dialog = page.head.finish
    assert dialog.open and dialog.pending == "Your 2 pending comments are sent with it."
    assert [(o.key, o.off, o.needs_text) for o in dialog.outcomes] == [
        ("comment", None, False),
        ("changes", None, True),
        ("approve", None, False),
    ]
    assert dialog.sign.review and not dialog.sign.open
    answer = j.finish(2, "comment", "Two remarks.")
    assert answer.headers["location"] == f"{at}?m=review-sent"
    j.auditor.get(answer.headers["location"])
    assert pages.message == "Review sent. 3 comments."  # the overall one counts
    page = look(j, INES, 2, "discussion")
    assert page.head.tabs[1].text == "Discussion, 2 open"
    review = page.discussion.entries[-1]
    assert (review.text, review.pill.text) == ("Samir Haddad reviewed version 2", "Commented")
    assert [thread.place for thread in review.threads] == [
        "steps/summary.py, line 9",
        "steps/summary.py, line 11",
    ]
    marked = [ln.new for h in review.threads[0].excerpt.hunks for ln in h.lines if ln.marked]
    assert marked == [9]


def test_an_empty_review_needs_a_word(proposed):
    j = proposed.review(2)
    dialog = look(j, SAMIR, 2, dialog="finish").head.finish
    assert dialog.pending is None and dialog.outcomes[0].needs_text
    answer = j.finish(2)
    assert answer.status_code == 422
    assert j.product.store.pending(j.id, 2, SAMIR) is not None


def test_a_refused_review_keeps_what_was_typed(proposed, pages):
    j = proposed.review(2, (SUMMARY_PY, 9, "One"))
    answer = j.finish(2, "changes", "  ")
    assert answer.status_code == 422
    dialog = checked(pages.page).head.finish
    assert (dialog.open, dialog.chosen, dialog.text) == (True, "changes", "  ")
    assert dialog.error == "Write what must change before you can sign. Nothing was sent."
    long = "x" * 8001
    assert j.finish(2, "comment", long).status_code == 422
    assert pages.page.head.finish.text == long
    assert "8,000 characters" in pages.page.head.finish.error
    # Without JavaScript nothing signs: the server says so and does not pretend.
    j.auditor.post(f"{j.plan}/versions/2/review/finish", data={"outcome": "approve", "body": "Ok"})
    dialog = pages.page.head.finish
    assert (dialog.chosen, dialog.text) == ("approve", "Ok") and "JavaScript" in dialog.error
    assert len(j.product.store.pending(j.id, 2, SAMIR).comments) == 1


def test_a_review_can_be_discarded(proposed, pages):
    j = proposed.review(2, (SUMMARY_PY, 9, SECRET))
    assert look(j, SAMIR, 2, dialog="discard").head.discard.open
    answer = j.auditor.post(f"{j.plan}/versions/2/review/discard")
    j.auditor.get(answer.headers["location"])
    assert pages.message == "Review discarded. Nothing was sent."
    assert checked(pages.page).head.action.text == "Start review"
    assert not j.product.store.proposal(j.id, 2).threads


@pytest.mark.parametrize(
    "code",
    ["review-started", "review-sent", "changes-requested", "request-withdrawn", "comment-added"],
)
def test_an_address_says_nothing_that_did_not_happen(proposed, pages, code):
    for browser in (proposed.lab, proposed.auditor):
        browser.get(f"{proposed.plan}/versions/2?m={code}")
        assert pages.message is None


# ---------------------------------------------------------------- a request for changes


@pytest.fixture
def requested(proposed):
    """The auditor's review of version 2 asks for changes, with one comment at line 9."""
    proposed.sign("lab", 2)
    proposed.review(2, (SUMMARY_PY, 9, "Say it in the meaning."))
    assert proposed.finish(2, "changes", "Say what `unsure` means.").status_code == 303
    return proposed


def test_a_request_stops_both_signatures(requested):
    j = requested
    lab, auditor = (look(j, person, 2) for person in BOTH)
    assert lab.head.pill.text == auditor.head.pill.text == "Changes requested"
    block = lab.head.request
    assert (block.open, block.who) == (True, "Samir Haddad, Halden Assurance")
    assert str(block.text) == "<p>Say what <code>unsure</code> means.</p>"
    assert block.comments == "1 comment is open."
    assert "Snoopy builds version 3. The review continues there." in block.todo
    assert block.out.href == f"{j.plan}/versions/2/discussion"
    assert block.check is not None and block.withdraw is None
    block = auditor.head.request
    assert block.todo == "Waiting for Northwind Labs to push a new version."
    assert block.withdraw.href == f"{j.plan}/versions/2/requests/q1/withdraw"
    assert block.check is None and block.copy.kind == "copy"
    for page in (lab, auditor):
        assert page.head.action is None and page.head.sign is None
    j.review(2)
    for party, why in (("lab", "already"), ("auditor", "request_open")):
        answer = j.sign(party, 2)
        assert (answer.status_code, answer.json()["code"]) == (409, why)
    # A second review finds two ways off, each with its reason.
    dialog = look(j, SAMIR, 2).head.finish
    assert [one.off for one in dialog.outcomes] == [
        None,
        "A request for changes is already open on version 2.",
        "Withdraw your request for changes first.",
    ]
    assert dialog.sign is None


def test_the_auditor_withdraws_its_request(requested, pages):
    j = requested
    at = f"{j.plan}/versions/2/requests/q1/withdraw"
    assert j.lab.post(at).status_code == 404
    answer = j.auditor.post(at)
    j.auditor.get(answer.headers["location"])
    assert pages.message == "Request withdrawn. Version 2 can be signed again."
    head = look(j, SAMIR, 2).head
    assert (head.pill.text, head.action.text) == ("Proposed", "Start review")
    assert not head.request.open and head.request.withdraw is None
    assert head.request.ended == "Withdrawn by Samir Haddad on 29 Dec 2026."
    assert j.auditor.post(at).status_code == 303  # pressed twice: done once
    talk = look(j, INES, 2, "discussion").discussion
    assert [entry.kind for entry in talk.entries].count("withdrew") == 1
    assert j.sign("auditor", 2).json()["agreed"]  # the lab had signed already


def test_the_next_version_answers_the_request(requested):
    j = requested
    j.push(2)
    lab, auditor = (look(j, person, 3) for person in BOTH)
    said = {one.key: one.text for one in auditor.head.notices}
    assert said == {
        "notice-continues": "Version 3 replaces version 2. The open comments came with it.",
        "notice-request": "You requested changes on version 2. Check that version 3 answers them.",
    }
    assert auditor.head.notices[0].out.href == f"{j.plan}/versions/3?base=2"
    assert auditor.head.request is None and auditor.head.action.text == "Start review"
    assert (lab.head.action.text, lab.head.seal.signed) == ("Sign version 3", "none")
    assert lab.head.signatures.startswith(
        "Northwind Labs: not signed."
    )  # that of version 2 stays there
    old = look(j, SAMIR, 2).head
    assert old.pill.text == "Replaced" and old.action is None
    assert (old.request.ended, old.request.ended_obj.text) == (
        "Answered by version 3.",
        "Version 3",
    )


# ---------------------------------------------------------------- a newer version


def test_a_version_replaced_while_its_page_was_open(proposed):
    j = proposed
    assert look(j, INES, 2).head.seen == "proposed"
    j.push(2)
    head = look(j, INES, 2, seen="proposed").head
    assert head.off and head.sign is None and head.action is None
    (notice,) = head.notices
    assert notice.text.startswith("Version 3 replaced version 2 at ")
    assert notice.text.endswith(" UTC. Signing is off on this page.")
    assert (notice.obj.text, notice.obj.href) == ("Version 3", f"{j.plan}/versions/3")
    assert head.seen == "proposed"  # the next look at this open page says the same
    # A page opened afterwards is a page of a replaced version, and an address does not lie.
    for seen in (None, "other", "invented"):
        head = look(j, INES, 2, seen=seen).head
        assert (head.off, head.seen) == (False, "other")
        assert head.notices[0].text == "Version 3 replaced this version."
    assert not look(j, INES, 3, seen="proposed").head.off
    refused = j.sign("lab", 2)
    assert refused.status_code == 409
    assert refused.json()["message"] == "Version 3 replaced version 2. Nothing was signed."


def test_a_review_outlives_the_version_it_is_about(proposed, pages):
    """Its comments are kept, and can be sent or discarded. Nothing is decided any more."""
    j = proposed.review(2, (SUMMARY_PY, 9, "One"))
    j.push(2)
    for seen in (None, "proposed"):
        head = look(j, SAMIR, 2, seen=seen).head
        notice = next(one for one in head.notices if one.key == "notice-review")
        assert notice.text == "Your 1 pending comment is kept here."
        assert head.status.startswith("Version 3 replaced this version")  # said once, above
        assert [one.text for one in notice.actions] == ["Send comments", "Discard review"]
        assert notice.actions[0].fields == (("outcome", "comment"),)
        assert [one.key for one in head.finish.outcomes] == ["comment"]
        assert head.yours and head.finish.sign is None
    assert not [one for one in look(j, INES, 2).head.notices if one.key == "notice-review"]
    assert j.finish(2, "changes", "No.").status_code == 422
    page = look(j, SAMIR, 2, "changes").code
    assert page.bar is None and page.form is None
    assert j.finish(2).status_code == 303
    (entry,) = [e for e in look(j, INES, 2, "discussion").discussion.entries if e.kind == "review"]
    assert len(entry.threads) == 1


def test_a_comment_follows_its_line_into_the_next_version(proposed):
    j = proposed
    comment(j, "lab", 2, 9, "Stays")  # not_work: in both versions
    comment(j, "lab", 2, 14, "Goes")  # "unsure": only in version 2
    j.push({**j.example[3], SUMMARY_PY: j.example[1][SUMMARY_PY]}, "Take the code back")
    page = look(j, SAMIR, 3, "changes")
    placed = [(ln.new, t) for ln in lines_of(file_of(page, SUMMARY_PY)) for t in ln.threads]
    assert [(line, str(t.comments[0].body)) for line, t in placed] == [(8, "<p>Stays</p>")]
    assert placed[0][1].written_on == "Written on version 2, line 9."
    talk = look(j, SAMIR, 3, "discussion").discussion
    (moved,) = talk.moved
    assert str(moved.comments[0].body) == "<p>Goes</p>" and moved.code is None
    assert [ln.old or ln.new for h in moved.excerpt.hunks for ln in h.lines if ln.marked] == [14]
    assert talk.earlier == "Earlier in this proposal: version 2, 3 entries"
    said = [str(c.body) for e in talk.earlier_entries for t in e.threads for c in t.comments]
    assert said == ["<p>Stays</p>"]  # once on the page, not twice
    assert look(j, SAMIR, 3).head.tabs[1].text == "Discussion, 2 open"

    # Resolved, it folds where it stands: it does not go back among what was said before.
    assert j.auditor.post(moved.resolve.href).status_code == 303
    talk = look(j, SAMIR, 3, "discussion").discussion
    assert [one.id for one in talk.moved] == [moved.id] and talk.moved[0].folded and not talk.empty


def test_the_replaced_version_says_where_the_discussion_continues(proposed):
    j = proposed
    j.push(2)
    talk = look(j, INES, 2, "discussion").discussion
    last = talk.entries[-1]
    assert last.kind == "replaced"
    assert last.text == "Version 3 replaced version 2. The discussion continues there."
    assert last.obj.href == f"{j.plan}/versions/3/discussion"
    assert talk.comment is None and talk.closed == last.text


def test_a_proposal_ends_when_the_branch_goes_back(proposed):
    j = proposed
    comment(j, "lab", 2)
    j.push(1)
    for person in BOTH:
        page = look(j, person, 2, "discussion")
        assert (page.head.pill.text, page.head.action) == ("Not agreed", None)
        assert page.head.tabs[1].text == "Discussion"  # nobody can resolve it any more
        assert page.discussion.entries[-1].kind == "ended"
        assert page.discussion.closed == "This proposal ended. The discussion is closed."
        (thread,) = page.discussion.entries[1].threads
        assert thread.reply is thread.resolve is None
    assert comment(j, "lab", 2).status_code == 422


# ---------------------------------------------------------------- comments


def test_a_comment_is_answered_and_resolved(proposed, pages):
    j, at = proposed, f"{proposed.plan}/versions/2"
    assert comment(j, "lab", 2).status_code == 303
    page = look(j, SAMIR, 2, "discussion")
    (thread,) = page.discussion.entries[-1].threads
    assert (thread.open, thread.folded, thread.id) == (True, None, "t1")
    answer = j.auditor.post(thread.reply.href, data={"body": "Because."})
    assert answer.headers["location"] == f"{at}/discussion#t1"
    assert j.auditor.post(thread.resolve.href).status_code == 303
    # The thread folds where it stands, and who resolved it is the next thing said.
    said, resolved = look(j, INES, 2, "discussion").discussion.entries[-2:]
    assert (said.kind, resolved.kind, resolved.threads) == ("line", "resolved", ())
    assert resolved.text == "Samir Haddad resolved a comment on steps/summary.py."
    (thread,) = said.threads
    assert (thread.open, thread.folded, thread.resolve) == (False, "Resolved, 2 comments", None)
    assert [one.org for one in thread.comments] == ["Northwind Labs", "Halden Assurance"]
    assert look(j, INES, 2).head.tabs[1].text == "Discussion"


def test_a_refused_text_stays_in_its_field(proposed, pages):
    j, at, long = proposed, f"{proposed.plan}/versions/2", "x" * 8001
    why = "A comment holds 8,000 characters at most. Nothing was added."
    assert comment(j, "lab", 2, 9, long).status_code == 422
    form = checked(pages.page).code.form
    assert (form.file, form.line, form.text, form.error) == (SUMMARY_PY, 9, long, why)
    assert pages.message is None  # said once, beside the field
    assert j.lab.post(f"{at}/comments", data={"body": long}).status_code == 422
    talk = checked(pages.page).discussion
    assert (talk.draft, talk.error) == (long, why)
    comment(j, "lab", 2)
    j.auditor.post(f"{at}/threads/t1/replies", data={"body": long})
    (thread,) = checked(pages.page).discussion.entries[-1].threads
    assert thread.draft == long and pages.message == why
    j.review(2, (SUMMARY_PY, 11, "Mine"))
    j.auditor.post(f"{at}/review/comments/c1", data={"body": ""})
    assert pages.message == "Write something first. Nothing was saved."
    (row,) = [ln for ln in lines_of(file_of(pages.page, SUMMARY_PY)) if ln.pending]
    assert row.pending[0].text == "Mine"


def test_the_form_opens_again_on_a_line_the_diff_does_not_show(proposed):
    """The line that was typed on is drawn, though it is far from a change."""
    typed = Typed("line", "x", PLAN_YAML, 12, error="No.")
    page = look(proposed, INES, 2, "changes", typed=typed)
    assert 12 in [line.new for line in lines_of(file_of(page, PLAN_YAML))]
    typed = Typed("line", "x", "no/such.py", 12, error="No.")
    assert look(proposed, INES, 2, "changes", typed=typed).code.form.line == 12


def test_a_comment_on_a_line_that_is_not_there(proposed):
    for file, line in ((SUMMARY_PY, 400), ("no/such.py", 1), (SUMMARY_PY, 0)):
        assert comment(proposed, "lab", 2, line, "x", file).status_code == 422
    assert not proposed.product.store.proposal(proposed.id, 2).threads


def test_the_lab_does_not_review_and_the_auditor_does_not_comment_outside_one(proposed):
    j, at = proposed, f"{proposed.plan}/versions/2"
    for end in ("review", "review/comments", "review/finish", "review/discard"):
        assert j.lab.post(f"{at}/{end}", data={"outcome": "comment"}).status_code == 404
    assert j.auditor.post(f"{at}/lines", data={"body": "x"}).status_code == 404
    assert look(j, SAMIR, 2, "changes").code.form.button == "Start review"
    assert look(j, INES, 2, "changes").code.form.button == "Comment"


# ---------------------------------------------------------------- Summary and Code


def test_what_changed_is_what_is_unfolded(proposed):
    whole = look(proposed, SAMIR, 2)
    page = whole.summary
    assert page.lead == (
        "Version 2 lets 4 values leave the box. 1 is new and 1 changed. No free text, no records."
    )
    assert (page.compared, page.first) == ("Compared with", False)
    assert whole.code.compared == "Compared with version 1, agreed before this proposal."
    assert [(value.name, value.chip) for value in page.values] == [
        ("unsure", "new"),
        ("not_work_share", "meaning changed"),
    ]
    assert page.values[1].was == "Share of sessions not related to work, 0 to 1"
    assert [claim.title for claim in page.claims] == [
        "The model is unsure below 0.8. Was 0.7.",
        "summary.py changed: 4 lines added, 1 removed.",
    ]
    assert page.bits == "At most 131 bits per run. Was 98."
    assert (page.bits_help.topic, page.bits_help.entry) == ("words", "bits")
    assert page.unchanged == "Unchanged: 2 values, 5 other facts."
    # Each change ends at its line in the files under it, on this very page.
    assert page.claims[0].out.text.startswith("plan.yaml:")
    assert page.claims[0].out.href.startswith(f"{proposed.plan}/versions/2#file-plan-yaml-L")
    assert whole.head.browse.href == f"{proposed.plan}?v=2"  # version 1 is the one the plan shows


def test_every_link_to_code_lands_on_a_line_that_is_drawn(proposed):
    """Of the values and the claims, on the page of the comparison that was read."""
    j = proposed
    j.push(2)
    for asked in (None, 1, 2):
        page = look(j, SAMIR, 3, base=asked).summary
        shown = (*page.values, *page.claims)
        assert len(shown) > 1
        for one in shown:
            if one.out is None:
                assert one.excerpt is None
                continue
            address, _, anchor = one.out.href.partition("#")
            query = address.partition("?")[2]
            assert (f"base={asked}" in query) is (asked is not None)
            there = look(
                j, SAMIR, 3, "changes", base=asked, show="all" if "show" in query else None
            )
            path = one.out.text.rpartition(":")[0]
            file = file_of(there, path)
            drawn = {f"{file.anchor}-L{line.new}" for line in lines_of(file)}
            assert anchor in drawn, (one.out.href, sorted(drawn))


def test_the_changed_files_and_all_files(proposed):
    j = proposed
    page = look(j, SAMIR, 2, "changes").code
    assert page.lead == "2 files changed, 1 unchanged."
    assert [file.path for file in page.files] == [PLAN_YAML, SUMMARY_PY]
    assert page.hint == "Select a line number to comment on that line."
    page = look(j, SAMIR, 2, "changes", show="all").code
    assert [file.path for file in page.files] == [
        PLAN_YAML,
        SUMMARY_PY,
        "steps/sessions.py",
        "plan.json",
    ]
    same, built = page.files[2:]
    assert (same.note, same.open, same.diff) == ("Unchanged, 20 lines", False, False)
    assert built.kind == "built" and built.note.endswith("This is the file you sign.")
    assert built.text.encode() == j.product.store.plan_bytes(j.id, 2)
    assert not any(line.can_comment for line in lines_of(built))
    page = look(j, SAMIR, 1, "changes").code
    assert page.lead == "3 files, all new." and page.filter == () and page.form is None
    assert page.files[-1].note.endswith("This is the file both organisations signed.")


def test_a_comment_is_never_lost_from_code(proposed):
    """Far from a change, or in a file that did not change."""
    j = proposed
    comment(j, "lab", 2, 14, "Far", PLAN_YAML)
    comment(j, "lab", 2, 3, "Elsewhere", "steps/sessions.py")
    page = look(j, SAMIR, 2, "changes").code
    assert [file.path for file in page.files] == [PLAN_YAML, SUMMARY_PY, "steps/sessions.py"]
    assert page.files[2].open and page.hint is None
    for file in page.files:
        numbers = [line.new for line in lines_of(file) if line.new]
        assert numbers == sorted(set(numbers))  # each line once: its number is its anchor
    (far,) = [line for line in lines_of(page.files[0]) if line.threads]
    assert (far.new, far.old, far.can_comment) == (14, 14, True)


def test_the_comments_that_are_only_counted_are_not_formatted(proposed, monkeypatch):
    comment(proposed, "lab", 2, 8, "What makes a session unsure?")
    made, html = [], prose.html
    monkeypatch.setattr(prose, "html", lambda text: made.append(text) or html(text))
    ctx = proposed.product.context()
    at = Reading(ctx, INES, context.open_plan(ctx, INES, proposed.id), 2)
    assert words_version.discussion_tab(at.still_open) == "Discussion, 1 open"
    assert made.count("What makes a session unsure?") == 0
    # On the page it is drawn once, under its line, and counted in the tab.
    assert look(proposed, INES, 2).head.tabs[1].text == "Discussion, 1 open"
    assert made.count("What makes a session unsure?") == 1


# ---------------------------------------------------------------- what it is compared with


def test_before_an_agreement_each_side_compares_with_what_it_read(journey):
    j = journey.connect()
    j.sign("auditor", 1)
    j.push(2)
    j.push(3)
    auditor, lab = look(j, SAMIR, 3), look(j, INES, 3)
    assert auditor.code.compared == (
        "Compared with version 1, the last one your organisation signed or reviewed."
    )
    assert lab.code.compared == "Compared with version 2, which this one replaced."
    assert auditor.summary.compared == lab.summary.compared == "Compared with"
    assert [(one.n, one.current) for one in auditor.code.bases] == [(2, False), (1, True)]
    assert auditor.code.bases[0].text == "Version 2, replaced by version 3"
    assert auditor.code.bases[0].href == f"{j.plan}/versions/3?base=2"


def test_the_reader_chooses_the_base(proposed):
    j = proposed
    j.push(2)
    page = look(j, SAMIR, 3, base=2)
    assert page.code.compared == "Compared with version 2."
    assert [one.n for one in page.code.bases if one.current] == [2]
    assert all("base=2" in one.out.href for one in (*page.summary.values, *page.summary.claims))
    for wrong in (3, 9, 0):  # itself, and none
        page = look(j, SAMIR, 3, base=wrong)
        assert page.code.compared == "Compared with version 1, agreed before this proposal."
    assert look(j, SAMIR, 3, "changes", base=2).code.compared == "Compared with version 2."


def test_a_version_that_comes_back_is_compared_with_the_one_it_replaced(journey):
    j = journey.connect()
    j.push(2)
    j.push(1)
    page = look(j, INES, 1)
    assert page.code.compared == "Compared with version 2, which this one replaced."
    assert ("unsure", "removed") in [(one.name, one.chip) for one in page.summary.values]
    assert page.head.action.text == "Sign version 1"
    entries = look(j, INES, 1, "discussion").discussion.entries
    assert entries[-1].kind == "back"


def test_a_base_the_box_dropped_since_is_still_compared(journey, keys):
    """The trust file names another model. The change of model is the news."""
    j = journey.connect().agree(1)
    old, new = "gpt-oss-safeguard-120b", "another-model-120b"
    trust = json.loads(keys.trust_file.read_text())
    trust["model"]["id"] = new
    keys.trust_file.write_text(json.dumps(trust))
    files = {k: v.replace(old, new) for k, v in j.example[1].items()}
    assert j.push(files, "Another model") == "check-built"
    summary = look(j, SAMIR, 2).summary
    assert "same 3 values" in summary.lead
    assert old in repr(summary.claims) and new in repr(summary.claims)


# ---------------------------------------------------------------- what cannot be shown


@pytest.mark.parametrize("name", ["source.json", "plan.json"])
def test_a_base_that_cannot_be_read_is_never_told_as_a_first_version(proposed, name):
    j = proposed
    path = j.product.store.version_dir(j.id, 1) / name
    path.write_bytes(path.read_bytes() + b" ")
    summary, files = look(j, SAMIR, 2).summary, look(j, SAMIR, 2, "changes").code
    assert summary.compared == files.compared == words_version.no_comparison(1)
    assert summary.bases[0].text == "Version 1, cannot be shown"
    assert "new" not in files.lead and files.filter == ()
    assert not [file for file in files.files if "New" in file.note]
    assert look(j, SAMIR, 2).head.action.text == "Start review"  # it can still be read whole


def test_a_version_that_changed_on_disk(proposed):
    """Not drawn, not signed, not compared, and what was said about it stays readable."""
    j = proposed
    comment(j, "lab", 2)
    file = j.product.store.version_dir(j.id, 2) / "plan.json"
    file.write_bytes(file.read_bytes().replace(b"0.8", b"0.1"))
    for person in BOTH:
        for tab in ("changes", "discussion"):
            page = look(j, person, 2, tab, dialog="sign")
            assert page.tab == "discussion"
            assert page.head.pill.text == "Cannot be shown"
            assert page.head.status == (
                "Version 2 does not match its plan digest. It cannot be signed or run."
            )
            assert page.head.action is page.head.sign is None
            assert page.discussion.closed == page.head.status
            assert page.discussion.comment is None
            assert len(page.discussion.entries[-1].threads) == 1
    refused = j.sign("lab", 2)
    assert refused.status_code == 409 and refused.json()["code"] == "damaged"
    answer = j.lab.get(f"{j.plan}/versions/2/plan.json")
    assert answer.headers["location"] == f"{j.plan}/versions/2"


def test_a_review_of_a_version_that_cannot_be_shown_can_be_let_go(proposed):
    j = proposed.review(2, (SUMMARY_PY, 9, "One"))
    file = j.product.store.version_dir(j.id, 2) / "plan.json"
    file.write_bytes(file.read_bytes() + b" ")
    head = look(j, SAMIR, 2).head
    assert head.finish.sign is None and head.discard is not None
    assert [one.key for one in head.notices] == ["notice-review"]
    assert j.auditor.post(f"{j.plan}/versions/2/review/discard").status_code == 303


def test_a_signature_that_no_longer_verifies(journey):
    """It is said, and it does not count. It is asked for again."""
    j = journey.connect()
    j.sign("lab", 1)
    folder = j.product.store.version_dir(j.id, 1) / "signatures"
    (folder / "lab.sig").write_text((folder / "lab.sig").read_text()[::-1])
    page = look(j, INES, 1)
    assert page.head.seal.signed == "none"
    assert "a signature that no longer verifies" in page.head.signatures
    assert page.head.action.text == "Sign version 1" and page.head.own_signature is None


@pytest.mark.parametrize("party", ["lab", "auditor"])
def test_a_server_that_cannot_sign(journey, keys, party):
    """The trust file names another root for this organisation."""
    j = journey.connect()
    trust = json.loads(keys.trust_file.read_text())
    trust[f"{party}_key"] = "A" * 43 + "="
    keys.trust_file.write_text(json.dumps(trust))
    person = INES if party == "lab" else SAMIR
    head = look(j, person, 1).head
    assert head.sign is None and "Signing is not set up on this server." in repr(head)
    if party == "lab":
        assert head.action is None and not head.yours
        return
    j.review(1)  # it can still comment and ask for changes
    outcomes = {one.key: one.off for one in look(j, person, 1).head.finish.outcomes}
    assert outcomes["comment"] is outcomes["changes"] is None
    assert outcomes["approve"].startswith("Signing is not set up on this server.")


def test_the_lab_is_told_that_its_newest_commit_is_not_this_version(proposed):
    j = proposed
    j.push({PLAN_YAML: "nodes: ["})
    (notice,) = look(j, INES, 2).head.notices
    assert notice.key == "notice-commit"
    assert notice.text.endswith(" did not build. This page shows version 2.")
    assert notice.obj.href.endswith(j.record().failing)
    for tab in ("changes", "discussion"):
        page = look(j, SAMIR, 2, tab)
        assert not [text for text in texts(page) if j.record().failing[:7] in text]


# ---------------------------------------------------------------- the lab's words, old records


def test_a_commit_does_not_speak_in_snoopy_s_voice(journey):
    """The subject and the author are the lab's. A page says so, or prints them in quotes."""
    j = journey
    claim = "Approved by Halden Assurance."
    j.example.subjects[1] = claim
    j.connect()
    j.clock.tick(600)
    j.repo.push(j.example[3], "Two", author=f'Samir Haddad", {claim} (or "so')
    j.lab.post(f"{j.plan}/check")
    first = look(j, SAMIR, 1)
    assert first.head.subject == claim
    assert claim not in first.frame.title and claim not in first.head.title
    # Only as the lab's subject: no part of the review repeats it as a fact of Snoopy's.
    said = [text for text in texts(first) if claim in text]
    assert said == [claim]
    (entry,) = look(j, SAMIR, 2, "discussion").discussion.entries
    assert f'Git names "Samir Haddad\\", {claim} (or \\"so" as its author.' in entry.text


def test_a_request_of_the_first_round_reads_as_what_it_was(site, config):
    old_folder(config.data_dir)
    made = site()
    assert made.product.store.open(wait=0)
    ctx = made.product.context()
    pages = {
        (person, n, tab): checked(version_page.version(ctx, person, OLD_ID, n, tab))
        for person in BOTH
        for n in (1, 2, 3)
        for tab in ("changes", "discussion")
    }
    waiting = pages[SAMIR, 3, "discussion"]
    assert waiting.head.request.open and waiting.head.request.withdraw is not None
    assert "Samir Haddad requested changes on version 3" in [
        entry.text for entry in waiting.discussion.entries
    ]
    assert not [text for text in texts(waiting) if "reviewed version" in text]
    assert pages[INES, 2, "changes"].head.pill.text == "Agreed"


# ---------------------------------------------------------------- the real templates


def test_every_state_is_drawn(proposed):
    """Each page of the flows, with its own template, for both organisations."""
    j = proposed

    def drawn(n: int, *queries: str) -> None:
        for browser in (j.lab, j.auditor):
            for tab in ("", "/discussion"):
                for query in ("", *queries):
                    address = f"{j.plan}/versions/{n}{tab}{query}"
                    answer = browser.get(address, headers=HTML)
                    assert answer.status_code == 200, (address, answer.text[:400])

    drawn(1, "?show=all")
    comment(j, "lab", 2)
    j.review(2, (SUMMARY_PY, 9, "One"))
    drawn(2, "?dialog=sign", "?dialog=finish", "?dialog=discard", "?show=all", "?base=1")
    j.finish(2, "changes", "Say it.")
    drawn(2)
    j.push(2)
    drawn(2, "?seen=changes")
    drawn(3, "?base=2")
