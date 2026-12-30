"""A plan as each organisation reads it: the head of its tabs, the Plan tab (the explorer), Reviews,
and a commit that did not build. What the builders return on real records."""

from __future__ import annotations

import pytest
from conftest import INES, SAMIR
from test_product_contract import beams, problems, texts

from server.product import views, words_version
from server.product.models import Reason
from server.product.pages import plan as plan_pages
from server.product.pages import version as version_page

HTML = {"accept": "text/html"}
BROKEN = {"plan.yaml": "nodes: ["}
BOTH = (INES, SAMIR)


def checked(page):
    """The page, after the rules every page keeps."""
    assert page is not None
    assert not list(problems(page, type(page), "page"))
    assert len(list(beams(page))) <= 1
    return page


def overview(j, person, item: str | None = None, version: int | None = None) -> views.PlanPage:
    """The Plan tab."""
    return checked(plan_pages.explorer(j.product.context(), person, j.id, item, version))


def versions(j, person) -> views.VersionsPage:
    return checked(plan_pages.versions(j.product.context(), person, j.id))


def commit(j, sha: str) -> views.CommitPage:
    return checked(plan_pages.commit(j.product.context(), INES, j.id, sha))


def lines(page: views.PlanPage) -> list[tuple[str, str, str]]:
    """What stands above the explorer: its kind, its tone and where it leads."""
    return [(line.key, line.tone, line.obj.text if line.obj else "") for line in page.lines]


# ---------------------------------------------------------------- the Plan tab, as the plan moves


def test_from_the_first_version_to_the_first_result(journey):
    j = journey.connect()
    lab, auditor = (overview(j, person) for person in BOTH)
    assert (lab.head.short, lab.head.title) == (
        "Subscription use",
        "Is the assistant subscription used for company work?",
    )
    assert lab.head.status == "Version 1 is yours to sign."
    assert auditor.head.status == "Version 1 is yours to review."
    assert lab.lines[0].text == "Version 1 is proposed. Yours to sign."
    assert auditor.lines[0].text == "Version 1 is proposed. Yours to review."
    for page in (lab, auditor):
        assert lines(page) == [("line-proposed", "you", "Version 1")]
        assert (page.head.action, page.head.seal.digest) == (None, None)
        assert page.explorer.n == page.head.shown == 1  # nothing agreed: the newest is shown
    j.sign("lab", 1)
    lab, auditor = (overview(j, person) for person in BOTH)
    assert lines(lab) == [("line-proposed", "quiet", "Version 1")]
    assert lines(auditor) == [("line-proposed", "you", "Version 1")]
    j.sign("auditor", 1)
    for person in BOTH:
        page = overview(j, person)
        assert lines(page) == []  # the agreed version is the one shown: nothing is new
        assert (page.head.action.text, page.head.action.look) == ("New run", "main")
        assert page.head.seal.signed == "both"


def test_a_result_ends_the_first_run_s_light(journey):
    j = journey.connect().agree(1)
    j.run()
    for person in BOTH:
        page = overview(j, person)
        assert (page.head.action.look, page.head.action.beam) == ("plain", False)
        assert page.head.status == "Version 1 agreed on 29 Dec 2026."
        assert list(beams(page)) == []


def test_a_new_version_beside_the_agreed_one(journey):
    j = journey.connect().agree(1)
    j.push(3)
    for person, act in ((INES, "sign"), (SAMIR, "review")):
        page = overview(j, person)
        assert lines(page) == [("line-proposed", "you", "Version 2")]
        assert page.lines[0].text == f"Version 2 is proposed. Yours to {act}."
        assert page.lines[0].obj.href == f"{j.plan}/versions/2"
        assert page.head.status == (
            f"Version 1 is agreed and still runs. Version 2 is yours to {act}."
        )
        assert page.explorer.n == 1  # what runs is what is shown
        assert not page.head.action.beam and page.head.notice is None


