"""The design foundation: the kit's macros, the shell, the style sheets and ui.js.

A screen is tested with its own samples. Here: every macro draws, the shell holds the same
places for both roles, nothing breaks the content policy, text a stranger wrote stays text, the
colours can be read, and the files a page asks for are all in the folder."""

from __future__ import annotations

import re
import shutil
import subprocess
import typing
from dataclasses import replace
from pathlib import Path

import pytest
from jinja2 import nodes
from pages_html import parse, rules
from samples import MESSAGES, PART, SAMPLES, common

from server.config import UI_ROOT
from server.product import render, views, words
from server.product.pages import context

HERE = Path(__file__).resolve().parent
ASSETS = UI_ROOT / "assets" / "product"
TEMPLATES = render.TEMPLATES
KIT = sorted(name for name, part in PART.items() if part == "kit")
SHEETS = ("tokens.css", "base.css", "parts.css", "code.css", "kit.css", "juice.css")
# The foundation itself: nothing in it may break the content policy of the server.
FOUND_TEMPLATES = ("_ui.html", "_box.html", "_kit.html", "base.html", "bare.html")
FOUND_ASSETS = (*SHEETS, "ui.js", "icons.svg", "icon.svg")


def draw(name: str, theme: str = "dark") -> str:
    template, shell, page = SAMPLES[name]
    if shell is not None:
        shell = replace(shell, theme=theme)
    return render.draw(render.environment(), template, shell, page, MESSAGES.get(name), theme)


def sheet(name: str) -> str:
    """A style sheet without its comments."""
    return re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)


def styled() -> set[str]:
    """Every class a style sheet has a rule for."""
    found: set[str] = set()
    for name in SHEETS:
        found |= set(re.findall(r"\.(-?[a-zA-Z_][\w-]*)", re.sub(r"url\([^)]*\)", "", sheet(name))))
    return found


# ---------------------------------------------------------------- the samples


def test_the_kit_has_its_samples():
    assert {"kit-a", "kit-l", "kit-dialog-a", "kit-panel-a", "kit-bare", "kit-hostile"} <= set(KIT)
    assert SAMPLES["kit-bare"][1] is None
    assert {SAMPLES[name][1].org.party for name in ("kit-a", "kit-l")} == {"auditor", "lab"}


@pytest.mark.parametrize("name", KIT)
@pytest.mark.parametrize("theme", ["dark", "light", "system"])
def test_a_kit_sample_draws_and_keeps_the_rules(name, theme):
    html = draw(name, theme)
    page = parse(html)
    assert rules(page) == []
    assert page.one("html").attrs["data-theme"] == theme
    assert page.one("html").attrs["lang"] == "en-GB"
    assert len(page.all("main")) == 1 and page.one("main").attrs["id"] == "main"
    assert "data:" not in re.sub(r"\bdata-[\w-]+=", "", html).replace("metadata:", "")
    # Every address a page asks for is on this server.
    for node in page.walk():
        for attribute in ("src", "href", "action", "formaction"):
            at = node.attrs.get(attribute)
            if at and node.tag in ("script", "link", "img", "use", "form", "button", "source"):
                assert at.startswith(("/", "#", "?")) and not at.startswith("//"), at
    # A picture is named or hidden, never neither.
    for svg in page.all("svg"):
        assert svg.attrs.get("aria-hidden") == "true" or svg.attrs.get("aria-label"), svg.raw[:90]
    for button in page.all("button"):
        assert button.text.strip() or button.attrs.get("aria-label"), button.raw[:120]
    for link in page.all("a"):
        assert link.text.strip() or link.attrs.get("aria-label"), link.raw[:120]
    for field in [*page.all("input"), *page.all("textarea"), *page.all("select")]:
        if field.attrs.get("type") == "hidden":
            continue
        named = field.attrs.get("aria-label") or field.inside("label")
        ids = {label.attrs.get("for") for label in page.all("label")}
        assert named or field.attrs.get("id") in ids, field.raw[:120]


def test_markup_a_stranger_wrote_stays_text():
    html = draw("kit-hostile")
    page = parse(html)
    assert "<script>alert" not in html and 'onclick="x"' not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert not [node for node in page.all("script") if not node.attrs.get("src")]
    assert common.HOSTILE in page.one("h1").text or common.LONG.strip() in page.one("h1").text
    # The name of the organisation, the person and the box line of the shell too.
    side = page.one(cls="side")
    assert common.HOSTILE in side.text
    assert not side.all("b") and not side.all("script")


# ---------------------------------------------------------------- the macros

# The names and the first arguments that every template writes against.
PROMISED = {
    "icon": ["name", "size"],
    "seal": ["s", "size", "quiet"],
    "field": ["s", "side", "simulated"],
    "pill": ["p"],
    "obj": ["o", "block"],
    "child": ["href"],
    "crumbs": ["items"],
    "tabs": ["items", "label"],
    "action": ["a", "big"],
    "button": ["text", "look"],
    "help": ["h"],
    "link_out": ["l"],
    "disclosure": ["id", "title", "meta", "chip", "open"],
    "card": ["title", "note", "link"],
    "panel_body": ["title", "line", "close"],
    "dialog": ["id", "title", "open"],
    "confirm": ["d"],
    "message": ["m"],
    "empty": ["e"],
    "facts": ["rows"],
    "figure": ["f", "size"],
    "choice": ["name", "value", "checked", "off"],
    "text_field": ["name", "label", "value", "hint", "error"],
    "text_area": ["name", "label", "value", "error", "required"],
    "code_lines": ["hunks", "diff"],
    "excerpt": ["e"],
    "file_bar": ["f"],
    "month": ["d"],
    "bar": ["share"],
    "people": ["c"],
}
# The rest of the kit: marks and small parts, then what an object page is made of.
ADDED = """sprite mark seal_mark texture vtag digest box small_face simulated sim_note leaving
    chip copy check_line page_head quote event entry avatar comment thread_frame check period
    filters picker count flow_side stage_io leaves""".split()
ADDED += "version band readout info bars explorer_item hd out vals figs prog".split()


def macros() -> dict[str, list[str]]:
    env = render.environment()
    source = env.loader.get_source(env, "_ui.html")[0]
    tree = env.parse(source)
    return {m.name: [a.name for a in m.args] for m in tree.find_all(nodes.Macro)}


def test_the_promised_macros_keep_their_names_and_arguments():
    found = macros()
    for name, arguments in PROMISED.items():
        assert name in found, name
        assert found[name][: len(arguments)] == arguments, name
    assert not [name for name in ADDED if name not in found]
    # A macro nobody listed is one nobody promised to keep.
    assert not [n for n in found if n not in PROMISED and n not in ADDED and not n.startswith("_")]


