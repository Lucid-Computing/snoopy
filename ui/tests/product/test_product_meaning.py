"""The review summary: what a plan releases, what its result leaves out, and that no change
between two versions stays without a word. Everything here is synthetic."""

import copy
import json
import re
from dataclasses import replace
from functools import partial
from types import SimpleNamespace

import expected as shown
import pytest
from aiab.audit.protocol import AuditError, canonical, decode
from aiab.baked.bundle import check_bundle, file_digest
from aiab.baked.graph import build_report
from aiab.baked.output import capacity, check_schema
from aiab.baked.plan_ir import FIELD_OPS, REPORT_TYPES, report_schema
from samples import HOSTILE
from test_product_contract import problems

from server.config import STATIC_DIR, UI_ROOT
from server.product import meaning
from server.product.meaning import AROUND, DEAD, Side, compare, leaves
from server.product.models import VersionRecord

NAMES = {"lab": "Northwind Labs", "auditor": "Halden Assurance"}
PLAN = shown.PLAN
MODEL = {"id": "gpt-oss-safeguard-120b", "temperature": 0, "max_output_tokens": 512}
OTHER_MODEL = "kimi-k3-1-pro"  # one of the box's models
DOC = '"""Keep the text."""\n'
RUN_ITEMS = 'def run(records):\n    return [{"id": r["id"], "text": r["content"], "record_ids": [r["id"]]} for r in records]\n'  # noqa: E501


# ---------------------------------------------------------------- plans


def step(name, kind, inputs, config, title=None):
    return {
        "id": name,
        "type": kind,
        "title": title or name.title(),
        "inputs": inputs,
        "config": config,
    }


def logs(**changes):
    config = {
        "source": "assistant-prod",
        "input_scope": {"agents": []},
        "filter": {"kinds": ["request"], "keywords": []},
    }
    return step("logs", "input_logs", {}, config | changes, "Agent sessions")


def document(*nodes):
    return {
        "version": "aiab-plan-ir/v0",
        "plan_id": "invented",
        "title": "An invented question?",
        "description": "Synthetic.",
        "nodes": list(nodes),
    }


def classifier(name, given, **changes):
    config = {
        "model": dict(MODEL),
        "group_by": "session",
        "window": 12,
        "instructions": "Is it about work?\nAnswer for the whole session.",
        "labels": [
            {"name": "work", "description": "about work", "flag": False},
            {"name": "private", "description": "about private life", "flag": True},
        ],
        "threshold": 0.6,
        "positive_examples": ["request: a letter"],
        "negative_examples": ["request: a bug"],
        "output_contract": {"score": True, "evidence_ids": True},
    }
    return step(name, "classifier", {"items": given}, config | changes)


def python(name, inputs, code, output):
    return step(name, "run_python", inputs, {"code": code, "output": output})


def filter_rules(name, given, *rules, match="all", exclude=False):
    config = {"mode": "rules", "match": match, "exclude": exclude, "rules": list(rules)}
    return step(name, "filter_logs", {"records": given}, config)


def filter_model(name, given, **changes):
    llm = {
        "model": dict(MODEL),
        "question": "Does it touch customer data?",
        "judge": "record",
        "yes_examples": ["cat customers.csv"],
        "no_examples": ["ls"],
        "threshold": 0.5,
        "unsure": "keep",
    }
    return step(name, "filter_logs", {"records": given}, {"mode": "llm", "llm": llm | changes})


def rule(field, op, value, **more):
    return {"field": field, "op": op, "value": value, **more}


def records_report(given, **changes):
    config = {
        "metadata": ["record_count", "agent_count", "agent_ids", "first_ts"],
        "include_records": True,
        "records": {
            "max_records": 20,
            "fields": ["session_id", "kind", "content"],
            "max_content_chars": 200,
        },
        "min_count": 5,
        "max_result_bytes": 4096,
    }
    return step("report", "records_report", {"records": given}, config | changes)


def final_report(given, fields, **privacy):
    rules = {"allow_free_text": False, "min_count": 5, "max_result_bytes": 512}
    return step(
        "report", "final_report", {"result": given}, {"fields": fields, "privacy": rules | privacy}
    )


def branches():
    """Every record step, two branches and a report that includes records."""
    source = logs(
        input_scope={
            "agents": ["ana", "bo"],
            "window_start": "2026-12-01T00:00:00Z",
            "window_end": "2027-01-01T00:00:00Z",
        },
        filter={
            "kinds": ["request", "tool_call"],
            "keywords": ["deploy", "delete"],
            "sessions": ["s-1", "s-2"],
        },
    )
    return document(
        source,
        filter_rules(
            "shell",
            "logs.records",
            rule("kind", "in", ["tool_call"]),
            rule("content", "contains", "bash", case_sensitive=True),
            rule("time", "between", ["2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z"]),
        ),
        filter_model("judged", "logs.records"),
        step("both", "combine_logs", {"a": "shell.records", "b": "judged.records"}, {"op": "or"}),
        python(
            "pick",
            {"records": "both.records"},
            DOC + "def run(records):\n    return records[:50]\n",
            {"name": "kept", "type": "LogRecords", "fields": {}},
        ),
        records_report("pick.kept"),
    )


def answers():
    """A free model step, a classifier that reads its answers, and free text in the report."""
    return document(
        logs(),
        step(
            "why",
            "run_llm",
            {"records": "logs.records"},
            {
                "model": dict(MODEL),
                "system_prompt": "You read one session.",
                "user_prompt": "Why was this done?\n\n{{records}}",
                "output": {"name": "reasons", "type": "Items", "fields": {}},
            },
        ),
        classifier("sort", "why.reasons"),
        step(
            "sum_up",
            "run_llm",
            {"labels": "sort.results"},
            {
                "model": dict(MODEL),
                "system_prompt": "You sum up.",
                "user_prompt": "Sum up: {{labels}}",
                "output": {
                    "name": "text",
                    "type": "Value",
                    "fields": {"summary": "string", "count": "integer"},
                },
            },
        ),
        final_report(
            "sum_up.text",
            [
                {"name": "summary", "type": "string", "description": "What happened"},
                {"name": "total", "type": "integer", "from": "count", "description": "How many"},
            ],
            allow_free_text=True,
        ),
    )


def windows():
    """A classifier that reads the log records themselves, and a report of its answers."""
    return document(
        logs(max_records=100),
        classifier("judge", "logs.records"),
        final_report(
            "judge.results",
            [
                {"name": "parts", "type": "integer", "from": "count", "description": "Judged"},
                {"name": "share", "type": "number", "from": "proportion.private"},
            ],
        ),
    )


def stand_in(plan, raw, like):
    """What the box would give for a plan it refuses, near enough to compare its settings."""
    config = dict(like.bundle.config)
    try:
        config["output_schema"] = report_schema(plan["nodes"][-1])
    except KeyError:
        pass  # a type of value that does not exist
    return SimpleNamespace(plan=plan, config=config, digest=file_digest({"plan.json": raw}))


def side_of(trust, plan, n=1, *, steps=None, like=None) -> Side:
    """One version of a plan the box accepts. ``like``: a side to borrow from when the box
    refuses the plan, to see that a change is named all the same."""
    raw = canonical(plan) + b"\n"
    try:
        bundle = check_bundle({"plan.json": raw}, trust)
    except (AuditError, ValueError, TypeError):
        if like is None:
            raise
        bundle = stand_in(plan, raw, like)
    record = VersionRecord(
        n=n,
        digest=bundle.digest,
        bytes=len(raw),
        commit="a" * 40,
        built="2026-12-29T09:41:00Z",
        source="sha256:" + "0" * 64,
        files=(),
        steps=steps or {},
        places={},
        sample=False,
    )
    return Side(decode(raw), bundle, record, {}, dict(NAMES))


@pytest.fixture
def side(trust):
    return partial(side_of, trust)


STEPS = {"sessions": "steps/sessions.py", "summary": "steps/summary.py"}


