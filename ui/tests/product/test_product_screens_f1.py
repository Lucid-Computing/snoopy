"""The pages around the plan, drawn from their samples: Sign in, Home, Plans, Connect a
repository, Runs, Data, Activity, Settings, How it works, the help topics and the plain pages.

What is held here is what a reader sees and can do: every sample draws in the three themes and
keeps the page rules; the movement rules (a row of a table is one link, an object link leads
elsewhere, the rest opens in place); the words of an empty state and of a refusal; a simulated
run that never looks like a real one; text a stranger wrote that stays text; and the style
sheets and the script of these pages. Nothing here is a drawing: a version is its number and its
digest, a value stands over its name, the box is one of three parts on "How it works".

Three signs have one meaning each. A solid amber square: it leaves the box, or it left. A hollow
grey square: a simulated run, nothing left. The one cobalt block of a page (class "beam"): what
needs the reader now. A page has at most one main button (class "btn-primary")."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from pages_html import parse, rules
from samples import MESSAGES, PART, SAMPLES, common

from server.config import UI_ROOT
from server.product import render

ASSETS = UI_ROOT / "assets" / "product"
TEMPLATES = render.TEMPLATES
F1 = sorted(name for name, part in PART.items() if part == "f1")
MINE = (
    "login.html home.html plans.html connect.html runs.html data.html activity.html settings.html"
    " how.html help.html plain.html _topic.html _activity.html _runrow.html"
    " _plancard.html"
).split()
SHEETS = tuple(f"pages/{name}.css" for name in ("simple", "home", "help", "runs", "data"))
LINKED = {  # the sheets of a page, after the kit's and before those of the movement
    "login.html": ["simple", "signin"],
    "home.html": ["simple", "runs", "home"],
    "connect.html": ["simple", "plan"],
    "runs.html": ["simple", "runs"],
    "data.html": ["data"],
    "how.html": ["simple", "help"],
}
TOPICS = ("journey", "plan", "seal", "signing", "box", "run", "data", "limits", "demo", "words")


def draw(name: str, theme: str = "dark") -> str:
    template, shell, page = SAMPLES[name]
    if shell is not None:
        shell = replace(shell, theme=theme)
    return render.draw(render.environment(), template, shell, page, MESSAGES.get(name), theme)


def read(name: str):
    return parse(draw(name))


def main(name: str):
    return read(name).one("main")


def sheet(name: str) -> str:
    return re.sub(r"/\*.*?\*/", "", (ASSETS / name).read_text(), flags=re.S)


def main_buttons(node) -> list[str]:
    """What the main buttons say. A page has one at most."""
    return [button.text for button in node.all(cls="btn-primary")]


def squares(node) -> list[bool]:
    """The squares before released values: True is amber, it left the box; False is hollow."""
    return ["hd-no" not in square.classes for square in node.all(cls="hd")]


def glyph(node) -> str:
    """The icon of a tag: "#i-alert"."""
    return node.one("use").attrs["href"]


def is_fragment(name: str) -> bool:
    return SAMPLES[name][0] == "help.html"


# ---------------------------------------------------------------- every sample, every theme


def test_there_is_a_sample_of_every_state():
    wanted = """login login-refused login-sso login-sso-refused
        home-first-l home-first-a home-needs-l home-needs-a home-reviewing-a home-changes-l
        home-agreed-a home-first-version-a home-nothing-l home-nothing-a
        home-running-a home-real-l home-many-a home-unreadable-l
        plans-l plans-a plans-states-a plans-empty-l plans-empty-a
        connect-form connect-refused connect-checking connect-failed-reach connect-failed-build
        connect-taken
        runs-a runs-two-plans-l runs-real-a runs-stopped-l runs-empty-l runs-empty-a
        data-l data-a data-empty-a
        activity-l activity-a activity-filter-empty-a activity-empty-l
        settings-l settings-a settings-forget-l how-demo-a how-box-l
        not-found-a not-found-out went-wrong-l not-sent-here-a locked""".split()
    assert set(wanted) <= set(F1)
    assert {f"help-{key}" for key in (*TOPICS, "check-seal")} <= set(F1)


@pytest.mark.parametrize("name", F1)
@pytest.mark.parametrize("theme", ["dark", "light", "system"])
def test_a_sample_draws_and_keeps_the_rules(name, theme):
    html = draw(name, theme)
    page = parse(html)
    assert rules(page, fragment=is_fragment(name)) == []
    assert "data:" not in re.sub(r"\bdata-[\w-]+=", "", html).replace("metadata:", "")
    if not is_fragment(name):
        assert page.one("html").attrs["data-theme"] == theme
        assert len(page.all("main")) == 1
    for node in page.walk():
        assert "target" not in node.attrs, "nothing opens a new window"
        for attribute in ("src", "href", "action", "formaction"):
            at = node.attrs.get(attribute)
            if at:
                assert at.startswith(("/", "#", "?")) and not at.startswith("//"), at
    for svg in page.all("svg"):
        assert svg.attrs.get("aria-hidden") == "true" or svg.attrs.get("aria-label"), svg.raw[:90]
    assert len(main_buttons(page)) <= 1, "one main action a page"
    for button in page.all("button"):
        assert button.text.strip() or button.attrs.get("aria-label"), button.raw[:120]
    for link in page.all("a"):
        # ui.obj names a link by its object; only the hostile samples hold one without a name.
        nameless = name.endswith("-hostile") and "obj" in link.classes
        assert link.text.strip() or link.attrs.get("aria-label") or nameless, link.raw[:120]
    ids = {label.attrs.get("for") for label in page.all("label")}
    for field in [*page.all("input"), *page.all("textarea"), *page.all("select")]:
        if field.attrs.get("type") != "hidden":
            named = field.attrs.get("aria-label") or field.inside("label")
            assert named or field.attrs.get("id") in ids, field.raw[:120]


@pytest.mark.parametrize("name", [name for name in F1 if name.endswith("-hostile")])
def test_markup_a_stranger_wrote_stays_text(name):
    html = draw(name)
    page = parse(html)
    assert "<script>alert" not in html and 'onclick="x"' not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert not [node for node in page.all("script") if not node.attrs.get("src")]
    assert not page.all("b", onclick="x")


# ---------------------------------------------------------------- the movement rules

HOME = [name for name in F1 if SAMPLES[name][0] == "home.html" and not name.endswith("hostile")]
VIEWS = [
    name
    for name in F1
    if SAMPLES[name][0] in ("home.html", "runs.html", "activity.html", "data.html")
]


@pytest.mark.parametrize("name", VIEWS)
def test_a_view_has_no_chevron_and_its_rows_end_with_an_object_link(name):
    """Home, Runs, Activity and Data list things that live elsewhere: an object link with its
    arrow leads there, never the chevron of a thing that is inside this one."""
    content = main(name)
    assert not content.all(cls="chev") and not content.all(cls="card-child")
    for surface in content.all(cls="leads"):
        blocks = surface.all("a", cls="obj-block")
        if not blocks:  # the object is gone: its name stands as text
            assert surface.all(cls="obj-gone") or name.endswith("hostile"), surface.text[:80]
            continue
        assert len(blocks) == 1 and blocks[0].attrs["href"].startswith("/")
        links = [a for a in surface.all("a") if a is not blocks[0]]
        nested = [a for a in links if not any(a in s.all("a") for s in surface.all(cls="leads"))]
        assert not nested, "one link a card, so that its whole surface leads there"


@pytest.mark.parametrize("name", ["plans-l", "plans-a", "plans-states-a"])
def test_a_plan_is_a_row_of_the_table_and_one_link(name):
    content = main(name)
    table = content.one("table", cls="table-rows")
    heads = [th.text for th in table.one("thead").all("th")]
    assert heads == ["Plan", "State", "Version", "Reads", "Steps", "Leaves the box", "Changed"]
    rows = table.one("tbody").all("tr")
    assert len(rows) == len(SAMPLES[name][2].cards)
    for row, given in zip(rows, SAMPLES[name][2].cards, strict=True):
        link = row.one("a")
        assert (link.text, link.attrs["href"]) == (given.obj.text, given.obj.href)
        assert "table-link" in link.classes and len(row.all("a")) == 1 and not row.all("button")
        assert given.title in row.text
        # The state is a word in its colour: blue for what is the reader's, red for a failure.
        pills = [(pill.text, pill.classes[1]) for pill in row.all(cls="pill")]
        assert pills == [(pill.text, f"pill-{pill.tone}") for pill in given.pills]
        said = [line.text for line in row.all(cls="is-bad")]
        assert said == ([given.failed] if given.failed else [])
        assert f"v{given.n}" in row.one(cls="ver").text and given.digest[:8] in row.text
        # What leaves the box stands behind the amber square, and nothing else in the row does.
        leaves = row.one(cls="plan-out")
        assert leaves.text == given.leaves and squares(leaves) == squares(row) == [True]
    assert not content.all(cls="obj") and not content.all("svg", cls="seal-svg")


@pytest.mark.parametrize("name", [name for name in F1 if not is_fragment(name)])
def test_no_page_here_has_tabs_and_each_has_its_message_place(name):
    page = read(name)
    assert not page.all("nav", cls="tabs")
    template, shell, _ = SAMPLES[name]
    if shell is not None or template == "login.html":
        assert len(page.all(id="message")) == 1


def test_home_s_section_headers_lead_to_the_sidebar_s_pages():
    content = main("home-nothing-a")
    heads = {a.text: a.attrs["href"] for a in content.all("a", cls="go")}
    assert heads == {
        "All plans": "/plans",
        "All runs": "/plan-runs",
        "All data": "/data",
        "All activity": "/activity",
    }
    titles = [h.text for h in content.all("h2")]
    assert titles == ["Latest output", "Plans", "Latest runs", "Data", "Activity"]


# ---------------------------------------------------------------- sign in


def test_sign_in_is_a_form_with_one_main_button():
    page = read("login")
    assert page.one("h1").text == "Sign in to Snoopy"
    form = page.one("form")
    assert (form.attrs["method"], form.attrs["action"]) == ("post", "/login")
    assert form.one("input", name="next").attrs["value"] == "/"
    assert {i.attrs["name"] for i in form.all("input")} == {"next", "username", "password"}
    assert form.one("button").text == "Sign in" and main_buttons(page) == ["Sign in"]
    assert "autofocus" in form.one("input", name="username").attrs
    half = page.one("section", cls="plain-login-half")
    assert half.one("form") is form
    assert half.one(cls="simnote").text == SAMPLES["login"][2].demo
    # The other half of the window is a decoration: no word, no control, hidden from a reader.
    veil = page.one(cls="veil")
    assert veil.attrs["aria-hidden"] == "true" and not veil.children
    assert not page.all("svg", cls="box") and not page.all(cls="fielded")
    assert not page.all(cls="side")


def test_a_refused_sign_in_says_so_once_above_the_button_and_keeps_the_name():
    html = draw("login-refused")
    page = parse(html)
    form = page.one("form")
    assert html.count("Unknown account or wrong password.") == 1
    assert form.one("p", role="alert").text == "Unknown account or wrong password."
    assert html.index("Unknown account or wrong password.") < html.index("<button")
    assert form.one("input", name="username").attrs["value"] == "bob"
    assert "autofocus" in form.one("input", name="password").attrs
    assert "autofocus" not in form.one("input", name="username").attrs
    assert "value" not in form.one("input", name="password").attrs


def test_single_sign_on_stands_in_place_of_the_form():
    for name in ("login-sso", "login-sso-refused"):
        page = read(name)
        given = SAMPLES[name][2]
        assert not page.all("input", name="password") and not page.all("form")
        start = page.one("a", cls="btn-primary")
        assert (start.text, start.attrs["href"]) == ("Sign in with WorkOS", given.start_href)
        swap = page.one("a", cls="btn-ghost")
        assert (swap.text, swap.attrs["href"]) == ("Sign in with a password", "/login/local")
        assert not page.all(cls="simnote")
    assert read("login-sso-refused").one("p", role="alert").text == given.error


# ---------------------------------------------------------------- Home


@pytest.mark.parametrize("name", HOME)
def test_home_says_what_needs_you_first(name):
    given = SAMPLES[name][2]
    page = read(name)
    assert page.one("h1").text == given.h1
    regions = [node.attrs["id"] for node in page.one("main").has("data-live")]
    assert regions == [
        "home-head",
        "home-needs",
        "home-latest",
        "home-waiting",
        "home-plans",
        "home-runs",
        "home-data",
        "home-activity",
    ]
    needs = page.one(id="home-needs")
    assert ("hidden" in needs.attrs) == (not given.needs and not given.first)
    cards = [node for node in needs.all("article")]
    assert [card.attrs["id"] for card in cards] == [n.key for n in given.needs]
    for card, n in zip(cards, given.needs, strict=True):
        link = card.one("a")
        assert link.attrs["href"] == n.obj.href and link.text == n.obj.text
        assert n.title in card.text and n.plan in card.text
        assert ("beam" in card.classes) == n.beam
        if n.quote:
            assert f"\u201c{n.quote}\u201d" in card.text
        if n.n:  # the version is named by its number and the start of its digest
            assert (f"v{n.n}" in card.one(cls="ver").text) and n.digest[:8] in card.text
        else:
            assert not card.all(cls="ver")
    # The first is a block with its state and the page's main button, the others are rows.
    assert ["home-need" in card.classes for card in cards] == [not i for i in range(len(cards))]
    assert ["row" in card.classes for card in cards] == [bool(i) for i in range(len(cards))]
    for card, n in zip(cards[:1], given.needs[:1], strict=True):
        pill = card.one(cls="pill")
        assert pill.text == "Needs you" and card.one("a", cls="btn-primary")
        said = ("pill-bad", "#i-alert") if n.failed else ("pill-you", "#i-eye")
        assert (pill.classes[1], glyph(pill)) == said, "a failure has its own sign"
    assert len(page.all(cls="beam")) == (1 if given.needs else 0)
    assert len(main_buttons(page)) == (1 if given.needs or given.connect else 0)
    drawings = ("seal-svg", "seal-tray", "hero", "fielded", "box")
    assert not [node for cls in drawings for node in page.one("main").all(cls=cls)]


@pytest.mark.parametrize("name", [name for name in HOME if SAMPLES[name][2].needs])
def test_each_thing_that_needs_you_says_its_line(name):
    """The line says why, or what to do: "Your organisation's signature no longer verifies. Sign
    it again." A title alone does not, whether the thing is the first or one of the others."""
    given = SAMPLES[name][2].needs
    cards = read(name).one(id="home-needs").all("article")
    silent = [n.title for card, n in zip(cards, given, strict=True) if n.line not in card.text]
    assert silent == []