def test_the_kit_page_calls_every_macro():
    """So the gallery shows each one, and a macro that stops drawing fails a test."""
    env = render.environment()
    text = env.loader.get_source(env, "_kit.html")[0]
    shell = env.loader.get_source(env, "base.html")[0] + env.loader.get_source(env, "bare.html")[0]
    inside = env.loader.get_source(env, "_ui.html")[0]
    never = []
    for name in macros():
        if name.startswith("_"):
            continue
        call = re.compile(rf"\b(?:ui\.)?{name}\(")
        if not re.search(rf"ui\.{name}\(", text + shell) and len(call.findall(inside)) < 2:
            never.append(name)
    assert never == []


def test_one_block_of_a_page_at_most_is_marked_as_yours():
    """Class "beam": what is yours to act on now has the cobalt edge. It is one block a page."""
    for name in KIT:
        lit = [node for node in parse(draw(name)).all(cls="beam") if not node.inside("dialog")]
        assert len(lit) == (1 if SAMPLES[name][2].beam == "card" else 0), name
        assert all("card" in node.classes for node in lit), name
    # When the main action is what is yours, nothing more is drawn for it: it is cobalt already.
    assert parse(draw("kit-l")).all("a", cls="btn-primary")
    parts = sheet("parts.css")
    assert re.search(r"\.beam\s*{\s*border-color:\s*var\(--blue\);\s*}", parts)
    # It is an edge, not a light that travels.
    everything = "".join(sheet(name) for name in SHEETS)
    assert not re.search(r"beam-ring|offset-path|@keyframes beam", everything)


# ---------------------------------------------------------------- the shell


@pytest.mark.parametrize("party", ["lab", "auditor"])
def test_the_shell_for_each_role(party):
    name = "kit-l" if party == "lab" else "kit-a"
    shell = SAMPLES[name][1]
    page = parse(draw(name))
    side = page.one(cls="side")
    # Who is signed in, and for whom.
    assert shell.org.name in side.one(cls="org").text
    assert shell.org.role in side.one(cls="org").text
    assert shell.person in side.one(cls="account").text
    # Five places, in this order, then how it works and settings.
    labels = [item.one(cls="nav-label").text.strip() for item in side.all(cls="nav-item")]
    assert labels == ["Home", "Plans", "Runs", "Data", "Activity", "How it works", "Settings"]
    hrefs = [item.attrs["href"] for item in side.all(cls="nav-item")]
    assert hrefs == [
        "/",
        "/plans",
        "/plan-runs",
        "/data",
        "/activity",
        "/how-it-works",
        "/settings",
    ]
    current = [
        item for item in side.all(cls="nav-item") if item.attrs.get("aria-current") == "page"
    ]
    assert [item.attrs["href"] for item in current] == ({"plans": ["/plans"]}.get(shell.active, []))
    # The counts live in parts the page refreshes by id.
    home, runs, box = (page.one(id=i) for i in ("nav-home", "nav-runs", "box-line"))
    for part in (home, runs, box):
        assert "data-live" in part.attrs
    assert (str(shell.needs) in home.text) == bool(shell.needs)
    assert (str(shell.running) in runs.text) == bool(shell.running)
    if shell.needs:
        assert home.one(cls="nav-count").attrs["aria-label"] == f"{shell.needs} things need you"
    if shell.running:
        assert runs.one(cls="nav-run").attrs["aria-label"] == f"{shell.running} run in progress"
        assert runs.one(cls="nav-run").one("span", cls="ring") and not runs.all("svg")
    # The box line says in words what the box is, and opens its help.
    assert box.text == shell.box.text
    assert box.tag == "a" and box.attrs["data-help"] == "box"
    assert box.attrs["href"] == "/how-it-works#box"  # where it leads without the script
    assert box.classes == ["boxnote", f"boxnote-{shell.box.state}"]
    assert box.one("use").attrs["href"] == "#i-box"
    # Only a box that was attested has its icon in the full ink.
    base = sheet("base.css")
    assert re.search(r"\.boxnote > \.ico\s*{\s*color:\s*var\(--ink-3\)", base)
    assert re.findall(r"\.boxnote-(\w+) > \.ico\s*{\s*color:\s*var\(--ink\)", base) == ["attested"]
    # The account menu: the theme, then sign out.
    menu = side.one(cls="account")
    assert menu.tag == "details" and "data-menu" in menu.attrs
    themes = menu.has("data-theme-set")
    assert [b.attrs["data-theme-set"] for b in themes] == ["dark", "light", "system"]
    assert [b.attrs["aria-pressed"] for b in themes] == ["true", "false", "false"]
    assert menu.one("form", action="/theme").attrs["method"] == "post"
    assert menu.one("form", action="/logout").attrs["method"] == "post"
    # The frame: a skip link first, the breadcrumb, one main, the panel, the announcer.
    first = page.one("body").all("a")[0]
    assert first.attrs["href"] == "#main" and "skip" in first.classes
    assert page.one(cls="topbar").one("nav", cls="crumbs").attrs["aria-label"] == "Breadcrumb"
    assert page.one("main").attrs["tabindex"] == "-1"
    assert "hidden" in page.one("aside", id="panel").attrs  # the script shows it
    assert page.one(id="announce").attrs["aria-live"] == "polite"
    assert page.one(id="message") is not None
    assert "data-refresh" in page.one("body").attrs
    # The tab's title and its icon.
    assert page.one("title").text == SAMPLES[name][2].frame.title
    icon = page.one("link", rel="icon")
    assert icon.attrs["href"].startswith("/assets/product/icon.svg")
    scripts = [node.attrs["src"].split("?")[0] for node in page.all("script")]
    assert scripts[:3] == [f"/assets/product/{name}.js" for name in ("juice", "ui", "flow")]


def test_the_shell_writes_the_theme_the_server_chose():
    for theme, scheme in (("dark", "dark"), ("light", "light"), ("system", "light dark")):
        page = parse(draw("kit-a", theme))
        assert page.one("html").attrs["data-theme"] == theme
        assert page.one("meta", name="color-scheme").attrs["content"] == scheme
        pressed = [
            b.attrs["data-theme-set"]
            for b in page.has("data-theme-set")
            if b.attrs["aria-pressed"] == "true"
        ]
        assert pressed == [theme]


def test_a_page_without_the_shell():
    page = parse(draw("kit-bare", "light"))
    assert not page.all(cls="side") and not page.all("aside")
    assert page.one("html").attrs["data-theme"] == "light"
    assert page.one("body").all("a")[0].attrs["href"] == "#main"
    scripts = [node.attrs["src"].split("?")[0] for node in page.all("script")]
    assert scripts == ["/assets/product/ui.js"]


def test_a_dialog_and_a_panel_the_server_drew():
    """Without the script, ?dialog= and ?step= still show what was asked for."""
    (dialog,) = [d for d in parse(draw("kit-dialog-a")).all("dialog") if "open" in d.attrs]
    assert not [d for d in parse(draw("kit-a")).all("dialog") if "open" in d.attrs]
    assert dialog.attrs["aria-labelledby"] == dialog.one("h2").attrs["id"]
    assert dialog.has("data-close")
    panel = parse(draw("kit-panel-a"))
    body = panel.one(id="panel-body")
    assert body.inside("main") and body.one("h2").text.strip()
    assert body.has("data-close")