@pytest.fixture
def version(side, example):
    return lambda n: replace(side(decode(example.plan_json[n]), n, steps=STEPS), source=example[n])


def by_key(items):
    return {item.key: item for item in items}


def said(change) -> str:
    """Everything a change puts on the page."""
    rows = [f"{r.name} {r.chip} {r.meaning} {r.was}" for r in change.leaves]
    return "\n".join(rows + [f"{i.key} {i.text} {i.detail} {i.quote}" for i in change.left_out])


def silent(old: Side, new: Side) -> bool:
    """Whether nothing is said. What is said must also be more than a chip: a changed item
    reads differently from the same item with nothing to compare it with."""
    change = compare(old, new)
    # The last resort: true, and a failure of the summary all the same.
    assert "could not name the difference" not in said(change)
    unmoved = [by_key(compare(None, s).left_out) for s in (old, new)]
    for item in change.left_out:
        if item.chip == "changed" and item.key != "other":
            for plain in unmoved:
                same = plain[item.key]
                assert (item.text, item.detail) != (same.text, same.detail), item.key
    named = [r for r in change.leaves if r.chip and (r.chip in ("new", "removed") or r.was)]
    named += [i for i in change.left_out if i.chip and i.text]
    assert len(named) == len(change.leaves) + len(change.left_out)
    return not named


# ---------------------------------------------------------------- the example, word for word


def test_a_first_version_lists_everything_as_ux_writes_it(version):
    change = compare(None, version(1))
    assert change.leaves == shown.LEAVES_1
    assert change.leaves_same == change.left_out_same == ()
    assert (change.now.bits, change.bits_was, change.new_values) == (98, None, 0)
    assert change.left_out == shown.LEFT_OUT_1
    assert meaning.lead(change.now) == shown.LEAD_1
    assert meaning.meanings_note(version(1)) == shown.MEANINGS


def test_version_3_against_version_1_as_ux_writes_it(version):
    change = compare(version(1), version(3))
    assert change.leaves == shown.CHANGED_3
    assert change.leaves_same == shown.SAME_3
    assert change.left_out == shown.LEFT_OUT_3
    assert (change.now.bits, change.bits_was, change.new_values) == (131, 98, 1)
    assert meaning.lead(change.now, 1) == shown.LEAD_3
    assert {i.key for i in change.left_out_same} == {
        "kinds",
        "logs",
        "python:sessions",
        "labels:work_related",
        "minimum",
    }


def test_version_2_against_version_1(version):
    change = compare(version(1), version(2))
    assert [(r.name, r.chip) for r in change.leaves] == [("unsure", "new")]
    assert by_key(change.left_out)["python:summary"].text == (
        "summary.py changed (2 lines added, 0 removed)."
    )


def test_two_equal_versions_have_no_change(version):
    change = compare(version(3), version(3))
    assert change.leaves == change.left_out == ()
    assert len(change.leaves_same) == 4
    assert change.bits_was == change.now.bits == 131


@pytest.mark.parametrize("name", list(shown.STEP_NAMES))
def test_each_step_of_the_example_as_ux_writes_it(version, name):
    panel = meaning.step(version(1), name, lambda s: f"{PLAN}?step={s}")
    sample = shown.step_panel(name)
    assert panel == sample


def test_a_step_that_does_not_exist(version):
    assert meaning.step(version(1), "nope", str) is None


def test_how_the_plan_measures_as_ux_writes_it(version):
    assert meaning.measures(version(1)) == shown.MEASURES
    assert meaning.value_notes(version(1)) == shown.VALUE_NOTES


# ---------------------------------------------------------------- nothing changes in silence

ELSEWHERE = {
    "kinds": ["response", "tool_result"],
    "fields": ["id", "ts"],
    "metadata": ["kind_counts", "session_count"],
    "type": ["integer", "number", "string", "boolean", "Items", "Value"],
}


def leaf_paths(value, at=()):
    """Every value that holds no other, empty lists and objects included."""
    inner = (
        value.items()
        if isinstance(value, dict)
        else enumerate(value)
        if isinstance(value, list)
        else ()
    )
    if not value or not isinstance(value, dict | list):
        yield at
    for key, item in inner:
        yield from leaf_paths(item, (*at, key))


def other_values(plan, path, value):
    """Values to put in place of a leaf, the likeliest first."""
    if isinstance(value, bool):
        return [not value]
    if isinstance(value, int | float):
        return [value + 1, value - 1, value / 2, value * 1.5]
    if isinstance(value, list):
        return [["added"], [{"name": "added"}]]
    if isinstance(value, dict):
        return [{"added": "integer"}, {"added": "logs.records"}]
    refs = [
        f"{n['id']}.{port}"
        for n in plan["nodes"]
        for port in ("records", "results", "items", "kept", "reasons", "text")
    ]
    choices = {
        "and": ["or"],
        "or": ["and"],
        "all": ["any"],
        "session": ["record"],
        "record": ["session"],
        "keep": ["drop"],
        "drop": ["keep"],
        "not_work": ["other"],
        "contains": ["starts_with"],
        MODEL["id"]: [OTHER_MODEL],
    }.get(value, [])
    dates = ["2026-12-01T12:00:00Z", "2026-12-02T12:00:00Z", "2027-01-02T00:00:00Z"]
    named = next((ELSEWHERE[k] for k in reversed(path) if k in ELSEWHERE), [])
    code = [value + "\n# changed\n"] if "\n" in value else []
    return [*choices, *code, *named, value + "x", *refs, *dates, value + "\n"]


def put(plan, path, value):
    """The plan with one value changed. A step's id or the name of its output is changed
    where other steps read it too."""
    changed = copy.deepcopy(plan)
    if (
        path[-1] == "id"
        and path[0] == "nodes"
        and len(path) == 3
        or path[-2:] == ("output", "name")
    ):
        node, at = plan["nodes"][path[1]], path[-1] == "id"
        for other in changed["nodes"]:
            for name, ref in other["inputs"].items():
                step, port = ref.split(".")
                if step == node["id"]:
                    other["inputs"][name] = f"{value}.{port}" if at else f"{step}.{value}"
    at = changed
    for key in path[:-1]:
        at = at[key]
    at[path[-1]] = value
    return changed


def dotted(path):
    return ".".join(map(str, path))


def every_leaf_changed(side, plan):
    """Change each leaf in turn. Gives the leaves no accepted plan can change: those are
    changed all the same, and the summary must still name them."""
    old, refused = side(plan), []
    count = 0
    for path in leaf_paths(plan):
        value = plan
        for key in path:
            value = value[key]
        values = [v for v in other_values(plan, path, value) if canonical(v) != canonical(value)]
        accepted = 0
        for other in values:
            changed = put(plan, path, other)
            try:
                new = side(changed, 2)
            except (AuditError, ValueError, TypeError):
                continue
            assert not silent(old, new), f"{dotted(path)}: {value!r} to {other!r}"
            assert not silent(new, old), f"{dotted(path)}: {other!r} to {value!r}"
            accepted += 1
            if accepted == 2:
                break
        count += 1
        if not accepted:
            refused.append(dotted(path))
            if path[-1] == "type" and value in ("input_logs", *REPORT_TYPES):
                continue  # a plan has one of each, or nothing can read it
            if path[-1] in ("inputs", "mode"):
                continue  # the log source reads no step; a mode changes with its settings
            if path[-2:-1] == ("inputs",) and "." in str(value):
                order = list(old.bundle.order)
                above = order[: order.index(plan["nodes"][path[1]]["id"])]
                values = [f"{i}.x" for i in above if i != value.split(".")[0]]
                if not values:
                    continue  # the first step after the log source can read nothing else
            new = side(put(plan, path, values[0]), 2, like=old)
            assert not silent(old, new), f"{dotted(path)}: {value!r} to {values[0]!r}"
    return count, refused