def test_home_opens_on_the_latest_output_when_nothing_needs_you():
    """Its values are large, so what they are is said beside them: a hollow square and the word
    "Simulated" for a simulated run, the amber square for values that left the box."""
    for name, simulated in (("home-nothing-a", True), ("home-real-l", False)):
        given = SAMPLES[name][2]
        run = next(row for row in given.runs.rows if row.figures)
        assert run.simulated == simulated
        block = read(name).one(id="home-latest")
        assert "hidden" not in block.attrs and block.one("h2").text == "Latest output"
        link = block.one("a")
        assert (link.text, link.attrs["href"]) == (run.obj.text, run.obj.href)
        assert run.plan in block.text and run.period in block.text
        values = [(f.one(cls="fig-v").text, f.one("code").text) for f in block.all(cls="figc")]
        assert values == [(f.text, f.name) for f in run.figures]
        assert squares(block) == [not simulated] * len(run.figures)
        assert [p.text for p in block.all(cls="pill-sim")] == ["Simulated"] * simulated
    for name in ("home-needs-l", "home-agreed-a", "home-first-l"):
        block = read(name).one(id="home-latest")
        assert "hidden" in block.attrs and not block.text, name


def test_the_first_run_shows_the_journey_and_one_way_in():
    lab, auditor = read("home-first-l"), read("home-first-a")
    for page, name in ((lab, "home-first-l"), (auditor, "home-first-a")):
        given = SAMPLES[name][2]
        stops = page.all("li", cls="home-stop")
        assert [s.one("strong").text for s in stops] == [
            "Connect",
            "Propose",
            "Review",
            "Sign",
            "Run",
        ]
        assert [given.stops[i].line in s.text for i, s in enumerate(stops)] == [True] * 5
        assert [s.one(cls="stage-n").text for s in stops] == ["1", "2", "3", "4", "5"]
        assert [s.one(cls="home-stop-who").text for s in stops] == [s.who for s in given.stops]
        assert not page.one(cls="home-strip").all("a"), "the sequence leads nowhere"
        assert page.one("p", cls="t-lead").text == given.line
        for hidden in ("latest", "waiting", "plans", "runs", "activity"):
            assert "hidden" in page.one(id=f"home-{hidden}").attrs
        help_link = page.one(id="home-needs").one("a", cls="help")
        assert (help_link.text, help_link.attrs["data-help"]) == ("How Snoopy works", "journey")
    connect = lab.one(id="home-needs").one("a", cls="btn")
    assert (connect.text, connect.attrs["href"]) == ("Connect a repository", "/connect")
    assert "btn-primary" in connect.classes and main_buttons(lab) == ["Connect a repository"]
    yours = ["is-you" in stop.classes for stop in lab.all("li", cls="home-stop")]
    assert yours == [True, False, False, False, False]
    assert len(auditor.one(id="home-needs").all("a")) == 1  # the help link
    assert "This server holds no data that can be run." in auditor.one(id="home-data").text