# ---------------------------------------------------------------- no drawing stands for a thing


def macro(text: str, **given):
    env = render.environment()
    source = '{% import "_ui.html" as ui with context %}' + text
    return parse('<div id="drawn">' + env.from_string(source).render(**given) + "</div>")


def nothing(page) -> bool:
    """The macro printed no element and no text."""
    drawn = page.one(id="drawn")
    return not drawn.text.strip() and not [n for n in drawn.walk() if n is not drawn]


def test_a_version_is_named_never_drawn():
    """A version is its number and, where identity matters, its short digest in mono. The seal
    macro keeps its name and prints that."""
    digest = common.DIGEST[2].removeprefix("sha256:")
    short = digest[:8]
    lab = views.Seal(digest, "lab")
    # Large enough to have meant identity: the short digest. Under that: nothing.
    big = macro("{{ ui.seal(s, 64) }}", s=lab)
    assert big.one(cls="ver").text.strip() == short and not big.all("svg")
    assert nothing(macro("{{ ui.seal(s, 24) }}", s=lab))
    assert (
        macro("{{ ui.seal(s, 240, quiet=False, tray=True) }}", s=lab).one(cls="ver").text == short
    )
    # With a number it says so at every size.
    named = macro("{{ ui.seal(s, 24) }}{{ ui.seal(s, 40) }}", s=views.Seal(digest, "lab", 2))
    assert [n.text.strip() for n in named.all(cls="ver")] == ["v2", f"v2{short}"]
    # No version: nothing, not an outline.
    assert nothing(macro("{{ ui.seal(s, 96) }}", s=views.Seal(None)))
    # The macro for new work, and the tag with a title.
    one = macro("{{ ui.version(3, d) }}{{ ui.version(1) }}", d=common.DIGEST[2])
    assert [n.text for n in one.all(cls="ver")] == [f"v3{short}", "v1"]
    assert one.all(cls="ver")[0].one("code").text == short
    tag = macro('{{ ui.vtag(s, "Version 2", "Proposed today") }}', s=lab).one(cls="vtag")
    assert "Version 2" in tag.text and short in tag.text and not tag.all("svg")
    # Nothing in the kit page draws a seal, a tray, a coloured field or the box's cube.
    page = parse(draw("kit-a"))
    for gone in ("seal-svg", "seal-tray", "field", "field-ink", "fielded", "box-cell", "stage-box"):
        assert not page.all(cls=gone), gone
    assert not page.has("data-inks")
    assert not [n for n in page.all("link") if "/inks/" in n.attrs.get("href", "")]
    assert "draw_seal" not in render.GLOBALS and "inks_href" not in render.GLOBALS


def test_the_box_is_one_icon_and_simulated_never_looks_real():
    page = parse(draw("kit-a"))
    boxes = page.all(cls="face")
    # Every state of the box is still told apart by its attribute, and each is one icon.
    states = {box.attrs["data-state"] for box in boxes}
    assert states == set(typing.get_args(typing.get_type_hints(views.BoxFace)["state"]))
    for box in boxes:
        assert box.tag == "svg" and "ico" in box.classes
        assert [n.tag for n in box.walk()] == ["use"]
        simulated = box.attrs.get("data-sim") == "true"
        assert box.one("use").attrs["href"] == ("#i-box-sim" if simulated else "#i-box-solid")
        assert box.attrs["width"] in ("16", "20")
        if box.attrs.get("aria-hidden") != "true":
            assert ("simulated" in box.attrs["aria-label"]) == simulated
    assert {f.attrs.get("data-sim") for f in boxes} == {"true", None}
    # A simulated thing has its own edge, its own icon and its own word.
    parts = sheet("parts.css")
    for name in ("pill-sim", "simnote"):
        assert re.search(rf"\.{name}\s*{{[^}}]*border:\s*1px dashed", parts), name
    for name in ("pill", "pill-ok", "pill-now", "notice"):
        assert "dashed" not in re.search(rf"\.{name}(?: > \.ico)?\s*{{([^}}]*)}}", parts).group(1)
    for pill in page.all(cls="pill-sim"):
        assert pill.one("use").attrs["href"] == "#i-hatch"
    assert "Simulated" in page.all(cls="pill-sim")[0].text
    note = page.all(cls="simnote")[0]
    assert note.all("use")[0].attrs["href"] == "#i-hatch"
    # What goes in and what comes out are plain lines, with the true state of each.
    real, simulated = page.all(cls="stage")
    for stage in (real, simulated):
        assert stage.one(cls="io-in").one(cls="io-label").text.strip() == "Goes in"
        assert stage.one(cls="io-out").one(cls="io-label").text.strip() == "Comes out"
        assert not stage.all("svg", cls="face")
    assert "is-real" in real.one(cls="io-in").classes
    assert "is-hollow" in real.one(cls="io-out").classes  # nothing has come out yet
    assert "is-hollow" in simulated.one(cls="io-in").classes  # nothing was sent
    assert simulated.all(cls="pill-sim") and not real.all(cls="pill-sim")


@pytest.mark.parametrize("place", ["sidebar", "kit"])
def test_where_the_box_is_simulated_the_words_say_so(place):
    """The icon of a simulated box is the icon of a real one: what tells them apart is a word.
    Wherever the box is drawn for a server whose runs are simulated, the words beside it or its
    accessible name say "simulated". The figure of "How it works" is left out: it explains what
    a box does on any server, and the same page says in "This demo" that this one has none."""
    said, silent = 0, []
    for name, (_, shell, _) in SAMPLES.items():
        if "hostile" in name:
            continue  # a stranger's text stands where the product's own words would
        for use in parse(draw(name)).all("use"):
            if not use.attrs["href"].startswith("#i-box"):
                continue
            icon = use.parent
            if "icon-tile" in icon.parent.classes:
                continue  # the kit's list of every icon, each with its name
            if "face" in icon.classes:
                where, simulated = "kit", icon.attrs.get("data-sim") == "true"
            else:
                where = "sidebar" if "boxnote" in icon.parent.classes else "how"
                simulated = shell is None or shell.demo
            if where != place or not simulated:
                continue
            said += 1
            beside = f"{icon.attrs.get('aria-label', '')} {icon.parent.text}"
            if "simulated" not in beside.lower():
                silent.append((name, beside.strip()))
    assert said and silent == []


def test_the_product_writes_the_words_of_a_simulated_box():
    """The samples are made by hand: these are the words the server itself writes."""
    assert "simulated" in words.NO_BOX
    for state in typing.get_args(typing.get_type_hints(views.BoxFace)["state"]):
        assert context.face(state, True).label == context.face(state, False).label + " (simulated)"