def test_every_leaf_of_the_example_is_named_when_it_changes(side, example):
    """An auditor signs on this summary: nothing changes in silence."""
    for n in (1, 3):
        count, refused = every_leaf_changed(side, decode(example.plan_json[n]))
        assert count >= 60
        # What no accepted plan can change: the format, the kinds of step, the declared
        # shape of what the steps hand on, and the temperature.
        allowed = re.compile(
            r"version|nodes\.\d+\.(type|inputs|inputs\.\w+)"
            r"|nodes\.\d+\.config\.(output\.\w+(\.\w+)?|model\.temperature|fields\.\d+\.(from|type)"
            r"|labels\.\d+\.name)"
        )
        assert [path for path in refused if not allowed.fullmatch(path)] == []


@pytest.mark.parametrize("plan", [branches, answers, windows])
def test_every_leaf_of_a_plan_with_every_step_is_named_when_it_changes(side, plan):
    count, refused = every_leaf_changed(side, plan())
    assert count > 40 and len(refused) < count / 2


@pytest.mark.parametrize(
    "path",
    [
        STATIC_DIR / "tests" / "fixtures" / "graph-plan" / "plan.json",
        STATIC_DIR.parent / "plan" / "plan.json",
        UI_ROOT / "server" / "template" / "plan.json",
    ],
    ids=["graph-plan", "plan", "template"],
)
def test_every_leaf_of_the_repository_s_plans_is_named_when_it_changes(side, path):
    every_leaf_changed(side, decode(path.read_bytes()))


def containers(value, at=()):
    if isinstance(value, dict | list):
        yield at, value
        items = value.items() if isinstance(value, dict) else enumerate(value)
        for key, item in items:
            yield from containers(item, (*at, key))


@pytest.mark.parametrize("plan", [branches, answers, windows, None])
def test_every_key_and_entry_removed_doubled_or_moved_is_named(side, example, plan):
    """The shape of the plan, not only its values: each optional key taken away, each entry
    of a list taken away or repeated, each pair of neighbours swapped."""
    plan = plan() if plan else decode(example.plan_json[3])
    old, accepted = side(plan), 0
    for path, held in containers(plan):
        if not path:
            continue
        tries = []
        if isinstance(held, dict):
            tries += [{k: v for k, v in held.items() if k != key} for key in held]
        else:
            tries += [held[:i] + held[i + 1 :] for i in range(len(held))]
            tries += [held[: i + 1] + held[i:] for i in range(len(held))]
            tries += [
                held[:i] + [held[i + 1], held[i]] + held[i + 2 :] for i in range(len(held) - 1)
            ]
        for changed in tries:
            if canonical(changed) == canonical(held):
                continue
            try:
                new = side(put(plan, path, changed), 2)
            except (AuditError, ValueError, TypeError):
                continue
            accepted += 1
            assert not silent(old, new), dotted(path)
            assert not silent(new, old), dotted(path)
    assert accepted > 5


def test_what_changed_is_named_and_not_only_flagged(side):
    """One change at a time, and the words that must be on the page."""
    cases = [
        (branches, "nodes.0.title", "Other", 'the title of "Other" (now "Other", was "Agent'),
        (branches, "nodes.0.config.source", "prod-2", 'the source (now "prod-2", was "assistant'),
        (branches, "nodes.0.config.input_scope.agents", ["ana"], "the senders (removed bo)"),
        (branches, "nodes.0.config.filter.keywords", ["deploy"], 'the words (removed "delete")'),
        (branches, "nodes.0.config.filter.sessions", ["s-2", "s-1"], "sessions (in another order)"),
        (branches, "nodes.1.config.match", "any", "which rules must hold (now any, was all)"),
        (branches, "nodes.1.config.exclude", True, "a record that matches (now dropped, was kept)"),
        (branches, "nodes.1.config.rules.1.value", "zsh", 'the text contains "zsh" (capitals'),
        (branches, "nodes.1.inputs.records", "judged.records", 'what "Shell" reads as records'),
        (branches, "nodes.2.config.llm.model.id", OTHER_MODEL, "the model (now kimi-k3-1-pro, was"),
        (branches, "nodes.2.config.llm.question", "Is it risky?", "the question (1 line added, 1"),
        (branches, "nodes.2.config.llm.unsure", "drop", "an unsure answer (now dropped, was kept)"),
        (branches, "nodes.3.config.op", "and", "how the lists join (now both, was either)"),
        (branches, "nodes.5.config.min_count", 9, "the smallest count shown (now 9, was 5)"),
        (branches, "nodes.5.config.records.max_records", 9, "the most records (now 9, was 20)"),
        (branches, "nodes.5.config.max_result_bytes", 99, "largest result, in bytes (now 99, was"),
        (answers, "nodes.1.config.user_prompt", "{{records}}", "the request (0 lines added, 2 rem"),
        (answers, "nodes.1.config.model.max_output_tokens", 99, "in tokens (now 99, was 512)"),
        (answers, "nodes.2.config.group_by", "record", 'group_by of "Sort" (not used'),
        (answers, "nodes.2.config.window", 3, 'window of "Sort" (not used'),
        (answers, "nodes.2.config.labels.0.flag", True, "work is now a flagged label"),
        (answers, "nodes.2.config.labels.0.description", "x", 'of work, was "about work"'),
        (answers, "nodes.4.config.fields.1.description", "Sum", "Was: How many"),
        (windows, "nodes.1.config.window", 1, "the records in a part (now 1, was 12)"),
        (windows, "nodes.1.config.output_contract.score", False, "see the confidence (now no, was"),
        (windows, "nodes.0.config.max_records", 9, "max_records of"),
        (windows, "nodes.2.config.fields.1.from", "proportion.work", "was read from proportion.p"),
        (
            windows,
            "nodes.2.config.privacy.max_result_bytes",
            9,
            'result of "Report", in bytes (now',
        ),
        (windows, "nodes.2.config.privacy.allow_free_text", True, "free text (now yes, was no)"),
        (windows, "title", "New?", 'the plan\'s title (now "New?", was "An invented question?")'),
        (windows, "description", "New", "the plan's description"),
    ]
    for plan, path, value, words in cases:
        keys = tuple(int(k) if k.isdigit() else k for k in path.split("."))
        change = compare(side(plan()), side(put(plan(), keys, value), 2))
        assert words in said(change), (path, said(change))


def test_two_changes_are_both_named(side):
    """A change that an item tells does not cover for one it does not."""
    plan = put(windows(), ("nodes", 1, "config", "threshold"), 0.9)
    plan["title"] = "Another question?"
    change = by_key(compare(side(windows()), side(plan, 2)).left_out)
    assert change["cutoff:judge"].text == "Confidence cut-off 0.6, now 0.9."
    assert "the plan's title" in change["other"].detail
    assert change["other"].text == "Other parts of the plan changed. Read plan.yaml."


def test_a_value_written_another_way_is_said_without_a_chip_on_the_value(side):
    """``from`` equal to the name, and no ``from``, release the same thing. The plans differ."""
    fields = [{"name": "count", "type": "integer", "description": "Judged"}]
    old = windows()
    old["nodes"][2] = final_report("judge.results", fields)
    new = put(old, ("nodes", 2, "config", "fields", 0, "from"), "count")
    change = compare(side(old), side(new, 2))
    assert change.leaves == ()
    assert "fields.count.from" in by_key(change.left_out)["other"].detail


def test_a_difference_nobody_can_name_is_still_said(side):
    old = side(windows())
    odd = replace(old, bundle=replace(old.bundle, digest="sha256:" + "1" * 64))
    (item,) = compare(old, odd).left_out
    assert (item.key, item.chip) == ("other", "changed")
    assert "could not name the difference" in item.detail


def test_true_and_one_are_two_values(side):
    old = put(branches(), ("nodes", 1, "config", "rules", 0), rule("length", "at_least", 1))
    new = put(branches(), ("nodes", 1, "config", "rules", 0), rule("length", "at_least", True))
    assert not silent(side(old), side(new, 2, like=side(old)))


# ---------------------------------------------------------------- steps that come and go


