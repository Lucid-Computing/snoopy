"""Running a plan: New run, and the one page of a run from its first second to its values.

Each sample of ``samples/f4.py`` is drawn by its template and read as a page. The data source is
chosen on New run with the period. A run reads like an executed job (a band of facts, the output,
the five stages as a list, the record) on one page without tabs. A page says what is and explains
nothing: no block of reading advice, no fold on a few lines. And what must never happen: a
stranger's text read as markup, a simulated run that reads as a real one, amber on anything that
does not leave a box."""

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
F4 = sorted(name for name, part in PART.items() if part == "f4")
MINE = ("new_run.html", "run.html", "_stages.html", "_result.html", "_runrow.html", "runs.html")
SHEETS = ("pages/run.css", "pages/print.css", "pages/runs.css", "pages/data.css")
STAGES = (
    "Check the signatures",
    "Attest the box",
    "Seal and send the data",
    "Run the plan",
    "Verify the report",
)
WORDS = {"Done", "Under way", "Next", "Not done", "Simulated", "Failed"}
MARKS = {"done": "#i-check", "simulated": "#i-hatch", "failed": "#i-alert"}  # beside the word
GONE = (  # blocks of an earlier design: their content is a help topic, or on the plan's page
    "How to read these values",
    "How it was measured",
    "What this does not tell you",
    "What was covered",
    "Evidence",
    "Technical details",
    "What happens during a run",
    "What comes back",
    "Why it matters",
    "The question",
    "Other runs of this plan",
)


def of(template: str) -> list[str]:
    return [name for name in F4 if SAMPLES[name][0] == template]


def calm(names: list[str]) -> list[str]:
    """Without the samples that hold markup in every field."""
    return [name for name in names if not name.endswith("-hostile")]


NEW = calm(of("new_run.html"))
RUNS = calm(of("run.html"))
LIVE = [name for name in RUNS if SAMPLES[name][2].live]
RESULTS = [name for name in RUNS if SAMPLES[name][2].output is not None]
FAILED = [name for name in RUNS if SAMPLES[name][2].failed is not None]
STARTS = [name for name in NEW if SAMPLES[name][2].blocked is None]
BLOCKED = [name for name in NEW if SAMPLES[name][2].blocked is not None]


def simulated(name: str) -> bool:
    return SAMPLES[name][2].head.simulated is not None


def draw(name: str, theme: str = "dark") -> str:
    template, shell, page = SAMPLES[name]
    assert shell is not None
    return render.draw(
        render.environment(), template, replace(shell, theme=theme), page, MESSAGES.get(name), theme
    )


def drawn(name: str) -> tuple[Node, object]:
    return parse(draw(name)).one("main"), SAMPLES[name][2]


def acts(name: str) -> Node:
    """The actions of the page: at the right of the top bar, outside the page itself."""
    return parse(draw(name)).one(id="bar-acts")


def words(node: Node) -> int:
    return len(visible(node).split())


def visible(node: Node) -> str:
    """The text a reader has: without what a picture or a script holds."""
    parts = []
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
        elif child.tag not in ("svg", "script", "template"):
            parts.append(visible(child))
    return re.sub(r"\s+", " ", "".join(parts))