def test_the_version_selector(journey):
    """Every version, newest first. The agreed one is shown unless the reader chose another."""
    j = journey.connect().agree(1)
    j.push(3)
    page = overview(j, SAMIR)
    assert [(c.n, c.text, c.current) for c in page.head.choices] == [
        (2, "Version 2, proposed", False),
        (1, "Version 1, agreed", True),
    ]
    assert [c.href for c in page.head.choices] == [f"{j.plan}?v=2", j.plan]
    assert page.head.digest == j.product.store.version(j.id, 1).digest
    chosen = overview(j, SAMIR, version=2)
    assert (chosen.head.shown, chosen.explorer.n) == (2, 2)
    assert [c.current for c in chosen.head.choices] == [True, False]
    assert chosen.head.digest == chosen.explorer.digest == j.product.store.version(j.id, 2).digest
    # Each item keeps the version; the plan's own default needs no parameter.
    every = [item for group in chosen.explorer.groups for item in group.items]
    assert all(item.href.startswith(f"{j.plan}?v=2&item=") for item in every)
    assert all("v=" not in item.href for g in page.explorer.groups for item in g.items)
    # Version 2 releases one value more than version 1.
    names = lambda found: [i.text for g in found.explorer.groups[2:3] for i in g.items]  # noqa: E731
    assert len(names(chosen)) == len(names(page)) + 1
    # A version the plan does not have is the default one, on every other tab too.
    assert overview(j, SAMIR, version=9).head.shown == 1
    assert versions(j, SAMIR).head.shown == 1


def test_a_run_needs_no_choice_of_data_in_the_plan(journey):
    """The data a run reads is chosen on New run: a plan without a saved source offers the
    run all the same, and nothing on its pages asks for the data."""
    j = journey.connect(source=None).agree(1)
    lab, auditor = (overview(j, person) for person in BOTH)
    for page in (lab, auditor):
        assert page.head.action.text == "New run"
        assert page.head.status == "Version 1 is agreed. Either organisation can start a run."
        assert not [text for text in texts(page) if "Choose the data" in text]
    head = version_page.version(j.product.context(), INES, j.id, 1, "changes").head
    assert head.action.text == "New run"


def test_only_the_lab_has_the_settings_and_the_note_on_changes(journey):
    j = journey.connect()
    lab, auditor = (overview(j, person) for person in BOTH)
    assert [tab.text for tab in lab.head.tabs] == ["Plan", "Reviews", "Runs", "Settings"]
    assert [tab.text for tab in auditor.head.tabs] == ["Plan", "Reviews", "Runs"]
    assert [tab.href for tab in lab.head.tabs] == [
        j.plan, f"{j.plan}/versions", f"{j.plan}/runs", f"{j.plan}/settings",
    ]  # fmt: skip
    assert lab.change_note == (
        "To change this plan, edit plan.yaml in your repository and push to main."
    )
    assert auditor.change_note is None
    lab, auditor = (versions(j, person) for person in BOTH)
    assert lab.following.startswith("Following main at ") and lab.check is not None
    assert auditor.following is auditor.check is None


def test_the_explorer_lists_the_plan_and_selects_step_1(journey):
    j = journey.connect().agree(1)
    x = overview(j, SAMIR).explorer
    assert [group.title for group in x.groups] == ["Data in", "Steps", "Values out", "Files"]
    data, steps, values, files = (group.items for group in x.groups)
    assert [(i.key, i.text, i.mono) for i in data] == [("data", "assistant-prod", True)]
    assert [(i.n, i.text, i.meta) for i in steps] == [
        ("1", "Assistant sessions", "Data source"),
        ("2", "One text per session", "Python"),
        ("3", "Related to company work?", "Model step"),
        ("4", "Count the labels", "Python"),
        ("5", "Report", "Report"),
    ]
    assert [(i.text, i.meta, i.tone) for i in values] == [
        ("sessions", "integer", "amber"),
        ("not_work_share", "number", "amber"),
        ("over_threshold", "boolean", "amber"),
    ]
    assert [i.text for i in files] == [
        "plan.yaml", "steps/sessions.py", "steps/summary.py", "plan.json",
    ]  # fmt: skip
    every = [*data, *steps, *values, *files]
    assert [i.key for i in every if i.current] == ["step-logs"]  # step 1, at first
    assert x.pane.key == "step-logs" and x.pane.eyebrow == "Step 1 of 5, data source"
    assert len({i.key for i in every}) == len(every)
    for item in every:  # each one opens, and nothing but the pane differs
        there = overview(j, SAMIR, item.key).explorer
        assert there.pane.key == item.key
        assert [i.key for g in there.groups for i in g.items if i.current] == [item.key]
        assert j.auditor.get(item.href, headers=HTML).status_code == 200
    assert overview(j, SAMIR, "step-no_such_step").explorer.pane.key == "step-logs"


