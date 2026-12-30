"""The review's screens: the header of a version's review, its tabs Changes and Discussion, the
request for changes, and the dialogs that sign, finish and discard a review.

Each sample of ``samples/f3.py`` is drawn by ``version.html`` and read as a page. The tests
hold the movement rules (a tab stays in the review, a change is one line that ends at its
place in the files under it, one link leads out: to the plan at this version), what the page
draws of each field of its view, the regions a script swaps in place, the hooks the two scripts
read, and what must never happen: a stranger's text read as markup, a second main action, a
pending comment or a review's buttons on the lab's page, a refused form that loses its text, a
part of the Plan tab drawn again in a review."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from pages_html import Node, parse, rules
from samples import HOSTILE, MESSAGES, PART, SAMPLES

from server.config import UI_ROOT
from server.product import render, views

HERE = Path(__file__).resolve().parent
ASSETS = UI_ROOT / "assets" / "product"
TEMPLATES = render.TEMPLATES
F3 = sorted(name for name, part in PART.items() if part == "f3")
CALM = [name for name in F3 if not name.endswith("-hostile")]
MINE = (
    "version.html",
    "_summary.html",
    "_code.html",
    "_discussion.html",
    "_request.html",
    "_threads.html",
    "_sign.html",
    "_finish.html",
)
SCRIPTS = ("pages/version.js", "pages/sign.js")
SHEET = "pages/version.css"


def page_of(name: str) -> views.VersionPage:
    return SAMPLES[name][2]


def on(tab: str) -> list[str]:
    return [name for name in CALM if page_of(name).tab == tab]


def lab(name: str) -> bool:
    return SAMPLES[name][1].org.party == "lab"


def draw(name: str, theme: str = "dark") -> str:
    template, shell, page = SAMPLES[name]
    assert template == "version.html" and shell is not None
    return render.draw(
        render.environment(), template, replace(shell, theme=theme), page, MESSAGES.get(name), theme
    )


def main(name: str) -> Node:
    return parse(draw(name)).one("main")


def words(text: str) -> int:
    return len(text.split())


def inside_dialog(node: Node) -> bool:
    return node.inside("dialog")


def hidden(node: Node) -> bool:
    """It, or a part of the page around it, is not shown."""
    at = node
    while at is not None:
        if "hidden" in at.attrs:
            return True
        at = at.parent
    return False


def main_buttons(node: Node) -> list[Node]:
    """The filled buttons a reader sees in it."""
    return [button for button in node.all(cls="btn-primary") if not hidden(button)]


# The seal: the lab's half, the auditor's half, and the square both make together.
SEALS = {
    "none": ["off", "off", "off"],
    "lab": ["on", "off", "off"],
    "auditor": ["off", "on", "off"],
    "both": ["on", "on", "on"],
}


def seal_of(node: Node) -> list[str | None]:
    return [path.attrs["class"] for path in node.one("svg", cls="sealmark").all("path")]


def summary_of(details: Node) -> Node:
    """The line of a disclosure itself, not of one folded inside it."""
    found = [c for c in details.children if isinstance(c, Node) and c.tag == "summary"]
    assert len(found) == 1, details.attrs
    return found[0]


def source(name: str) -> str:
    """A template without its comments."""
    return re.sub(r"\{#.*?#\}", "", (TEMPLATES / name).read_text(), flags=re.S)


# ---------------------------------------------------------------- the samples


def test_every_state_of_the_contract_has_a_sample():
    """Each state of a version, for the lab (-l) or the auditor (-a), can be looked at."""
    promised = """version-first-l version-first-a version-lab-signed-l version-lab-signed-a
        version-auditor-signed-l version-auditor-signed-a version-reviewing-a version-changes-l
        version-changes-a version-withdrawn-a version-agreed-new-l version-agreed-a
        version-was-agreed-l version-replaced-a version-replaced-open-l
        version-replaced-reviewing-a version-ended-l version-damaged-a version-no-root-l
        version-answers-a version-same-values-a version-only-code-a version-sign-l
        version-sign-second-l version-finish-a version-finish-off-a version-finish-refused-a
        version-finish-sign-a version-discard-a code-changed-l code-changed-a code-reviewing-a
        code-all-a code-first-l code-read-only-a code-refused-l discussion-l discussion-a
        discussion-earlier-l discussion-moved-a discussion-empty-l discussion-closed-a
        version-hostile code-hostile discussion-hostile""".split()
    added = """version-failed-commit-l version-answered-l version-no-root-a
        version-finish-no-root-a version-stale-signature-a
        discussion-refused-l discussion-reviewing-a code-first-reviewing-a""".split()
    assert set(promised) | set(added) <= set(F3)
    assert {SAMPLES[name][0] for name in F3} == {"version.html"}
    assert {lab(name) for name in CALM} == {True, False}
    assert {page_of(name).tab for name in CALM} == {"changes", "discussion"}


@pytest.mark.parametrize(
    "name",
    F3,
)
@pytest.mark.parametrize("theme", ["dark", "light", "system"])
def test_a_sample_draws_and_keeps_the_rules(name, theme):
    html = draw(name, theme)
    page = parse(html)
    assert rules(page) == []
    assert page.one("html").attrs["data-theme"] == theme
    assert "data:" not in re.sub(r"\bdata-[\w-]+", "", html).replace("metadata:", "")
    # Every address a page asks for is on this server.
    for node in page.walk():
        for attribute in ("src", "href", "action", "formaction"):
            at = node.attrs.get(attribute)
            if at and node.tag in ("script", "link", "img", "use", "form", "button", "source"):
                assert at.startswith(("/", "#", "?")) and not at.startswith("//"), at
    # A picture is named or hidden, a control has a name, a field has a label.
    for svg in page.all("svg"):
        assert svg.attrs.get("aria-hidden") == "true" or svg.attrs.get("aria-label"), svg.raw[:90]
    for control in [*page.all("button"), *page.all("a"), *page.all("summary")]:
        assert control.text.strip() or control.attrs.get("aria-label"), control.raw[:120]
    labelled = {label.attrs.get("for") for label in page.all("label")}
    for field in [*page.all("input"), *page.all("textarea"), *page.all("select")]:
        if field.attrs.get("type") == "hidden":
            continue
        named = field.attrs.get("aria-label") or field.inside("label")
        assert named or field.attrs.get("id") in labelled, field.raw[:120]
    # Nothing opens a new window.
    assert not [a for a in page.all("a") if a.attrs.get("target")]


@pytest.mark.parametrize("name", ["version-hostile", "code-hostile", "discussion-hostile"])
def test_markup_a_stranger_wrote_stays_text(name):
    html = draw(name)
    page = parse(html)
    assert "<script>alert" not in html and 'onclick="x"' not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert not [node for node in page.all("script") if not node.attrs.get("src")]
    content = page.one("main")
    assert HOSTILE in content.text
    # The page's own <b> are the two figures of "Was" and "Now": none came from the text.
    assert not content.has("onclick") and not content.all("script")
    assert all(set(b.attrs) <= {"class"} for b in content.all("b"))
    # A text is never turned into a link: every address is one the server wrote.
    for a in content.all("a"):
        assert a.attrs.get("href", "").startswith(("/", "?", "#")), a.raw[:120]
    # The signing step's data attributes hold the text as a value, not as markup.
    for box in content.has("data-sign-box"):
        assert box.attrs["data-member"] == HOSTILE and box.attrs["data-org"] == HOSTILE


def test_no_partial_is_included_as_if_it_could_be_missing():
    for name in MINE:
        assert "ignore missing" not in source(name), name


# ---------------------------------------------------------------- the header, on both tabs


@pytest.mark.parametrize("name", CALM)
def test_the_header_says_the_same_thing_on_every_tab(name):
    """One block: "Version 2", the pill, the lab's subject, the status line; then a strip with
    the digest, the signatures behind their seal and the one link out. One h1. The message
    stands under it, then the notices, the request for changes and the tabs, in that order."""
    html = draw(name)
    page = parse(html)
    content = page.one("main")
    head = page_of(name).head
    top = content.one(id="version-head")
    assert top.attrs["data-seen"] == head.seen and "data-live" in top.attrs
    band = top.one("header", cls="band")
    assert content.one("h1").text == head.title and content.one("h1").inside("header")
    assert band.one(cls="band-title").one(cls="pill").text == head.pill.text
    assert band.one(cls="ver-band-status").text == head.status
    assert band.one(cls="ver-head-signs").text == head.signatures
    assert band.one(cls="band-lead").text == head.subject
    # No drawing stands for the version: its number and its short digest, in mono.
    assert not top.all("svg", cls="seal-svg") and not top.all(cls="seal-tray")
    facts = band.one(cls="band-facts")
    assert [dt.text for dt in facts.all("dt")] == ["Digest", "Signatures"]
    digest, signatures = facts.all("dl")
    assert digest.one(cls="ver").one("code").text == head.digest.removeprefix("sha256:")[:8]
    assert digest.one(cls="ver").one("b").text == f"v{head.n}"
    # The seal beside the signatures says who has signed, half by half, and nothing more.
    assert seal_of(signatures.one("dd", cls="ver-head-signs")) == SEALS[head.seal.signed]
    # The one link out of a review: the plan at this version.
    out = [a for a in band.all("a") if "go" in a.classes]
    if head.browse:
        assert [a.text for a in out] == [f"Browse the plan at version {head.n}"]
        assert out[0].attrs["href"] == head.browse.href
        assert out[0].attrs["href"].split("?")[0] == f"/plans/{head.plan_id}"
    else:
        assert not out
    down = [a for a in band.all("a") if "Download" in a.text]
    assert [a.text for a in down] == ([head.own_signature.text] if head.own_signature else [])
    # The breadcrumb: Plans / Subscription use / Version N, the last one not a link.
    crumbs = page.one(cls="crumbs").all("li")
    assert [c.text for c in crumbs] == ["Plans", "Subscription use", head.title]
    assert crumbs[0].all("a") and crumbs[1].all("a") and not crumbs[2].all("a")
    assert crumbs[1].one("a").attrs["href"].endswith("/versions")
    # The order of the frame.
    order = [
        node.attrs.get("id")
        for node in content.children
        if isinstance(node, Node) and node.attrs.get("id")
    ]
    frame = ["version-head", "message", "version-notices", "request-block", "version-tabs"]
    assert order[:5] == frame
    for region in ("version-notices", "request-block", "version-tabs"):
        assert "data-live" in content.one(id=region).attrs
    assert ("hidden" in content.one(id="request-block").attrs) is (head.request is None)
    assert ("hidden" in content.one(id="version-notices").attrs) is (not head.notices)


@pytest.mark.parametrize("name", CALM)
def test_one_main_action(name):
    """The filled button says what to do next: a page has one at most, whatever the tab. In a
    review the bar holds it, and the header repeats the act as a plain button. One form has a
    filled button of its own beside it, as in the review of a pull request: "Add a comment" at
    the foot of Discussion, whose button sends what was written there and nothing else."""
    content = main(name)
    action = page_of(name).head.action
    shown = [button for button in main_buttons(content) if not inside_dialog(button)]
    form = content.all("form", id="add-comment")
    writes = [button for button in shown if form and button in form[0].all(cls="btn-primary")]
    assert len(writes) <= 1 and (not writes or page_of(name).discussion is not None)
    filled = [button.text for button in shown if button not in writes]
    assert len(filled) <= 1, filled
    if action is not None and action.look == "main":
        assert filled == [action.text]
    # A dialog stands over the page and has its own: one for the step it shows.
    for dialog in content.all("dialog"):
        assert len(main_buttons(dialog)) == (0 if dialog.attrs["id"] == "discard" else 1)


@pytest.mark.parametrize("name", CALM)
def test_the_blue_edge_is_on_the_one_block_that_waits_for_the_reader(name):
    """The header, when the reader is to act and the act is in it; in review mode the bar that
    follows the reader, not both; else nothing. A dialog has no edge of its own."""
    content = main(name)
    page = page_of(name)
    lit = content.all(cls="beam")
    if page.code is not None and page.code.bar is not None:
        assert lit == [content.one(id="review-bar")]
    elif page.head.yours and page.head.action is not None:
        assert lit == [content.one(id="version-head").one("header", cls="band")]
    else:
        assert lit == []


@pytest.mark.parametrize("name", CALM)
def test_tabs_move_sideways_and_never_leave_the_version(name):
    """Two nouns, each with its address under the version, one current."""
    content = main(name)
    head = page_of(name).head
    tabs = content.one(id="version-tabs").all("a", cls="tab")
    assert [t.attrs["href"] for t in tabs] == [t.href for t in head.tabs]
    assert [t.text.split(",")[0] for t in tabs] == ["Changes", "Discussion"]
    assert len([t for t in tabs if t.attrs.get("aria-current") == "page"]) == 1
    base = f"/plans/{head.plan_id}/versions/{head.n}"
    assert [t.attrs["href"].split("?")[0] for t in tabs] == [base, f"{base}/discussion"]
    # Each has its own icon, before its word. None has the arrow of a link that leaves.
    for tab, icon in zip(tabs, ("#i-changes", "#i-comment"), strict=True):
        assert [use.attrs["href"] for use in tab.all("use")] == [icon]
        assert isinstance(tab.children[0], Node) and tab.children[0].tag == "svg"


# The kinds of link a version's page may hold. Anything else would be a sentence fragment that
# silently changes page.
LINKS = {
    "tab": "sideways",
    "obj": "an object link",
    "go": "a link out: the plan at this version, a notice's way",
    "info": "help, behind the information icon",
    "ver-at": "the place of a change, in the files under it",
    "menu-item": "a picker",
    "seg-item": "a filter",
    "btn": "an action",
    "btn-icon": "close",
}


@pytest.mark.parametrize("name", CALM)
def test_every_link_is_one_of_the_kinds_of_movement(name):
    content = main(name)
    for a in content.all("a"):
        assert set(a.classes) & set(LINKS), a.raw[:160]
    # An object link names its object and ends with an arrow; it never stands in a sentence.
    for a in content.all("a", cls="obj"):
        assert a.one(cls="obj-name").text and a.all("svg")
        assert a.parent.tag != "p" or a.parent.text == a.text
    # A link out says where it leads.
    for a in content.all("a", cls="go"):
        assert a.text.startswith(("Open ", "Browse ", "Show ")), a.text
    # The place of a change is on this page: the files are under the list.
    base = f"/plans/{page_of(name).head.plan_id}/versions/{page_of(name).head.n}"
    for a in content.all("a", cls="ver-at"):
        assert a.attrs["href"].split("?")[0].split("#")[0] == base and "#file-" in a.attrs["href"]
    # A title and a pill never navigate.
    for a in content.all("a"):
        assert not a.all("h1") and not a.all("h2") and not a.all(cls="pill")


@pytest.mark.parametrize("name", CALM)
def test_notices_end_with_an_object_link_or_one_link_out(name):
    content = main(name)
    head = page_of(name).head
    drawn = content.one(id="version-notices").all(cls="notice")
    assert [n.attrs["id"] for n in drawn] == [n.key for n in head.notices]
    for node, notice in zip(drawn, head.notices, strict=True):
        assert node.one("p", cls="notice-main").text == notice.text
        assert not node.one("p", cls="notice-main").all("a")
        end = node.one(cls="ver-notice-end")
        assert [a.text for a in end.all("a", cls="obj")] == (
            [notice.obj.text] if notice.obj else []
        )
        assert [a.text for a in end.all("a", cls="go")] == ([notice.out.text] if notice.out else [])
        acts = [b.text for b in end.all("button")] + [a.text for a in end.all("a", cls="btn")]
        assert acts == [a.text for a in notice.actions]
        # What can be done comes first; what leads away is last.
        ways = [link.text for link in (notice.out, notice.obj) if link]
        assert [c.text for c in end.children if isinstance(c, Node)] == acts + ways


def test_the_message_is_said_once_under_the_header():
    """After a signature the page says it once: in the one message, with role status."""
    for name in ("version-lab-signed-l", "version-agreed-new-l", "version-changes-a"):
        html = draw(name)
        said = MESSAGES[name].text
        assert html.count(said) == 1
        message = parse(html).one(id="message")
        assert message.attrs["role"] == "status" and said in message.text
    # A message that ends with an object link (a check that built a version).
    message = main("version-answered-l").one(id="message")
    assert message.one("a", cls="obj").text == "Version 3"
    # Without one the place is there and empty: flow.js and sign.js write into it.
    empty = main("version-first-l").one(id="message")
    assert empty.text == "" and empty.attrs["tabindex"] == "-1"


# ---------------------------------------------------------------- the request for changes


def test_the_request_is_a_block_of_its_own_above_the_tabs_on_every_tab():
    for name in ("version-changes-l", "version-changes-a", "discussion-l", "discussion-a"):
        content = main(name)
        request = page_of(name).head.request
        block = content.one(id="request-block").one("section", cls="ver-request")
        assert block.one("h2").text == request.title == "Changes requested"
        assert block.one("header").one("p").text.startswith(f"{request.who}, ")
        assert block.one("header").one("time").attrs["datetime"] == request.at
        assert (
            block.one("blockquote").text
            == "Count the share over labelled sessions, and say so in the meaning."
        )
        assert block.one(cls="ver-request-open").text == request.comments
        assert block.one(cls="ver-request-todo").text == request.todo
        # It is not an entry of the discussion and not inside the tab.
        assert not block.inside("article") and not [e for e in block.all(cls="entry")]
        posts = {f.attrs["action"].rsplit("/", 1)[-1]: f for f in block.all("form")}
        if lab(name):
            # The lab reads what to do, looks for the commit that answers, opens the comments.
            assert (
                set(posts) == {"check"}
                and posts["check"].one("button").text == "Check for new commits"
            )
            # The link to the comments is not drawn on the tab it leads to.
            ways = [] if page_of(name).tab == "discussion" else [request.out.text]
            assert [a.text for a in block.all("a", cls="go")] == ways
            assert "Withdraw" not in block.text and "Copy link" not in block.text
        else:
            assert (
                set(posts) == {"withdraw"}
                and posts["withdraw"].one("button").text == "Withdraw request"
            )
            assert "data-flow" in posts["withdraw"].attrs
            assert block.one("button", cls="btn", type="button").text.startswith("Copy link")
            assert "Check for new commits" not in block.text and not block.all("a", cls="go")


def test_a_request_that_ended_folds_to_one_line_that_opens_in_place():
    for name, ended in (
        ("version-withdrawn-a", "Withdrawn by bob on 29 Dec 2026."),
        ("version-answered-l", "Answered by version 3."),
    ):
        place = main(name).one(id="request-block")
        assert not place.all("section", cls="ver-request")
        folded = place.one("details")
        assert "open" not in folded.attrs
        assert summary_of(folded).text == f"Changes requested {ended}"
        assert folded.one("blockquote").text.startswith("Count the share over labelled sessions")
        assert not folded.all("form") and not folded.all("button")
    assert (
        main("version-answered-l").one(id="request-block").one("a", cls="obj").text == "Version 3"
    )


# ---------------------------------------------------------------- Changes: what changes


@pytest.mark.parametrize("name", on("changes"))
def test_changes_says_what_changes_then_shows_the_files(name):
    content = main(name)
    page = page_of(name)
    s, code = page.summary, page.code
    titles = [h.text for h in content.all("h2") if not inside_dialog(h)]
    titles = [t for t in titles if t != "Changes requested"]
    assert titles == ["What it does" if s.first else "What changes", "Files"]
    # Nothing of the Plan tab or of a tutorial is drawn again in a review.
    for gone in ("How it works", "Checks", "Not in this page", "Signatures", "commit message"):
        assert gone not in [h.text for h in content.all("h2")], gone
    assert not content.all(cls="works") and not content.all(cls="explorer")
    assert not content.all("details", id="commit-message") and not content.all(cls="ver-not")
    what = content.one("section", cls="ver-what")
    lead, bits = what.one(cls="ver-what-say").all("p")
    assert lead.text == s.lead and "ver-what-bits" in bits.classes
    assert bits.one("span").text == s.bits
    assert bits.one("a", cls="info").attrs["data-help"] == s.bits_help.topic
    top = what.one("header", cls="card-head")
    assert top.one("h2") and top.one("a", cls="info").attrs["data-help"] == "review"
    if s.bases:
        compared = what.one(cls="ver-compared")
        assert s.compared in compared.text
        items = compared.one("details", cls="picker").all("a", cls="menu-item")
        assert [a.attrs["href"] for a in items] == [b.href for b in code.bases]
    else:
        assert not what.all(cls="ver-compared")
    # One line a change. Nothing folds: the lines of code are in the files under the list.
    assert not [d for d in what.all("details") if "picker" not in d.classes]
    lines = what.all("li", cls="ver-change")
    assert len(lines) == len(s.values) + len(s.claims)
    for node, x in zip(lines, s.values, strict=False):
        assert "ver-change-out" in node.classes and node.all(cls="hd")  # amber: it leaves the box
        assert node.one("code", cls="ver-change-name").text == x.name
        assert node.one(cls="ver-change-type").text == x.type
        if x.has_meaning:
            assert x.meaning in node.text
        if x.was:
            assert x.was in node.one(cls="ver-change-was").text
        assert [t.text for t in node.all(cls="tag")] == ([x.chip.capitalize()] if x.chip else [])
        if x.out:
            assert node.one("a", cls="ver-at").attrs["href"] == x.out.href
    for node, c in zip(lines[len(s.values) :], s.claims, strict=True):
        assert "ver-change-out" not in node.classes
        assert not node.all(cls="hd") and not node.all(cls="tag-amber")
        assert node.one(cls="ver-change-text").text == c.title
        assert [t.text for t in node.all(cls="tag")] == ([c.chip] if c.chip else [])
        if c.out:
            assert node.one("a", cls="ver-at").attrs["href"] == c.out.href
    assert [p.text for p in what.all(cls="ver-what-same")] == ([s.unchanged] if s.unchanged else [])
    # Then the files, at the whole width: after the list, never beside it.
    marks = ("what-title", "files-title")
    order = [n.attrs.get("id") for n in content.walk() if n.attrs.get("id") in marks]
    assert order == list(marks)


def test_a_first_version_lists_what_it_does_and_shows_its_files_as_added():
    content = main("version-first-l")
    page = page_of("version-first-l")
    assert page.summary.first and not content.all(cls="ver-compared")
    assert len(content.all("li", cls="ver-change")) == 3 + 7  # its values, then its seven facts
    assert not content.one("section", cls="ver-what").all(cls="tag")  # new against nothing
    files = content.all("details", cls="file")
    sources = [f for f, view in zip(files, page.code.files, strict=True) if view.kind == "source"]
    assert len(sources) == 3
    for node in sources:
        assert "open" in node.attrs and node.all(cls="diff")
        rows = node.all(cls="ln")
        assert rows and all("ln-add" in row.classes for row in rows)
    changed = main("version-lab-signed-a")
    claim = changed.one("li", id="claim-cutoff-work-related")
    assert claim.one(cls="tag").text == "Changed" and "Was 0.7" in claim.text


def test_a_version_that_cannot_be_shown_draws_no_changes():
    content = main("version-damaged-a")
    assert not content.all("section", cls="ver-what") and not content.all(cls="ver-files")
    assert content.all(cls="ver-talk") and not content.all("form")


def test_the_first_view_of_a_review_is_short():
    """At most 125 words before any scroll or click, in a window of 1440 by 900 px: the header,
    the notices, the tabs and what changes; or the header and the request for changes."""
    for name in on("changes"):
        content = main(name)
        head = page_of(name).head
        if head.finish and head.finish.open:
            continue
        parts = [content.one(id="version-head"), content.one(id="version-tabs")]
        if head.request is not None and head.request.open:
            parts.append(content.one(id="request-block"))
        else:
            what = content.one("section", cls="ver-what")
            parts += [content.one(id="version-notices")]
            under = page_of(name).summary.first or len(head.notices) > 1  # the list is lower
            parts += [what.one(cls="ver-what-say").all("p")[0]] if under else [what]
        seen = sum(words(visible(part)) for part in parts)
        assert seen <= 125, (name, seen)
        assert words(head.status) <= 14, head.status


def visible(node: Node) -> str:
    """The text a reader sees without a click: nothing of a closed <details> but its summary,
    nothing of <noscript>, <template> or a closed menu."""
    out = []
    for child in node.children:
        if isinstance(child, str):
            out.append(child)
        elif child.tag in ("noscript", "template", "svg", "pre") or "hidden" in child.attrs:
            continue
        elif child.tag == "details" and "open" not in child.attrs:
            out += [
                visible(s) for s in child.children if isinstance(s, Node) and s.tag == "summary"
            ]
        else:
            out.append(visible(child))
    return " ".join(out)


# ---------------------------------------------------------------- Changes: the files


@pytest.mark.parametrize("name", on("changes"))
def test_changes_lists_the_files_and_comments_on_lines(name):
    content = main(name)
    code = page_of(name).code
    # One line: what the files are, then how to comment while the version takes comments.
    hints = [code.hint, "Drag, or hold Shift, to take several lines."] if code.hint else []
    assert [h.text for h in content.all(cls="ver-hint")] == hints
    assert content.one("p", cls="ver-code-lead").text == " ".join([code.lead, *hints])
    files = content.all("details", cls="file")
    assert [f.attrs["id"] for f in files] == [f.anchor for f in code.files]
    assert [("open" in f.attrs) for f in files] == [f.open for f in code.files]
    for node, file in zip(files, code.files, strict=True):
        bar = summary_of(node)
        assert (
            bar.one(cls="code-name").text == file.path
            and bar.one(cls="code-note").text == file.note
        )
        assert bar.one("button", cls="btn-icon").attrs["data-copy"] == f"{file.anchor}-text"
        assert [a.text for a in bar.all("a")] == (["Download plan.json"] if file.download else [])
    # The two-way filter and the picker are controls of this page: links to this tab.
    shown = [a.text for a in content.all("a", cls="seg-item")]
    assert shown == [c.text for c in code.filter]
    base = f"/plans/{page_of(name).head.plan_id}/versions/{page_of(name).head.n}"
    for a in [
        *content.all("a", cls="seg-item"),
        *[a for a in content.all("a", cls="menu-item") if not inside_dialog(a)],
    ]:
        assert a.attrs["href"].split("?")[0] == base
    # A line number is a button only while the version takes comments.
    buttons = content.all("button", cls="ln-btn")
    template = content.all("template", id="line-form")
    plain = content.all("form", cls="ver-plain-form")
    if code.form is None:
        assert not buttons and not template and not plain
        assert not content.all("form", cls="ver-reply") and not content.all("textarea")
    else:
        assert buttons and all(b.attrs["data-action"] == code.form.action for b in buttons)
        assert all(b.attrs["aria-label"].startswith("Comment on line ") for b in buttons)
        form = template[0].one("form")
        assert form.attrs["action"] == code.form.action and "data-flow" in form.attrs
        # "first" is where a range of lines begins. The script fills the three.
        sent = {i.attrs["name"]: i.attrs["value"] for i in form.all("input")}
        assert sent == {"file": "", "line": "", "first": ""}
        assert form.one("textarea").attrs["name"] == "body" and form.one("textarea").text == ""
        assert form.one("button", type="submit").text == code.form.button
        assert form.one("a", cls="btn").text == "Cancel"
        # Without a script each source file ends with a plain form: line number, the first line
        # of a range, comment, button.
        sources = [f for f in code.files if f.kind == "source"]
        assert len(plain) == len(sources) and all(f.inside("noscript") for f in plain)
        for form, file in zip(plain, sources, strict=True):
            assert form.attrs["action"] == code.form.action and form.attrs["method"] == "post"
            assert form.one("input", type="hidden").attrs["value"] == file.path
            line, first = form.all("input", type="number")
            assert line.attrs["name"] == "line" and "required" in line.attrs
            assert first.attrs["name"] == "first" and "required" not in first.attrs
            assert form.one("textarea").attrs["name"] == "body"
            assert form.one("button").text == code.form.button


def test_review_mode_is_a_bar_that_stays_and_comments_that_stay_pending():
    content = main("code-reviewing-a")
    bar = content.one(id="review-bar")
    assert bar.one(cls="ver-bar-text").text == "Reviewing version 2. 2 pending comments."
    opens = {a.text: a.attrs["data-dialog"] for a in bar.all("a")}
    assert opens == {"Discard review": "discard", "Finish review": "finish"}
    assert content.one("dialog", id="finish") and content.one("dialog", id="discard")
    sheet = (ASSETS / SHEET).read_text()
    assert re.search(r"\.ver-bar \{[^}]*position: sticky", sheet)
    pending = content.all(cls="thread-pending")
    assert [p.attrs["id"] for p in pending] == ["c1", "c2"]
    for node in pending:
        assert node.one(cls="pill").text == "Pending" and "Only you see this." in node.text
        edit = node.one("details", cls="ver-edit")
        assert summary_of(edit).text == "Edit" and "open" not in edit.attrs
        field = edit.one("textarea")
        assert (
            field.attrs["name"] == "body" and field.text and "data-flow" in edit.one("form").attrs
        )
        delete = [f for f in node.all("form") if f.attrs["action"].endswith("/delete")]
        assert len(delete) == 1 and delete[0].one("button").text == "Delete"
        assert node.inside("div") and not node.all("a")
    # Its button under a line keeps a new comment pending.
    assert (
        content.one("template", id="line-form").one("button", type="submit").text == "Add to review"
    )
    # Out of review mode there is no bar, and the button under a line starts a review.
    other = main("code-changed-a")
    assert not other.all(id="review-bar") and not other.all(cls="thread-pending")
    assert other.one("template", id="line-form").one("button", type="submit").text == "Start review"


def test_a_thread_under_a_line_is_read_answered_and_resolved_in_place():
    content = main("code-changed-a")
    thread = content.one(id="t1")
    assert thread.parent.attrs["class"] == "under"
    assert [c.one("strong").text for c in thread.all(cls="comment")] == ["bob", "alice"]
    reply = thread.one("form", cls="ver-reply")
    assert reply.attrs["action"].endswith("/threads/t1/replies") and "data-flow" in reply.attrs
    assert reply.one("textarea").attrs["name"] == "body" and reply.one("button").text == "Reply"
    resolve = [f for f in thread.all("form") if f.attrs["action"].endswith("/resolve")]
    assert len(resolve) == 1 and resolve[0].one("button").text == "Resolve"
    assert not thread.all("a")  # in Changes itself there is no "Open in Changes"
    # Read-only: the comments stay, the forms go.
    closed = main("code-read-only-a").one(id="t1")
    assert closed.all(cls="comment") and not closed.all("form")


def test_a_refused_line_comment_is_open_again_with_its_text():
    content = main("code-refused-l")
    form = [f for f in content.all("form", cls="ver-line-form") if not f.inside("template")]
    assert len(form) == 1
    form = form[0]
    code = page_of("code-refused-l").code
    assert form.parent.attrs["class"] == "under"
    assert {i.attrs["name"]: i.attrs["value"] for i in form.all("input")} == {
        "file": "steps/summary.py",
        "line": "9",
        "first": "",
    }
    assert form.one("label").text == "Comment on line 9"
    assert form.one("textarea").text == code.form.text
    assert form.one("textarea").attrs["aria-invalid"] == "true"
    said = form.one("p", role="alert")
    assert said.text == code.form.error and "data-said" in said.attrs
    # The copy for other lines is blank.
    blank = content.one("template", id="line-form").one("form")
    assert blank.one("textarea").text == "" and blank.one("p", role="alert").text == ""


# ---------------------------------------------------------------- Discussion


@pytest.mark.parametrize("name", on("discussion"))
def test_discussion_holds_the_entries_in_order_and_never_navigates(name):
    content = main(name)
    d = page_of(name).discussion
    talk = content.one(cls="ver-talk")
    entries = [e for e in talk.all(cls="entry") if e.tag != "form"]
    now = [e for e in entries if not e.inside("details")]
    assert [e.attrs["id"] for e in now] == [e.id for e in d.entries]
    for node, entry in zip(now, d.entries, strict=True):
        # What somebody wrote is a box with its author beside it. What happened is one line.
        written = bool(entry.who and (entry.body or entry.threads))
        assert (node.tag, "entry-box" in node.classes) == (
            ("article", True) if written else ("div", False)
        )
        assert ("entry-event" in node.classes) is not written
        assert len(node.all(cls="entry-body")) == (1 if entry.body else 0)
        head = node.one("header", cls="entry-head") if written else node
        assert head.one("p", cls="entry-text").text == entry.text
        assert head.one("time").attrs["datetime"] == entry.at
        assert [p.text for p in head.all(cls="pill")] == ([entry.pill.text] if entry.pill else [])
        assert [a.text for a in head.all("a")] == ([entry.obj.text] if entry.obj else [])
        if written:
            assert head.one("strong").text == entry.who
            assert [i.text for i in node.children if isinstance(i, Node) and "avatar" in i.classes]
        blocks = node.all(cls="ver-thread")
        assert [b.attrs.get("id") or b.parent.attrs.get("id") for b in blocks] == [
            t.id for t in entry.threads
        ]
    if d.earlier:
        earlier = talk.one("details", id="earlier")
        assert "open" not in earlier.attrs and summary_of(earlier).text == d.earlier
        before = [e.attrs["id"] for e in entries if e.inside("details")]
        assert before == [e.attrs["id"] for e in earlier.all(cls="entry")]
        assert before == [e.id for e in d.earlier_entries]
    else:
        assert not talk.all("details", id="earlier")
    assert [p.text for p in talk.all("p", cls="ver-talk-none")] == ([d.empty] if d.empty else [])
    moved = talk.all("section", cls="ver-talk-moved")
    assert len(moved) == (1 if d.moved else 0)
    if d.moved:
        assert moved[0].one("h2").text == "Comments on lines that changed"
        assert [t.attrs["id"] for t in moved[0].all(cls="thread")] == [t.id for t in d.moved]
    # The form, while the version takes comments; else the sentence that says why not.
    forms = talk.all("form", id="add-comment")
    if d.comment:
        form = forms[0]
        assert form.attrs["action"] == d.comment.href and "data-flow" in form.attrs
        assert (
            form.one("label").text == "Add a comment"
            and form.one("textarea").attrs["name"] == "body"
        )
        assert form.one("button", type="submit").text == d.comment.text == "Comment"
        assert not talk.all(cls="ver-closed")
    else:
        assert not forms and talk.one(cls="ver-closed").text == d.closed
    # Only "Open in Changes" and an object link lead anywhere.
    for a in talk.all("a"):
        assert set(a.classes) & {"go", "obj"}, a.raw[:120]


def test_a_review_is_one_entry_with_its_outcome_and_its_line_comments_in_context():
    content = main("discussion-a")
    review = content.one("article", id="e3")
    assert review.one("header").one(cls="entry-text").text == "bob reviewed version 2"
    assert review.one("header").one("strong").text == "bob"
    assert review.one("header").one(cls="pill").text == "Changes requested"
    assert review.one(cls="entry-body").text.startswith("Count the share over labelled sessions")
    # An open thread block: the file and line, three lines of code, the comments, the reply
    # field, "Resolve", and one link out.
    block = review.one(id="t1")
    assert block.one(cls="code-name").text == "steps/summary.py, line 9"
    assert len(block.all(cls="ln")) == 3 and len(block.all(cls="is-marked")) == 1
    assert len(block.all(cls="comment")) == 2
    assert block.one("form", cls="ver-reply").one("button").text == "Reply"
    assert [a.text for a in block.all("a")] == ["Open in Changes"]
    assert block.one("a").attrs["href"].endswith("/versions/2#file-steps-summary-py-L10")
    # A resolved one is one line that opens in place, with its reply field.
    folded = review.one("details", id="t2")
    assert "open" not in folded.attrs
    assert summary_of(folded).text == "Resolved, 2 comments steps/summary.py, line 8"
    assert len(folded.all(cls="comment")) == 2 and folded.all("form", cls="ver-reply")
    # The request for changes is not an entry: it stands above the tabs.
    assert not content.one(cls="ver-talk").all(cls="ver-request")
    assert content.one(id="request-block").all(cls="ver-request")


def test_a_refused_comment_and_a_refused_reply_keep_their_text():
    content = main("discussion-refused-l")
    d = page_of("discussion-refused-l").discussion
    form = content.one("form", id="add-comment")
    field = form.one("textarea")
    assert field.text == d.draft and field.attrs["aria-invalid"] == "true"
    assert form.one(cls="error").text == d.error
    assert field.attrs["aria-describedby"] == form.one(cls="error").attrs["id"]
    reply = content.one(id="t1").one("form", cls="ver-reply")
    assert reply.one("textarea").text == "We will also rename the field."


# ---------------------------------------------------------------- what each role sees


@pytest.mark.parametrize("name", CALM)
def test_the_lab_never_sees_a_review_in_progress_and_the_auditor_never_a_failed_commit(name):
    text = main(name).text
    page = page_of(name)
    if lab(name):
        for words_ in (
            "Start review",
            "Finish review",
            "Discard review",
            "Withdraw request",
            "Add to review",
            "Only you see this.",
            "Pending",
        ):
            assert words_ not in text, words_
        assert page.head.finish is None and page.head.discard is None
    else:
        for words_ in ("Check for new commits", "did not build", "Checked "):
            assert words_ not in text, words_
        # An auditor signs only as the outcome of a review: it has no dialog "sign".
        assert not main(name).all("dialog", id="sign")


# ---------------------------------------------------------------- signing


SIGNING = ["version-sign-l", "version-sign-second-l", "version-finish-sign-a"]


@pytest.mark.parametrize("name", SIGNING)
def test_the_signing_step_is_short_and_holds_what_sign_js_reads(name):
    content = main(name)
    head = page_of(name).head
    d = head.sign if head.sign else head.finish.sign
    dialog = content.one("dialog", id="sign" if head.sign else "finish")
    assert "open" in dialog.attrs
    box = dialog.one("div", cls="ver-sign")
    assert "data-sign-box" in box.attrs
    read = {
        k: box.attrs[f"data-{k}"] for k in ("party", "member", "digest", "trusted", "upload", "org")
    }
    assert read == {
        "party": d.party,
        "member": d.member,
        "digest": d.digest,
        "trusted": d.trusted,
        "upload": d.upload,
        "org": d.org,
    }
    assert (box.attrs.get("data-review") == "1") is d.review
    # What is signed, with its short digest in mono; the seal as this signature leaves it; who
    # signs; the key's line.
    under = box.one(cls="ver-sign-under")
    assert under.one("strong").text == d.under
    assert under.one("code").text == d.seal.digest.removeprefix("sha256:")[:8]
    assert not box.all(cls="seal-tray") and not box.all("svg", cls="seal-svg")
    signed = {d.party, d.seal.signed} - {"none"}
    assert seal_of(box) == SEALS["both" if len(signed) == 2 else d.party]
    who = box.one(cls="ver-sign-who")
    assert who.all("p")[0].text == d.who
    line = who.one("p", cls="t-meta")
    assert "data-key-line" in line.attrs and line.text == ""
    # "If you sign": the lines, and the open comments.
    means = box.one(cls="ver-sign-if")
    assert means.one("h3").text == "If you sign"
    assert [li.text for li in means.all("li")] == list(d.lines)
    assert [p.text for p in box.all("p", cls="ver-sign-open")] == (
        [d.open_line] if d.open_line else []
    )
    # The exact bytes are one disclosure away, with the way to check them in place: help
    # does not open a panel over a dialog.
    exact = [x for x in box.all("details") if summary_of(x).text == "Exactly what is signed"]
    assert len(exact) == 1 and "open" not in exact[0].attrs
    assert (
        d.exact.line in exact[0].text
        and exact[0].one(cls="digest")
        and exact[0].one("svg", cls="bits")
    )
    assert not dialog.has("data-help")
    check = exact[0].one("details", data_topic="check-seal")
    assert summary_of(check).text == d.exact.help.text and d.exact.check.command in check.text
    assert d.test_keys in box.one(cls="simnote").text
    # One button signs, the only filled one the dialog shows. A refusal has its place.
    button = box.one("button", cls="btn-primary")
    assert button.text == d.button and "data-sign" in button.attrs
    assert button.attrs["type"] == "button" and main_buttons(dialog) == [button]
    assert dialog.has("data-sign") == [button]
    said = box.one("p", role="alert")
    assert "data-said" in said.attrs and said.text == "" and said.attrs["tabindex"] == "-1"
    assert "Signing needs JavaScript" in box.one("noscript").text
    way_back = box.one(cls="dialog-actions")
    if head.sign:
        assert way_back.one("a", cls="btn-ghost").text == "Cancel" and not way_back.has(
            "data-sign-back"
        )
    else:
        back = way_back.one("button", cls="btn-ghost")
        assert back.text == "Back" and "data-sign-back" in back.attrs and not way_back.all("a")


def test_the_signing_dialog_keeps_its_word_budget():
    """At most 80 words before the disclosure, for a first signature. The fourth line of "If you
    sign" and the open comments come on top when they apply."""
    for name, most in (("version-sign-l", 80), ("version-sign-second-l", 100)):
        dialog = main(name).one("dialog", id="sign")
        assert words(visible(dialog)) <= most, (name, words(visible(dialog)))