def test_home_shows_runs_as_a_table_of_readouts_and_never_a_simulated_one_as_real():
    page = read("home-nothing-a")
    runs = page.one(id="home-runs")
    assert runs.one("header").one(cls="pill-sim").text == "Simulated on synthetic data"
    table = runs.one("table", cls="table-rows")
    heads = [th.text for th in table.one("thead").all("th")]
    assert heads == ["Run", "Period", "Version", "Output", "State", "When, UTC"]
    rows = table.one("tbody").all("tr")
    assert [r.one("a", cls="table-link").text for r in rows] == ["Run 3", "Run 2", "Run 1"]
    assert all(len(r.all("a")) == 1 for r in rows)
    first = rows[0]
    values = [(v.one("b").text, v.one("code").text) for v in first.all(cls="val")]
    assert values == [("0.071", "not_work_share"), ("28", "sessions"), ("No", "over_threshold")]
    assert squares(first) == [False] * 3, "a simulated value did not leave the box"
    assert "v1" in first.one(cls="ver").text and common.DIGEST[1][-64:][:8] in first.text
    assert first.one(cls="pill-ok").text == "Done" and first.attrs["data-state"] == "completed"
    said = rows[2].one(cls="runs-said")
    assert said.text == "Stopped at stage 1 of 5. A signature is not valid."
    assert "is-bad" in said.classes and rows[2].one(cls="pill-bad").text == "Failed"
    assert not rows[2].all(cls="val")
    # In the table no value is set as a figure: no display size, no drawing of a box or a seal.
    for gone in ("t-figure", "t-poster", "stat", "fig", "hatched", "box", "seal-svg"):
        assert not runs.all(cls=gone), gone
    running = read("home-running-a").one(id="home-runs").one("tbody").all("tr")[0]
    assert running.attrs["data-state"] == "running" and running.one(cls="pill-now")
    assert "Stage 3 of 5" in running.one(cls="runs-said").text
    bars = running.one(cls="prog")
    assert bars.attrs["aria-label"] == "Stage 3 of 5"
    assert [bar.classes for bar in bars.all("i")] == [["is-done"], ["is-done"], ["is-now"], [], []]
    real = read("home-real-l").one(id="home-runs")
    assert not real.all(cls="pill-sim") and squares(real) == [True] * 3
    empty = read("home-agreed-a").one(id="home-runs")
    assert "No run yet. A run starts once both organisations have signed a version." in empty.text
    assert not empty.all("table")