def test_amber_is_only_what_leaves_the_box():
    """A solid amber square and an amber name: the value leaves the box, or it left. What did not
    has the hollow grey square and no amber."""
    real = macro('{{ ui.out("a") }}{{ ui.leaving("One value leaves") }}{{ ui.hd() }}')
    sample = macro('{{ ui.out("a", True) }}{{ ui.leaving("One would", True) }}{{ ui.hd(True) }}')
    assert len(real.all(cls="hd")) == len(sample.all(cls="hd")) == 3
    assert not real.all(cls="hd-no") and len(sample.all(cls="hd-no")) == 3
    assert sample.one(cls="out-no") and sample.one(cls="leaving-no")
    parts = sheet("parts.css")
    assert re.search(
        r"\.hd-no\s*{\s*background:\s*none;\s*border:\s*1px solid var\(--ink-3\)", parts
    )
    for name in ("out-no", "leaving-no"):
        assert re.search(rf"\.{name}\s*{{\s*color:\s*var\(--ink-2\);\s*}}", parts), name
    # No other part of the kit is amber.
    amber = {
        selector.strip()
        for sheet_name in SHEETS
        if sheet_name not in ("tokens.css", "kit.css")
        for selector in re.findall(r"([^{}]+){[^{}]*var\(--amber[^{}]*}", sheet(sheet_name))
    }
    assert amber == {".hd", ".out", ".leaving", ".leaves-head", ".tag-amber"}


def test_a_released_value_is_printed_whole_under_its_field():
    """A value is printed exactly as it was released, larger than all else, under the name of its
    field in mono behind the square. Its meaning and its type are plain text."""
    short = replace(SAMPLES["kit-a"][2].figures[0], text="0.071")
    middle = replace(short, name="b", text="1,234.56")
    long = replace(short, name="c", text="0.0714285714", released_as="released as 0.0714")
    figures = (short, middle, long)
    block = macro("{{ ui.figs(f) }}", f=figures).one(cls="figs")
    assert "figs-3" in block.classes
    cells = block.all(cls="figc")
    for cell, figure in zip(cells, figures, strict=True):
        assert cell.one(cls="fig-name").one("code").text == figure.name
        assert cell.one(cls="hd").classes == ["hd"]
        assert cell.one(cls="fig-v").text == figure.text
        assert cell.one(cls="fig-mean").text == figure.meaning
        kind = figure.type + (f", {figure.released_as}" if figure.released_as else "")
        assert cell.one(cls="fig-kind").text == kind
        assert not cell.all(cls="pill")
    # A longer value is set smaller, so that it stays whole.
    assert [cell.one("p", cls="fig").classes for cell in cells] == [
        ["fig"],
        ["fig", "fig-m"],
        ["fig", "fig-s"],
    ]
    tokens, parts = sheet("tokens.css"), sheet("parts.css")
    scale = {n: float(px) for n, px in re.findall(r"--fs-([a-z]+):\s*([\d.]+)px", tokens)}
    assert max(scale, key=scale.get) == "figure" and scale["figure"] == 56
    assert re.findall(r"([^{}]+){[^{}]*var\(--fs-figure\)", parts) == ["\n.fig "]
    sizes = [re.search(rf"\.fig-{n}\s*{{\s*font-size:\s*(\d+)px", parts).group(1) for n in "ms"]
    assert sizes == ["42", "28"]
    assert "overflow-wrap: anywhere" in re.search(r"\.fig-s\s*{([^}]*)}", parts).group(1)
    # In a row of a table: the value over its name, and how many more there are.
    row = macro("{{ ui.vals(f, True, 1, 2) }}", f=figures).one(cls="vals")
    assert [v.one("b").text for v in row.all(cls="val")] == ["0.071", "1,234.56", "+2"]
    assert [c.text for c in row.all("code")] == [short.name, "b"]
    assert len(row.all(cls="hd-no")) == 2  # a sample
    # The two readouts keep the value as it is too.
    one = macro('{{ ui.readout("12", "duration", unit="s", size="l") }}').one(cls="readout")
    assert (
        one.one(cls="readout-v").text == "12s" and one.one(cls="readout-label").text == "duration"
    )
    for size in ("poster", "figure", "small"):
        stat = macro("{{ ui.figure(f, size) }}", f=long, size=size).one(cls="stat")
        assert stat.one(cls="readout-v").text == long.text and stat.one("code").text == "c"
    # Figures keep one width everywhere, so that a column of them lines up.
    assert "font-variant-numeric: tabular-nums" in re.search(
        r"\nhtml\s*{([^}]*)}", sheet("base.css")
    ).group(1)


def test_only_what_acts_looks_like_it_acts():
    """A field's name, a type and a hint are plain text: no ground, no border."""
    base, parts = sheet("base.css"), sheet("parts.css")
    plain = ("hint", "tag", "t-meta", "stat-sub", "fig-kind", "fig-mean", "explorer-meta", "sub")
    rules_of = {name: rf"\.{name}\s*{{([^}}]*)}}" for name in plain}
    for name, pattern in {"chip": r"code\.chip\s*{([^}]*)}", **rules_of}.items():
        rule = re.search(pattern, base + parts).group(1)
        assert "background" not in rule and "box-shadow" not in rule and "border" not in rule, name
        assert "cursor" not in rule, name
    # A button has a ground, a border and the pointer. The quiet one gives up the first two until
    # it is pointed at. A pill has a ground and no pointer.
    button = re.search(r"\n\.btn\s*{([^}]*)}", parts).group(1)
    assert "border: 1px solid var(--" in button and "background: var(--" in button
    assert "cursor: pointer" in button
    for name in ("btn-primary", "btn-ghost:hover"):
        rule = re.search(rf"\.{name}\s*{{([^}}]*)}}", parts).group(1)
        assert "background: var(--" in rule, name
    danger = re.search(r"\.btn-danger\s*{([^}]*)}", parts).group(1)
    assert "background" not in danger and "border" not in danger  # it keeps those of a button
    for page in (parse(draw("kit-a")), parse(draw("kit-l"))):
        for name in ("btn-primary", "btn-ghost", "btn-danger"):
            assert all("btn" in node.classes for node in page.all(cls=name)), name
        assert all(pill.tag == "span" for pill in page.all(cls="pill"))
    pill = re.search(r"\n\.pill\s*{([^}]*)}", parts).group(1)
    assert "background: var(--block)" in pill and "cursor" not in pill