def test_a_version_that_cannot_be_signed_here_offers_no_signing():
    for name in (
        "version-changes-l",
        "version-replaced-open-l",
        "version-no-root-l",
        "version-agreed-a",
        "version-ended-l",
    ):
        content = main(name)
        assert not content.has("data-sign") and not content.has("data-sign-box"), name
        assert not [a for a in content.all("a") if a.attrs.get("data-dialog") == "sign"], name


# ---------------------------------------------------------------- finishing a review


FINISHING = [name for name in CALM if page_of(name).head.finish is not None]


@pytest.mark.parametrize("name", FINISHING)
def test_the_finish_dialog_is_one_form_with_three_outcomes(name):
    content = main(name)
    f = page_of(name).head.finish
    dialog = content.one("dialog", id="finish")
    assert dialog.one("h2").text == f.title and ("open" in dialog.attrs) is f.open
    form = dialog.one("form", cls="ver-finish")
    assert form.attrs["action"] == f.action and form.attrs["method"] == "post"
    assert "data-flow" in form.attrs and "data-finish" in form.attrs
    assert [p.text for p in form.all("p", cls="ver-finish-pending")] == (
        [f.pending] if f.pending else []
    )
    chosen = next(o for o in f.outcomes if o.key == f.chosen)
    label = form.one("label", cls="label")
    assert label.text == chosen.label and "data-finish-label" in label.attrs
    field = form.one("textarea")
    assert (
        field.attrs["id"] == label.attrs["for"]
        and field.attrs["name"] == "body"
        and field.text == f.text
    )
    radios = form.all("input", type="radio")
    assert [r.attrs["value"] for r in radios] == [o.key for o in f.outcomes]
    for radio, o in zip(radios, f.outcomes, strict=True):
        card = radio.parent
        assert radio.attrs["name"] == "outcome" and radio.attrs["data-outcome"] == o.key
        assert radio.attrs["data-button"] == o.button and radio.attrs["data-label"] == o.label
        assert (radio.attrs.get("data-needs-text") == "1") is o.needs_text
        assert card.one("strong").text == o.title and o.text in card.text
        assert ("disabled" in radio.attrs) is (o.off is not None)
        assert [x.text for x in card.all(cls="choice-off")] == ([o.off] if o.off else [])
        assert ("checked" in radio.attrs) is (o.key == f.chosen and o.off is None)
    said = form.one("p", role="alert")
    assert said.text == (f.error or "") and "data-said" in said.attrs
    go = form.one("button", type="submit")
    assert go.text == chosen.button and "data-finish-go" in go.attrs
    assert form.one("a", cls="btn-ghost").text == "Cancel"
    # Step 2 is there only when approving is possible, and hidden until it is asked for.
    step = dialog.has("data-sign-step")
    assert len(step) == (1 if f.sign else 0)
    if f.sign:
        assert ("hidden" in step[0].attrs) is (not f.sign.open)
        assert ("hidden" in form.attrs) is f.sign.open
        assert step[0].one("h3", cls="t-section").text == f.sign.title
    else:
        assert "hidden" not in form.attrs