def test_home_draws_the_data_as_a_chart_of_days_and_the_totals_by_month():
    data = read("home-nothing-a").one(id="home-data")
    given = SAMPLES["home-nothing-a"][2].data[0]
    assert "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026" in data.text
    assert data.one(cls="home-source-line").one("code").text == "prod"
    # The chart has a scale, a bar for each day with a session, and the figure of each bar.
    top = [part.text for part in data.one(cls="chart-top").all("span")]
    assert top == ["Sessions a day", f"Most {given.most}"]
    chart = data.one("figure", cls="chart")
    assert [t.text for t in chart.one("figcaption").all("span")] == ["9 Nov 2026", "27 Dec 2026"]
    told = [d.text for d in given.days if d.sessions]
    assert [title.text for title in chart.one("svg").all("title")] == told
    assert len(chart.one("svg").all("rect", cls="chart-bar")) == len(told)
    named = "Sessions a day in prod, 9 Nov 2026 to 27 Dec 2026"
    assert chart.one("svg").attrs["aria-label"] == named and not chart.all("a")
    months = data.one("table", cls="home-months").one("tbody").all("tr")
    names = [m.one("th").children[0] for m in months]
    assert names == ["December 2026", "November 2026"]
    assert [m.all("td")[0].text for m in months] == ["28", "31"]
    assert "A run covered it" in months[1].text and "Not over yet" not in months[1].text
    assert "Not over yet" in months[0].text
    assert not data.all("a", cls="obj")
    none = read("home-agreed-a").one(id="home-data").one("table", cls="home-months")
    assert "No run yet" in none.text and "A run covered it" not in none.text
    # One row, one height: the two cards stretch, nothing aligns them to the top.
    assert not re.search(r"\.home-pair \{[^}]*align-items: start", sheet("pages/home.css"))
    assert re.search(r"\.home-pair \{[^}]*align-items: stretch", sheet("pages/home.css"))


def test_home_shows_the_same_timeline_as_activity_and_names_a_plan_only_among_several():
    one = read("home-nothing-a").one(id="home-activity")
    assert [h.text for h in one.one(cls="plain-day").all("h3")] == ["Today"]
    assert len(one.one("ol", cls="activity").all("li")) == 6
    assert common.SHORT not in one.one("ol").text
    several = read("home-needs-l").one(id="home-activity")
    assert common.SHORT in several.one("ol").text
    failed = [a.attrs["href"] for a in several.all("a") if a.attrs["href"].endswith(common.BAD)]
    assert len(failed) == 1


def test_the_lab_sees_a_commit_that_did_not_build_and_a_damaged_plan_is_said():
    page = read("home-needs-l")
    lead = page.one(id="need-subscription-use-commit")
    assert lead.one(cls="pill-bad").text == "Needs you"
    assert lead.one("a").text == f"Commit {common.BAD[:7]}"
    failed = page.one(id="home-plans").one(cls="is-bad")
    assert failed.text == f"Commit {common.BAD[:7]} did not build"
    alert = read("home-unreadable-l").one("main").one(cls="message-error")
    assert alert.attrs["role"] == "alert" and "could not be read" in alert.text


# ---------------------------------------------------------------- Plans, Connect


def test_plans_offers_the_way_to_a_first_plan_to_the_lab_only():
    lab = main("plans-empty-l")
    assert "No plan yet. A plan starts as a repository that holds plan.yaml." in lab.text
    way = lab.one("a")
    assert (way.text, way.attrs["href"]) == ("Connect a repository", "/connect")
    assert "btn-primary" in way.classes
    auditor = main("plans-empty-a")
    assert not auditor.all("a") and "when Northwind Labs connects a repository" in auditor.text
    head = main("plans-l").one(cls="head-actions").one("a")
    assert head.text == "Connect a repository" and "btn-primary" not in head.classes
    assert not main("plans-a").all(cls="head-actions")
    assert "data-live" in main("plans-l").one(id="plans-list").attrs


def test_connect_has_its_fields_its_four_checks_and_one_main_action():
    page = read("connect-form")
    assert [a.text for a in page.one(cls="crumbs").all("a")] == ["Plans"]
    form = page.one("main").one("form")
    assert (form.attrs["action"], "data-replace" in form.attrs) == ("/connect", True)
    assert [i.attrs["name"] for i in form.all("input")] == ["url", "branch", "folder"]
    assert form.one("input", name="branch").attrs["value"] == "main"
    assert form.one("button").text == "Connect repository"
    assert main_buttons(page) == ["Connect repository"]
    assert form.one("a", cls="btn-ghost").text == "Cancel"
    assert "AIAB_GIT_TOKEN" in form.one(cls="hint").text
    assert not page.one("main").all("details"), "three lines are no disclosure"
    assert "Auditor: Halden Assurance" in page.one("main").text
    assert len(page.all("li", cls="plain-check")) == 4
    assert [h.text for h in page.one("main").all("h2")] == ["Repository", "Checks"]


def test_a_refused_address_stays_in_its_field_with_the_reason():
    form = main("connect-refused").one("form")
    field = form.one("input", name="url")
    assert field.attrs["value"] == "git@host:northwind/plan.git"
    assert field.attrs["aria-invalid"] == "true"
    said = form.one(id=field.attrs["aria-describedby"])
    assert said.text == "Use an https address. Nothing was connected."


def test_connect_while_checking_and_after_a_failure():
    checking = main("connect-checking")
    assert not checking.all("button", type="submit")
    assert all("readonly" in i.attrs for i in checking.one("form").all("input"))
    states = [li.classes[1] for li in checking.all("li", cls="plain-check")]
    assert states == ["is-done", "is-running", "is-waiting", "is-waiting"]
    assert "Not done" not in checking.text
    assert "data-live" in checking.one(id="connect-state").attrs
    failed = main("connect-failed-build")
    lines = failed.all("li", cls="plain-check")
    assert "1 thing to fix in steps/match.py. Nothing was connected." in lines[2].text
    assert "Not done" in lines[3].text and "Not done" not in lines[1].text
    assert failed.one("form").one("input", name="url").attrs["value"].endswith(".git")
    assert failed.one("form").one("button").text == "Connect repository"
    assert [h.text for h in failed.all("h2")][-1] == "Why"
    assert failed.one(cls="is-marked")  # the line the reason names
    taken = main("connect-taken").all("li", cls="plain-check")[2].one("a")
    assert (taken.text, taken.attrs["href"]) == (common.SHORT, common.PLAN)