@pytest.mark.parametrize("n", [1, 3])
def test_a_step_is_read_in_the_pane(journey, n):
    """Its few facts, then its code or its part of plan.yaml, whole."""
    j = journey.connect().agree(1)
    if n == 3:
        j.push(3)
        j.agree(2)
    pane = overview(j, SAMIR, "step-summary").explorer.pane
    assert (pane.kind, pane.title) == ("step", "Count the labels")
    assert pane.eyebrow == "Step 4 of 5, python"
    assert pane.described_by == "Northwind Labs describes it:" and pane.description
    assert [fact.label for fact in pane.facts][:2] == ["Reads", "Returns"]
    file = pane.file
    assert (file.path, file.diff, file.anchor) == ("steps/summary.py", False, "pane-code")
    source = j.product.store.source(j.id, 1 if n == 1 else 2)["steps/summary.py"]
    assert file.text == source
    assert len([row for hunk in file.hunks for row in hunk.lines]) == len(source.splitlines())
    # A model step has no file of its own: its lines of plan.yaml, numbered as in the file.
    model = overview(j, SAMIR, "step-work_related").explorer.pane
    assert model.instructions and model.labels and model.examples
    assert model.file.path == "plan.yaml" and model.file.note.startswith("lines ")
    first = model.file.hunks[0].lines[0].new
    yaml = j.product.store.source(j.id, 1 if n == 1 else 2)["plan.yaml"].splitlines()
    assert "id: work_related" in yaml[first - 1]
    report = overview(j, SAMIR, "step-report").explorer.pane
    released = next(fact for fact in report.facts if fact.label == "Releases")
    assert len(released.values) == (3 if n == 1 else 4) and released.code


def test_the_other_panes(journey):
    j = journey.connect().agree(1)
    data = overview(j, SAMIR, "data").explorer.pane
    assert (data.kind, data.title, data.mono) == ("data", "assistant-prod", True)
    assert [fact.label for fact in data.facts] == ["Source", "Period"]
    assert data.notes[0] == "One month of usage logs" and data.file is None
    value = overview(j, SAMIR, "value-not_work_share").explorer.pane
    assert (value.kind, value.title, value.amber) == ("value", "not_work_share", True)
    assert [fact.label for fact in value.facts] == ["Meaning", "Type", "Size", "Source"]
    assert value.file.path == "plan.yaml"
    marked = [row.new for hunk in value.file.hunks for row in hunk.lines if row.marked]
    yaml = j.product.store.source(j.id, 1)["plan.yaml"].splitlines()
    assert len(marked) == 1 and "not_work_share" in yaml[marked[0] - 1]
    whole = overview(j, SAMIR, "file-plan-yaml").explorer.pane
    assert (whole.kind, whole.file.path) == ("file", "plan.yaml")
    assert whole.file.text == j.product.store.source(j.id, 1)["plan.yaml"]
    built = overview(j, SAMIR, "file-plan-json").explorer.pane
    assert built.file.kind == "built" and built.file.download.href == (
        f"{j.plan}/versions/1/plan.json"
    )
    assert built.file.text == j.product.store.plan_bytes(j.id, 1).decode()
    assert j.auditor.get(built.file.download.href).status_code == 200