def test_a_new_filter_is_named_with_what_it_does_and_what_reads_it(side):
    old = document(logs(), records_report("logs.records"))
    new = document(
        logs(),
        filter_rules("shell", "logs.records", rule("content", "contains", "bash")),
        records_report("shell.records"),
    )
    change = by_key(compare(side(old), side(new, 2)).left_out)
    assert change["filter:shell"].chip == "new"
    assert change["filter:shell"].text == (
        'The filter "Shell" keeps only records where the text contains "bash".'
    )
    assert 'a new step, "Shell" (Filter)' in change["other"].detail
    assert 'what "Report" reads as records (now "Shell" (shell.records), was "Agent sessions"' in (
        change["other"].detail
    )
    back = by_key(compare(side(new, 2), side(old, 3)).left_out)
    assert back["filter:shell"].chip == "removed"


def test_a_filter_that_stops_asking_a_model_says_what_it_was(side):
    old = document(logs(), filter_model("f", "logs.records"), records_report("f.records"))
    rules = filter_rules("f", "logs.records", rule("content", "contains", "a"))
    new = document(logs(), rules, records_report("f.records"))
    item = by_key(compare(side(old), side(new, 2)).left_out)["filter:f"]
    assert item.text == 'The filter "F" keeps only records where the text contains "a".'
    assert item.detail == (
        'It worked another way. Was: In "F" a model drops each record that does not match.'
        ' Its question was: "Does it touch customer data?"'
    )
    assert "Was: The filter" in said(compare(side(new), side(old, 2)))


def test_a_step_that_changes_its_name_is_an_old_one_gone_and_a_new_one(side):
    new = json.loads(json.dumps(windows()).replace("judge", "judged"))
    change = by_key(compare(side(windows()), side(new, 2)).left_out)
    assert change["cutoff:judge"].chip == "removed"
    assert change["cutoff:judged"].chip == "new"
    renamed = json.loads(json.dumps(windows()).replace('"logs', '"source'))
    other = by_key(compare(side(windows()), side(renamed, 2)).left_out)["other"]
    assert "a new step" in other.detail and "a step that is gone" in other.detail


def test_a_filter_beside_the_report_does_not_claim_to_filter_it(side):
    plan = document(
        logs(),
        filter_rules("aside", "logs.records", rule("content", "contains", "bash")),
        records_report("logs.records"),
    )
    item = by_key(meaning.compare(None, side(plan)).left_out)["filter:aside"]
    assert item.detail.startswith(DEAD)
    assert not any("filter" in line for line in meaning.measures(side(plan)))
    assert DEAD in meaning.step(side(plan), "aside", str).notes


def test_a_filter_on_one_branch_says_that_there_is_a_way_around(side):
    items = by_key(compare(None, side(branches())).left_out)
    assert AROUND in items["filter:shell"].detail
    assert AROUND not in items["python:pick"].detail
    assert AROUND not in items["combine:both"].detail


def test_python_before_a_model_says_when_another_model_reads_around_it(side):
    mask = python(
        "mask",
        {"records": "logs.records"},
        DOC + RUN_ITEMS,
        {"name": "items", "type": "Items", "fields": {}},
    )
    count = "def run(a, b=None):\n    return {}\n".replace(", b=None", ", b")
    join = python(
        "count",
        {"a": "first.results", "b": "second.results"},
        count,
        {"name": "v", "type": "Value", "fields": {"n": "integer"}},
    )
    report = final_report("count.v", [{"name": "n", "type": "integer"}])
    around = document(
        logs(),
        mask,
        classifier("first", "mask.items"),
        classifier("second", "logs.records"),
        join,
        report,
    )
    item = by_key(compare(None, side(around)).left_out)["python:mask"]
    assert AROUND in item.detail
    through = put(around, ("nodes", 3, "inputs", "items"), "mask.items")
    item = by_key(compare(None, side(through)).left_out)["python:mask"]
    assert AROUND not in item.detail
    # The same step, untouched: what it says of the plan is no longer true, so it changed.
    changed = by_key(compare(side(through), side(around, 2)).left_out)
    assert changed["python:mask"].chip == "changed"
    assert f"New in this version: {AROUND}" in changed["python:mask"].detail
    changed = by_key(compare(side(around), side(through, 2)).left_out)
    assert f"No longer true: {AROUND}" in changed["python:mask"].detail


def test_with_two_model_steps_each_item_names_its_step(side):
    items = by_key(compare(None, side(answers())).left_out)
    assert items["cutoff:sort"].text == '"Sort": Confidence cut-off 0.6.'
    assert items["labels:why"].text == (
        '"Why": The model\'s instructions: 1 line, and a request of 3 lines.'
        " One answer per session."
    )


# ---------------------------------------------------------------- the log source


@pytest.mark.parametrize(
    ("kinds", "text", "detail"),
    [
        (
            ["tool_call", "request"],
            "The log source reads requests and tool calls only.",
            "Responses and tool results are not read.",
        ),
        (
            ["request", "response", "tool_call"],
            "The log source reads requests, responses and tool calls only.",
            "Tool results are not read.",
        ),
        (
            ["tool_result", "tool_call", "response", "request"],
            "The log source reads every kind of record.",
            "",
        ),
    ],
)
def test_the_kinds_of_record(side, kinds, text, detail):
    plan = document(logs(filter={"kinds": kinds, "keywords": []}), records_report("logs.records"))
    item = by_key(compare(None, side(plan)).left_out)["kinds"]
    assert (item.text, item.detail) == (text, detail)


START, END = "2026-12-01T00:00:00Z", "2027-01-01T00:00:00Z"
DATES = "1 Dec 2026, 00:00 UTC, to 1 Jan 2027, 00:00 UTC"


@pytest.mark.parametrize(
    ("scope", "text", "detail"),
    [
        ({}, "any period of assistant-prod, every sender.", ""),
        ({"agents": ["ana"]}, "any period of assistant-prod, 1 sender named in the plan.", ""),
        (
            {"agents": ["ana", "bo"], "window_start": START, "window_end": END},
            f"assistant-prod, {DATES}, 2 senders named in the plan.",
            "The box enforces the period and the senders.",
        ),
        (
            {"window_start": START, "window_end": END},
            "any period of assistant-prod, every sender.",
            "The plan names a period but no sender, so the box does not enforce it."
            f" The period it names: {DATES}.",
        ),
        (
            {"agents": ["ana"], "window_start": START},
            "any period of assistant-prod, 1 sender named in the plan.",
            "The plan names only a start for the period, so the box does not enforce it."
            " The period it names: from 1 Dec 2026, 00:00 UTC.",
        ),
    ],
)
def test_the_logs_a_run_may_read_and_who_enforces_it(side, scope, text, detail):
    plan = document(logs(input_scope={"agents": []} | scope), records_report("logs.records"))
    made = side(plan)
    item = by_key(compare(None, made).left_out)["logs"]
    assert (item.text, item.detail) == (f"Logs a run may read: {text}", detail)
    assert ("The box enforces" in item.detail) == ("input_scope" in made.bundle.config)


def test_keywords_and_sessions_as_the_box_uses_them(side):
    chosen = {"kinds": ["request"], "keywords": ["", 'say "hi"'], "sessions": ["s-1"]}
    plan = document(logs(filter=chosen), records_report("logs.records"))
    items = by_key(compare(None, side(plan)).left_out)
    assert items["keywords"].text == (
        'Only records that contain one of these words are read: "say \\"hi\\"".'
    )
    assert items["sessions"].text == "The plan names 1 session. No other session is read."
    # The box ignores an empty word and an empty list of sessions: so does the summary.
    chosen = {"kinds": ["request"], "keywords": [""], "sessions": []}
    empty = document(logs(filter=chosen), records_report("logs.records"))
    assert not {"keywords", "sessions"} & by_key(compare(None, side(empty)).left_out).keys()
    assert not silent(side(empty), side(document(logs(), records_report("logs.records")), 2))