def test_connect_asks_nothing_about_data():
    """The data a plan runs over is chosen when a run starts: no question here."""
    source = (TEMPLATES / "connect.html").read_text()
    assert "_question.html" not in source and "question" not in source
    for name in F1:
        if SAMPLES[name][0] == "connect.html":
            assert not main(name).all("input", type="radio")


# ---------------------------------------------------------------- Runs, Data, Activity


def test_runs_is_a_table_of_jobs_and_a_row_opens_its_run():
    """Run and plan, period and data source, version tag, the values over their names, state,
    when and who."""
    content = main("runs-two-plans-l")
    picker = content.one("details", cls="picker")
    assert [a.text for a in picker.all("a")] == ["All plans", common.SHORT, "Tool use review"]
    table = content.one(id="runs-list").one("table", cls="runs-t")
    names = [cell.text for cell in table.one("thead").all("th")]
    assert names == ["Run", "Data", "Version", "Output", "State", "When, UTC"]
    rows = table.one("tbody").all("tr", cls="runs-r")
    assert len(rows) == len(table.one("tbody").all("tr"))
    # The whole row is one link to the run, and holds no other.
    links = [r.one("a") for r in rows]
    assert [a.text for a in links] == ["Run 4", "Run 3", "Run 5"]
    assert all("table-link" in a.classes for a in links) and not table.all("button")
    assert [a.attrs["href"] for a in links] == [f"{common.PLAN}/runs/{n}" for n in (4, 3, 5)]
    assert all(len(r.all("td")) == len(names) for r in rows)
    plans = [r.all("td")[0].one(cls="sub").text for r in rows]
    assert plans == [common.SHORT, common.SHORT, "Tool use review"]
    states = [[p.text for p in r.one(cls="runs-c-state").all(cls="pill")] for r in rows]
    assert states == [["Running", "Simulated"], ["Done", "Simulated"], ["Done"]]
    assert [r.attrs["data-state"] for r in rows] == ["running", "completed", "completed"]
    assert [bool(r.all(cls="pill-now")) for r in rows] == [True, False, False]
    assert "Stage 3 of 5: Seal and send the data" in rows[0].one(cls="runs-c-out").text
    values = rows[1].one(cls="vals")
    assert [b.text for b in values.all("b")] == ["0.071", "28", "No"]
    assert [c.text for c in values.all("code")] == ["not_work_share", "sessions", "over_threshold"]
    # The square before a value is hollow in a simulated run and amber in a real one.
    assert (squares(rows[1]), squares(rows[2])) == ([False] * 3, [True] * 3)
    # A version is its number and its short digest in mono: no drawing stands for it.
    tag = rows[1].one(cls="ver")
    assert (tag.one("b").text, len(tag.one("code").text)) == ("v1", 8)
    assert not table.all(cls="seal") and not table.all("svg", cls="box")
    data = rows[2].all("td")[1]
    assert data.one("code").text == "prod" and "December 2026" in data.text
    when = rows[2].all("td")[-1]
    assert when.one(cls="sub").text == "bob" and when.one("time").attrs["datetime"]
    assert not main("runs-a").all("details", cls="picker")
    assert main("runs-a").one(cls="simnote").text == "Simulated on synthetic data."
    # A list that says "simulated" once does not say it again on each row.
    assert not main("runs-a").one(cls="runs-t").all(cls="pill-sim")
    failed = main("runs-a").all("tr", cls="runs-r")[-1]
    assert failed.attrs["data-state"] == "failed" and failed.one(cls="pill-bad").text == "Failed"
    assert "is-bad" in failed.one(cls="runs-said").classes


def test_runs_empty_offers_a_run_only_when_a_plan_can_run():
    lab = main("runs-empty-l")
    assert "No run yet. A run starts from a plan once both organisations" in lab.text
    way = lab.one("a")
    assert (way.text, way.attrs["href"]) == ("New run", f"{common.PLAN}/runs/new")
    assert f"{common.SHORT}, version 1" in lab.text
    assert not main("runs-empty-a").all("a")


def test_a_plan_s_own_runs_are_the_same_table_with_the_state_first():
    """A plan's Runs tab draws the table without the plan's name: every run there is of it."""
    env = render.environment()
    module = env.get_template("_runrow.html").make_module({"asset": lambda name: f"/a/{name}"})
    # A run whose page is gone is a row that leads nowhere.
    gone = replace(common.ROW_2, obj=replace(common.ROW_2.obj, href=None))
    table = parse(str(module.runs_table((common.ROW_3, gone)))).one("table", cls="runs-t")
    names = [cell.text for cell in table.one("thead").all("th")]
    assert names == ["State", "Run", "Data", "Version", "Output", "When, UTC"]
    first, second = table.one("tbody").all("tr", cls="runs-r")
    assert first.all("td")[0].one(cls="pill").text == "Done"
    link = first.all("td")[1].one("a")
    assert (link.text, link.attrs["href"]) == ("Run 3", f"{common.PLAN}/runs/3")
    assert len(first.all("a")) == 1 and "December 2026" in first.text
    assert common.SHORT not in table.text and not table.all(cls="chev")
    assert second.one("strong").text == "Run 2" and not second.all("a")
    # Each page that draws the table links its sheet.
    drawn = [t for t in TEMPLATES.glob("*.html") if re.search(r"{{ runs_table\(", t.read_text())]
    pages = {t.name: t.read_text() for t in drawn if t.name != "_runrow.html"}
    assert set(pages) == {"home.html", "runs.html", "plan_runs.html"}
    assert all('asset("pages/runs.css")' in text for text in pages.values())