# ---------------------------------------------------------------- a commit that did not build


def test_a_failed_commit_is_the_lab_s_alone(journey, pages):
    """Its number, its reasons and the fact that it is there: the auditor learns none of it."""
    j = journey.connect().agree(1)
    j.push(3)

    def seen_by_the_auditor() -> list[str]:
        del pages[:]
        for path in ("/", "/plans", "/activity", j.plan, f"{j.plan}/versions", f"{j.plan}/runs"):
            assert j.auditor.get(path).status_code == 200
        for tab in ("", "/discussion"):
            assert j.auditor.get(f"{j.plan}/versions/2{tab}").status_code == 200
        return [repr((one.template, one.page, one.message)) for one in pages]

    before = seen_by_the_auditor()
    assert j.push(BROKEN, "Half of a change") == "check-failed"
    failing = j.record().failing
    assert seen_by_the_auditor() == before
    assert j.auditor.get(f"{j.plan}/commits/{failing}").status_code == 404

    page = overview(j, INES)
    assert lines(page) == [
        ("line-commit", "bad", f"Commit {failing[:7]}"),
        ("line-proposed", "you", "Version 2"),  # it is still the lab's to sign
    ]
    assert page.lines[0].text.startswith(f"Commit {failing[:7]} did not build. plan.yaml, line 1: ")
    assert page.lines[0].obj.href == f"{j.plan}/commits/{failing}"
    assert page.head.status == f"Commit {failing[:7]} did not build. Fix plan.yaml and push."
    assert page.head.notice is None  # the newest commit gives no version
    rows = versions(j, INES).rows
    assert [(row.kind, row.title) for row in rows] == [
        ("commit", f"Commit {failing[:7]}"),
        ("version", "Version 2"),
        ("version", "Version 1"),
    ]
    assert (rows[0].pill.text, rows[0].subject, rows[0].tone) == (
        "Did not build",
        "Half of a change",
        "bad",
    )
    assert [row.kind for row in versions(j, SAMIR).rows] == ["version", "version"]


def test_the_page_of_a_failed_commit(journey):
    j = journey.connect()
    good = j.example[1]
    wrong = good["steps/summary.py"].replace('"""\n', '"""\nimport os\n', 1)
    j.push({**good, "steps/summary.py": wrong}, "Read the clock")
    first = j.record().failing
    page = commit(j, first)
    assert page.title == f"Commit {first[:7]} did not build"
    assert page.status == (
        "Fix it and push. Halden Assurance does not see commits that did not build."
    )
    assert page.why == "The box would refuse this plan." and page.stages_note is not None
    assert page.found.startswith("On main, 29 Dec 2026")
    assert (page.still, page.still_obj.text) == (
        "Version 1 is still the proposed version.",
        "Version 1",
    )
    reason = page.reasons[0]
    assert reason.place == "steps/summary.py, line 2"
    assert reason.rule.startswith("A step may import only")
    marked = [ln.new for h in reason.excerpt.hunks for ln in h.lines if ln.marked]
    assert marked == [2]
    assert page.subject == "Read the clock"

    # A newer commit: the old one still has its page, and nobody is told to fix it.
    j.push({**good, "plan.yaml": good["plan.yaml"].replace("steps/summary.py", "steps/none.py")})
    page = commit(j, first)
    assert page.status.startswith("This commit made no version. A newer commit came after it.")
    assert page.still == "Version 1 is the proposed version."  # not "still": this is the past
    page = commit(j, j.record().failing)
    assert page.why == "Snoopy could not build plan.json." and page.stages_note is None
    assert "steps/none.py" in page.reasons[0].message
    # One that made a version has the page of that version.
    built = j.product.store.version(j.id, 1).commit
    answer = j.lab.get(f"{j.plan}/commits/{built}")
    assert answer.headers["location"] == f"{j.plan}/versions/1"