def test_every_rule_has_its_words():
    cases = {
        'the text contains "a"': rule("content", "contains", "a"),
        'the text does not contain "a"': rule("content", "not_contains", "a"),
        'the text is exactly "a" (capitals matter)': rule(
            "content", "equals", "a", case_sensitive=True
        ),
        'the text starts with "a"': rule("content", "starts_with", "a"),
        'the text ends with "a"': rule("content", "ends_with", "a"),
        'the text matches the pattern "a+"': rule("content", "regex", "a+"),
        "the kind is request or tool_call": rule("kind", "in", ["request", "tool_call"]),
        "the sender is ana": rule("agent", "in", ["ana"]),
        "the sender is not ana": rule("agent", "not_in", ["ana"]),
        "the session is s-1": rule("session", "in", ["s-1"]),
        "the session is none of s-1 and s-2": rule("session", "not_in", ["s-1", "s-2"]),
        "the time is before 1 Dec 2026, 00:00 UTC": rule("time", "before", START),
        "the time is 1 Dec 2026, 00:00 UTC, or later": rule("time", "after", START),
        "the time is from 1 Dec 2026, 00:00 UTC, to before 1 Jan 2027, 00:00 UTC": rule(
            "time", "between", [START, END]
        ),
        "the text has at least 1,000 characters": rule("length", "at_least", 1000),
        "the text has at most 1 character": rule("length", "at_most", 1),
    }
    assert {(r["field"], r["op"]) for r in cases.values()} == {
        (field, op) for field, ops in FIELD_OPS.items() for op in ops
    }
    for words, made in cases.items():
        assert meaning.rule_words(made) == words
    assert "cannot put in words" in meaning.rule_words(rule("content", "new_op", "a"))


@pytest.mark.parametrize(
    ("match", "exclude", "words"),
    [
        ("all", False, "keeps only records that meet every one of these 2 rules: "),
        ("any", False, "keeps only records that meet at least one of these 2 rules: "),
        ("all", True, "drops records that meet every one of these 2 rules: "),
        ("any", True, "drops records that meet at least one of these 2 rules: "),
    ],
)
def test_a_filter_with_two_rules(side, match, exclude, words):
    rules = rule("content", "contains", "a"), rule("length", "at_most", 9)
    made = filter_rules("f", "logs.records", *rules, match=match, exclude=exclude)
    plan = document(logs(), made, records_report("f.records"))
    text = by_key(compare(None, side(plan)).left_out)["filter:f"].text
    assert text == (
        f'The filter "F" {words}the text contains "a"; the text has at most 9 characters.'
    )


def test_a_model_filter_says_what_it_drops_and_what_doubt_does(side):
    def item(**changes):
        plan = document(
            logs(), filter_model("f", "logs.records", **changes), records_report("f.records")
        )
        return by_key(compare(None, side(plan)).left_out)["filter:f"]

    kept = item()
    assert kept.text == 'In "F" a model drops each record that does not match.'
    assert "Below a confidence of 0.5 the answer is unsure and the record is kept." in kept.detail
    assert kept.quote == "Does it touch customer data?"
    assert "the session is dropped." in item(unsure="drop", judge="session").detail
    plan = document(logs(), filter_model("f", "logs.records"), records_report("f.records"))
    del plan["nodes"][1]["config"]["llm"]["threshold"]
    detail = by_key(compare(None, side(plan)).left_out)["filter:f"].detail
    assert "The answer counts whatever the model's confidence." in detail


# ---------------------------------------------------------------- the cut-off and the unit


def test_the_cut_off_that_comes_goes_and_falls(side):
    def cutoff(old, new):
        plans = []
        for limit in (old, new):
            plan = windows()
            plan["nodes"][1]["config"] |= {"group_by": "record", "threshold": limit}
            if limit is None:
                del plan["nodes"][1]["config"]["threshold"]
            plans.append(plan)
        return by_key(compare(side(plans[0]), side(plans[1], 2)).left_out)["cutoff:judge"]

    assert cutoff(0.6, 0.55).text == "Confidence cut-off 0.6, now 0.55."
    assert cutoff(0.6, 0.55).detail.endswith("Expect fewer unsure records.")
    assert cutoff(None, 0.6).text == "Confidence cut-off 0.6, before there was none."
    gone = cutoff(0.6, None)
    assert gone.text == "No confidence cut-off, was 0.6: every record gets a label."
    assert gone.detail == "Expect no unsure records."
    # Never rounded: the two differ, and so do the words.
    assert cutoff(0.7, 0.7000001).text == "Confidence cut-off 0.7, now 0.7000001."
    assert "so every record gets a label" in cutoff(0.6, 0).detail


def test_what_a_model_labels_is_named_for_what_it_is(side):
    """A long session that is read in parts gets a label for each part."""
    items = by_key(compare(None, side(windows())).left_out)
    assert items["window:judge"].text == (
        "The model reads up to 12 records of a session at a time."
    )
    assert "The model gives each part of a session a label" in items["cutoff:judge"].detail
    plan = put(windows(), ("nodes", 1, "config", "group_by"), "record")
    items = by_key(compare(None, side(plan)).left_out)
    assert items["window:judge"].text == "The model reads one record at a time."
    assert "Below 0.6 the record is unsure." in items["cutoff:judge"].detail
    # Whole sessions reach a free step, and its answers the classifier.
    items = by_key(compare(None, side(answers())).left_out)
    assert "Below 0.6 the session is unsure." in items["cutoff:sort"].detail
    assert "window:sort" not in items


def test_a_changed_model_is_named_first(side):
    plan = put(windows(), ("nodes", 1, "config", "model", "id"), OTHER_MODEL)
    plan["nodes"][1]["config"]["instructions"] += "\nMore."
    item = by_key(compare(side(windows()), side(plan, 2)).left_out)["labels:judge"]
    assert item.text.startswith("The model changed: kimi-k3-1-pro, was gpt-oss-safeguard-120b.")
    assert item.detail.startswith("Also changed: the instructions (2 lines added, 1 removed).")


# ---------------------------------------------------------------- Python


def reading(code):
    return meaning.read_python(code)


def test_constants_are_the_text_of_the_source():
    found = reading(
        '"""Doc."""\nimport re\nA = 1\nB: int = 0x10\nC = re.compile("x")\nD = [1, 2]\n'
        'E = -0.10\nF = "é" "b"\nG = 1; H = {"a": (1, None)}\n'
    )
    assert found.docstring == "Doc."
    assert found.constants == (
        ("A", "1"),
        ("B", "0x10"),
        ("D", "[1, 2]"),
        ("E", "-0.10"),
        ("F", '"é" "b"'),
        ("G", "1"),
        ("H", '{"a": (1, None)}'),
    )
    assert found.computed == 1


@pytest.mark.parametrize(
    "more",
    [
        "LIMIT = 0.5",
        "from math import pi as LIMIT",
        "def LIMIT():\n    pass",
        "X = (LIMIT := 0.5)",
        "LIMIT, Y = 1, 2",
        "LIMIT[0] = 5",
        "def f(x=(LIMIT := 5)):\n    pass",
        "Z = LIMIT = 3",
    ],
)
def test_a_name_set_again_is_not_shown_as_a_constant(more):
    """Showing the first value would tell the auditor a limit that does not hold."""
    assert "LIMIT" not in dict(reading(f"LIMIT = 0.10\n{more}\n").constants)


def test_a_literal_over_several_lines_shows_its_first():
    text = "[\n    1,\n    2,\n]"
    assert reading(f"W = {text}\n").constants == (("W", text),)
    assert meaning.constant("W", text) == "W = [ ..."


@pytest.mark.parametrize(
    "code",
    [
        "A = " + "-" * 60_000 + "1",
        "A = " + "(" * 5_000 + ")" * 5_000,
        "A = " + "[" * 150 + "]" * 150,
        "A = 0x" + "f" * 50_000,
        "A = " + "9" * 50_000,
        "A = {[]: 1}\nB = {{}}",
        "A = 1\0",
        "def run(:",
        "A = '\ud800'",
        "A = " + "+".join(["1"] * 5_000),
    ],
)
def test_no_code_breaks_the_summary(code):
    """Found while the plan was written: ``ast.parse`` raises MemoryError on a chain of signs,
    and ``repr`` of a long hexadecimal number raises ValueError."""
    found = reading(code)
    for name, value in found.constants:
        assert len(meaning.constant(name, value)) < 100