def test_the_band_the_explorer_and_the_chart():
    facts = (views.Fact("Version", ("v2 f795ebca",), code=True), ("Period", "December 2026"))
    band = macro(
        '{% call ui.band("Run 3", pills=(p,), facts=facts, actions=(a,), eyebrow="Subscription '
        'use", lead="One line.") %}<span id="more">x</span>{% endcall %}',
        p=views.Pill("Done", "ok"),
        facts=facts,
        a=views.Action("link", "Download report", "/r"),
    ).one("header", cls="band")
    # The texture is its ground, first and hidden: it stands for nothing.
    assert band.classes == ["band", "has-tex"]
    ground = [node for node in band.children if not isinstance(node, str)][0]
    assert ground.classes == ["tex"] and ground.attrs["aria-hidden"] == "true"
    # Its state is a word in a pill, never a colour alone.
    assert band.one("h1").text == "Run 3" and band.one(cls="pill-ok").text.strip() == "Done"
    assert band.one(cls="band-eyebrow").text == "Subscription use"
    assert band.one(cls="band-more").one(id="more") is not None
    assert band.one(cls="band-actions").one("a").attrs["href"] == "/r"
    labels = [(d.one("dt").text, d.one("dd").text) for d in band.one(cls="band-facts").all("div")]
    assert labels == [("Version", "v2 f795ebca"), ("Period", "December 2026")]
    assert "mono" in band.one(cls="band-facts").all("dd")[0].classes
    # A line of the explorer: a link with its place, never a button.
    item = macro(
        '{{ ui.explorer_item("Sessions", "?item=step-1", current=True, n="1", meta="python") }}'
    )
    link = item.one("a", cls="explorer-item")
    assert link.attrs["href"] == "?item=step-1" and link.attrs["aria-current"] == "true"
    assert (
        link.one(cls="explorer-n").text == "1" and link.one(cls="explorer-name").text == "Sessions"
    )
    # A bar a value, on one line; the tallest is the whole height; a zero has no bar and keeps
    # its place, so that a day without a session is seen as one.
    chart = macro(
        '{{ ui.bars([2, 0, 4], "Sessions a day", labels=("1", "3"), titles=("2", "0", "4")) }}'
    ).one("figure")
    svg = chart.one("svg")
    assert svg.attrs["role"] == "img" and svg.attrs["aria-label"] == "Sessions a day"
    bars = svg.all("rect", cls="chart-bar")
    assert [(b.attrs["x"], b.attrs["height"]) for b in bars] == [("3.33%", "42"), ("70.0%", "84")]
    assert [title.text for title in svg.all("title")] == ["2", "4"]
    assert svg.one("line", cls="chart-zero").attrs["x2"] == "100%"
    assert [s.text for s in chart.one("figcaption").all("span")] == ["1", "3"]
    empty = macro('{{ ui.bars([], "Nothing") }}').one("svg")
    assert empty.all("rect") == [] and empty.one("line", cls="chart-zero")
    # The information icon opens the help panel and has a name.
    info = macro("{{ ui.info(h) }}", h=views.HelpLink("About the output", "report")).one("a")
    assert info.attrs["data-help"] == "report" and info.attrs["aria-label"] == "About the output"
    assert info.attrs["href"] == "/how-it-works#report"


# ---------------------------------------------------------------- icons


def symbols(text: str) -> dict[str, str]:
    return dict(re.findall(r'<symbol id="i-([a-z0-9-]+)"[^>]*>(.*?)</symbol>', text, flags=re.S))


def test_the_sprite_of_the_page_is_the_sprite_file():
    inline = (TEMPLATES / "_ui.html").read_text()
    block = inline[inline.index("{# icons:start #}") : inline.index("{# icons:end #}")]
    file = (ASSETS / "icons.svg").read_text()
    assert symbols(block) == symbols(file) and len(symbols(file)) >= 60
    # One professional set (Tabler), with its licence beside it.
    licence = (ASSETS / "icons-LICENSE").read_text()
    assert licence.startswith("MIT License") and "Paweł Kuna" in licence
    assert "this permission notice shall be included in all" in licence
    # One stroke weight: no symbol sets its own, and the sheet evens out the two sizes of an
    # icon. A symbol is 24 units wide, and an icon asked at 20 px is drawn at 18.
    assert "stroke-width" not in file and "<g" not in file
    parts = sheet("parts.css")
    large = float(re.search(r"\n\.ico\s*{[^}]*stroke-width:\s*([\d.]+)", parts).group(1))
    small = float(re.search(r'\.ico\[width="16"\]\s*{\s*stroke-width:\s*([\d.]+)', parts).group(1))
    assert re.search(r'\.ico\[width="20"\]\s*{\s*width:\s*18px;\s*height:\s*18px', parts)
    assert abs(large * 18 / 24 - small * 16 / 24) < 0.05
    # In the sidebar 20 px, in text 16 px by default.
    shell = (TEMPLATES / "base.html").read_text()
    assert set(re.findall(r'ui\.icon\("[a-z-]+", (\d+)\)', shell)) == {"16", "20"}
    assert macros()["icon"] == ["name", "size", "cls"]
    assert "macro icon(name, size=16" in inline


def test_every_icon_a_template_names_is_in_the_sprite():
    drawn = set(symbols((ASSETS / "icons.svg").read_text()))
    asked: set[str] = set()
    for path in sorted(TEMPLATES.glob("*.html")):
        text = path.read_text()
        asked |= set(re.findall(r'(?:ui\.)?icon\(\s*"([a-z0-9-]+)"', text))
        asked |= set(re.findall(r'href="#i-([a-z0-9-]+)"', text))
        asked |= set(re.findall(r'mark="([a-z0-9-]+)"', text))
    assert asked and not sorted(asked - drawn)
    # The icons the view models name: a pill's tone, an object's kind, a message's tone.
    page = parse(draw("kit-a") + draw("kit-l"))
    used = {node.attrs["href"][3:] for node in page.all("use")}
    assert not sorted(used - drawn)


# ---------------------------------------------------------------- the content policy


@pytest.mark.parametrize("name", FOUND_TEMPLATES)
def test_a_template_has_no_inline_style_or_script(name):
    text = (TEMPLATES / name).read_text()
    assert not re.search(r"\sstyle\s*=", text)
    assert not re.search(r"<style\b", text)
    assert not re.search(r"\son[a-z]+\s*=\s*[\"']", text)
    assert not re.search(r"<script(?![^>]*\bsrc=)", text)
    assert not re.search(r"https?://|(?<![:\w])//[a-z]", re.sub(r'xmlns(:\w+)?="[^"]*"', "", text))
    assert "data:image" not in text and "javascript:" not in text