def test_data_says_what_it_is_in_one_line_then_shows_it():
    page = read("data-l")
    content = page.one("main")
    lead = "Usage logs on this server, by source and by month. Counts only."
    assert content.one("p", cls="t-lead").text == lead
    title = content.one("h1")
    assert title.text == "Data" and title.one("a", cls="info").attrs["data-help"] == "data"
    assert content.one(cls="head-title").one(cls="pill").text == "Synthetic data"
    assert not content.all("details")  # nothing folds: a month is on the page
    prod, plant = content.all("section", cls="data-source")
    assert prod.one("h2").one("code").text == "prod" and "Prod Agent Logs" in prod.one("h2").text
    # The totals of a source, each under its name.
    totals = prod.one("dl", cls="data-totals")
    names = ["Sessions", "Records", "First to last record, UTC"]
    assert [name.text for name in totals.all("dt")] == names
    assert [value.text for value in totals.all("dd")] == ["59", "1,911", "9 Nov to 27 Dec 2026"]
    assert "3 records say no usable time and are not counted." in plant.text
    months = prod.all("article", cls="data-month")
    assert [m.attrs["id"] for m in months] == ["prod-2026-12", "prod-2026-11"]
    december, november = months
    assert december.one("h3").text == "December 2026" and "Not over yet" in december.text
    assert [b.text for b in december.one(cls="data-figs").all("b")] == ["28", "1,198"]
    # A real chart of sessions per day: bars the server drew, in the kit's blue. A few days are
    # named under the line, and the caption gives the scale.
    chart = december.one("figure", cls="data-chart").one("svg", cls="daybars")
    days = [n for n in common.DEC_DAYS]
    assert len(chart.all("rect", cls="chart-bar")) == len([n for n in days if n])
    assert len(chart.all("rect", cls="chart-zero")) == len([n for n in days if n == 0])
    assert [t.text for t in chart.all("text")] == ["1", "8", "15", "22", "29"]
    assert chart.attrs["aria-label"] == "December 2026: 28 sessions"
    said = f"Sessions per day, UTC. Most in a day: {max(days)}."
    assert december.one("figcaption").text == said and max(days) == 3
    assert december.one("svg", cls="bar")  # its records beside the largest month
    # Which runs covered the month: each a link to the run, with its plan and its state.
    covered = november.one(cls="data-runs").all("a", cls="data-run")
    assert [a.attrs["href"] for a in covered] == [f"{common.PLAN}/runs/{n}" for n in (2, 1)]
    assert [a.one("strong").text for a in covered] == ["Run 2", "Run 1"]
    # Both are simulated: the list says so once, above them, and each says its state.
    above = november.one("header", cls="data-covered-head")
    assert [pill.text for pill in above.all(cls="pill-sim")] == ["Simulated"]
    assert [[pill.text for pill in a.all(cls="pill")] for a in covered] == [["Done"], ["Failed"]]
    assert all(common.SHORT in a.text and a.all(cls="ver") for a in covered)
    # The way to start a run on a month: New run, with the source and the month chosen.
    (new_run,) = december.one(cls="data-new").all("a", cls="btn")
    assert new_run.text == "New run"
    assert new_run.attrs["href"] == f"{common.PLAN}/runs/new?source=prod&period=2026-12"
    two = november.one(cls="data-new")
    assert len(two.all("a", cls="btn")) == 2 and "Tool use review" in two.text
    (alone,) = plant.all("article", cls="data-month")
    assert "None yet." in alone.text and not alone.all("svg", cls="daybars")
    assert alone.one("a", cls="btn").attrs["href"].endswith("runs/new?source=plant&period=2026-12")
    assert "This server holds no data that can be run." in main("data-empty-a").text
    assert not main("data-a").one(cls="head-title").all(cls="pill")
    # Colour comes from the kit's chart tokens, through the bars' own classes.
    assert "chart-1" not in sheet("pages/data.css") and "#" not in sheet("pages/data.css")


def test_a_simulated_run_says_so_among_the_runs_over_a_month():
    """Among real runs, nothing above the list can say that all are simulated: each simulated
    row says it for itself."""
    template, shell, page = SAMPLES["data-a"]
    source = page.sources[0]
    month = replace(source.periods[0], runs=(common.run_row(3), common.REAL_ROW))
    page = replace(page, sources=(replace(source, periods=(month,)),))
    drawn = parse(render.draw(render.environment(), template, shell, page, None, "dark"))
    simulated, real = drawn.all("a", cls="data-run")
    assert "Simulated" not in real.text
    assert [pill.text for pill in simulated.all(cls="pill-sim")] == ["Simulated"]
    assert not drawn.one("header", cls="data-covered-head").all(cls="pill-sim")


def test_activity_filters_this_page_and_its_rows_lead_to_their_object():
    content = main("activity-l")
    kinds = content.one("nav", cls="seg").all("a")
    assert [a.text for a in kinds] == ["All", "Versions", "Reviews", "Signatures", "Runs"]
    assert [a.attrs.get("aria-current") for a in kinds] == ["true", None, None, None, None]
    assert kinds[1].attrs["href"] == "/activity?kind=versions"
    assert [h.text for h in content.all("h2")] == ["Today", "Yesterday", "27 Dec 2026"]
    rows = content.all("li", cls="act")
    assert len(rows) == 13
    assert rows[0].one("a").attrs["href"].endswith("/runs/3") and "10:12 UTC" in rows[0].text
    gone = rows[-1]
    assert "alice removed Night shift." in gone.text and not gone.all("a")
    earlier = content.one(id="activity-earlier").one("a", cls="btn")
    assert earlier.text == "Show earlier" and "data-earlier" in earlier.attrs
    assert not main_buttons(content)
    assert earlier.attrs["href"].startswith("/activity?before=")
    assert not content.has("data-live"), "a list being read does not move"
    assert not main("activity-a").all("details", cls="picker")
    assert "No event of this kind yet." in main("activity-filter-empty-a").text
    assert "Nothing has happened yet." in main("activity-empty-l").text


# ---------------------------------------------------------------- Settings


def test_settings_shows_both_organisations_the_key_and_the_plans():
    page = read("settings-l")
    content = page.one("main")
    yours, other = content.all("section", cls="plain-org")
    assert yours.one("h2").text == common.LAB and "Lab, yours" in yours.text
    assert "alice" in yours.text and "ines" in yours.text
    assert "Accounts are made on the server, from the command line." in yours.text
    assert other.one("h2").text == common.AUDITOR and "yours" not in other.text
    assert other.one("code").text == "1a3a7644" and "The first 8 characters." in other.text
    assert other.one("a", cls="help").attrs["data-help"] == "signing"
    key = content.one(id="signing-key")
    assert (key.attrs["data-party"], key.attrs["data-member"]) == ("lab", "alice")
    assert key.attrs["data-org"] == common.LAB and key.attrs["data-test-keys"] == "1"
    assert "data-key-text" in key.one(cls="plain-key-text").attrs
    forget = key.one("a", cls="btn-danger")
    assert forget.text == "Forget this key" and "hidden" in forget.attrs
    assert forget.attrs["data-dialog"] == "forget"
    helps = [(a.text, a.attrs["data-help"]) for a in content.one(cls="plain-key-help").all("a")]
    assert helps == [("Signing key", "signing"), ("Test keys", "words")]
    links = [(a.text, a.attrs["href"]) for a in content.one(cls="plain-plan-settings").all("a")]
    assert links[0] == (f"Settings of {common.SHORT}", f"{common.PLAN}/settings")
    assert len(links) == 2
    assert "data source" not in content.text
    assert not content.all(cls="disc") and not content.all(cls="pill"), "no plate, no pill"
    auditor = main("settings-a")
    assert not auditor.all(cls="plain-plan-settings")
    assert auditor.one(id="signing-key").attrs["data-test-keys"] == ""
    assert auditor.all("section", cls="plain-org")[0].one("h2").text == common.AUDITOR