def test_python_is_read_and_never_run(side, tmp_path):
    """A step that writes a file when it is imported, in each place that runs at import."""
    trace = tmp_path / "ran"
    write = f"open({str(trace)!r}, 'w').close()"
    code = (
        f"A = {write}\n{write}\nclass C:\n    x = {write}\n"
        f"def run(records, y={write}):\n    return []\n"
    )
    plan = document(
        logs(),
        python(
            "p",
            {"records": "logs.records"},
            code,
            {"name": "kept", "type": "LogRecords", "fields": {}},
        ),
        records_report("p.kept"),
    )
    made = side(plan, like=side(branches()))  # the box refuses such code
    compare(None, made)
    more = put(plan, ("nodes", 1, "config", "code"), code + "\n")
    compare(made, side(more, 2, like=made))
    meaning.step(made, "p", str)
    assert not trace.exists()


def test_every_view_has_the_types_of_the_contract(side):
    for plan in (branches(), answers(), windows()):
        made = side(plan)
        change = compare(side(windows()), side(plan, 2))
        rows = (*change.leaves, *change.leaves_same, *change.left_out, *change.left_out_same)
        views = [*rows, *(meaning.step(made, name, str) for name in made.bundle.order)]
        assert [problem for view in views for problem in problems(view, type(view), "view")] == []


def test_a_huge_constant_stays_on_the_page_as_text(side):
    code = "BIG = 0x" + "f" * 40_000 + "\n" + RUN_ITEMS
    plan = document(
        logs(),
        python(
            "p", {"records": "logs.records"}, code, {"name": "i", "type": "Items", "fields": {}}
        ),
        classifier("judge", "p.i"),
        final_report("judge.results", [{"name": "n", "type": "integer", "from": "count"}]),
    )
    detail = by_key(compare(None, side(plan)).left_out)["python:p"].detail
    assert "BIG = 0xffff" in detail and len(detail) < 400


def test_a_changed_constant_is_shown_with_its_old_text(version, example):
    old = version(1)
    text = example[1]["steps/summary.py"].replace("LIMIT = 0.10", "LIMIT = 0.5")
    plan = put(old.plan, ("nodes", 3, "config", "code"), text)
    new = replace(old, plan=plan, bundle=replace(old.bundle, plan=plan, digest="sha256:x"))
    item = by_key(compare(old, new).left_out)["python:summary"]
    assert item.text == "summary.py changed (1 line added, 1 removed)."
    assert "Constant LIMIT = 0.5, was 0.10." in item.detail


def test_a_changed_description_is_quoted(version, example):
    old = version(1)
    text = example[1]["steps/summary.py"].replace("Turn the labels", "Turn all labels")
    plan = put(old.plan, ("nodes", 3, "config", "code"), text)
    new = replace(old, plan=plan, bundle=replace(old.bundle, plan=plan))
    item = by_key(compare(old, new).left_out)["python:summary"]
    assert item.detail.endswith("Northwind Labs now describes it:")
    assert item.quote == "Turn all labels into the numbers the report releases."


def test_an_output_that_the_report_does_not_release_is_named(side):
    """``unsure`` of the example is told as a new value. A field that is not released is not."""

    def plan(fields):
        return document(
            logs(),
            classifier("judge", "logs.records"),
            python(
                "count",
                {"labels": "judge.results"},
                "def run(labels):\n    return {}\n",
                {"name": "v", "type": "Value", "fields": fields},
            ),
            final_report("count.v", [{"name": "n", "type": "integer"}]),
        )

    old, new = plan({"n": "integer"}), plan({"n": "integer", "hidden": "integer"})
    item = by_key(compare(side(old), side(new, 2)).left_out)["python:count"]
    assert "What it returns (added hidden integer)." in item.detail


def test_what_python_does_is_said_for_what_the_box_lets_it_do(side):
    """A step that hands on log records can only choose among them: the box puts the run's
    own records back."""
    item = by_key(compare(None, side(branches())).left_out)["python:pick"]
    assert item.text == 'The code of "Pick" chooses which records reach the report.'


def test_two_files_of_one_name_are_told_apart(version):
    made = version(1)
    steps = {"sessions": "a/run.py", "summary": "b/run.py"}
    made = replace(made, version=replace(made.version, steps=steps))
    items = by_key(compare(None, made).left_out)
    assert items["python:sessions"].text.startswith("a/run.py rewrites")


def test_a_file_that_moves_and_changes_nothing_is_no_change(version):
    old = version(1)
    steps = {"sessions": "steps/one.py", "summary": "steps/summary.py"}
    new = replace(old, version=replace(old.version, steps=steps))
    assert silent(old, new)


# ---------------------------------------------------------------- what leaves the box


def test_a_records_report_says_what_leaves(side):
    made = side(branches())
    found = leaves(made)
    assert [v.name for v in found.values] == [
        "record_count",
        "agent_count",
        "agent_ids",
        "first_ts",
        "records_total",
        "records_included",
        "records",
    ]
    assert found.free_text and found.records
    assert found.notes == (
        "This plan discloses records: up to 20 per run, with session id, kind,"
        " text (first 200 characters).",
        "Sender names leave the box.",
    )
    line = meaning.lead(found)
    assert line == f"7 values per run. {' '.join(found.notes)}"
    assert "Snoopy's words" in meaning.meanings_note(made)
    items = by_key(compare(None, made).left_out)
    assert items["cut"].text == "At most 20 records leave, each cut to 200 characters."
    # The box suppresses small counts, but not these two (graph.build_records_report).
    assert items["minimum"].detail == (
        "records_total and records_included are not covered: they are exact."
    )


def test_a_records_report_without_records(side):
    config = {"metadata": ["record_count"], "include_records": False}
    plan = document(logs(), records_report("logs.records", **config))
    del plan["nodes"][1]["config"]["records"]
    found = leaves(side(plan))
    assert not found.free_text and not found.records and found.notes == ()
    assert meaning.lead(found) == "1 value per run. No free text, no records."
    change = compare(side(plan), side(document(logs(), records_report("logs.records")), 2))
    assert {r.name: r.chip for r in change.leaves}["records"] == "new"
    assert by_key(change.left_out)["cut"].chip == "new"


def test_records_with_a_sender_and_no_text(side):
    rc = {"max_records": 1, "fields": ["id", "agent_id"], "max_content_chars": 9}
    plan = document(logs(), records_report("logs.records", metadata=[], records=rc))
    found = leaves(side(plan))
    assert found.records and not found.free_text
    assert "Sender names leave the box." in found.notes
    assert meaning.lead(found).startswith("3 values per run. No free text. This plan discloses")
    text = by_key(compare(None, side(plan)).left_out)["cut"].text
    assert text == "At most 1 record leaves, without its text."


def test_free_text_is_named(side):
    found = leaves(side(answers()))
    assert found.free_text and not found.records
    assert meaning.lead(found) == (
        "2 values per run. Free text leaves the box: summary. No records."
    )
    assert "which holds free text, and never the data" in meaning.measures(side(answers()))[-1]
    assert meaning.report_line(side(answers())).startswith("Free text leaves the box: summary.")


def test_the_report_of_a_plan_that_includes_records_does_not_say_never_the_logs(side):
    last = meaning.measures(side(branches()))[-1]
    assert last == (
        "Halden Assurance receives the result, which can hold up to 20 records of the data."
    )