@pytest.mark.parametrize("name", FOUND_ASSETS)
def test_an_asset_asks_nothing_of_another_host(name):
    text = (ASSETS / name).read_text()
    if name.endswith(".css"):
        text = sheet(name)
        assert "@import" not in text
        for at in re.findall(r"url\(\s*[\"']?([^\"')]+)", text):
            assert at.startswith("/assets/product/") or (
                at.startswith("fonts/") and name == "tokens.css"
            ), at
            file = ASSETS / at.removeprefix("/assets/product/")
            assert file.is_file(), at
    if name.endswith(".svg"):
        text = re.sub(r'xmlns(:\w+)?="[^"]*"', "", text)
        assert "<script" not in text and "<style" not in text and " style=" not in text
    if name.endswith(".js"):
        text = re.sub(r"//[^\n]*", "", text)
        assert not re.search(
            r"\b(eval|innerHTML|outerHTML|insertAdjacentHTML|document\.write)\b", text
        )
        assert "localStorage" not in text and "sessionStorage" not in text
        assert ".style." not in text and 'setAttribute("style"' not in text
    assert not re.search(r"https?://", text), name
    assert not re.search(r"url\(\s*[\"']?data:", text) and "data:image" not in text


def test_the_textures_are_small_pictures_on_the_pixel_grid():
    """Three pictures of one mosaic of small squares, for the light theme, the dark one and the
    cobalt block: each an indexed PNG of a few kilobytes, in the blues of the product."""
    folder = ASSETS / "img"
    pictures = ["mosaic-cobalt.png", "mosaic-night.png", "mosaic-paper.png"]
    assert sorted(path.name for path in folder.glob("*.png")) == pictures
    # The other files are the mark and the still picture of the sign in page, one for each theme.
    others = {path.name for path in folder.iterdir()} - set(pictures)
    assert others == {"mark.svg", "veil-dark.webp", "veil-light.webp"}
    tokens, parts = sheet("tokens.css"), sheet("parts.css")
    shown = re.search(r"\.tex::before, \.tex::after\s*{([^}]*)}", parts).group(1)
    across, down = map(
        int, re.search(r"var\(--tex\) 0 0 / (\d+)px (\d+)px no-repeat", shown).groups()
    )
    for name in pictures:
        data = (folder / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) < 8_000, name
        width, height = (int.from_bytes(data[at : at + 4], "big") for at in (16, 20))
        assert data[25] == 3 and b"tRNS" in data, name  # indexed, and one entry is "nothing"
        at = data.index(b"PLTE")
        inks = data[at + 4 : at + 4 + int.from_bytes(data[at - 4 : at], "big")]
        used = {tuple(inks[i : i + 3]) for i in range(0, len(inks), 3)} - {(0, 0, 0)}
        assert 2 <= len(used) <= 5, name  # flat squares: no ramp of half tones
        # It means nothing, so it is never the colour of something that does.
        assert all(blue >= red and blue >= green for red, green, blue in used), name
        # Two pixels of the file for one of the page: the squares keep their edges.
        assert (width, height) == (2 * across, 2 * down), name
    # It holds two pictures, one over the other: the ground, then the few bright squares.
    assert f"height: {down // 2}px" in shown
    assert re.search(rf"\.tex::after\s*{{\s*background-position:\s*0 -{down // 2}px", parts)
    # A theme has its own, and nothing that is read stands on it.
    assert tokens.count("mosaic-paper.png") == 1 and tokens.count("mosaic-night.png") == 2
    assert "pointer-events: none" in re.search(r"\n\.tex\s*{([^}]*)}", parts).group(1)
    assert re.search(r"\.has-tex > \.band-top > \.band-main[^{]*{\s*max-width:\s*62%", parts)
    everything = "".join(sheet(name) for name in SHEETS)
    assert "blur(" not in everything and ".svg" not in everything
    assert not re.search(r"body::after", sheet("base.css"))  # no grain over the page
    assert not re.search(r"\.card::after", parts)  # no corner ticks


# ---------------------------------------------------------------- fonts


def test_the_fonts_and_their_licences():
    fonts = ASSETS / "fonts"
    faces = {path.name for path in fonts.glob("*.woff2")}
    # One sans and one mono, each with its Latin Extended part.
    assert {
        re.match(r"(uncut-sans|commit-mono)-(latin|extra)-", name).group(1) for name in faces
    } == {
        "uncut-sans",
        "commit-mono",
    }
    licences = {"LICENSE-uncut-sans.txt", "LICENSE-commit-mono.txt"}
    for licence in licences:
        assert "SIL OPEN FONT LICENSE" in (fonts / licence).read_text().upper()
    # The faces of earlier designs are gone, and no sheet names them.
    assert {path.name for path in fonts.iterdir()} == faces | licences
    everything = "".join(sheet(name) for name in SHEETS)
    gone = r"geist|jetbrains|mona|snoopy-sans|bricolage|saira|hanken|martian|font-stretch"
    assert not re.search(gone, everything, flags=re.I)
    # Titles are set in the interface's own family, at 500: no display face.
    tokens, base = sheet("tokens.css"), sheet("base.css")
    assert re.search(r'--sans:\s*"Uncut Sans"', tokens)
    assert re.search(r'--mono:\s*"Commit Mono"', tokens) and "--display" not in tokens
    title = re.search(r"\.t-title\s*{([^}]*)}", base).group(1)
    assert "font-weight: var(--w-medium)" in title and "font-family" not in title
    assert re.search(r"--w-medium:\s*500", tokens)
    for name in ("base.html", "bare.html"):
        text = (TEMPLATES / name).read_text()
        preloaded = re.findall(r'rel="preload" href="/assets/product/fonts/([\w.-]+)"', text)
        assert preloaded == [
            "uncut-sans-latin-wght-normal.woff2",
            "commit-mono-latin-wght-normal.woff2",
        ]
        assert set(preloaded) <= faces
    # Each face a sheet loads is a file here, loaded once.
    loaded = loaded_faces()
    assert len(loaded) == len(set(loaded)) and set(loaded) <= faces


def loaded_faces() -> list[str]:
    return re.findall(r"url\(\s*[\"']?(?:/assets/product/)?fonts/([\w.-]+)", sheet("tokens.css"))


def test_no_font_file_is_shipped_and_never_loaded():
    faces = {path.name for path in (ASSETS / "fonts").glob("*.woff2")}
    assert sorted(faces - set(loaded_faces())) == []


# ---------------------------------------------------------------- the style sheets

# Names with no rule of their own: the look a part has by default, and names a script, a page's
# own sheet or a test may hang on.
PLAIN = {"boxnote-none", "brand-name", "entry", "explorer-amber", "fig-say"}
PLAIN |= {f"entry-{kind}" for kind in ("proposed", "replaced", "review")}
# The table of runs, the output and the stages of a run, drawn by the macros of their pages.
PLAIN |= {"runs-r", "runs-c-state", "runs-c-out", "run-output", "run-line", "stages"}
# Macros that only the kit page still calls, and what they write without a rule.
RETIRED = {
    "child": "card-child card-chev",
    "figure": "stat stat-value stat-as stat-sample stat-figure stat-poster stat-small",
    "readout": "readout-l readout-m readout-s",
    "flow_side": "io-in io-out io-label io-figure io-state is-real is-hollow",
    "stage_io": "stage-io",
    "leaves": "leaves leaves-list leaves-note",
    "month": "days",
    "period": "period-head period-month period-figs period-note",
    "seal": "seal",
    "vtag": "vtag ver-d",
}


