"""The values of a simulated run: written in advance by the repository, or generated."""

import json
import re

import pytest
from aiab.audit.protocol import canonical, decode
from aiab.baked.bundle import check_bundle
from aiab.baked.output import check_result
from conftest import START

from server.product import counts, demo
from server.product.store import Refused

HELD = counts.Held(28, 1198, 28, 415, "metadata")
DECEMBER = counts.period("2026-12", START)
NOVEMBER = counts.period("2026-11", START)


@pytest.fixture
def bundle(example, trust):
    """``bundle(3)``; ``bundle(1, change)`` with a plan the test changed."""

    def make(n=1, change=None):
        plan = decode(example.plan_json[n])
        if change:
            change(plan)
        return check_bundle({"plan.json": canonical(plan) + b"\n"}, trust)

    return make


def sample(default, **periods):
    return json.dumps({"default": default, **periods}).encode()


def fields(plan, *wanted, min_count=5, free_text=False):
    """The report releases these (name, type), straight from the summary step."""
    config = plan["nodes"][-1]["config"]
    config["fields"] = [
        {"name": name, "type": kind, "from": name, "description": name} for name, kind in wanted
    ]
    config["privacy"].update(min_count=min_count, allow_free_text=free_text)
    plan["nodes"][-2]["config"]["output"]["fields"] = dict(wanted)


def records_report(plan):
    plan["nodes"] = [
        plan["nodes"][0],
        {
            "id": "report",
            "type": "records_report",
            "title": "Report",
            "inputs": {"records": "logs.records"},
            "config": {
                "metadata": ["record_count", "session_count", "kind_counts", "first_ts"],
                "include_records": False,
                "min_count": 5,
                "max_result_bytes": 4096,
            },
        },
    ]


# ---------------------------------------------------------------- authored


def test_the_periods_own_entry_else_the_default(example, bundle):
    raw = example[1]["demo/results.json"].encode()
    november = counts.Held(31, 713, 31, 252, "metadata")
    assert demo.values(bundle(), raw, HELD, DECEMBER) == (
        {"sessions": 28, "not_work_share": 0.071, "over_threshold": False},
        "authored",
    )
    assert demo.values(bundle(), raw, november, NOVEMBER) == (
        {"sessions": 31, "not_work_share": 0.065, "over_threshold": False},
        "authored",
    )


def test_the_counts_stand_for_their_names(bundle):
    def change(plan):
        fields(plan, *((name, "integer") for name in "abcd"))

    raw = sample({"a": "$sessions", "b": "$records", "c": "$records_read", "d": "$sessions_read"})
    held = counts.Held(28, 1198, 9, 415, "metadata")
    result, _ = demo.values(bundle(1, change), raw, held, DECEMBER)
    assert result == {"a": 28, "b": 1198, "c": 415, "d": 9}
    made, how = demo.values(bundle(1, change), None, held, DECEMBER)
    assert how == "generated" and max(made.values()) <= 9  # no more than the plan reads


def test_a_count_that_is_not_known_is_not_made_up(bundle):
    def change(plan):
        fields(plan, ("c", "integer"))

    held = counts.Held(28, 1198, None, None, "keywords")
    with pytest.raises(Refused) as why:
        demo.values(bundle(1, change), sample({"c": "$records_read"}), held, DECEMBER)
    assert why.value.code == "invalid_output"
    with pytest.raises(Refused):
        demo.values(bundle(1, change), sample({"c": "$sessions_read"}), held, DECEMBER)


@pytest.mark.parametrize("count, released", [(1, 0), (4, 0), (5, 5), (0, 0)])
def test_a_small_count_is_reported_as_zero_as_the_box_does(bundle, count, released):
    held = counts.Held(count, 9, count, 9, "metadata")
    raw = sample({"sessions": "$sessions", "not_work_share": 1, "over_threshold": True})
    result, _ = demo.values(bundle(), raw, held, DECEMBER)
    assert result == {"sessions": released, "not_work_share": 1.0, "over_threshold": True}
    assert isinstance(result["not_work_share"], float) and result["over_threshold"] is True


