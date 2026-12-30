"""The plan's screens: the header and the four tabs of a plan (Plan, Reviews, Runs, Settings),
the explorer of the Plan tab, and the page of a commit that did not build.

Each sample of ``samples/f2.py`` is drawn by its template and read as a page. The tests hold
the movement rules (a tab stays in the plan, a row goes one level deeper, an item of the
explorer changes the right pane and nothing else), what each screen shows element by element,
the regions that are swapped in place while the page is open (``data-live``), and what must
never happen: a stranger's text read as markup, a second main action, something that looks like
a button and is not one."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from pages_html import Node, parse, rules
from samples import HOSTILE, MESSAGES, PART, SAMPLES

from server.config import UI_ROOT
from server.product import render, views

ASSETS = UI_ROOT / "assets" / "product"
TEMPLATES = render.TEMPLATES
F2 = sorted(name for name, part in PART.items() if part == "f2")
MINE = (
    "_planhead.html",
    "_works.html",
    "_reasons.html",
    "plan.html",
    "versions.html",
    "plan_runs.html",
    "plan_settings.html",
    "commit.html",
)
SHEETS = ("pages/plan.css", "pages/works.css")
TAB_ICONS = {"Plan": "i-plans", "Reviews": "i-pull", "Runs": "i-runs", "Settings": "i-settings"}


def of(template: str) -> list[str]:
    return [name for name in F2 if SAMPLES[name][0] == template]


def calm(names: list[str]) -> list[str]:
    """Without the samples that hold markup in every field."""
    return [name for name in names if not name.endswith("-hostile")]


def draw(name: str, theme: str = "dark") -> str:
    template, shell, page = SAMPLES[name]
    assert shell is not None
    return render.draw(
        render.environment(), template, replace(shell, theme=theme), page, MESSAGES.get(name), theme
    )


def drawn(name: str) -> tuple[Node, object, views.Shell]:
    _, shell, page = SAMPLES[name]
    assert shell is not None
    return parse(draw(name)).one("main"), page, shell


def short(digest: str) -> str:
    """The eight characters a page prints of a digest."""
    return digest.removeprefix("sha256:")[:8]


def words(node: Node) -> int:
    return len(node.text.split())


def icons(node: Node) -> list[str]:
    return [(use.attrs.get("href") or "").partition("#")[2] for use in node.all("use")]


def signers(mark: Node) -> tuple[bool, ...]:
    """What the mark of the signatures says: the lab signed, the auditor signed, both did."""
    return tuple("on" in half.classes for half in mark.all("path"))


def region(main: Node, id: str) -> Node:
    found = main.one(id=id)
    assert "data-live" in found.attrs, id
    return found


# ---------------------------------------------------------------- every sample, both themes


def test_every_state_of_the_contract_has_a_sample():
    wanted = {
        # Plan: each state of the header and of the lines above the explorer
        "plan-proposed-l", "plan-proposed-a", "plan-lab-signed-l", "plan-changes-l",
        "plan-changes-a", "plan-agreed-new-l", "plan-agreed-new-a", "plan-agreed-runs-l",
        "plan-agreed-runs-a", "plan-newer-l", "plan-newer-a", "plan-version-2-a",
        "plan-failed-commit-l", "plan-went-back-l", "plan-damaged-a",
        # the explorer: one sample for each kind of item
        "plan-item-data-a", "plan-item-python-a", "plan-item-model-l", "plan-item-report-a",
        "plan-item-value-a", "plan-item-file-l", "plan-item-built-a",
        # Reviews, Runs, Settings, a commit
        "versions-l", "versions-a", "versions-first-a", "versions-checked-l", "versions-no-news-l",
        "plan-runs-a", "plan-runs-running-a", "plan-runs-stages-l", "plan-runs-failed-l",
        "plan-runs-mixed-a", "plan-runs-empty-a", "plan-runs-unsigned-l",
        "plan-settings-l", "plan-settings-unsigned-l", "plan-settings-remove-l",
        "commit-build-l", "commit-box-l", "commit-unread-l",
    }  # fmt: skip
    assert wanted <= set(F2)
    for template in MINE:
        if not template.startswith("_"):
            assert f"{template[:-5].replace('_', '-')}-hostile" in F2


@pytest.mark.parametrize("name", F2)
@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_sample_draws_and_keeps_the_rules(name, theme):
    html = draw(name, theme)
    page = parse(html)
    assert rules(page) == []
    assert page.one("html").attrs["data-theme"] == theme
    main = page.one("main")
    # One main action at most, outside the dialogs.
    filled = [b for b in main.all(cls="btn-primary") if not b.inside("dialog")]
    assert len(filled) <= 1, name
    # Nothing opens a new window, nothing leads to another server.
    for node in page.walk():
        assert "target" not in node.attrs, node.tag
        for attribute in ("href", "action", "src"):
            at = node.attrs.get(attribute)
            if at and node.tag in ("a", "form", "link", "script", "img"):
                assert at.startswith(("/", "#", "?")) and not at.startswith("//"), at
    # A picture is named or hidden; a control has a name.
    for svg in main.all("svg"):
        assert svg.attrs.get("aria-hidden") == "true" or svg.attrs.get("aria-label"), name
    for control in [*main.all("a"), *main.all("button")]:
        assert control.text or control.attrs.get("aria-label"), control.raw[:80]
    for field in [*main.all("input"), *main.all("textarea"), *main.all("select")]:
        if field.attrs.get("type") != "hidden":
            assert field.inside("label") or field.attrs.get("aria-label") or field.attrs.get("id")
    # A form is a real form: it works without a script.
    for form in main.all("form"):
        assert form.attrs.get("method") == "post" and form.attrs.get("action"), name


@pytest.mark.parametrize("name", [n for n in F2 if n.endswith("-hostile")])
def test_a_strangers_text_stays_text(name):
    html = draw(name)
    assert HOSTILE not in html
    assert "<script>alert" not in html and 'onclick="x"' not in html
    page = parse(html)
    assert not [n for n in page.all("b") if "onclick" in n.attrs]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


def test_the_templates_are_whole():
    for name in MINE:
        text = (TEMPLATES / name).read_text()
        assert "ignore missing" not in text, name
        assert "standin" not in text, name
        assert " style=" not in text and "<style" not in text, name
        # No script written in a page: the one of the Plan tab is a file of the assets.
        assert not re.search(
            r"<script(?! src=\"\{\{ asset\(\"pages/works\.js\"\) \}\}\" defer>)", text
        ), name
        assert "\u2014" not in text and "\u2013" not in text, name
    assert not (TEMPLATES / "_f2_standin.html").exists()


def test_the_sheets_use_tokens_only():
    for name in SHEETS:
        text = re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", text), name
        assert "rgb(" not in text and "rgba(" not in text and "hsl(" not in text, name
        assert "url(" not in text and "!important" not in text, name
        # No face of its own: a font is always a token.
        for face in re.findall(r"font(?:-family)?:[^;]*;", text):
            assert '"' not in face and "'" not in face, face
        # A class of these screens carries their prefix; the shared ones are named beside them.
        own = set(re.findall(r"\.((?:plan|works)-[\w-]+)", text))
        assert own, name
        # What moves takes its time from a token.
        for moved in re.findall(r"(?:transition|animation)[\w-]*:[^;}]*", text):
            assert "var(--t-" in moved and not re.search(r"\d m?s\b|\d+m?s\b", moved), moved


def test_nothing_moves_for_a_reader_who_asked_for_no_motion():
    """One rule of base.css stops every transition and animation. It is ``!important`` and the
    sheets of these screens hold no ``!important``, so nothing here outranks it."""
    base = (ASSETS / "base.css").read_text()
    (rule,) = re.findall(r"@media \(prefers-reduced-motion: reduce\) \{\s*([^}]*)\}", base)
    assert rule.startswith("*, *::before, *::after {")
    assert "animation: none !important" in rule and "transition: none !important" in rule
    for name in ("plan-agreed-runs-a", "versions-l", "plan-runs-a", "plan-settings-l"):
        sheets = [link.attrs["href"] for link in parse(draw(name)).all("link", rel="stylesheet")]
        assert any(at.startswith("/assets/product/base.css") for at in sheets), name


def test_nothing_of_the_first_art_direction_is_drawn():
    """No seal, no colour field, no box drawing, no plate under an icon, no big display figure,
    in any template or sheet of these screens."""
    for name in MINE:
        text = re.sub(r"\{#.*?#\}", "", (TEMPLATES / name).read_text(), flags=re.S)
        for gone in ("ui.seal(", "ui.vtag(", "ui.field(", "ui.box(", "ui.small_face(", "ui.beam("):
            assert gone not in text, (name, gone)
        for gone in ("seal-tray", "hero", "disc ", "t-display", "t-figure", "t-poster", "hatched"):
            assert gone not in text, (name, gone)
        assert "data-panel" not in text, f"{name}: a step opens no side panel"
    for name in SHEETS:
        text = re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)
        for gone in ("--display", "--noise", "--dither", "--field-", "--lift-"):
            assert gone not in text, (name, gone)


def test_every_class_of_these_screens_has_a_rule_or_is_a_hook():
    styled: set[str] = set()
    for name in SHEETS:
        styled |= set(re.findall(r"\.((?:plan|works)-[\w-]+)", (ASSETS / name).read_text()))
    used: set[str] = set()
    for name in MINE:
        text = re.sub(r"\{#.*?#\}", "", (TEMPLATES / name).read_text(), flags=re.S)
        used |= set(re.findall(r"\b((?:plan|works)-[a-z][a-z-]*[a-z])\b(?!\.css|\.html)", text))
    used -= {"plan-head", "plan-lines", "plan-line-", "plan-review-", "plan-review"}
    built = {f"plan-line-{k}" for k in ("you", "bad", "quiet")}
    built |= {"plan-review-version", "plan-review-commit"}
    hooks = {  # ids and names that need no rule of their own
        "plan-versions-title", "plan-runs-title", "plan-repository", "plan-removal",
        "plan-why-title", "plan-commit-title", "plan-settings", "plan-run-rows", "plan-set",
        "plan-repo-address", "plan-band", "plan-commit-band", "plan-reviews", "plan-sig-name",
        "plan-why", "plan-commit-next", "plan-line-quiet", "works-code",
        # the reason in the place of the explorer, and the labels: the shared rules draw them
        "plan-problem", "works-labels",
    }  # fmt: skip
    # Names the script that moves these screens looks for.
    script = (ASSETS / "pages/juice-review.js").read_text()
    for name in ("plan-pick", "works-head-text"):
        assert f".{name}" in script, name
        hooks.add(name)
    missing = used - styled - hooks - built
    assert not missing, sorted(missing)


# ---------------------------------------------------------------- the header and the tabs


@pytest.mark.parametrize(
    "name", calm([*of("plan.html"), *of("versions.html"), *of("plan_runs.html")])
)
def test_the_header_is_the_same_on_every_tab(name):
    main, page, shell = drawn(name)
    head: views.PlanHead = page.head
    top = region(main, "plan-head")
    band = top.one("header", cls="plan-band")
    # The plan's name, its question in one line, where it stands.
    assert band.one("h1").text == head.short
    assert band.one(cls="plan-question").text == head.title
    assert band.one(cls="plan-band-status").text == head.status
    assert words(band.one(cls="plan-band-status")) <= 14, head.status
    # The version selector: every version, newest first, the one the Plan tab reads chosen.
    picker = band.one("details", cls="picker")
    assert "data-menu" in picker.attrs and picker.one("summary").attrs["aria-label"]
    assert f"v{head.shown}" in picker.one("summary").text
    assert picker.one("summary").one("code").text == short(head.digest)
    # No drawing stands for a version: its number and its short digest, in mono. The picker
    # holds the sign that it opens and the tick of each choice, and no other picture.
    assert icons(picker) == ["i-chevron-down", *["i-check"] * len(head.choices)]
    assert len(picker.all("svg")) == len(icons(picker))
    choices = picker.all("a", cls="menu-item")
    assert [a.text for a in choices] == [c.text for c in head.choices]
    assert [a.attrs["href"] for a in choices] == [c.href for c in head.choices]
    assert [("aria-current" in a.attrs) for a in choices] == [c.current for c in head.choices]
    assert [c.n for c in head.choices] == sorted((c.n for c in head.choices), reverse=True)
    # Beside it, the state of the version shown: the one pill of the band.
    assert [n.text for n in band.all(cls="pill")] == ([head.pill.text] if head.pill else [])
    # The mark in it says who signed that version, never who signed another one.
    for mark in band.all("svg", cls="sealmark"):
        assert "pill" in mark.parent.classes and short(head.seal.digest) == short(head.digest)
        lab, auditor = (head.seal.signed in (one, "both") for one in ("lab", "auditor"))
        assert signers(mark) == (lab, auditor, lab and auditor)
    for choice in choices:  # choosing a version opens the Plan tab at it
        assert choice.attrs["href"].split("?")[0] == f"/plans/{head.plan_id}"
    # The one action. The band itself never carries the beam.
    assert "beam" not in band.classes
    buttons = [a for a in band.all("a") if "btn" in a.classes]
    if head.action:
        (link,) = buttons
        assert link.text == head.action.text and link.attrs["href"] == head.action.href
        assert "btn-primary" in link.classes  # the one action of the header is the main one
    else:
        assert not buttons and not band.all("button")
    if head.notice:
        assert head.notice in top.one(cls="plan-notice").text
    # The answer of the last action stands right under it, then the tabs.
    assert main.one(id="message") is not None
    tabs = main.one("nav", cls="tabs")
    assert tabs.attrs["aria-label"] == "Plan"
    assert [t.text for t in tabs.all("a")] == [t.text for t in head.tabs]
    assert len([t for t in tabs.all("a") if t.attrs.get("aria-current") == "page"]) == 1
    # A tab never leaves the plan. It is a noun behind its own icon, never an arrow.
    for tab in tabs.all("a"):
        assert tab.attrs["href"].startswith(f"/plans/{head.plan_id}")
        assert icons(tab) == [TAB_ICONS[tab.text]] and len(tab.all("svg")) == 1
    party = shell.org.party
    names = ["Plan", "Reviews", "Runs", *(["Settings"] if party == "lab" else [])]
    assert [t.text for t in tabs.all("a")] == names


def test_the_breadcrumb_ends_on_the_plan_and_the_commit():
    for name in ("plan-newer-a", "versions-l", "plan-runs-a", "plan-settings-l"):
        crumbs = parse(draw(name)).one("nav", cls="crumbs")
        assert [li.text for li in crumbs.all("li")] == ["Plans", "Subscription use"]
        assert [a.attrs["href"] for a in crumbs.all("a")] == ["/plans"]
    crumbs = parse(draw("commit-box-l")).one("nav", cls="crumbs")
    assert [li.text for li in crumbs.all("li")] == ["Plans", "Subscription use", "Commit 52779be"]
    # The plan's crumb opens the tab that lists what was being read: Reviews.
    assert crumbs.all("a")[1].attrs["href"] == "/plans/subscription-use/versions"


def test_the_message_of_the_last_action_stands_under_the_header():
    refused, _, _ = drawn("plan-settings-refused-l")
    assert refused.one(id="message").attrs["role"] == "alert"


# ---------------------------------------------------------------- Plan: the explorer


@pytest.mark.parametrize("name", calm(of("plan.html")))
def test_the_lines_above_the_explorer(name):
    """What is new is one line each, with the way to it: no card, no drawing."""
    main, page, _ = drawn(name)
    place = region(main, "plan-lines")
    assert ("hidden" in place.attrs) == (not page.lines)
    drawn_lines = place.all(cls="plan-line")
    assert [n.attrs["id"] for n in drawn_lines] == [line.key for line in page.lines]
    for node, line in zip(drawn_lines, page.lines, strict=True):
        assert node.one("p").text == line.text
        assert f"plan-line-{line.tone}" in node.classes
        if line.obj:
            link = node.one("a", cls="obj")  # another object: its name, then an arrow
            assert link.text == line.obj.text and link.attrs["href"] == line.obj.href
        assert not node.all("button") and not node.all(cls="btn")
    # Nothing here repeats a review or a run: no result, no card of a version.
    assert not main.all(cls="card-child") and not main.all(cls="figure")


@pytest.mark.parametrize("name", calm(of("plan.html")))
def test_the_explorer_lists_the_plan_in_the_order_of_a_run(name):
    main, page, _ = drawn(name)
    if page.explorer is None:
        assert page.problem in main.one(cls="plan-problem").text
        assert not main.all(cls="explorer")
        return
    x: views.Explorer = page.explorer
    shell = main.one(cls="explorer")
    assert "data-explorer" in shell.attrs
    nav = shell.one("nav", cls="explorer-list")
    assert nav.attrs["aria-label"] == f"Plan at version {x.n}"
    assert [p.text for p in nav.all("p", cls="explorer-group")] == [
        "Data in", "Steps", "Values out", "Files",
    ]  # fmt: skip
    listed = nav.all("a", cls="explorer-item")
    wanted = [item for group in x.groups for item in group.items]
    assert [a.attrs["href"] for a in listed] == [item.href for item in wanted]
    for node, item in zip(listed, wanted, strict=True):
        assert item.text in node.text
        # It is a link to ?item=<key> of this page: it works without a script.
        assert node.attrs["href"].startswith(f"/plans/{page.head.plan_id}?")
        assert f"item={item.key}" in node.attrs["href"]
        assert ("aria-current" in node.attrs) == item.current
        assert "data-panel" not in node.attrs and "chev" not in node.raw
        if item.n:
            assert node.one(cls="explorer-n").text == item.n
        if item.tone == "amber":  # amber is for what leaves the box, and nothing else
            assert item.key.startswith("value-")
    assert [item.current for item in wanted].count(True) == 1
    steps = [item for item in wanted if item.key.startswith("step-")]
    assert [item.n for item in steps] == [str(i) for i in range(1, len(steps) + 1)]
    # No hint that looks like a button, no type or field name on a plate.
    assert "Select a step" not in main.text and not nav.all(cls="chip") and not nav.all("button")
    assert not main.all(cls="panel-body"), "nothing opens over the page"


@pytest.mark.parametrize("name", calm(of("plan.html")))
def test_the_pane_shows_the_selected_item(name):
    main, page, _ = drawn(name)
    if page.explorer is None:
        return
    x: views.Explorer = page.explorer
    p = x.pane
    pane = main.one("section", id="explorer-pane")
    assert "explorer-pane" in pane.classes and pane.attrs["data-item"] == p.key
    assert pane.one("h2").text == p.title
    said = pane.one("header").one("p", cls="t-meta")  # what kind of thing it is, under its name
    assert said.text == p.eyebrow.replace(", python", ", Python")
    # Amber is for a value that leaves the box, and nothing else in the pane has it.
    assert ("works-amber" in said.classes) == p.amber == (p.kind == "value")
    assert len(pane.all(cls="hd")) == (1 if p.amber else 0)
    # The version it is read at: number and short digest, no drawing.
    version = pane.one("header").one(cls="ver")
    assert version.one("b").text == f"v{x.n}" and version.one("code").text == short(x.digest)
    assert not version.all("svg") and not pane.all("svg", cls="sealmark")
    for fact in (*p.facts, *p.labels, *p.examples):
        assert fact.label in pane.text
        for value in fact.values:
            assert value in pane.text
    if p.help:  # explanations are one click away, never a paragraph on the page
        info = pane.one("a", cls="info")
        assert info.attrs["data-help"] == p.help.topic and info.attrs["aria-label"]
        assert info.attrs["href"].startswith("/how-it-works#")
    if p.instructions:
        assert pane.one("blockquote", cls="works-said").text
    for note in p.notes:
        assert note in pane.text
    if p.file:
        viewer = pane.one(cls="works-code")
        assert viewer.one(cls="code-name").text == p.file.path
        rows = [row for hunk in p.file.hunks for row in hunk.lines]
        assert len(viewer.all(cls="ln")) == len(rows)
        assert not viewer.inside("details"), "the code is not folded"
        if p.file.download:
            assert viewer.one("a").attrs["href"] == p.file.download.href
    else:
        assert not pane.all(cls="works-code")
    # Nothing in the pane folds, and nothing in it leads to another page but a download.
    assert not pane.all("details")
    for link in pane.all("a"):
        assert "info" in link.classes or "download" in link.raw.lower(), link.raw[:80]


def test_each_kind_of_item_has_its_pane():
    seen = {}
    for name in calm(of("plan.html")):
        page = SAMPLES[name][2]
        if page.explorer:
            seen[page.explorer.pane.kind] = page.explorer.pane
    assert set(seen) == {"data", "step", "value", "file"}
    assert seen["value"].amber and seen["value"].mono and seen["file"].mono
    main, page, _ = drawn("plan-item-python-a")
    assert main.one(cls="works-code").one(cls="code-name").text == "steps/sessions.py"
    main, page, _ = drawn("plan-item-model-l")  # no file of its own: its part of plan.yaml
    assert main.one(cls="works-code").one(cls="code-name").text == "plan.yaml"
    main, page, _ = drawn("plan-item-built-a")
    assert main.one(cls="works-code").one("a").text == "Download plan.json"


def test_the_plan_page_loads_the_script_that_swaps_the_pane():
    html = draw("plan-agreed-runs-a")
    assert "/assets/product/pages/works.js" in html
    script = (ASSETS / "pages/works.js").read_text()
    for hook in ("explorer-pane", "[data-explorer]", ".explorer-list", "pushState", "popstate"):
        assert hook in script, hook
    assert "scrollTo" not in script and "scrollIntoView" not in script  # the scroll stays


def test_a_chosen_version_is_kept_by_every_item():
    main, page, _ = drawn("plan-version-2-a")
    assert page.head.shown == 2 and page.explorer.n == 2
    for link in main.one("nav", cls="explorer-list").all("a"):
        assert "v=2" in link.attrs["href"]
    main, page, _ = drawn("plan-newer-a")  # the agreed version is the one shown by itself
    for link in main.one("nav", cls="explorer-list").all("a"):
        assert "v=" not in link.attrs["href"]
    line = main.one(id="line-proposed")
    assert line.one("a", cls="obj").attrs["href"] == "/plans/subscription-use/versions/2"


# ---------------------------------------------------------------- Reviews


@pytest.mark.parametrize("name", calm(of("versions.html")))
def test_reviews_lists_every_version_as_a_row(name):
    main, page, shell = drawn(name)
    lab = shell.org.party == "lab"
    table = main.one("table", cls="table-rows")
    assert [th.text for th in table.one("thead").all("th")] == [
        "Version", "Commit", "State", "Signatures", "Built",
    ]  # fmt: skip
    body = region(main, "versions-list")
    rows = body.all("tr")
    assert len(rows) == len(page.rows)
    for node, row in zip(rows, page.rows, strict=True):
        (link,) = node.all("a")  # one row opens one review
        assert "table-link" in link.classes and link.attrs["href"] == row.href
        cells = node.all("td")
        assert row.subject in cells[1].text
        # The state is a word with its tone, and the word alone says it.
        state = cells[2].one(cls="pill")
        assert state.text == row.pill.text and f"pill-{row.pill.tone}" in state.classes
        assert len(state.all("svg")) == 1
        if row.kind == "version":
            assert f"v{row.n}" in link.text and short(row.digest) in link.text
            signed = cells[3].all(cls="plan-sig")
            assert [("is-signed" in s.classes) for s in signed] == [has for _, has in row.signed]
            for mark, (name_, has) in zip(signed, row.signed, strict=True):
                assert name_ in mark.text
                assert mark.text.endswith(" signed" if has else " not signed")
                assert mark.text.endswith(" not signed") != has
            # The mark says the same as the names beside it, here and in the state.
            lab_signed, auditor_signed = (has for _, has in row.signed)
            both = lab_signed and auditor_signed
            assert len(cells[3].all("svg", cls="sealmark")) == 1
            for drawn_mark in node.all("svg", cls="sealmark"):
                assert signers(drawn_mark) == (lab_signed, auditor_signed, both)
        else:
            assert lab, "a commit that gave no version is the lab's alone"
            assert row.title.removeprefix("Commit ") in link.text and not cells[3].all("span")
        assert cells[4].one("time").attrs["datetime"] == row.at
        assert not link.all("svg")  # a version is a number and a digest, not a drawing
    follow = main.all(cls="plan-follow-text")
    assert bool(follow) == lab
    if lab:
        assert page.following in follow[0].text
        assert region(main, "check-line").one("button").text == "Check for new commits"
    assert page.note in main.text


def test_reviews_shows_the_eight_states_of_a_version():
    main, page, _ = drawn("versions-l")
    pills = {row.pill.text for row in page.rows}
    assert pills == {
        "Proposed", "Changes requested", "Agreed", "Replaced", "Not agreed", "Cannot be shown",
        "Did not build", "Could not be read",
    }  # fmt: skip
    assert {row.tone for row in page.rows} == {"you", "now", "amber", "ok", "quiet", "bad"}


def test_reviews_check_answer_stands_on_the_buttons_line():
    main, page, _ = drawn("versions-checked-l")
    line = main.one(id="check-line")
    assert page.check.answer.text in line.text and page.check.text not in line.text
    link = line.one("a", cls="obj")  # the answer ends with the object link
    assert link.text.endswith("Version 2") and link.attrs["href"].endswith("/versions/2")
    assert line.one("button").text == "Check for new commits"
    quiet, page, _ = drawn("versions-no-news-l")
    assert page.check.answer.text in quiet.one(id="check-line").text


# ---------------------------------------------------------------- Runs


@pytest.mark.parametrize("name", calm(of("plan_runs.html")))
def test_runs_lists_each_run_as_a_line_that_opens_it(name):
    """The table is the one every list of runs uses (_runrow.html). This tab gives it the
    plan's runs, says once when all of them are simulated, and says what will appear while
    there is none."""
    main, page, _ = drawn(name)
    listed = region(main, "runs-list")
    rows = listed.all("tr", cls="runs-r")
    assert len(rows) == len(page.runs.rows)
    for node, row in zip(rows, page.runs.rows, strict=True):
        (link,) = node.all("a")  # one row opens one run, and holds nothing else to press
        assert "table-link" in link.classes and link.attrs["href"] == row.obj.href
        assert link.text == row.obj.text and row.period in node.text
        assert not node.all("button") and not node.all("form")
        version = node.one(cls="ver")  # a version is a number and a digest, not a drawing
        assert version.one("b").text == f"v{row.tag[0]}" and not version.all("svg")
        assert version.one("code").text == short(row.tag[1])
        # Amber is for what left the box: the square of a simulated value is hollow and grey.
        assert [("hd-no" in s.classes) for s in node.all(cls="hd")] == [
            row.simulated for _ in node.all(cls="hd")
        ]
        assert len(node.all(cls="hd")) == min(len(row.figures), 3)
    if rows:  # the link of a row covers the whole of it
        parts = (ASSETS / "parts.css").read_text()
        assert re.search(r"\.table-link::after \{[^}]*position: absolute; inset: 0;", parts)
    if page.runs.note:
        assert page.runs.note in listed.one(cls="simnote").text
    if page.runs.rows:
        assert not listed.all(cls="empty")
        # A simulated run says so, on its row or once above the list.
        for node, row in zip(rows, page.runs.rows, strict=True):
            if row.simulated:
                assert "Simulated" in node.text or "Simulated" in (page.runs.note or "")
    else:
        assert page.runs.empty.text in listed.one(cls="empty").text
        assert not listed.all("a")  # "New run" is the header's


def test_runs_empty_states_say_what_will_appear():
    agreed, page, _ = drawn("plan-runs-empty-a")
    assert "A run reads one month of data and gives one result." in agreed.text
    head = agreed.one(id="plan-head").one("a", cls="btn")
    assert head.text == "New run" and "btn-primary" in head.classes
    unsigned, _, _ = drawn("plan-runs-unsigned-l")
    assert "A run starts once both organisations have signed a version." in unsigned.text
    assert not [a for a in unsigned.one(id="plan-head").all("a") if "btn" in a.classes]


# ---------------------------------------------------------------- Settings (lab)


@pytest.mark.parametrize("name", calm(of("plan_settings.html")))
def test_settings_sections(name):
    main, page, shell = drawn(name)
    assert shell.org.party == "lab"
    # The repository and the removal, and nothing about data: a run chooses what it reads.
    assert [h.text for h in main.all("h2") if not h.inside("dialog")] == ["Repository", "Removal"]
    assert not main.all("input", type="radio") and "data source" not in main.text.lower()
    assert [f.attrs["action"] for f in main.all("form")] == [
        f"/plans/{page.head.plan_id}/{end}"
        for end in ("check", *(["remove"] if page.remove else []))
    ]
    repo = main.one(id="plan-repository")
    assert [d.text for d in repo.all("dt")] == ["Address", "Branch", "Folder"]
    assert [d.text for d in repo.all("dd")] == [page.repository, page.branch, page.folder]
    assert not repo.all("a")  # an address outside this server is never a link
    check = region(main, "check-line")
    assert check.inside("section") and check.one("button").text == "Check for new commits"
    said = page.check.answer.text if page.check.answer else page.check.text
    assert said in check.text
    removal = main.one(id="plan-removal")
    if page.remove:
        opener = removal.one("a", cls="btn-danger")
        assert opener.text == "Remove plan" and opener.attrs["data-dialog"] == "remove"
        assert opener.attrs["href"] == "/plans/subscription-use/settings?dialog=remove"
        dialog = main.one("dialog", id="remove")
        assert ("open" in dialog.attrs) == page.remove.open
        assert page.remove.title in dialog.text and page.remove.text in dialog.text
        gone = dialog.one("form")
        assert gone.attrs["action"] == "/plans/subscription-use/remove"
        assert gone.one("button").text == "Remove plan"
        cancel = [a for a in dialog.all("a") if a.text == "Cancel"]
        assert len(cancel) == 1 and "data-close" in cancel[0].attrs
        assert cancel[0].attrs["href"] == "/plans/subscription-use/settings"
    else:
        assert page.kept in removal.text
        assert not removal.all("a") and not removal.all("button") and not main.all("dialog")


# ---------------------------------------------------------------- a commit that did not build


@pytest.mark.parametrize("name", calm(of("commit.html")))
def test_commit_page(name):
    main, page, shell = drawn(name)
    assert shell.org.party == "lab"
    band = main.one("header", cls="band")
    assert band.one("h1").text == page.title
    # The commit's subject in quotes, for it is the lab's words, then where it stands.
    quoted = [f"\u201c{page.subject}\u201d"] if page.subject else []
    assert [line.text for line in band.all(cls="band-lead")] == [*quoted, page.status]
    assert not main.all("nav", cls="tabs")  # no tabs, and no main action: the act is a push
    assert not main.all(cls="btn-primary") and not main.all(cls="beam")
    facts = band.one("dl", cls="band-facts")
    assert page.found in facts.text
    if page.still:
        assert page.still in facts.text
        link = facts.one("a", cls="obj")
        assert link.text.endswith(page.still_obj.text)
        assert link.attrs["href"] == page.still_obj.href
    else:
        assert not facts.all("a", cls="obj")
    # The first view says the title and the first reason with its line.
    why = main.one("section", aria_labelledby="plan-why-title")
    assert why.one("h2").text == "Why" and page.why in why.text
    reasons = why.all("li", cls="reason")
    assert len(reasons) == len(page.reasons)
    for node, reason in zip(reasons, page.reasons, strict=True):
        assert node.one("h3").text == reason.message and reason.place in node.text
        if reason.rule:
            assert reason.rule in node.text
        if reason.code:
            assert node.one(cls="reason-head").one("code", cls="t-3").text == reason.code
        marked = node.all(cls="is-marked")
        assert len(marked) == (1 if reason.excerpt else 0)  # one line marked
    if page.stages_note:
        assert page.stages_note in why.text
    # The one command is on the page, with a copy button: one line is not folded away.
    assert not main.all("details", id="check-folder")
    after = main.one("section", aria_labelledby="plan-commit-title")
    assert after.one("h2").text == "Check a folder before you push"
    assert after.one(id="check-command").text == page.command
    assert after.one("button", cls="btn-icon").attrs["data-copy"] == "check-command"
    check = region(main, "check-line")
    assert check.one("button").text == "Check for new commits"
    # Order: why it failed comes before how to check a folder.
    order = [n for n in main.walk() if n.attrs.get("id") in ("plan-why-title", "plan-commit-title")]
    assert [n.attrs["id"] for n in order] == ["plan-why-title", "plan-commit-title"]


def test_reasons_draw_on_connect_too():
    """Connect draws the same partial. Its classes carry the name of no screen, and the sheet
    that holds them is linked by both pages."""
    text = (TEMPLATES / "_reasons.html").read_text()
    text = re.sub(r"\{#.*?#\}", "", text, flags=re.S)
    assert not re.search(r"\b(plan|works)-", text)
    own = set(re.findall(r"\breason[\w-]*(?=[ \"])", " ".join(re.findall(r'class="[^"]*"', text))))
    sheet = (ASSETS / "pages/plan.css").read_text()
    assert {"reason", "reason-head", "reason-name", "reason-place", "reason-rule"} <= own
    assert not [name for name in own - {"reasons"} if f".{name} {{" not in sheet]
    for page in ("commit.html", "connect.html"):
        assert 'asset("pages/plan.css")' in (TEMPLATES / page).read_text(), page