def every_rule() -> set[str]:
    """Every class with a rule in any sheet of the product, those of one page included."""
    text = "".join(sheet(str(path.relative_to(ASSETS))) for path in sorted(ASSETS.rglob("*.css")))
    return set(re.findall(r"\.(-?[a-zA-Z_][\w-]*)", re.sub(r"url\([^)]*\)", "", text)))


def drawn_classes() -> tuple[set[str], set[str]]:
    """The classes on the kit pages: those the macros and the shell write, then those that only
    the kit page's own specimens write."""
    written: set[str] = set()
    for name in KIT:
        for node in parse(draw(name)).walk():
            if node.inside("svg") and node.tag != "svg":
                continue  # the inside of a drawing
            written |= set(node.classes)
    kit = (TEMPLATES / "_kit.html").read_text()
    kept = "".join(
        (TEMPLATES / name).read_text() for name in ("_ui.html", "base.html", "bare.html")
    )
    kept = re.sub(r"{#.*?#}", "", kept, flags=re.S)
    named = {
        word
        for value in re.findall(r'\b(?:class|cls)="([^"]*)"', kit)
        for word in re.findall(r"[a-zA-Z][\w-]*", value)
    }
    named |= set(re.findall(r'ui\.icon\("[a-z-]+", \d+, "([\w-]+)"\)', kit))
    specimens = {
        name
        for name in written & (named | {c for c in written if c.startswith("st-")})
        if not re.search(rf"(?<![\w.-]){re.escape(name)}(?![\w-])", kept)
    }
    return written - specimens, specimens


def test_every_class_the_kit_writes_has_a_rule():
    have = every_rule()
    written, _ = drawn_classes()
    # Pygments' short names are in code.css; a token with no colour of its own is plain text.
    written = {c for c in written if not re.fullmatch(r"[a-z][a-z0-9]?[a-z0-9]?", c) or c in have}
    retired = {name for names in RETIRED.values() for name in names.split()}
    # "dialog-wide" has no rule and no page asks for it: checked at the end.
    assert sorted(written - have - PLAIN - retired - {"dialog-wide"}) == []
    # A name is on a list only while it is written and has no rule.
    assert not sorted((PLAIN | retired) & have) and not sorted((PLAIN | retired) - written)
    # What stands on the second list is drawn on no page of the product.
    pages = "".join(
        path.read_text()
        for path in sorted(TEMPLATES.glob("*.html"))
        if path.name not in ("_ui.html", "_kit.html")
    )
    assert not [name for name in RETIRED if re.search(rf"\bui\.{name}\(", pages)]
    assert not re.search(r"\bdialog\([^%]*\bwide=", pages)


def test_the_specimens_of_the_kit_page_are_drawn_with_classes_that_exist():
    """The kit page shows how a part looks: a specimen whose classes have no rule shows nothing
    of the product."""
    _, specimens = drawn_classes()
    named = {"kit-panel", "stage"}  # they name a block and draw nothing
    assert sorted(specimens - every_rule() - named) == []


def test_motion_stops_when_asked_and_focus_shows():
    base, parts, code = sheet("base.css"), sheet("parts.css"), sheet("code.css")
    # One rule ends all motion, on every element, whichever sheet asked for it.
    end = re.search(r"@media \(prefers-reduced-motion: reduce\)\s*{(.*?})\s*}", base, flags=re.S)
    selector, rule = end.group(1).strip().rstrip("}").split("{")
    assert selector.strip() == "*, *::before, *::after"
    assert "animation: none !important" in rule and "transition: none !important" in rule
    # What moves by itself is in juice.css, inside the question whether it may. The other sheets
    # only pass from one colour or place to the next.
    juice = sheet("juice.css")
    guard = "@media screen and (prefers-reduced-motion: no-preference) {"
    assert juice.count(guard) == 1
    before, inside = juice.split(guard)
    depth, at = 1, 0
    while depth:
        depth += {"{": 1, "}": -1}.get(inside[at], 0)
        at += 1
    for text in (before, inside[at:], base.replace(end.group(0), ""), parts, code):
        assert not re.search(r"\banimation\b|@keyframes", text)
    assert "@keyframes" in inside[:at]
    assert re.search(r":focus-visible\s*{[^}]*outline:\s*2px solid var\(--blue\)", base)
    # Where the outline is taken away, something else shows the focus: the whole row for a link
    # that covers its row, a line of its own for a line number. A place the script moves the
    # focus to (the main column, a title) shows none.
    everything = base + parts + code
    taken = [
        rule.split("{")[0].strip()
        for rule in re.findall(
            r"[^{}]+{[^{}]*(?:outline:\s*(?:none|0)\b|all:\s*unset)[^{}]*}", everything
        )
    ]
    assert taken == ['main:focus, [tabindex="-1"]:focus', ".table-link:focus-visible", ".ln-btn"]
    ring = r"\s*{[^}]*outline:\s*2px solid var\(--blue\)"
    for selector in (r"\.table-link:focus-visible::after", r"\.ln-btn:focus-visible"):
        assert re.search(selector + ring, everything), selector
    assert re.search(r"\.table-link::after\s*{[^}]*position: absolute; inset: 0", parts)
    # A radio is hidden under its card: the card shows the focus.
    assert re.search(
        r"\.choice:has\(input:focus-visible\), \.period:has\(input:focus-visible\)" + ring, parts
    )
    # A field has the ring whenever it is written in.
    assert re.search(r"\.input:focus, \.textarea:focus" + ring, parts)
    # A page still reads with scripts off, and prints.
    assert "@media print" in base


LIGHT = ':root, [data-theme="light"] {'
SYSTEM = '@media screen and (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {'
DARK = '@media screen { [data-theme="dark"] {'


def tokens_of(start: str) -> dict[str, str]:
    """The tokens of one theme, by name."""
    text = sheet("tokens.css")
    assert text.count(start) == 1, start
    block = text[text.index(start) + len(start) :]
    return dict(re.findall(r"--([\w-]+):\s*([^;]+);", block[: block.index("}")]))


