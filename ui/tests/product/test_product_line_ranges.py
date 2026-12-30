"""A comment on a range of lines: what is stored, what is refused, where it is drawn, and that
a state written before ranges existed is read and written as it was."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import INES, SAMIR
from test_product_version_pages import SUMMARY_PY, file_of, lines_of, look

from server.product import store as stores
from server.product import words
from server.product.activity import Happening
from server.product.models import Comment, PendingComment, ThreadRecord
from server.product.store import Refused, from_json, to_json

HERE = Path(__file__).resolve().parent
VERSION_JS = HERE.parents[1] / "assets" / "product" / "pages" / "version.js"
HTML = {"accept": "text/html"}
SAID = Comment("c1", "2026-12-29T10:12:00Z", INES, "Why?")
THREAD = ThreadRecord("t1", SUMMARY_PY, 8, "x = 1", 2, True, (SAID,))


@pytest.fixture
def proposed(journey):
    """Version 1 agreed, version 2 proposed after it."""
    j = journey.connect().agree(1)
    j.push(3)
    return j


def send(j, party: str, line, first="", n: int = 2, body: str = "Why?", file: str = SUMMARY_PY):
    form = {"file": file, "line": str(line), "first": str(first), "body": body}
    where = "lines" if party == "lab" else "review/comments"
    return getattr(j, party).post(f"{j.plan}/versions/{n}/{where}", data=form, headers=HTML)


def threads(j) -> tuple[ThreadRecord, ...]:
    return j.product.store.proposals(j.id)[-1].threads


# ---------------------------------------------------------------- what is stored


@pytest.mark.parametrize(
    ("cls", "record"),
    [
        (ThreadRecord, THREAD),
        (PendingComment, PendingComment("c1", "2026-12-29T10:12:00Z", SUMMARY_PY, 8, "x", "Why?")),
        (
            Happening,
            Happening("p1/e1", "2026-12-29T10:12:00Z", "reviews", "line", "both", "a", "b", line=8),
        ),
    ],
)
def test_a_comment_on_one_line_is_stored_as_it_was_before_ranges(cls, record):
    written = to_json(record)
    assert "first" not in written  # the file of a state from before, key for key
    assert from_json(cls, written) == record
    assert from_json(cls, written).first is None


def test_a_range_is_stored_and_read():
    record = ThreadRecord(**(vars(THREAD) | {"first": 6}))
    written = json.loads(json.dumps(to_json(record)))
    assert written["first"] == 6
    assert from_json(ThreadRecord, written) == record


@pytest.mark.parametrize("change", [{"first": "6"}, {"first": True}, {"last": 9}])
def test_a_damaged_record_is_still_refused(change):
    with pytest.raises(ValueError):
        from_json(ThreadRecord, to_json(THREAD) | change)
    with pytest.raises(ValueError):  # only what was added since may be missing
        from_json(ThreadRecord, {k: v for k, v in to_json(THREAD).items() if k != "review"})


def test_the_lab_comments_on_a_range(proposed):
    answer = send(proposed, "lab", 12, first=9)
    assert answer.status_code == 303
    assert answer.headers["location"].endswith("#file-steps-summary-py-L12")
    (thread,) = threads(proposed)
    source = proposed.product.store.source(proposed.id, 2)[SUMMARY_PY].split("\n")
    assert (thread.first, thread.line, thread.text) == (9, 12, source[11])


def test_the_first_line_of_one_line_is_not_stored(proposed):
    for first in ("", " ", 9):
        assert send(proposed, "lab", 9, first=first).status_code == 303
    assert [(t.first, t.line) for t in threads(proposed)] == [(None, 9)] * 3


@pytest.mark.parametrize("first", [10, 0, -2, "x", "9.5", 99999])
@pytest.mark.parametrize("party", ["lab", "auditor"])
def test_a_range_that_does_not_end_after_it_begins_is_refused(proposed, party, first):
    if party == "auditor":
        proposed.review(2)
    answer = send(proposed, party, 9, first=first, body="Kept in its field")
    assert answer.status_code == 422
    assert "The first line cannot come after the last one." in answer.text
    assert "Kept in its field" in answer.text
    assert not threads(proposed)
    pending = proposed.product.store.pending(proposed.id, 2, SAMIR)
    assert pending is None or not pending.comments


def test_a_range_ends_in_the_file_it_names(proposed):
    assert send(proposed, "lab", 900, first=9).status_code == 422
    assert send(proposed, "lab", 9, first=2, file="steps/other.py").status_code == 422
    with pytest.raises(Refused, match="no_line"):
        proposed.product.reviews.line(proposed.id, 2, INES, SUMMARY_PY, 900, "Why?", 9)
    assert not threads(proposed)


# ---------------------------------------------------------------- a review


def test_a_range_stays_with_a_pending_comment_and_with_its_thread(proposed):
    j, at = proposed, f"{proposed.plan}/versions/2/review"
    form = {"file": SUMMARY_PY, "line": "12", "first": "9", "body": "Say why."}
    assert j.auditor.post(at, data=form).status_code == 303  # it starts the review
    assert send(j, "auditor", 8, first=6).status_code == 303
    pending = j.product.store.pending(j.id, 2, SAMIR)
    assert [(one.first, one.line) for one in pending.comments] == [(9, 12), (6, 8)]
    # An edit changes the text and nothing else.
    assert j.auditor.post(f"{at}/comments/c1", data={"body": "Say more."}).status_code == 303
    page = look(j, SAMIR, 2)
    own = [one for line in lines_of(file_of(page, SUMMARY_PY)) for one in line.pending]
    assert [(one.lines, one.text) for one in own] == [
        ("Lines 6 to 8", "Why?"),
        ("Lines 9 to 12", "Say more."),
    ]
    assert not any(line.ranged for line in lines_of(file_of(look(j, INES, 2), SUMMARY_PY)))

    assert j.finish(2, "comment", "Two things.").status_code == 303
    assert [(t.first, t.line, t.review) for t in threads(j)] == [(9, 12, "r1"), (6, 8, "r1")]


# ---------------------------------------------------------------- where it is drawn


def test_a_range_stands_under_its_last_line_and_marks_all_of_them(proposed):
    send(proposed, "lab", 12, first=9)
    lines = lines_of(file_of(look(proposed, SAMIR, 2), SUMMARY_PY))
    (under,) = [line for line in lines if line.threads]
    assert under.new == 12
    (thread,) = under.threads
    assert (thread.lines, thread.place) == ("Lines 9 to 12", f"{SUMMARY_PY}, lines 9 to 12")
    marked = [i for i, line in enumerate(lines) if line.ranged]
    assert marked == list(range(marked[0], marked[-1] + 1))  # removed lines between them too
    numbers = [lines[i].new for i in marked if lines[i].new is not None]
    assert numbers == [9, 10, 11, 12]
    # A resolved one leaves its line, not its mark.
    proposed.auditor.post(thread.resolve.href)
    assert not any(ln.ranged for ln in lines_of(file_of(look(proposed, SAMIR, 2), SUMMARY_PY)))


def test_every_line_of_a_range_is_drawn_when_the_diff_does_not_show_it(proposed):
    send(proposed, "lab", 14, first=2, file="plan.yaml")
    drawn = [line.new for line in lines_of(file_of(look(proposed, SAMIR, 2), "plan.yaml"))]
    assert set(range(2, 15)) <= set(drawn)
    assert len(drawn) == len(set(drawn) - {None}) + drawn.count(None)  # and none of them twice


def test_discussion_quotes_the_range_and_says_which_lines(proposed):
    send(proposed, "lab", 12, first=9)
    entry = look(proposed, SAMIR, 2, "discussion").discussion.entries[-1]
    assert entry.text.endswith("commented on lines 9 to 12")
    (thread,) = entry.threads
    assert thread.excerpt.place == f"{SUMMARY_PY}, lines 9 to 12"
    rows = thread.excerpt.hunks[0].lines
    assert [row.new for row in rows] == [8, 9, 10, 11, 12, 13]
    assert [row.new for row in rows if row.marked] == [9, 10, 11, 12]


def test_a_long_range_is_quoted_by_its_last_lines_and_says_so(proposed):
    send(proposed, "lab", 40, first=11, file="plan.yaml")
    (thread,) = look(proposed, SAMIR, 2, "discussion").discussion.entries[-1].threads
    (hunk,) = thread.excerpt.hunks
    assert hunk.title == "The last 12 of 30 lines"
    assert [row.new for row in hunk.lines if row.marked] == list(range(29, 41))
    assert thread.excerpt.place == "plan.yaml, lines 11 to 40"


def test_a_resolved_comment_is_one_line_of_the_discussion(proposed):
    send(proposed, "lab", 12, first=9)
    proposed.auditor.post(f"{proposed.plan}/versions/2/threads/t1/resolve")
    entry = look(proposed, INES, 2, "discussion").discussion.entries[-1]
    assert (entry.kind, entry.threads) == ("resolved", ())
    assert entry.text == f"{SAMIR.name} resolved a comment on {SUMMARY_PY}."


def test_activity_says_the_range(proposed):
    send(proposed, "lab", 12, first=9)
    send(proposed, "lab", 8)
    said = proposed.auditor.get("/activity", headers=HTML).text
    assert f"commented on {SUMMARY_PY}, lines 9 to 12." in said
    assert f"commented on {SUMMARY_PY}, line 8." in said


# ---------------------------------------------------------------- in a later version


def later(proposed, change):
    send(proposed, "lab", 12, first=9)
    files = proposed.product.store.source(proposed.id, 2)
    results = proposed.example[3]["demo/results.json"]
    lines = files[SUMMARY_PY].split("\n")
    change(lines)
    files = files | {SUMMARY_PY: "\n".join(lines), "demo/results.json": results}
    assert proposed.push(files) == "check-built"
    return look(proposed, SAMIR, 3)


def test_a_range_moves_with_its_lines(proposed):
    page = later(proposed, lambda lines: lines.insert(3, "# one more line"))
    (thread,) = [t for ln in lines_of(file_of(page, SUMMARY_PY)) for t in ln.threads]
    assert thread.lines == "Lines 10 to 13"
    assert thread.written_on == "Written on version 2, lines 9 to 12."


def test_a_range_is_gone_when_one_of_its_lines_changed(proposed):
    page = later(proposed, lambda lines: lines.insert(10, "    # between them"))
    assert not [t for ln in lines_of(file_of(page, SUMMARY_PY)) for t in ln.threads]
    (moved,) = look(proposed, SAMIR, 3, "discussion").discussion.moved
    assert moved.place == f"{SUMMARY_PY}, lines 9 to 12"  # as version 2 had them


# ---------------------------------------------------------------- the page


def test_the_forms_carry_the_first_line(proposed):
    page = proposed.lab.get(f"{proposed.plan}/versions/2", headers=HTML).text
    assert '<input type="hidden" name="first" value="">' in page  # the one a script fills
    assert 'name="first" type="number"' in page  # the plain one, without a script
    refused = send(proposed, "lab", 12, first=9, body=" ")
    assert refused.status_code == 422
    assert "Comment on lines 9 to 12" in refused.text
    assert '<input type="hidden" name="first" value="9">' in refused.text


def test_words_of_a_range():
    assert words.lines(9) == "line 9"
    assert words.lines(15, 9) == "lines 9 to 15"
    assert words.place("plan.yaml", 15, first=9) == "plan.yaml, lines 9 to 15"
    assert stores.FORMAT == "snoopy-state/v2"  # a range is no new format


def test_the_script_takes_a_range():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    asked = [node, str(HERE / "line_ranges.cjs"), str(VERSION_JS)]
    done = subprocess.run(asked, capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout.strip()) == (0, "ok"), done.stderr