def sheet(name: str) -> str:
    """A style sheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)


def split_selectors(text: str) -> list[str]:
    """The selectors of a rule: a comma inside brackets does not part two of them."""
    parts, depth = [""], 0
    for char in text:
        depth += {"(": 1, ")": -1}.get(char, 0)
        if char == "," and not depth:
            parts.append("")
        else:
            parts[-1] += char
    return [part.strip() for part in parts]


# ---------------------------------------------------------------- every sample, both themes


def test_every_state_of_the_contract_has_a_sample():
    wanted = {
        # New run: both roles, a month chosen or not, one source or several, each reason it
        # cannot start
        "new-run-demo-l", "new-run-demo-a", "new-run-chosen-a", "new-run-covered-l",
        "new-run-box-l", "new-run-box-a", "new-run-newer-a", "new-run-refused-a",
        "new-run-three-l", "new-run-generated-a", "new-run-choose-l", "new-run-choose-a",
        "new-run-not-agreed-a", "new-run-signature-l", "new-run-damaged-a", "new-run-empty-l",
        "new-run-outside-a", "new-run-unknown-l", "new-run-no-source-l",
        # A run in progress: starting and each stage, simulated and real
        "run-starting-a", "run-stage-1-l", "run-stage-2-a", "run-stage-3-l", "run-stage-4-a",
        "run-stage-5-a", "run-real-starting-l", "run-real-stage-3-l", "run-real-stage-4-a",
        # A run that ended with its values
        "result-demo-a", "result-demo-generated-l", "result-real-l", "result-real-a",
        "result-unverified-a", "result-many-values-a", "result-one-value-l",
        # A run that ended without
        "run-failed-l", "run-failed-real-a", "run-failed-report-a", "run-interrupted-l",
        "new-run-hostile", "new-run-blocked-hostile", "run-hostile", "run-failed-hostile",
    }  # fmt: skip
    assert wanted <= set(F4), wanted - set(F4)
    # Removed on purpose with the tab "How it ran": a run has one page.
    assert not [name for name in F4 if name.startswith("how-ran")]
    # Both roles see each kind of page.
    for names in (STARTS, BLOCKED, LIVE, RESULTS, FAILED):
        assert {SAMPLES[name][1].org.party for name in names} == {"lab", "auditor"}
    # Simulated and real, where it applies.
    for names in (LIVE, RESULTS, FAILED):
        assert {simulated(name) for name in names} == {True, False}
    # One data source and several.
    assert {len(SAMPLES[name][2].sources) for name in STARTS} == {1, 2}


@pytest.mark.parametrize("name", F4)
@pytest.mark.parametrize("theme", ["dark", "light", "system"])
def test_a_sample_draws_and_keeps_the_rules(name, theme):
    html = draw(name, theme)
    page = parse(html)
    assert rules(page) == []
    assert page.one("html").attrs["data-theme"] == theme
    main = page.one("main")
    # One main action at most, those of the top bar included.
    assert len(page.all(cls="btn-primary")) <= 1, name
    # Nothing opens a new window, nothing leads to another server.
    for node in page.walk():
        assert "target" not in node.attrs, node.tag
        for attribute in ("href", "action", "src"):
            at = node.attrs.get(attribute)
            if at and node.tag in ("a", "form", "link", "script", "img"):
                assert at.startswith(("/", "#", "?")) and not at.startswith("//"), at
    # A picture is named or hidden; a control has a name.
    for svg in main.all("svg"):
        hidden = svg.attrs.get("aria-hidden") == "true"
        assert hidden or svg.attrs.get("aria-label"), (name, svg.attrs)
    for control in [*main.all("a"), *main.all("button")]:
        assert control.text or control.attrs.get("aria-label"), control.raw[:80]
    for field in [*main.all("input"), *main.all("textarea"), *main.all("select")]:
        if field.attrs.get("type") != "hidden":
            assert field.inside("label") or field.attrs.get("aria-label") or field.attrs.get("id")
    # A form is a real form: it works without a script.
    for form in main.all("form"):
        assert form.attrs.get("method") == "post" and form.attrs.get("action"), name
    # Nothing folds: these pages hide nothing behind a click.
    assert not main.all("details"), name
    # No drawing stands for a version or for the box, and no size is left of an earlier scale.
    for gone in ("seal", "box", "field", "stage-box", "hero", "t-poster", "t-figure", "t-display"):
        assert not main.all(cls=gone), (name, gone)


@pytest.mark.parametrize("name", [n for n in F4 if n.endswith("-hostile")])
def test_a_strangers_text_stays_text(name):
    html = draw(name)
    page = parse(html)
    assert "<script>alert" not in html and 'onclick="x"' not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    main = page.one("main")
    assert HOSTILE in main.text
    assert not main.all("b", onclick="x") and not main.all("script")
    assert not [node for node in page.all("script") if not node.attrs.get("src")]


def test_my_templates_wait_for_nobody_and_write_no_style():
    for name in MINE:
        source = (TEMPLATES / name).read_text()
        assert "ignore missing" not in source, name
        assert "_standin" not in source, name
        assert not re.search(r"\sstyle\s*=", source), name
        assert not re.search(r"\son[a-z]+\s*=", source), name
        assert "<script>" not in source and "<style" not in source, name
        # What is no longer drawn on a page is called by none of them.
        for macro in ("ui.seal(", "ui.box(", "ui.field(", "ui.small_face(", "ui.stage_io("):
            assert macro not in source, (name, macro)
        assert "ui.figure(" not in source and "ui.disclosure(" not in source, name


def test_the_sheets_use_the_tokens_only():
    for name in SHEETS:
        css = sheet(name)
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css), name
        assert "rgb(" not in css and "rgba(" not in css and "hsl(" not in css, name
        assert not re.search(r"font(-family)?:[^;]*(Saira|Hanken|Martian|Geist|Arial)", css)
        assert "999px" not in css, name
        assert "url(" not in css and "@import" not in css, name
        # No shadow of its own: a shadow is a token, or a hairline drawn with a token.
        for shadow in re.findall(r"box-shadow:([^;}]*)", css):
            assert "var(--" in shadow or shadow.strip() in ("none", "none !important"), shadow
        # No ground or ink of its own either.
        for colour in re.findall(r"(?:background|color|fill|stroke):([^;}]*)", css):
            assert "var(--" in colour or colour.strip() in (
                "none",
                "none !important",
                "inherit",
                "transparent",
            ), (name, colour)
    # A page restyles no class of the kit: every rule hangs on a class of its own, or on the
    # state of a stage.
    own = {
        "pages/run.css": (".run-", ".newrun", ".stage-", "[data-state="),
        "pages/runs.css": (".runs-",),
        "pages/data.css": (".data-",),
    }
    for name, prefixes in own.items():
        for selectors in re.findall(r"(?:^|[{}])\s*([^{}@]+?)\s*\{", sheet(name)):
            for selector in split_selectors(selectors):
                assert any(prefix in selector for prefix in prefixes), (name, selector)
    for name in (*NEW, *RUNS):
        for node in parse(draw(name)).has("data-state"):
            assert "stage-line" in node.classes, (name, node.attrs)
    # Nothing moves by itself here, and what passes from one colour to the next stops when the
    # reader asks for no motion.
    for name in SHEETS:
        assert not re.search(r"\banimation\b|@keyframes", sheet(name)), name
    base = sheet("base.css")
    end = base[base.index("prefers-reduced-motion: reduce") :]
    assert re.match(r"[^{]*\{\s*\*, \*::before, \*::after \{[^}]*transition: none !important", end)


def amber(node: Node) -> list[Node]:
    """What the kit draws in amber: the square, the name and the sentence of what leaves."""
    kinds = ("hd", "out", "leaving")
    found = [n for n in node.walk() for k in kinds if k in n.classes and f"{k}-no" not in n.classes]
    return found + [n for n in node.walk() if {"tag-amber", "leaves"} & set(n.classes)]


def test_amber_is_only_what_leaves_the_box():
    """The sheets of these pages colour nothing amber themselves: the kit does it, for two things
    here. The names of the values a real run will release (New run), and the output a box released
    and this server verified."""
    for name in SHEETS:
        assert "amber" not in sheet(name), name
    for name in RUNS:
        main, page = drawn(name)
        released = bool(page.output and page.output.released)
        assert bool(main.all(cls="is-released")) == bool(amber(main)) == released, name
        assert released == (name in ("result-real-l", "result-real-a"))
        if released:
            output = main.one("section", cls="is-released")
            assert len(amber(output)) == len(amber(main)) == 2 * len(page.output.figures) + 2
    for name in NEW:
        main, page = drawn(name)
        real = page.blocked is None and not page.simulated
        assert len(amber(main)) == (2 * len(page.fields) if real else 0), name


# Classes that only name a block, for a test or for the next designer: no rule of their own. The
# look of each comes from the class of the kit beside it.
NAMES = {
    "run-band", "run-output", "run-failed", "run-line", "newrun-main", "newrun-newer",
    "newrun-sources", "newrun-months-note",
}  # fmt: skip


def test_every_class_of_mine_has_a_rule():
    css = sheet("pages/run.css") + sheet("pages/print.css") + sheet("parts.css")
    styled = set(re.findall(r"\.((?:run|newrun|stage)-[\w-]+)", css))
    written: set[str] = set()
    for name in F4:
        for node in parse(draw(name)).one("main").walk():
            written |= {c for c in node.classes if c.startswith(("run-", "newrun-", "stage-"))}
    assert written, "no page was drawn"
    assert written - styled - NAMES == set(), written - styled - NAMES
    assert not NAMES - written, NAMES - written  # a name nobody writes any more is taken out
    assert not NAMES & styled, NAMES & styled  # and so is one that has a rule


@pytest.mark.parametrize("name", calm(F4))
def test_a_page_explains_nothing_itself(name):
    """An application, not a tutorial: what such a block would say is a help topic."""
    main, _ = drawn(name)
    text = visible(main)
    for title in GONE:
        assert title not in text, (name, title)
    assert not main.all(cls="eyebrow")


# ---------------------------------------------------------------- New run


@pytest.mark.parametrize("name", NEW)
def test_new_run_says_what_it_is(name):
    main, page = drawn(name)
    assert main.one("h1").text == "New run"
    crumbs = parse(draw(name)).one("nav", cls="crumbs")
    assert [li.text for li in crumbs.all("li")] == ["Plans", "Subscription use", "New run"]
    assert crumbs.all("a")[1].attrs["href"].endswith("/runs")  # the plan's Runs tab
    assert not main.all(cls="tabs")
    # The plan and its version tag: a number and a short digest in mono, never a drawing.
    plan = main.one(cls="newrun-plan")
    assert plan.one("a").attrs["href"] == page.plan.href and "obj" in plan.one("a").classes
    if page.tag:
        tag = plan.one(cls="ver")
        assert tag.one("b").text == f"v{page.tag[0]}"
        assert tag.one("code").text == page.tag[1].removeprefix("sha256:")[:8]
        assert not tag.inside("a")  # a tag is text; the plan beside it is the link
    else:
        assert not plan.all(cls="ver")
    assert page.agreed in plan.text and (page.proposed or "") in plan.text
    # No way from here to the plan's settings: the data is chosen on this page.
    assert not [a for a in main.all("a") if "/settings" in a.attrs.get("href", "")]


@pytest.mark.parametrize("name", STARTS)
def test_new_run_is_one_form_with_the_source_the_month_and_one_action(name):
    main, page = drawn(name)
    form = main.one("form")
    assert form.attrs["action"] == page.start.href and form.attrs["method"] == "post"
    assert (
        "data-flow" in form.attrs and "data-replace" in form.attrs and "data-period" in form.attrs
    )
    assert [h.text for h in main.all("h2")] == ["Plan", "Data source", "Period", "Output"]
    # The data source is posted with the period: one hidden field holds the chosen one.
    sent = form.one("input", type="hidden", name="source")
    assert sent.attrs["value"] == page.source
    chosen = [s for s in page.sources if s.chosen]
    assert [s.id for s in chosen] == [page.source]
    if len(page.sources) == 1:
        # One source is a fact, and nothing about it can be pressed.
        only = main.one(cls="newrun-source")
        assert only.tag == "p" and not only.all("a") and not main.all(cls="newrun-sources")
        assert page.sources[0].id in only.text and page.sources[0].line in only.text
    else:
        # Several are a choice: each is a link that draws the page with its months.
        links = main.one("nav", cls="newrun-sources").all("a", cls="newrun-source")
        assert [a.attrs["href"] for a in links] == [s.href for s in page.sources]
        assert [a.attrs.get("aria-current") == "true" for a in links] == [
            s.chosen for s in page.sources
        ]
        for link, source in zip(links, page.sources, strict=True):
            assert link.one("code").text == source.id
            assert source.label in link.text and source.line in link.text
    # One radio card a month, in one group, required: the form works with no script.
    group = main.one(role="radiogroup")
    radios = group.all("input", type="radio")
    assert [r.attrs["value"] for r in radios] == [p.id for p in page.periods]
    assert all(r.attrs["name"] == "period" and "required" in r.attrs for r in radios)
    assert all(r.inside("label") and r.inside("form") for r in radios)
    assert [r.attrs["data-month"] for r in radios] == [p.text for p in page.periods]
    assert ["checked" in r.attrs for r in radios] == [p.chosen for p in page.periods]
    cards = group.all("label", cls="newrun-month")
    for card, period in zip(cards, page.periods, strict=True):
        assert period.text in card.text
        figures = [b.text for b in card.one(cls="newrun-month-figs").all("b")]
        assert figures == [f"{period.sessions:,}", f"{period.records:,}"]
        # A real chart of sessions per day, drawn by the server, in the blue of charts.
        charts = card.all("svg", cls="daybars")
        assert len(charts) == (1 if period.days else 0)
        if period.days:
            assert charts[0].attrs["role"] == "img" and charts[0].attrs["aria-label"]
            assert charts[0].all("rect", cls="chart-bar") or charts[0].all("rect", cls="chart-zero")
        for line in period.details:
            assert line in card.text
        assert (period.pill.text if period.pill else "") in card.text
        if period.covered:
            assert period.covered.text in card.text
        assert not card.all("a")  # a label holds no link
    assert main.one("h2", id="newrun-period").one("a", cls="info").attrs["data-help"] == "data"
    # What will come out: the names of the released values, each behind its square. It is amber
    # for a real run, and hollow for a simulated one: nothing will leave a box.
    side = main.one(cls="newrun-side")
    fields = side.one(cls="newrun-fields").all("li")
    assert [li.one("code").text for li in fields] == [f.name for f in page.fields]
    assert [li.all("span")[-1].text for li in fields] == [f.type for f in page.fields]
    for li in fields:
        assert ("hd-no" in li.one(cls="hd").classes) == page.simulated
        assert ("out-no" in li.one(cls="out").classes) == page.simulated
    # Simulated or real, in one line, and the pill only when it is simulated.
    kind = side.one(cls="newrun-kind")
    assert kind.text == page.kind_text and ("is-drawn" in kind.classes) == page.simulated
    assert re.search(r"\.newrun-kind\.is-drawn\s*\{[^}]*1px dashed", sheet("pages/run.css"))
    assert [p.text for p in side.all(cls="pill")] == (["Simulated"] if page.simulated else [])
    assert bool(side.one("header").all(cls="pill-sim")) == page.simulated
    button = side.one("button", type="submit")
    assert button.text == page.start.text and button.attrs["data-busy"] == "Starting"
    assert "disabled" not in button.attrs  # a reader without a script can still start
    assert button.inside("form")
    assert bool(side.all(cls="newrun-off")) == bool(page.start.off)
    cancel = side.one("a", cls="btn-ghost")
    assert cancel.text == "Cancel" and cancel.attrs["href"] == page.cancel.href
    assert form.attrs.get("data-names") == page.start_names


def test_the_exact_words_of_new_run():
    main, _ = drawn("new-run-chosen-a")
    text = main.text
    for said in (
        "Agreed on 29 Dec 2026.",
        "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026",
        "The plan reads 415 of the 1,198 records: requests only.",
        "No box is connected. Nothing is encrypted or sent. The values are sample values"
        " written by Northwind Labs, not measured.",
        "3 values leave the box. Nothing else.",
        "Start simulated run",
        "Not over yet",
    ):
        assert said in text, said
    assert "Run 2 already covered this month." in drawn("new-run-covered-l")[0].text
    assert "Version 2 is proposed and does not run yet." in drawn("new-run-newer-a")[0].text
    real, _ = drawn("new-run-box-l")
    assert "Start run over December 2026" in real.text
    assert "Halden Assurance never receives the data." in real.text
    assert "Simulated" not in real.text


@pytest.mark.parametrize("name", BLOCKED)
def test_a_run_that_cannot_start_gives_one_sentence_and_no_button(name):
    main, page = drawn(name)
    assert not main.all(role="radiogroup") and not main.all("form")
    assert not main.all("button") and not main.all(cls="newrun-side")
    why = main.one(cls="newrun-why")
    assert why.text == page.blocked
    links = [a for a in main.all("a") if "newrun-source" not in a.classes]
    wanted = [page.plan.href]
    if page.blocked_obj and page.blocked_obj.href:
        wanted.append(page.blocked_obj.href)
    assert [a.attrs["href"] for a in links] == wanted
    # Another source may hold data: with several, the choice stays on the page.
    several = len(page.sources) > 1 and bool(page.fields)
    assert bool(main.all("nav", cls="newrun-sources")) == several
    if several:
        assert name == "new-run-outside-a"


def test_a_refusal_stands_under_the_title():
    main, page = drawn("new-run-refused-a")
    said = main.one(id="message")
    assert said.attrs["role"] == "alert" and said.text == page.error
    assert said.text.endswith("Nothing was sent.")
    assert [f.attrs["value"] for f in main.one("form").all("input") if "checked" in f.attrs] == [
        "2026-12"
    ]  # the chosen month is kept
    # Where flow.js writes a refusal that came without a page.
    assert "data-said" in main.one("form").one(cls="said").attrs


def test_new_run_is_short():
    """Labels, not sentences: the whole form, with what each month holds, what comes out and
    the line that says "simulated", is at most 125 words, and no state adds a block to it."""
    for name in STARTS:
        assert words(drawn(name)[0]) <= 125, (name, words(drawn(name)[0]))
    for name in BLOCKED:
        assert words(drawn(name)[0]) <= 60, (name, words(drawn(name)[0]))


# ---------------------------------------------------------------- the band of a run


@pytest.mark.parametrize("name", RUNS)
def test_the_band_of_a_run(name):
    main, page = drawn(name)
    head = main.one(id="run-head")
    assert head.tag == "header" and "band" in head.classes and "data-live" in head.attrs
    assert main.one("h1").text == page.head.title
    said = [p.text for p in head.one(cls="band-title").all(cls="pill")]
    assert said == [page.head.state.text, *(p.text for p in page.head.pills)]
    # The state is a word in a pill, with the mark and the colour of its tone.
    state = head.one(cls="band-title").all(cls="pill")[0]
    assert f"pill-{page.head.state.tone}" in state.classes
    if page.head.state.tone == "now":
        assert state.one("span", cls="ring") and not state.all("svg")
    else:
        mark = {"ok": "#i-check-disc", "bad": "#i-x-disc"}[page.head.state.tone]
        assert state.one("use").attrs["href"] == mark
    plan = head.one("a", cls="run-plan")  # another object: name and arrow
    assert plan.inside("h1") is False and "obj" in plan.classes
    assert plan.attrs["href"] == page.head.plan.href and plan.text == page.head.plan.text
    assert plan.one("use").attrs["href"] == "#i-arrow-right"
    lead = head.one(cls="band-lead")
    assert lead.one(cls="run-question").text == page.head.question
    status = lead.one(cls="run-status")
    assert status.attrs["role"] == "status" and status.text == page.head.status
    assert len(status.text.split()) <= 14
    # The facts of the run, in one line of cells: version, source, period, counts, who, time.
    cells = head.one("dl", cls="band-facts").all("div")
    shown = [fact for fact in page.head.facts if fact.values[0]]
    assert [c.one("dt").text for c in cells] == ["Version", *(fact.label for fact in shown)]
    tag = cells[0].one(cls="ver")
    assert tag.one("b").text == f"v{page.head.tag[0]}" and len(tag.one("code").text) == 8
    assert not head.one("dl").all("a")  # facts, not links: the record below leads to the version
    for cell, fact in zip(cells[1:], shown, strict=True):
        value = cell.one("dd")
        assert all(text in value.text for text in fact.values)
        assert bool(value.all("code")) == fact.code
        assert (fact.note in value.one("small").text) if fact.note else not value.all("small")
    labels = [fact.label for fact in shown]
    assert labels[:5] == ["Data source", "Period", "Sessions", "Records", "Started by"]
    assert ("Duration" in labels) == (not page.live)
    crumbs = parse(draw(name)).one("nav", cls="crumbs")
    assert [li.text for li in crumbs.all("li")][-1] == page.head.title
    assert crumbs.all("a")[1].attrs["href"].endswith("/runs")
    # One page: no tabs, in any state.
    assert not main.all("nav", cls="tabs") and not main.all(cls="tab")
    kind = "live" if page.live else "result" if page.output else "failed"
    assert main.one(id="run-body").attrs["data-kind"] == kind
    assert main.one(id="message") is not None


def test_the_actions_of_a_run():
    """They stand in the top bar, in every state, and the page swaps them while a run goes."""
    actions = acts("result-demo-a")
    assert "data-live" in actions.attrs
    download = actions.one("a")
    assert download.text == "Download report" and "download" in download.attrs
    assert download.attrs["href"].endswith("/runs/3/report.json")
    assert "data-print" in actions.one("button").attrs and actions.one("button").text == "Print"
    for name in RESULTS:  # a finished run has no main action
        assert not parse(draw(name)).all(cls="btn-primary"), name
    for name in LIVE:
        assert not acts(name).all("a") and not acts(name).all("button"), name
    for name in FAILED:
        again = acts(name).one(cls="btn-primary")
        assert again.text == "New run on the same period"
        assert "runs/new?source=prod&period=" in again.attrs["href"]
    for name in RUNS:  # and nowhere else
        assert not drawn(name)[0].all(cls="band-actions"), name


# ---------------------------------------------------------------- the stages


@pytest.mark.parametrize("name", RUNS)
def test_the_five_stages_are_a_list_with_state_and_duration(name):
    main, page = drawn(name)
    part = main.one("section", aria_labelledby="run-stages-title")
    head = part.one("header", cls="card-head")
    assert head.one("h2").text == "Stages"
    assert head.one("a", cls="info").attrs["data-help"] == "run"
    lines = part.one("ol", cls="stages").all("li", cls="stage-line")
    assert [li.attrs["id"] for li in lines] == [f"stage-{n}" for n in range(1, 6)]
    assert [li.one(cls="stage-n").text for li in lines] == ["1", "2", "3", "4", "5"]
    assert [li.one(cls="stage-name").one("strong").text for li in lines] == list(STAGES)
    for line, view in zip(lines, page.stages.stages, strict=True):
        assert line.attrs["data-state"] == view.state
        # The state is a word. What was done, drawn or failed has its mark beside it, what is
        # under way the ring; what is still to come or was not done has none.
        state = line.one(cls="stage-state")
        assert state.text == view.word and view.word in WORDS
        marks = [use.attrs["href"] for use in state.all("use")]
        assert marks == ([MARKS[view.state]] if view.state in MARKS else [])
        assert bool(state.all(cls="ring")) == (view.state == "running")
        assert line.one(cls="stage-time").text == view.took
        # What the stage recorded stands under its name, in plain text: nothing to open.
        assert [rec.text for rec in line.all(cls="stage-rec")] == list(view.recorded)
        assert ("aria-current" in line.attrs) == view.current
        assert not line.all("a") and not line.all("button") and not line.all("details")
    # A stage that failed says why, and the ones after it were not done.
    failed = [i for i, view in enumerate(page.stages.stages) if view.state == "failed"]
    for at in failed:
        assert page.stages.stages[at].recorded
        assert {view.word for view in page.stages.stages[at + 1 :]} <= {"Not done"}
    if page.stages.leave_note:
        assert page.stages.leave_note in part.text
    # A bar of the time is for a real run that finished: five parts, each named with its time.
    real = page.output is not None and not simulated(name)
    assert bool(part.all(cls="run-measure")) == real
    if real:
        bar = part.one("svg", cls="run-segs")
        assert bar.attrs["role"] == "img" and bar.attrs["aria-label"]
        assert [title.text for title in bar.all("title")] == [
            f"{view.title}: {view.took}" for view in page.stages.stages
        ]


def test_each_state_of_a_stage_has_its_own_look():
    """Green is only what was done, red what failed; what was simulated has a dashed tile."""
    css = sheet("pages/run.css")
    found = [
        (selector, body)
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        for selector in split_selectors(selectors)
        if "[data-state=" in selector
    ]
    for colour, state in (("var(--green)", "done"), ("var(--red)", "failed")):
        named = [selector for selector, body in found if colour in body]
        assert named and all(f'[data-state="{state}"]' in selector for selector in named)
    dashed = [selector for selector, body in found if "dashed" in body]
    assert dashed == ['[data-state="simulated"] .stage-n']


@pytest.mark.parametrize("name", LIVE)
def test_a_run_in_progress_is_the_same_page_with_the_stages_advancing(name):
    main, page = drawn(name)
    steps = main.one(id="run-stages")
    assert "data-live" in steps.attrs and steps.one("ol", cls="stages")
    # No output, no result, no report yet; the record is there from the first second.
    assert not main.all(cls="run-output") and not main.all(cls="run-failed")
    assert main.one(cls="run-record")
    current = [view.n for view in page.stages.stages if view.current]
    marked = [li.attrs["id"] for li in steps.all("li") if "aria-current" in li.attrs]
    assert marked == [f"stage-{n}" for n in current] and len(current) <= 1
    assert bool(current) == (page.head.status != "Starting.")
    # A real run says that the reader may leave.
    assert bool(page.stages.leave_note) == (not simulated(name))
    whole = parse(draw(name))
    assert whole.one("body").attrs["data-refresh"] == "1"
    assert whole.all("noscript")  # without a script the page reloads itself
    assert main.one(id="run-body").attrs["data-kind"] == "live"


@pytest.mark.parametrize("name", [n for n in RUNS if not SAMPLES[n][2].live])
def test_a_run_that_ended_is_not_live(name):
    main, _ = drawn(name)
    assert "data-live" not in main.one(id="run-stages").attrs
    assert not [li for li in main.all("li", cls="stage-line") if "aria-current" in li.attrs]
    assert parse(draw(name)).one("body").attrs["data-refresh"] == "30"


@pytest.mark.parametrize("name", [n for n in RUNS if simulated(n)])
def test_a_simulated_run_never_looks_real(name):
    main, page = drawn(name)
    # One honest line, once, and the pill beside the title.
    (note,) = main.all(cls="simnote")
    assert note.text.startswith("Simulated. No box")
    assert note.one("a", cls="help").attrs["data-help"] == "demo"
    assert "Simulated" in [p.text for p in main.one(cls="band-title").all(cls="pill")]
    # Green stands for what was really done: in a simulated run, stage 1 at most.
    lines = main.all("li", cls="stage-line")
    done = [li.attrs["id"] for li in lines if li.attrs["data-state"] == "done"]
    assert set(done) <= {"stage-1"}
    assert not main.all(cls="run-measure")
    # Nothing is amber, and "attested" and "verified" are never said as done.
    assert not main.all(cls="is-released") and not amber(main)
    said = visible(main).lower()
    for never in ("attested", "signature verified", "signature valid", "left the box"):
        assert never not in said, never
    if page.output:
        # Sample values are marked once, beside the title, not on every value.
        marks = [p for p in main.all(cls="pill-sim") if p.text == "Sample values"]
        assert len(marks) == 1 and marks[0].inside("header")
        assert len(main.one(cls="run-output").all(cls="pill")) == 1
        # Each value has the hollow square: it did not leave a box.
        squares = main.one(cls="run-output").all(cls="hd")
        assert len(squares) == len(page.output.figures)
        assert all("hd-no" in square.classes for square in squares)


# ---------------------------------------------------------------- the output


def values(part: Node) -> list[tuple[str, str, str, str, str]]:
    """Each value of an output: its field, the value, how it was released, its type, its meaning.
    Up to three short ones stand side by side, more or a long one are the rows of a table."""
    found = []
    if part.all("table"):
        table = part.one("table", cls="run-values")
        heads = [th.text for th in table.one("thead").all("th", scope="col")]
        assert heads == ["Field", "Value", "Type", "Meaning"]
        for row in table.one("tbody").all("tr"):
            value, kind, meaning = row.all("td")
            assert "run-v" in value.classes and "run-type" in kind.classes
            as_text = "".join(n.text for n in value.all("small"))
            text = value.text.removesuffix(as_text) if as_text else value.text
            field = row.one("th", scope="row").one("code").text
            found.append((field, text, as_text, kind.text, meaning.text))
        return found
    for cell in part.one(cls="figs").all(cls="figc"):
        kind, _, as_text = cell.one(cls="fig-kind").text.partition(", ")
        meaning = "".join(p.text for p in cell.all(cls="fig-mean"))
        field = cell.one(cls="fig-name").one("code").text
        found.append((field, cell.one(cls="fig-v").text, as_text, kind, meaning))
    return found


def released(figures) -> list[tuple[str, str, str, str, str]]:
    return [
        (f.name, f.text, f.released_as or "", f.type, f.meaning if f.has_meaning else "")
        for f in figures
    ]


@pytest.mark.parametrize("name", RESULTS)
def test_the_output_is_every_released_value_with_its_field(name):
    main, page = drawn(name)
    out = page.output
    part = main.one("section", aria_labelledby="run-output-title")
    head = part.one("header", cls="card-head")
    assert head.one("h2").text == "Output"
    assert head.one("a", cls="info").attrs["data-help"] == "run-output"
    # The limits of a result stay one click away.
    limits = head.one("a", cls="help")
    assert limits.text == "Limits" and limits.attrs["data-help"] == "limits"
    # The field's name, the value exactly as released, its type, its meaning, in this order.
    assert values(part) == released(out.figures)
    long = any(len(f.text) > 24 for f in out.figures)
    assert bool(part.all("table")) == (len(out.figures) > 3 or long)
    assert "%" not in "".join(text for _, text, *_ in values(part))  # never a unit of our own
    assert part.one(cls="run-line").text.startswith(out.line)
    # The order of the page: the output stands before the stages and the record.
    titles = [h.text for h in main.one(id="run-body").all("h2")]
    assert titles == ["Output", "Stages", "Record"]
    # On paper the first line says what Snoopy is: it stands before the band.
    first = next(node for node in main.children if isinstance(node, Node))
    assert "run-about" in first.classes and first.text == page.about


def test_a_real_output_says_what_left_the_box_and_what_was_verified():
    main, page = drawn("result-real-l")
    part = main.one(cls="run-output")
    assert "is-released" in part.classes
    squares = part.all(cls="hd")
    assert len(squares) == len(page.output.figures) + 1  # one a value, one for the sentence
    assert not part.all(cls="hd-no")
    line = part.one(cls="run-line")
    assert line.one(cls="leaving").text == "These 3 values are everything that left the box."
    assert line.one(cls="run-line-verified").text == page.output.verified
    assert not main.all(cls="simnote") and not main.all(cls="pill-sim")
    assert [li.one(cls="stage-state").text for li in main.all("li", cls="stage-line")] == [
        "Done"
    ] * 5
    # A check that failed later: an alert above the values, nothing amber, nothing verified.
    main, _ = drawn("result-unverified-a")
    part = main.one(cls="run-output")
    order = [n for n in part.walk() if "run-alert" in n.classes or "figs" in n.classes]
    assert ["run-alert" in n.classes for n in order] == [True, False]
    assert order[0].attrs["role"] == "alert"
    assert order[0].text == "Verification failed. Do not rely on the values below."
    assert "is-released" not in part.classes and not amber(part)
    assert not part.all(cls="run-line-verified")
    assert "left the box" not in part.text


def test_many_values_are_a_table_and_one_is_large():
    main, page = drawn("result-many-values-a")
    rows = main.one("table").one("tbody").all("tr")
    assert len(rows) == 9
    assert any("agent-24" in row.text for row in rows)  # a long value is whole
    # A value without a meaning has an empty cell: the page makes up no words for it.
    assert rows[0].one("th").text == "record_count" and rows[0].all("td")[2].text == ""
    main, page = drawn("result-one-value-l")
    assert not main.all("table") and "figs-1" in main.one(cls="figs").classes
    assert values(main.one(cls="run-output")) == released(page.output.figures)
    assert len(page.output.figures) == 1


def test_the_first_view_of_a_finished_run_is_its_facts_and_its_values():
    """The band, the one line of a simulated run and the output: at most 125 words."""
    for name in ("result-demo-a", "result-real-l"):
        main, _ = drawn(name)
        seen = [main.one(id="run-head"), *main.all(cls="simnote"), main.one(cls="run-output")]
        count = sum(words(node) for node in seen)
        assert count <= 125, (name, count)


# ---------------------------------------------------------------- no result, and the record


@pytest.mark.parametrize("name", FAILED)
def test_a_run_without_a_result(name):
    main, page = drawn(name)
    found = page.failed
    block = main.one("section", cls="run-failed")
    title = block.one("h2")
    assert title.text == found.title and title.text.startswith("No result.")
    facts = block.one("dl")
    assert [dt.text for dt in facts.all("dt")] == ["What happened", "What came out", "What to do"]
    said = [dd.text for dd in facts.all("dd")]
    assert facts.all("dd")[0].one(cls="is-bad").text == found.happened  # the reason, in red
    assert found.happened in said[0] and said[1] == found.came_out and said[2] == found.to_do
    assert bool(facts.all("code")) == bool(found.code)
    assert not main.all(cls="run-output")
    assert bool(block.all(cls="run-alert")) == bool(found.unverified)
    if found.unverified:
        alert = block.one(cls="run-alert")
        assert alert.attrs["role"] == "alert" and alert.text == found.unverified
        rows = block.one("table").one("tbody").all("tr")
        assert [r.one("th").text for r in rows] == [f.name for f in found.figures]
        assert values(block) == released(found.figures)
        assert all("hd-no" in square.classes for square in block.all(cls="hd"))
        order = [n for n in block.walk() if n is alert or n.tag == "table"]
        assert order[0] is alert  # the values stand under the red line
    else:
        assert not block.all("table")
    assert [h.text for h in main.one(id="run-body").all("h2")] == [found.title, "Stages", "Record"]


@pytest.mark.parametrize("name", RUNS)
def test_the_record_of_a_run(name):
    main, page = drawn(name)
    part = main.one("section", cls="run-record")
    assert part.one("h2").text == "Record"
    facts = part.one("dl")
    labels = [dt.text for dt in facts.all("dt")]
    assert labels == ["Version", *(fact.label for fact in page.details), "Plan digest"]
    # The version that ran is an object link, by its name, with the arrow of one.
    version = facts.all("dd")[0].one(cls="obj")
    assert page.head.version.text in version.text
    assert version.attrs.get("href") == page.head.version.href
    for cell, fact in zip(facts.all("dd")[1:], page.details, strict=False):
        assert all(value in cell.text for value in fact.values) and fact.note in cell.text
    # The plan digest in full, with its copy button.
    assert "".join(part.one(cls="digest").text.split()) == page.digest.removeprefix("sha256:")
    copy = part.one("button")
    assert copy.attrs["data-copy-text"] == page.digest and copy.text.startswith("Copy")


# ---------------------------------------------------------------- paper


def test_paper_is_the_run_without_the_application():
    html = draw("result-demo-a")
    page = parse(html)
    links = [n for n in page.all("link") if "print.css" in (n.attrs.get("href") or "")]
    assert len(links) == 1 and links[0].attrs["media"] == "print"
    css = sheet("pages/print.css")
    assert re.search(r"@page\s*\{[^}]*size:\s*A4", css)
    assert "@media print" in css
    hidden = re.search(r"([^{}]*)\{\s*display: none !important;", css).group(1)
    for gone in (".btn", ".btn-icon", ".info", ".help", ".bar-acts", ".tex"):
        assert gone in [part.strip() for part in hidden.split(",")], gone
    assert re.search(r"\.run-about\s*\{[^}]*display: block", css)
    # Paper is light whatever the theme: the dark colours are for a screen only.
    tokens = sheet("tokens.css")
    light, *dark = re.split(r"(?=@media)", tokens)
    assert re.search(r":root, \[data-theme=\"light\"\]\s*\{\s*color-scheme: light", light)
    assert "color-scheme: dark" not in light and len(dark) == 2
    assert all(block.startswith("@media screen") for block in dark)
    # The frame of the application stays out: the sidebar, the top bar with the actions.
    base = sheet("base.css")
    paper = base[base.index("@media print") :]
    away = re.search(
        r"([^{}]*)\{\s*display: none !important;", paper[paper.index("}") + 1 :]
    ).group(1)
    assert {".side", ".topbar", ".panel"} <= {part.strip() for part in away.split(",")}
    # On the screen the first line of the paper is not shown.
    assert re.search(r"\.run-about\s*\{\s*display: none", sheet("pages/run.css"))
    assert not [
        n for n in parse(draw("new-run-demo-a")).all("link") if "print.css" in n.attrs["href"]
    ]


# ---------------------------------------------------------------- run.js


def test_run_js():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    done = subprocess.run(
        [node, str(HERE / "run.cjs"), str(ASSETS / "pages" / "run.js")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


def test_the_hooks_run_js_reads_are_the_ones_the_templates_write():
    script = (ASSETS / "pages" / "run.js").read_text()
    new_run = draw("new-run-box-l")
    for hook in ("data-period", "data-names", "data-start", "data-start-label", "data-month"):
        assert hook in new_run, hook
    assert "data-start-off" in draw("new-run-demo-a")
    assert "data-print" in draw("result-demo-a")
    for read in (
        "form[data-period]",
        "[data-start]",
        "[data-start-label]",
        "[data-start-off]",
        "dataset.month",
        "dataset.names",
        "[data-print]",
        "beforeprint",
        "afterprint",
        "product:updated",
    ):
        assert read in script, read
    for name in ("new-run-demo-a", "result-demo-a"):
        sources = [n.attrs.get("src", "") for n in parse(draw(name)).all("script")]
        assert any("pages/run.js" in src for src in sources)
    assert not isinstance(SAMPLES["new-run-demo-a"][2], views.RunPage)