def test_a_list_of_reasons_that_was_cut_says_so():
    one = Reason("plan.yaml", 4, None, "colour is not a type", None, 1, ())
    more = Reason("plan.yaml", None, None, words_version.MORE_REASONS, None, 1, ())
    (said,) = plan_pages.reasons((one, more))
    assert said.message == "colour is not a type"
    assert said.rule == words_version.MORE_THAN_SHOWN
    (alone,) = plan_pages.reasons((one,))
    assert (alone.rule, alone.excerpt) == (None, None)


# ---------------------------------------------------------------- versions that went


def test_the_branch_goes_back_to_the_agreed_version(journey):
    j = journey.connect().agree(1)
    j.push(3)
    assert j.push(1) == "check-reverted"
    lab, auditor = (overview(j, person) for person in BOTH)
    assert lab.head.notice == (
        "The newest commit gives version 1 again. The proposal of version 2 ended."
    )
    assert auditor.head.notice is None
    assert lines(lab) == []
    assert [(row.title, row.pill.text) for row in versions(j, INES).rows] == [
        ("Version 2", "Not agreed"),
        ("Version 1", "Agreed"),
    ]


def test_an_older_agreed_version_does_not_come_back(journey):
    j = journey.connect().agree(1)
    j.push(3)
    j.agree(2)
    assert j.push(1) == "check-reverted"
    lab = overview(j, INES)
    assert lab.head.notice == (
        "The newest commit gives version 1 again. The agreed version stays version 2."
    )
    assert lines(lab) == [] and lab.explorer.n == 2
    assert [(row.title, row.pill.text, row.line) for row in versions(j, SAMIR).rows] == [
        ("Version 2", "Agreed", "Agreed on 29 Dec 2026"),
        ("Version 1", "Replaced", "Agreed on 29 Dec 2026. Replaced by version 2 on 29 Dec 2026"),
    ]


def test_an_agreed_version_that_changed_on_disk(journey):
    """It is not drawn and it is not run. The other versions stay as they are."""
    j = journey.connect().agree(1)
    j.push(3)
    file = j.product.store.version_dir(j.id, 1) / "plan.json"
    file.write_bytes(file.read_bytes().replace(b"0.7", b"0.1"))
    for person in BOTH:
        page = overview(j, person)
        assert page.explorer is None and page.problem == words_version.damaged(1)
        assert page.head.action is None
        assert page.head.status.startswith("Version 1 cannot run.")
        rows = versions(j, person).rows
        assert [(row.pill.text, row.tone) for row in rows] == [
            ("Proposed", "you"),
            ("Cannot be shown", "bad"),
        ]
        # The proposed version is still there to review, and it can be browsed.
        assert lines(page) == [("line-proposed", "you", "Version 2")]
        assert overview(j, person, version=2).explorer is not None


def test_nothing_is_there_of_a_plan_that_is_not(journey):
    ctx = journey.connect().product.context()
    assert plan_pages.explorer(ctx, INES, "other", None) is None
    assert plan_pages.versions(ctx, INES, "other") is None
    assert plan_pages.commit(ctx, INES, journey.id, "0" * 40) is None


def test_every_page_of_a_plan_is_drawn(journey):
    """With its own template, for both organisations."""
    j = journey.connect(source=None)

    def drawn() -> None:
        for browser in (j.lab, j.auditor):
            for end in ("", "?item=step-report", "?item=file-plan-json", "/versions"):
                answer = browser.get(f"{j.plan}{end}", headers=HTML)
                assert answer.status_code == 200, (end, answer.text[:400])

    drawn()
    j.agree(1)
    drawn()
    j.push(3)
    j.push(BROKEN)
    drawn()
    page = j.lab.get(f"{j.plan}/commits/{j.record().failing}", headers=HTML)
    assert page.status_code == 200
    said = [t for p in BOTH for t in texts(overview(j, p))]
    assert not [text for text in said if "\u2013" in text or "\u2014" in text]