def test_forgetting_a_key_is_asked_once_in_a_dialog():
    closed = read("settings-l").one("dialog")
    assert closed.attrs["id"] == "forget" and "open" not in closed.attrs
    dialog = read("settings-forget-l").one("dialog")
    assert "open" in dialog.attrs and dialog.one("h2").text == "Forget key ME6V?"
    assert "Signatures already made stay valid." in dialog.text
    buttons = dialog.one(cls="dialog-actions")
    assert buttons.one("a").text == "Cancel"
    red = buttons.one("button")
    assert red.text == "Forget key" and "btn-danger" in red.classes
    assert "data-forget-confirm" in red.attrs and dialog.has("data-key-name")


# ---------------------------------------------------------------- How it works and help


def test_how_it_works_is_the_documentation_a_section_a_topic():
    page = read("how-demo-a")
    content = page.one("main")
    given = SAMPLES["how-demo-a"][2]
    assert page.one("h1").text == "How it works"
    assert content.one("header").one("p").text == given.lead
    # What goes in, the box, what comes out: three parts with their words, no drawing of the box.
    parts = content.one("ol", cls="plain-drawing").all("li")
    assert [li.one("strong").text for li in parts] == ["In", "The box", "Out"]
    assert [li.one("p").children[-1] for li in parts] == list(given.captions)
    # Amber: it leaves the box. The square stands there and nowhere else on the page.
    assert squares(parts[2]) == squares(content) == [True]
    assert not content.all("svg", cls="box") and not content.all(cls="fielded")
    topics = content.all("section", cls="plain-topic")
    assert [t.attrs["id"] for t in topics] == list(TOPICS)
    assert [t.one("h2").text for t in topics] == [t.title for t in given.topics]
    listed = [(a.text, a.attrs["href"]) for a in content.one("nav", cls="plain-toc").all("a")]
    assert listed == [(t.title, f"#{t.key}") for t in given.topics]
    out = [a for a in content.all("a") if not a.attrs["href"].startswith(("?", "#"))]
    assert not out, "no way out"
    assert not content.all("details"), "the documentation hides nothing"
    journey = topics[0]
    steps = journey.one("ol", cls="plain-seq").all("li")
    assert [s.one("strong").text for s in steps] == [
        "Connect.",
        "Propose.",
        "Review.",
        "Sign.",
        "Run.",
    ]
    seal = content.one(id="seal")
    assert seal.one("h2").text == "Versions and digests"
    check = seal.one(id="check-seal")
    assert check.one("h3").text == "Check a digest yourself"
    assert check.one("pre").text == common.CHECK_COMMAND
    copy = check.one("button")
    assert copy.attrs["data-copy-text"] == common.CHECK_COMMAND and "Copy" in copy.text
    assert check.one(id="plan-digest") and content.one(id="box").one(id="the-box")
    stages = content.one(id="run").one("ol", cls="plain-seq").all("li")
    assert [s.attrs["id"] for s in stages] == [f"stage-{n}" for n in range(1, 6)]
    assert "Check the signatures" in stages[0].one("strong").text
    assert "Nothing runs unless both agreed to these bytes." in stages[0].text
    limits = [li.text for li in content.one(id="limits").one("ul", cls="plain-points").all("li")]
    assert limits == [str(point) for point in given.topics[7].points] and len(limits) == 3
    words = content.one(id="words").all(cls="plain-term")
    assert [w.attrs["id"] for w in words] == [t.key for t in given.topics[-1].terms]
    assert "A boolean is 1 bit, an integer 33, a number 64." in content.one(id="bits").text
    assert "seal-word" not in [w.attrs["id"] for w in words]


def test_a_server_with_a_box_has_no_section_about_the_demo():
    content = main("how-box-l")
    assert "demo" not in [t.attrs["id"] for t in content.all("section", cls="plain-topic")]
    assert "#demo" not in [a.attrs["href"] for a in content.one(cls="plain-toc").all("a")]


@pytest.mark.parametrize("key", [*TOPICS, "check-seal"])
def test_a_help_topic_is_one_panel_body_with_no_link_out(key):
    html = draw(f"help-{key}")
    page = parse(html)
    assert not page.all("html") and not page.all("h1")
    body = page.one("section", id="panel-body")
    given = SAMPLES[f"help-{key}"][2]
    assert body.one("h2").text == given.title
    assert "data-close" in body.one(cls="btn-icon").attrs
    assert not body.all("a"), "the panel ends with no link out"
    for paragraph in given.paragraphs:
        assert parse(str(paragraph)).text in body.one(cls="panel-content").text


def test_the_panel_draws_any_topic_its_list_its_command_and_marks_an_asked_word():
    box = parse(draw("help-box")).one(id="panel-body")
    assert box.one(cls="plain-doc-lead").text == "No box connected. Runs are simulated."
    assert not box.all("svg", cls="box"), "the box is not drawn"
    captions = [li.text for li in box.one("ol", cls="plain-doc-caps").all("li")]
    assert captions[2] == "Only the agreed values come out."
    check = parse(draw("help-check-seal")).one(id="panel-body")
    assert check.one("h2").text == "Check a digest yourself"
    assert check.one("pre").text == common.CHECK_COMMAND
    assert "Copy" in check.one(cls="plain-cmd").one("button").text
    words = parse(draw("help-words-bits")).one(id="panel-body").all(cls="plain-term")
    assert [w.attrs["id"] for w in words if "is-asked" in w.classes] == ["bits"]
    run = parse(draw("help-run")).one(id="panel-body")
    assert len(run.one("ol", cls="plain-seq").all("li")) == 5 and not run.all("svg", cls="box")
    limits = parse(draw("help-limits")).one(id="panel-body")
    assert len(limits.one("ul", cls="plain-points").all("li")) == 3
    for key in (*TOPICS, "check-seal"):
        assert not parse(draw(f"help-{key}")).all("details"), key