@pytest.mark.parametrize(
    "entry",
    [
        {},
        {"sessions": 28, "not_work_share": 0.1},
        {"sessions": 28, "not_work_share": 0.1, "over_threshold": False, "more": 1},
        {"sessions": "28", "not_work_share": 0.1, "over_threshold": False},
        {"sessions": 28.0, "not_work_share": 0.1, "over_threshold": False},
        {"sessions": True, "not_work_share": 0.1, "over_threshold": False},
        {"sessions": 2**40, "not_work_share": 0.1, "over_threshold": False},
        {"sessions": 28, "not_work_share": "$share", "over_threshold": False},
        {"sessions": 28, "not_work_share": 0.1, "over_threshold": 0},
        {"sessions": 28, "not_work_share": None, "over_threshold": False},
        {"sessions": [28], "not_work_share": {"$sessions": 1}, "over_threshold": False},
    ],
)
def test_values_that_do_not_fit_the_report_are_refused(bundle, entry):
    with pytest.raises(Refused) as why:
        demo.values(bundle(), sample(entry), HELD, DECEMBER)
    assert why.value.code == "invalid_output"


def test_values_over_the_plans_size_are_refused(bundle):
    def change(plan):
        fields(plan, ("note", "string"), free_text=True)

    assert demo.values(bundle(1, change), sample({"note": "a" * 500}), HELD, DECEMBER)
    with pytest.raises(Refused):
        demo.values(bundle(1, change), sample({"note": "a" * 510}), HELD, DECEMBER)


def test_a_small_count_inside_a_records_report(bundle):
    kinds = {"request": 3, "response": 9, "tool_call": 0, "tool_result": 1}
    raw = sample({"record_count": 12, "session_count": 2, "kind_counts": kinds, "first_ts": ""})
    result, made = demo.values(bundle(1, records_report), raw, HELD, DECEMBER)
    assert made == "authored"
    assert result["session_count"] == 0 and result["record_count"] == 12
    assert result["kind_counts"] == {"request": 0, "response": 9, "tool_call": 0, "tool_result": 0}


# ---------------------------------------------------------------- generated


@pytest.mark.parametrize("raw", [None, b"not json", b'{"2026-12": {}}', b"[]"])
def test_without_a_usable_file_the_values_are_generated(bundle, raw):
    result, made = demo.values(bundle(), raw, HELD, DECEMBER)
    assert made == "generated"
    assert isinstance(result["sessions"], int) and 0 <= result["sessions"] <= 28
    assert 0 <= result["not_work_share"] <= 1
    assert re.fullmatch(r"[01]\.\d{1,3}", str(result["not_work_share"]))
    assert isinstance(result["over_threshold"], bool)


def test_generated_values_depend_on_the_plan_the_period_and_the_counts_only(bundle):
    first = demo.values(bundle(), None, HELD, DECEMBER)
    assert all(demo.values(bundle(), None, HELD, DECEMBER) == first for _ in range(3))
    others = [
        demo.values(bundle(), None, HELD, NOVEMBER),
        demo.values(bundle(3), None, HELD, DECEMBER),
        demo.values(bundle(), None, counts.Held(900, 9000, 1, 1, "metadata"), DECEMBER),
    ]
    assert all(other[0] != first[0] for other in others)


def test_every_generated_value_fits_its_report(bundle):
    def text(plan):
        fields(plan, ("note", "string"), ("count", "integer"), free_text=True)

    for made in (bundle(1), bundle(3), bundle(1, text), bundle(1, records_report)):
        for month in range(1, 13):
            period = counts.period(f"2026-{month:02}", START)
            result, kind = demo.values(made, None, HELD, period)
            check_result(result, made.config)
            assert kind == "generated"
    assert demo.values(bundle(1, text), None, HELD, DECEMBER)[0]["note"] == "synthetic"


def test_a_generated_count_below_the_minimum_is_zero(bundle):
    held = counts.Held(4, 9, 4, 9, "metadata")
    for month in range(1, 13):
        result, _ = demo.values(bundle(), None, held, counts.period(f"2026-{month:02}", START))
        assert result["sessions"] == 0


def test_the_choices_of_a_fixed_list_and_empty_lists():
    import random

    schema = {
        "type": "object",
        "properties": {
            "grade": {"type": "string", "enum": ["low", "high"]},
            "senders": {"type": "array", "items": {"type": "string"}, "maxItems": 4},
            "small": {"type": "integer", "minimum": 40, "maximum": 50},
        },
    }
    made = demo._generated(schema, random.Random(1), 28)
    assert made["grade"] in ("low", "high") and made["senders"] == [] and made["small"] == 40
