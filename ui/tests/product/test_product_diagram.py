"""The plan as a drawing."""

import re
from dataclasses import replace

import expected as shown
import pytest
from aiab.audit.protocol import decode
from samples import HOSTILE, PLAN
from test_product_meaning import (
    STEPS,
    answers,
    branches,
    document,
    filter_rules,
    logs,
    put,
    records_report,
    rule,
    side_of,
    step,
    windows,
)

from server.product import diagram, meaning
from server.product.prose import HIDDEN


def href(name):
    return f"?step={name}"


@pytest.fixture
def draw(trust):
    return lambda plan, open_step=None: diagram.model(side_of(trust, plan), href, open_step)


@pytest.mark.parametrize(("n", "chosen"), [(1, None), (1, "summary"), (3, "work_related")])
def test_the_example_as_ux_draws_it(trust, example, n, chosen):
    side = side_of(trust, decode(example.plan_json[n]), n, steps=STEPS)
    version = "" if n == 1 else f"version={n}&"
    made = diagram.model(side, lambda name: f"{PLAN}?{version}step={name}", chosen)
    assert made == shown.diagram(n, chosen)
    assert made.form == "line" and made.lanes is None


def chain(size):
    """``size`` steps in one line."""
    nodes, given = [logs()], "logs.records"
    for i in range(size - 2):
        nodes.append(filter_rules(f"f{i}", given, rule("content", "contains", "a")))
        given = f"f{i}.records"
    return document(*nodes, records_report(given))


def test_a_line_up_to_five_steps_then_a_list(draw):
    assert [draw(chain(n)).form for n in (2, 5, 6)] == ["line", "line", "list"]
    assert draw(chain(6)).lanes is None  # no branch: nothing to draw beside the list


def test_a_step_is_read_twice_or_reads_two(draw):
    made = draw(branches())
    assert made.form == "list"
    assert [(s.n, s.id, s.fact) for s in made.steps] == [
        (1, "logs", "Requests and tool calls only"),
        (2, "shell", "3 rules, keeps what matches all"),
        (3, "judged", "Drops each record that does not match"),
        (4, "both", "Records in either"),
        (5, "pick", "3 lines"),
        (6, "report", "7 values"),
    ]
    assert made.source_lines[0] == ("Usage logs, 1 Dec 2026, 00:00 UTC, to 1 Jan 2027, 00:00 UTC")
    assert made.source_lines[2:] == (
        "The plan names 2 senders",
        "The plan names 2 sessions. No other session is read.",
    )


def ends(svg):
    """Where each line of the drawing starts and ends, and where the steps are."""
    lines = []
    for path in re.findall(r'<path class="lane" d="([^"]*)"/>', svg):
        numbers = [int(n) for n in re.findall(r"\d+", path)]
        x, y = numbers[:2]
        lines.append(((x, y), (x, numbers[-1]) if "C" not in path else tuple(numbers[-2:])))
    stops = [
        (int(x), int(y)) for x, y in re.findall(r'<circle class="stop" cx="(\d+)" cy="(\d+)"', svg)
    ]
    return lines, stops


def test_the_lanes_join_the_steps_that_read_each_other(draw):
    plan = branches()
    svg = diagram.lanes(plan)
    lines, stops = ends(svg)
    order = ["logs", "shell", "judged", "both", "pick", "report"]
    assert [y for _, y in stops] == [28 + 56 * i for i in range(6)]
    at = dict(zip(order, stops, strict=True))
    want = {
        (at[ref.split(".")[0]], at[n["id"]]) for n in plan["nodes"] for ref in n["inputs"].values()
    }
    assert set(lines) == want and len(lines) == len(want)
    assert svg == draw(plan).lanes