@pytest.mark.parametrize("plan", [branches, answers, windows])
def test_bits_are_the_box_s_and_no_value_says_more_than_the_whole(side, plan):
    made = side(plan())
    found, schema = leaves(made), made.bundle.config["output_schema"]["properties"]
    assert found.bits == capacity(made.bundle.config)
    assert [v.bits for v in found.values] == [
        min(check_schema(schema[v.name]), found.bits) for v in found.values
    ]


def test_a_value_without_a_description_shows_its_name(side):
    row = leaves(side(windows())).values[1]
    assert (row.meaning, row.has_meaning) == ("share", False)


def test_the_chips_of_a_value(side):
    def change(**fields):
        plan = put(windows(), ("nodes", 2, "config", "fields", 0), fields)
        return compare(side(windows()), side(plan, 2)).leaves

    base = {"name": "parts", "type": "integer", "from": "count", "description": "Judged"}
    (row,) = change(**base | {"from": "count.work"})
    assert (row.chip, row.was) == (
        "source changed",
        "Now read from count.work, was read from count.",
    )
    (row,) = change(**base | {"type": "number"})
    assert (row.chip, row.was) == ("type changed", "Was: integer.")
    (row,) = change(**base | {"type": "number", "description": "All", "from": "max_score"})
    assert (row.chip, row.was) == (
        "type changed",
        "Was: integer. Judged. Now read from max_score, was read from count.",
    )
    del base["description"]
    (row,) = change(**base)
    assert (row.meaning, row.chip, row.was) == ("parts", "meaning changed", "Was: Judged")
    first, second = change(name="all", type="integer", **{"from": "count"})
    assert (first.name, first.chip) == ("all", "new")
    assert (second.name, second.chip) == ("parts", "removed")


# ---------------------------------------------------------------- panels of the other steps


def test_the_panel_of_every_kind_of_step(side):
    for plan in (branches(), answers(), windows()):
        made = side(plan)
        for n, name in enumerate(made.bundle.order, 1):
            panel = meaning.step(made, name, lambda s: f"?step={s}")
            assert (panel.n, panel.total) == (n, len(made.bundle.order))
            assert (panel.previous is None) == (n == 1)
            assert (panel.following is None) == (n == panel.total)


def test_the_panel_of_a_filter_and_of_a_free_step(side):
    made = side(branches())
    panel = meaning.step(made, "shell", str)
    assert panel.kind == "Filter" and panel.body == "filter"
    assert panel.facts[0].values[0] == "the kind is tool_call"
    assert panel.facts[0].note == "All must be true. Everything else is dropped."
    assert meaning.step(made, "judged", str).instructions == "Does it touch customer data?"
    source = meaning.step(made, "logs", str)
    assert {f.label: f.values for f in source.facts} == {
        "Source": ("assistant-prod",),
        "Reads": ("Requests and tool calls only",),
        "Keywords": ("deploy", "delete"),
        "Sessions": ("s-1", "s-2"),
        "Senders": ("ana", "bo"),
        "Period": (DATES,),
    }
    free = meaning.step(side(answers()), "why", str)
    assert free.described_by == "Northwind Labs gives no description. Read the instructions."
    assert free.facts[2].label == "Asked for each session"


def test_the_panel_shows_the_signed_code_and_not_another_file(version):
    """The step's text comes from plan.json: that is what both sign."""
    made = replace(version(1), source={"steps/summary.py": "x = 'another text'\n"})
    panel = meaning.step(made, "summary", str)
    assert panel.file.text == made.plan["nodes"][3]["config"]["code"]


def test_the_report_panel_says_where_a_value_is_read(side):
    facts = meaning.step(side(windows()), "report", str).facts
    assert facts[0].values == (
        "parts: number of items judged",
        "share: share of items labelled private, 0 to 1",
    )


# ---------------------------------------------------------------- hostile text