def test_the_information_icon_opens_a_topic_and_is_a_link_without_a_script():
    """What a page of a plan or of a run puts beside a title, in place of an explanation."""
    env = render.environment()
    source = '{% from "_topic.html" import info with context %}{{ info("limits", "A result") }}'
    link = parse(env.from_string(source).render()).one("a")
    assert link.attrs["href"] == "/how-it-works#limits" and link.attrs["data-help"] == "limits"
    assert link.attrs["aria-label"] == "About: A result" and "info" in link.classes
    assert link.one("svg").attrs["aria-hidden"] == "true" and not link.text.strip()


# ---------------------------------------------------------------- plain pages


def test_a_plain_page_says_one_thing_and_keeps_the_way_out():
    inside = read("not-found-a")
    assert inside.one("h1").text == "Not found"
    text = "This page does not exist, or your organisation cannot see it."
    assert [p.text for p in inside.one("main").all("p")] == [text]
    assert not inside.one("main").all(cls="disc") and not inside.one("main").all(cls="card")
    assert inside.all(cls="side") and not inside.one("main").all("a")
    outside = read("not-found-out")
    assert not outside.all(cls="side")
    assert outside.one("main").one("p", cls="empty-text").text == text
    home = outside.one("main").one("a")
    assert (home.text, home.attrs["href"]) == ("Home", "/")
    locked = read("locked")
    assert not locked.all(cls="side") and not locked.one("main").all("a")
    assert "Another Snoopy server uses this server's storage." in locked.one("main").text
    assert "Nothing was signed or sent." in read("went-wrong-l").one("main").text
    assert "Nothing was done. Open the page again." in read("not-sent-here-a").one("main").text


# ---------------------------------------------------------------- the files of these pages


def test_the_templates_keep_the_words_of_the_plan():
    """One word per thing, no dash, no word that claims too much."""
    banned = (
        "\u2014",
        "\u2013",
        "please",
        "simply",
        "easily",
        "successfully",
        "trustless",
        "unhackable",
        "Your turn",
        "log source",
        "Read the report",
        "Run details",
        "dry run",
        "pipeline",
    )
    for name in MINE:
        source = (TEMPLATES / name).read_text()
        said = re.sub(r"\{#.*?#\}", "", source, flags=re.S)
        for word in banned:
            assert word not in said, (name, word)
        assert "ignore missing" not in source
        assert not re.search(r"\sstyle=|<style|\son[a-z]+=", said), name


def test_the_style_sheets_use_tokens_and_their_own_names():
    kit = " ".join(sheet(name) for name in ("base.css", "parts.css", "code.css"))
    known = set(re.findall(r"\.(-?[a-zA-Z_][\w-]*)", kit))
    used = " ".join((TEMPLATES / name).read_text() for name in MINE)
    own = ("plain-", "home-", "plan-", "runs-", "data-")
    for name in SHEETS:
        css = sheet(name)
        coloured = css
        if name == "pages/home.css":
            # What needs you is a cobalt field in both themes, so it names its own inks. It is
            # the one place that may: every rule left out here is about that block alone.
            coloured = re.sub(r"(?m)^\s*\.home-need\.beam[^{},]*\{[^{}]*\}", "", css)
            assert coloured != css
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", coloured), f"{name}: a colour that is no token"
        assert not re.search(r"\brgba?\(|\bhsla?\(", coloured), name
        assert "http" not in css and "data:" not in css and "@import" not in css
        assert not re.search(r"font-family:(?!\s*var\()", css), f"{name}: a font by its name"
        # The gap of a form is each page's own: this sheet sets it for the sign-in form alone.
        named = re.sub(r"\.plain-login-in \.form(?:-actions)?(?= \{)", ".plain-login-in", css)
        for cls in set(re.findall(r"\.(-?[a-zA-Z_][\w-]*)", re.sub(r"url\([^)]*\)", "", named))):
            if cls in known or cls.startswith("is-"):
                continue
            assert cls.startswith(own), f"{name}: .{cls} is not the kit's"
            assert cls in used, f"{name}: .{cls} is in no template"
        assert "prefers-reduced-motion" in css or "animation" not in css
    styled = set(
        re.findall(
            r"\.((?:plain|home|runs)-[\w-]+)", " ".join(sheet(n) for n in (*SHEETS, "parts.css"))
        )
    )
    # Ids of live regions and titles, what the scripts read, and the names of parts that need no
    # rule of their own.
    hooks = set(
        """home-activity home-data home-first home-head home-latest home-latest-title home-more
        home-needs home-plans home-runs home-stop-text home-strip home-strip-title home-waiting
        plain-check-list plain-check-mark plain-check-text plain-check-what plain-checks
        plain-connect-form plain-key plain-plan-settings plain-why
        runs-c-out runs-c-state runs-list runs-r""".split()
    )
    drawn = re.sub(r"\{#.*?#\}", "", used, flags=re.S)
    names = set(re.findall(r"\b((?:plain|home|runs)-[a-z][\w-]*)", drawn))
    assert names - styled == hooks, "a name without a rule, or a hook that is gone"


def test_every_page_links_its_sheets_and_its_script():
    before = ["tokens", "base", "parts", "code"]
    moves = ["pages/juice-overview", "pages/juice-review", "pages/juice-runs"]
    for name in F1:
        if is_fragment(name):
            continue
        page = read(name)
        sheets = [n.attrs["href"].split("?")[0] for n in page.all("link", rel="stylesheet")]
        own = [f"pages/{sheet}" for sheet in LINKED.get(SAMPLES[name][0], ["simple"])]
        # A page without the shell has none of the areas that move.
        wanted = [*before, *own, "juice", *(moves if SAMPLES[name][1] else [])]
        assert sheets == [f"/assets/product/{sheet}.css" for sheet in wanted], name
    # The panel opens on any page: a topic brings its own sheet.
    panel = parse(draw("help-words")).one("link", rel="stylesheet").attrs["href"]
    assert panel.split("?")[0] == "/assets/product/pages/help.css"
    shared = [f"/assets/product/{script}.js" for script in ("juice", "ui", "flow")]
    areas = [f"/assets/product/{script}.js" for script in moves]
    for name, own in (
        ("activity-l", ["/assets/product/pages/simple.js"]),
        ("settings-l", ["/assets/sign.js", "/assets/product/pages/sign.js"]),
        ("home-needs-l", []),
    ):
        scripts = [n.attrs["src"].split("?")[0] for n in read(name).all("script")]
        assert scripts == [*shared, *own, *areas], name


def test_the_script_only_enhances_a_link_that_works_without_it():
    script = (ASSETS / "pages" / "simple.js").read_text()
    assert "eval(" not in script and "innerHTML" not in script and "http" not in script
    assert "a[data-earlier]" in script and "location.assign(link.href)" in script
    assert "pushState" not in script and "replaceState" not in script  # no history step
    assert all(f in script for f in ("activity-days", "activity-earlier"))