def test_no_line_crosses_a_step_it_does_not_join():
    """A straight part of a line that ran through another step would draw a link the plan
    does not have."""
    plan = branches()
    svg = diagram.lanes(plan)
    _, stops = ends(svg)
    for path in re.findall(r' d="([^"]*)"', svg):
        first = re.match(r"M(\d+) (\d+)(?:V(\d+))?", path)
        x, top, bottom = int(first[1]), int(first[2]), int(first[3] or first[2])
        last = "C" not in path
        assert not [s for s in stops if s[0] == x and top < s[1] < bottom + (0 if last else 1)]


def test_the_drawing_has_no_style_and_no_text():
    svg = diagram.lanes(branches())
    assert "style" not in svg and set(re.findall(r"<(\w+)", svg)) == {"svg", "path", "circle"}
    assert set(re.findall(r'class="(\w+)"', svg)) == {"lanes", "lane", "stop"}
    assert 'aria-hidden="true"' in svg


def fan(size):
    """``size`` filters that all read the source, joined two by two."""
    nodes = [logs()]
    nodes += [
        filter_rules(f"f{i}", "logs.records", rule("length", "at_least", i + 1))
        for i in range(size)
    ]
    given = "f0.records"
    for i in range(1, size):
        inputs = {"a": given, "b": f"f{i}.records"}
        nodes.append(step(f"j{i}", "combine_logs", inputs, {"op": "or"}))
        given = f"j{i}.records"
    return document(*nodes, records_report(given))


def test_above_eight_lanes_the_links_are_words(draw):
    assert diagram.lanes(fan(8)) is not None
    assert diagram.lanes(fan(9)) is None
    made = draw(fan(9))
    assert made.form == "list" and made.lanes is None
    facts = {s.id: s.fact for s in made.steps}
    number = {s.id: s.n for s in made.steps}
    assert facts["logs"] == "Requests only"
    assert facts["f3"] == "1 rule, keeps what matches, after step 1"
    assert facts["j1"] == f"Records in either, after step {number['f0']} and step {number['f1']}"


@pytest.mark.parametrize("plan", [branches, answers, windows])
def test_the_exit_names_every_value_and_claims_only_what_is_true(draw, trust, plan):
    side = side_of(trust, plan())
    made = draw(plan())
    asked = side.bundle.config["output_schema"]["properties"]
    assert {f.name for f in made.fields} == set(asked)
    assert made.exit_title == f"{len(asked)} values"
    now = meaning.leaves(side)
    assert ("No free text" in made.exit_line) is not now.free_text
    assert ("no records" in made.exit_line.lower()) is not now.records
    assert all(note in made.exit_line for note in now.notes)


def test_what_changed_is_marked_on_its_step_and_its_value(trust):
    side = side_of(trust, windows())
    name = meaning.leaves(side).values[0].name
    made = diagram.model(side, href, None, {"judge": "Changed", "report": "New"}, {name})
    assert {s.id: s.chip for s in made.steps} == {"logs": "", "judge": "Changed", "report": "New"}
    assert [f.name for f in made.fields if f.new] == [name]


def test_the_open_step_and_the_addresses(draw):
    made = draw(windows(), "judge")
    assert [(s.id, s.open, s.href) for s in made.steps] == [
        ("logs", False, "?step=logs"),
        ("judge", True, "?step=judge"),
        ("report", False, "?step=report"),
    ]


def test_hostile_titles_stay_text(trust):
    plan = put(branches(), ("nodes", 1, "title"), HOSTILE + "\u202e")
    plan["nodes"][0]["config"]["source"] = HOSTILE + "\u200b"
    side = side_of(trust, plan)
    side = replace(side, names={"lab": HOSTILE, "auditor": HOSTILE})
    made = diagram.model(side, href, None)
    assert made.lanes == diagram.lanes(branches())  # no text of the plan is in the drawing
    texts = [made.source, *made.source_lines, *(s.title for s in made.steps)]
    assert not [t for t in texts if HIDDEN.search(t)]
    assert not [t for t in texts if hasattr(t, "__html__")]  # str: Jinja escapes it