def texts(value):
    """Every text of a view, however deep."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from texts(item)
    elif isinstance(value, list | tuple | set):
        for item in value:
            yield from texts(item)
    elif hasattr(value, "__dataclass_fields__"):
        for name in value.__dataclass_fields__:
            yield from texts(getattr(value, name))


HIDING = "a\u202eb\u200bc\rd\u2028e\U000e0041f\xadg"
FREE = {"title", "description", "instructions", "question", "system_prompt", "source", "code"}
LISTS = {"keywords", "sessions", "positive_examples", "negative_examples", "yes_examples"}


def spoiled(plan, text):
    """``text`` in every place where a plan may hold free text."""

    def walk(value, key=None):
        if isinstance(value, dict):
            return {k: walk(v, k) for k, v in value.items()}
        if isinstance(value, list):
            if key in LISTS or key == "no_examples":
                return [f"{text}{i}" for i, _ in enumerate(value)] or [text]
            return [walk(v) for v in value]
        if key == "code":
            return f"{json.dumps(text)}\nHOSTILE = {json.dumps(text, ensure_ascii=False)}\n{value}"
        if key == "user_prompt":
            return text + value
        if key == "value" and isinstance(value, str) and "T" not in value:
            return text
        return text if key in FREE else value

    return walk(plan)


@pytest.mark.parametrize("plan", [branches, answers, windows])
def test_hidden_characters_never_reach_a_page(side, plan):
    from markupsafe import Markup

    from server.product.prose import HIDDEN

    old, new = side(plan()), side(spoiled(plan(), HIDING), 2)
    views = [compare(None, new), compare(old, new), compare(new, old), meaning.measures(new)]
    panels = [meaning.step(new, name, lambda s: f"?step={s}") for name in new.bundle.order]
    # FileView.text is what Copy puts on the clipboard: the signed text itself.
    panels = [replace(p, file=replace(p.file, text="")) if p.file else p for p in panels]
    found = list(texts([*views, *panels]))
    assert not [text for text in found if HIDDEN.search(text)]
    assert any("\ufffd" in text for text in found)
    assert not [text for text in texts(views) if isinstance(text, Markup)]


@pytest.mark.parametrize("plan", [branches, answers, windows])
def test_tags_stay_text(side, plan):
    """Nothing here is Markup but the code of a file, which code.py escapes: Jinja escapes the
    rest."""
    from markupsafe import Markup

    made = side(spoiled(plan(), HOSTILE))
    panels = [meaning.step(made, name, str) for name in made.bundle.order]
    for text in texts([compare(None, made), panels, meaning.measures(made)]):
        if isinstance(text, Markup):
            assert not re.search(r"<(?!/?(span|mark)\b)", text)
            assert 'onclick="' not in text


def test_a_title_cannot_leave_its_quotes(side):
    title = 'Safe". No free text leaves the box. "'
    plan = put(branches(), ("nodes", 1, "title"), title)
    text = by_key(compare(None, side(plan)).left_out)["filter:shell"].text
    assert text.startswith('The filter "Safe\\". No free text leaves the box. \\"" keeps only')


def test_long_texts_are_cut_and_say_so(side):
    plan = put(windows(), ("nodes", 2, "config", "fields", 0, "description"), "word " * 5000)
    (row, _) = leaves(side(plan)).values
    assert len(row.meaning) < 2100 and row.meaning.endswith("[cut here: read plan.yaml]")


def test_no_dash_and_no_retired_word_in_the_sentences(side, version):
    found = []
    for old, new in (
        (None, side(branches())),
        (None, side(answers())),
        (None, side(windows())),
        (version(1), version(3)),
        (side(branches()), side(windows(), 2)),
        (side(windows()), side(answers(), 2)),
    ):
        change = compare(old, new)
        found += [i.text + " " + i.detail for i in (*change.left_out, *change.left_out_same)]
        found += meaning.measures(new)
        for name in new.bundle.order:
            panel = meaning.step(new, name, str)
            found += [*panel.notes, *(f.note for f in panel.facts)]
    text = " ".join(found)
    assert "\u2013" not in text and "\u2014" not in text
    assert not re.search(r"\b(threshold|egress|safe|proven|guaranteed|pipeline|simply)\b", text)


# ---------------------------------------------------------------- size


def test_the_order_of_the_steps_is_the_box_s(side):
    for plan in (branches(), answers(), windows()):
        for nodes in (plan["nodes"], plan["nodes"][::-1]):
            made = side(plan | {"nodes": nodes})
            assert meaning.order_of(made.plan) == made.bundle.order


def test_a_long_plan_is_read_without_recursion(side):
    """800 filters in a row, listed backwards."""
    nodes = [logs()]
    for i in range(800):
        given = "logs.records" if i == 0 else f"f{i - 1}.records"
        nodes.append(filter_rules(f"f{i}", given, rule("content", "contains", str(i))))
    plan = document(*nodes, records_report("f799.records"))
    old = SimpleNamespace(**side(branches()).__dict__)
    bundle = replace(old.bundle, plan=plan)
    made = Side(plan | {"nodes": nodes[::-1] + plan["nodes"][-1:]}, bundle, old.version, {}, NAMES)
    assert len(meaning.items(made)) == 804  # kinds, logs, the filters, minimum, cut
    assert meaning.order_of(made.plan)[0] == "logs"


# ---------------------------------------------------------------- after the review of the code


def settings(plan, step):
    return next(n for n in plan["nodes"] if n["id"] == step)["config"]


def edited(side, example, change, prepare=None):
    """Version 3 of the example (``prepare``: changed first) against the same, changed."""
    old = decode(example.plan_json[3])
    if prepare:
        prepare(old)
    new = copy.deepcopy(old)
    change(new)
    return compare(side(old, steps=STEPS), side(new, 2, steps=STEPS))


def one_value(kind, source="count.private"):
    plan = windows()
    field = {"name": "private", "type": kind, "from": source, "description": "Private"}
    plan["nodes"][2]["config"]["fields"] = [field]
    return plan


def test_a_count_released_as_a_number_is_exact_and_the_page_says_so(side):
    """The box replaces a small value of type integer alone (graph.build_report)."""
    few = [{"item_id": str(i), "label": "private", "score": 0.9} for i in range(3)]
    for kind, released in (("integer", 0), ("number", 3.0)):
        plan = one_value(kind)
        report, model = plan["nodes"][2], plan["nodes"][1]
        assert build_report(report, model, "Classifications", few) == {"private": released}
    old, new = side(one_value("integer")), side(one_value("number"), 2)
    item = by_key(compare(old, new).left_out)["minimum"]
    assert (item.chip, item.text) == (
        "changed",
        "A count below 5 is reported as 0, except private.",
    )
    assert item.detail == "New in this version: private is not covered: it is exact."
    assert "0, except private." in meaning.report_line(new)
    assert "private is not covered" in meaning.value_notes(new)[0]
    assert "except" not in meaning.report_line(old) + meaning.value_notes(old)[0]
    share = side(one_value("number", "proportion.private"))
    assert by_key(compare(None, share).left_out)["minimum"].detail == ""


def test_a_value_says_from_where_it_is_read(side, example):
    def swap(plan):
        fields = settings(plan, "report")["fields"]
        fields[0]["from"], fields[1]["from"] = fields[1]["from"], fields[0]["from"]

    row = {r.name: r for r in edited(side, example, swap).leaves}["sessions"]
    assert (row.chip, row.was) == (
        "source changed",
        "Now read from unsure, was read from sessions.",
    )
    plan = decode(example.plan_json[3])
    settings(plan, "report")["fields"][0]["from"] = "unsure"
    first, *others = compare(None, side(plan, steps=STEPS)).leaves
    assert (first.chip, first.was) == ("", "It is read from unsure.")
    assert {row.was for row in others} == {None}


def test_a_part_that_changed_in_two_ways_tells_both(side, example):
    def labels(plan):
        found = settings(plan, "work_related")["labels"]
        found.reverse()
        found[0]["flag"] = False

    def detail(*changes):
        return by_key(edited(side, example, *changes).left_out)["labels:work_related"].detail

    said = detail(labels)
    assert "no longer a flagged label; the ones that stay are in another order)" in said

    def examples(*to):
        return lambda plan: settings(plan, "work_related").update(positive_examples=[*to])

    said = detail(examples("b", "a", "c"), examples("a", "b"))
    assert '(added "c"; the ones that stay are in another order)' in said
    said = detail(examples("a", "a", "c"), examples("a", "b"))
    assert '(added "c"; removed "b"; an entry is repeated or no longer is)' in said
    assert '(added "c"; an entry is repeated)' in detail(examples("a", "c", "c"), examples("a"))
    assert '(added "c")' in detail(examples("a", "c"), examples("a"))


@pytest.mark.parametrize("flag", [True, False])
def test_a_new_label_says_what_it_means_and_whether_it_is_flagged(side, example, flag):
    def add(plan):
        label = {"name": "other", "description": "anything else", "flag": flag}
        settings(plan, "work_related")["labels"].append(label)

    said = by_key(edited(side, example, add).left_out)["labels:work_related"].detail
    assert f'added other{", a flagged label" if flag else ""}: "anything else"' in said


LONG = "request: " + "Rewrite this paragraph for me. " * 8


@pytest.mark.parametrize(
    "put, says",
    [
        (
            lambda plan, text: settings(plan, "work_related").update(positive_examples=[text]),
            r'added (".+?"); removed (".+?")\)',
        ),
        (lambda plan, text: plan.update(description=text), r'now (".+?"), was (".+?")\)'),
        (
            lambda plan, text: settings(plan, "summary").update(
                code=f'TEXT = "{text}"\n\n\ndef run(labels):\n    return {{}}\n'
            ),
            r'Constant TEXT = (.+?"), was (.+?")\.',
        ),
        (
            lambda plan, text: settings(plan, "work_related")["labels"][0].update(description=text),
            r'now (".+?"), was (".+?")',
        ),
    ],
    ids=["example", "description", "constant", "label"],
)
def test_two_long_texts_that_differ_after_the_cut_do_not_look_the_same(side, example, put, says):
    change = edited(side, example, lambda p: put(p, LONG + "B"), lambda p: put(p, LONG + "A"))
    now, was = re.search(says, " ".join(item.detail for item in change.left_out)).groups()
    assert (now.rstrip('"')[-1], was.rstrip('"')[-1]) == ("B", "A")


def test_texts_that_differ_in_what_is_not_shown_say_so(side, example):
    change = edited(
        side,
        example,
        lambda plan: plan.update(description="a  b"),
        lambda plan: plan.update(description="a b"),
    )
    assert "which differs in what is not shown: read plan.yaml" in said_of(change)


def said_of(change):
    return " ".join(item.detail for item in change.left_out)


def test_a_constant_over_several_lines_that_changed_is_named(side, example):
    def write(word):
        code = f'SKIP = [\n    "{word}",\n]\n\n\ndef run(labels):\n    return {{}}\n'
        return lambda plan: settings(plan, "summary").update(code=code)

    change = edited(side, example, write("leisure"), write("homework"))
    assert "Constant SKIP changed (several lines): read the diff." in said_of(change)


@pytest.mark.parametrize(
    "inside",
    [
        "    LIMIT = 0.5",
        "    LIMIT += 1",
        "    for LIMIT in labels:\n        pass",
        "    return [LIMIT for LIMIT in labels]",
        "    def LIMIT():\n        pass",
        "    def f(LIMIT):\n        pass",
        "    from math import pi as LIMIT",
        "    LIMIT[0] = 5",
        "    match labels:\n        case [*LIMIT]:\n            pass",
        "    try:\n        pass\n    except ValueError as LIMIT:\n        pass",
    ],
)
def test_a_name_that_a_function_binds_is_not_shown_as_a_constant(inside):
    found = reading(f"LIMIT = 0.10\nOTHER = 1\n\n\ndef run(labels):\n{inside}\n")
    assert (found.constants, found.computed) == ((("OTHER", "1"),), 1)
    assert "LIMIT" not in meaning._constants(found)
    # Read and not bound: a constant as before.
    used = reading("LIMIT = 0.10\n\n\ndef run(labels):\n    return labels[LIMIT]\n")
    assert used.constants == (("LIMIT", "0.10"),)