def test_the_three_themes_of_the_tokens():
    """Light, dark, and the system's choice. Each names every colour; paper is always light."""
    text = sheet("tokens.css")
    for start, scheme in ((LIGHT, "light"), (SYSTEM, "dark"), (DARK, "dark")):
        assert text[text.index(start) + len(start) :].split(";")[0].strip() == (
            f"color-scheme: {scheme}"
        )
    light, system, dark = tokens_of(LIGHT), tokens_of(SYSTEM), tokens_of(DARK)
    assert system == dark  # the dark theme is one, however it was asked for
    assert set(light) == set(dark) and not [n for n in light if n[:2] == "t-"]
    assert all(light[n] != dark[n] for n in ("frame", "sheet", "block", "line", "ink", "blue"))
    # The one colour is the brand's cobalt; in the dark theme its light, periwinkle, is the ink.
    assert light["blue-solid"] == dark["blue-solid"] == light["blue-ink"] == "#1B3BFF"
    assert dark["blue-ink"] == "#93A5FF"
    # No colour is written outside a theme, so that none is left behind by one.
    rest = text[: text.index(LIGHT)]
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|rgba?\(", rest)


# ---------------------------------------------------------------- contrast


def colour(value: str) -> tuple[float, float, float, float]:
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        return (*(int(h[i : i + 2], 16) for i in (0, 2, 4)), 1.0)
    r, g, b, a = (float(x) for x in re.fullmatch(r"rgba\(([^)]+)\)", value).group(1).split(","))
    return (r, g, b, a)


def token(name: str, theme: str) -> tuple[float, float, float, float]:
    return colour(tokens_of(LIGHT if theme == "light" else DARK)[name])


def over(top, base):
    return (*(top[i] * top[3] + base[i] * (1 - top[3]) for i in range(3)), 1.0)


def luminance(c) -> float:
    def part(v: float) -> float:
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * part(c[0]) + 0.7152 * part(c[1]) + 0.0722 * part(c[2])


def ratio(a, b) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


SURFACES = ("frame", "sheet", "block", "band", "well", "control")
REACHED = ("row-hover", "lift")  # under the pointer: a row of a block, a place on the frame
CHOSEN = ("chosen", "blue-wash")
CODE = ("c-text", "c-key", "c-name", "c-str", "c-num", "c-note", "c-punct")
PAIRS = [  # the text, then its ground
    *[(ink, g) for ink in ("ink", "ink-2", "ink-3") for g in (*SURFACES, *REACHED, *CHOSEN)],
    *[(ink, g) for ink in ("ink", "ink-2") for g in ("green-wash", "red-wash", "control-hover")],
    ("ink", "control-press"),
    *[("blue-ink", g) for g in (*SURFACES, *REACHED, *CHOSEN)],  # a link, what is yours
    *[("on-blue", g) for g in ("blue-solid", "blue-hover", "blue-press")],  # the main action
    # An outcome, and what leaves the box.
    *[(c, g) for c in ("green", "red", "amber-ink") for g in ("sheet", "block", "band", "well")],
    *[(c, "row-hover") for c in ("green", "red", "amber-ink")],
    *[("amber-ink", g) for g in ("blue-wash", "control-hover")],  # a value in the explorer
    ("green", "green-wash"),
    ("red", "red-wash"),
    # Code: a line, an added or removed one with its sign, the line a claim points at.
    *[(c, g) for c in CODE for g in ("well", "add", "del", "blue-wash")],
    ("green", "add"),
    ("red", "del"),
    ("ink", "blue-wash"),
]


def unreadable(pairs, theme: str) -> list[tuple]:
    """The pairs under 4.5 to 1."""
    found = [
        (*pair, round(ratio(token(pair[0], theme), token(pair[1], theme)), 2)) for pair in pairs
    ]
    return [pair for pair in found if pair[-1] < 4.5]


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_text_can_be_read_on_its_ground(theme):
    """4.5 to 1 for every pair of tokens the kit puts text on."""
    assert unreadable(PAIRS, theme) == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_lines_being_chosen_can_be_read(theme):
    """A wash lies over them. The two quiet inks of the code go up a step there."""
    assert re.search(
        r"\.ln\.is-picked\s*{\s*--c-note:\s*var\(--ink-2\);\s*--c-punct:\s*var\(--ink-2\)",
        sheet("code.css"),
    )
    inks = [c for c in CODE if c not in ("c-note", "c-punct")] + ["ink-2", "ink"]
    low = []
    for ground in ("well", "add", "del"):
        under = over(token("pick", theme), token(ground, theme))
        low += [(ink, ground) for ink in inks if ratio(token(ink, theme), under) < 4.5]
    assert low == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_changed_word_of_code_can_be_read(theme):
    """A word that changed has a stronger ground than its line. The paler colours go up to the
    full ink on it: those that do not must be readable as they are."""
    css = sheet("code.css")
    raised = re.search(r"\.ln :is\(mark, \.dw\) :is\(([^)]*)\)[^{]*{\s*color:\s*var\(--ink\)", css)
    raised = {name.strip() for name in raised.group(1).split(",")}
    inks = {"c-text", "ink"}
    for names, ink in re.findall(r"([^{}]*){\s*color:\s*var\(--(c-[a-z]+|red)\)", css):
        shorts = set(re.findall(r"\.highlight (?:span)?(\.[a-z0-9]+)", names))
        if shorts - raised:
            inks.add(ink)
    pairs = [(ink, ground) for ink in sorted(inks) for ground in ("add-mark", "del-mark")]
    assert unreadable(pairs, theme) == []


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_the_small_words_of_the_explorer_can_be_read_under_the_pointer(theme):
    """A line of the explorer changes its ground when it is pointed at, and its small words at
    the right ("python", "number") take a stronger ink with it."""
    parts = sheet("parts.css")
    ground = re.search(r"\.explorer-item:hover\s*{\s*background:\s*var\(--([\w-]+)\)", parts).group(
        1
    )
    ink = re.search(
        r"\.explorer-item:hover \.explorer-meta\s*{\s*color:\s*var\(--([\w-]+)\)", parts
    ).group(1)
    assert unreadable([(ink, ground)], theme) == []


# ---------------------------------------------------------------- ui.js


def test_ui_js():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not installed")
    done = subprocess.run(
        [node, str(HERE / "ui.cjs"), str(ASSETS / "ui.js")],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"


def test_the_hooks_ui_js_listens_for_are_the_ones_the_templates_write():
    script = (ASSETS / "ui.js").read_text()
    written = "".join((TEMPLATES / name).read_text() for name in FOUND_TEMPLATES)
    for hook in (
        "data-theme-set",
        "data-menu",
        "data-nav-toggle",
        "data-dialog",
        "data-close",
        "data-help",
        "data-copy-text",
        "data-copy-link",
        "data-copy",
    ):
        assert hook in written, hook
        key = "".join(
            w.title() if i else w for i, w in enumerate(hook.removeprefix("data-").split("-"))
        )
        assert hook in script or f"dataset.{key}" in script or f"data.{key}" in script, hook
    # ui.js still listens for "data-panel", a step that opened in the side panel: nothing writes it.
    assert not [at.name for at in TEMPLATES.glob("*.html") if "data-panel" in at.read_text()]
    for gone in ("data-open-dialog", "data-close-dialog", "data-tip", "data-menu-close"):
        assert gone not in written and gone not in re.sub(r"//[^\n]*", "", script)
    assert 'id="panel"' in written and 'getElementById("panel")' in script
    assert 'id="announce"' in written and 'getElementById("announce")' in script