def test_an_outcome_that_cannot_be_chosen_is_shown_off_with_its_reason():
    form = main("version-finish-off-a").one("dialog", id="finish").one("form")
    off = {
        r.attrs["value"]: r.parent.one(cls="choice-off").text
        for r in form.all("input", type="radio")
        if "disabled" in r.attrs
    }
    assert off == {
        "changes": "A request for changes is already open on version 2.",
        "approve": "Withdraw your request for changes first.",
    }
    refused = main("version-finish-refused-a").one("dialog", id="finish")
    assert "open" in refused.attrs
    assert (
        refused.one("form").one("p", role="alert").text
        == "Write what must change before you can sign. Nothing was sent."
    )
    assert refused.one("label", cls="label").text == "What must change before you can sign?"
    assert refused.one("button", type="submit").text == "Request changes"


def test_discarding_a_review_asks_once():
    dialog = main("version-discard-a").one("dialog", id="discard")
    assert "open" in dialog.attrs and dialog.one("h2").text == "Discard your review?"
    assert "Your 3 pending comments will be deleted." in dialog.text
    form = dialog.one("form")
    assert (
        form.attrs["action"].endswith("/review/discard")
        and form.one("button").text == "Discard review"
    )
    assert (
        "btn-danger" in form.one("button").classes
        and dialog.one("a", cls="btn-ghost").text == "Cancel"
    )


# ---------------------------------------------------------------- scripts and styles


def test_version_js():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    done = subprocess.run(
        [node, str(HERE / "version.cjs"), str(ASSETS / "pages" / "version.js")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


def test_a_button_that_needs_a_text_is_never_an_outcome_of_the_finish_dialog():
    """The line form's button waits for a text. An outcome's radio carries the attribute of the
    same name: the script must hold buttons only, or "Request changes" could not be chosen."""
    script = (ASSETS / "pages" / "version.js").read_text()
    assert '$$("button[data-needs-text]")' in script and '$$("[data-needs-text]")' not in script
    content = main("version-finish-a")
    marked = content.one("dialog", id="finish").has("data-needs-text")
    assert {node.tag for node in marked} == {"input"}
    held = main("code-changed-a").one("template", id="line-form").has("data-needs-text")
    assert [node.tag for node in held] == ["button"]


def test_the_page_loads_its_scripts_and_sheets_in_order():
    page = parse(draw("version-first-l"))
    scripts = [node.attrs["src"].split("?")[0] for node in page.all("script")]
    mine = ["/assets/sign.js", "/assets/product/pages/sign.js", "/assets/product/pages/version.js"]
    assert [s for s in scripts if s in mine] == mine  # sign.js of the first application first
    assert all("defer" in node.attrs for node in page.all("script"))
    sheets = [n.attrs["href"].split("?")[0] for n in page.all("link", rel="stylesheet")]
    pages = [s for s in sheets if "/pages/" in s]
    # The diagram's sheet is not loaded any more: a review draws nothing of the Plan tab.
    assert "/assets/product/pages/version.css" in pages
    assert "/assets/product/pages/works.css" not in pages
    assert sheets.index(pages[0]) > sheets.index("/assets/product/parts.css")
    for name in (*SCRIPTS, SHEET):
        assert (ASSETS / name).is_file()


def test_the_hooks_the_scripts_listen_for_are_the_ones_the_templates_write():
    written = "".join((TEMPLATES / name).read_text() for name in (*MINE, "_ui.html"))
    version = (ASSETS / "pages" / "version.js").read_text()
    for hook in (
        "data-line",
        "data-file",
        "data-action",
        "data-comment-form",
        "data-cancel-comment",
        "data-needs-text",
        "data-edit",
        "data-finish",
        "data-outcome",
        "data-finish-label",
        "data-finish-go",
        "data-sign-step",
        "data-sign-back",
        "data-sign-title",
        "data-sign-box",
        "data-said",
    ):
        marked = hook if hook in written else hook.replace("-", "_", 1).replace("-", "_")
        assert marked in written, hook
        camel = re.sub(r"-(\w)", lambda m: m[1].upper(), hook.removeprefix("data-"))
        assert f"[{hook}" in version or f"dataset.{camel}" in version, hook
    sign = (ASSETS / "pages" / "sign.js").read_text()
    for hook in (
        "data-sign-box",
        "data-key-line",
        "data-sign",
        "data-said",
        "data-sign-back",
        "data-dialog",
    ):
        assert hook in written and f"[{hook}" in sign, hook
    assert 'id="line-form"' in written and '"#line-form"' in version
    for script in (version, sign):
        assert not re.search(
            r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(", script
        )


def styles(name: str) -> list[tuple[str, str]]:
    """The rules of a sheet: each selector alone, with what its rule declares."""
    text = re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)
    found = []
    for selectors, body in re.findall(r"([^{};]+)\{([^{}]*)\}", text):
        for one in re.split(r",(?![^()]*\))", selectors):  # not the commas of :is(a, b)
            found.append((one.strip(), body))
    return found


# The sheets every page loads.
SHARED = ("base.css", "parts.css", "code.css", "juice.css")
# What the review may say about a part of the kit: where it stands, never how it looks.
PLACE = {"scroll-margin-top", "scroll-padding-bottom", "margin-left", "flex-wrap"}


def test_the_sheet_uses_tokens_and_its_own_classes_only():
    sheet = re.sub(r"/\*.*?\*/", "", (ASSETS / SHEET).read_text(), flags=re.S)
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", sheet), "a colour that is not a token"
    assert not re.search(r"\brgba?\(|\bhsla?\(|oklch\(", sheet)
    assert "999px" not in sheet and "border-radius: 50%" not in sheet
    assert not re.search(r"font-family:\s*[\"A-Z]", sheet) and "box-shadow: 0 " not in sheet
    assert not re.search(r"--ink-[abc]\b", sheet)  # a seal's inks stay in the seal
    assert not re.search(r"\.card[^{]*::after", sheet)  # the corner ticks are the kit's
    # A corner is a token, or a token less the 1px border it lies in, or square.
    corner = r"(var\(--r-[a-z]+\)|calc\(var\(--r-[a-z]+\) - 1px\)|0)"
    for radius in re.findall(r"border-radius:\s*([^;}]+)[;}]", sheet):
        assert re.fullmatch(rf"inherit|{corner}( {corner})*", radius.strip()), radius
    # Every rule starts from a class of this lane: nothing of the kit is restyled. Beside the
    # classes "ver-", the lane has the parts of a conversation, which no shared sheet styles.
    shared = "".join(selector + " " for name in SHARED for selector, _ in styles(name))
    kit = set(re.findall(r"\.([\w-]+)", shared))
    for one, body in styles(SHEET):
        start = one.removeprefix("html:not(.js) ")  # a page without its script
        if start.startswith((".ver-", "[data-cancel-edit]")):
            continue
        first = re.match(r"(?:html:has\()?\.([\w-]+)", start)
        assert first, one
        if first[1] in kit or start.startswith("html"):
            assert set(re.findall(r"([\w-]+)\s*:", body)) <= PLACE, (one, body)


@pytest.mark.parametrize("name", [*MINE, *SCRIPTS, SHEET])
def test_the_words_of_this_lane_keep_the_voice(name):
    """No dash, no word the product has given up, no filler, and no claim the mechanism did not
    make."""
    path = (TEMPLATES / name) if name.endswith(".html") else (ASSETS / name)
    text = path.read_text()
    assert "\u2013" not in text and "\u2014" not in text
    if not name.endswith(".html"):
        return
    said = re.sub(r"\{[{%].*?[%}]\}", " ", source(name), flags=re.S)
    said = re.sub(r"<[^>]+>", " ", said)
    for word in (
        "Conversation",
        "Open review",
        "Your turn",
        "log source",
        "Read the report",
        "Run details",
        "in review",
        "superseded",
        "draft",
        "approved",
        "attested",
        "verified",
        "trustless",
        "secure",
    ):
        assert word not in said, (name, word)
    assert not re.search(r"\b(please|simply|just|easily|successfully)\b", said, flags=re.I), name
    assert "!" not in said, name
