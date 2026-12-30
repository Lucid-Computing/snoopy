"""plan.yaml as plain values, with the line of each. Nothing in a file makes an object."""

import time

import pytest
from aiab.audit.protocol import decode

from server.product import yamlread
from server.product.yamlread import BadYaml, read


def refused(text: str) -> tuple[int | None, str]:
    with pytest.raises(BadYaml) as error:
        read(text)
    return error.value.line, error.value.message


@pytest.mark.parametrize(
    "text, value",
    [
        ("null", None),
        ("~", None),
        ("", None),
        ("NULL", None),
        ("true", True),
        ("False", False),
        ("12", 12),
        ("-3", -3),
        ("+4", 4),
        ("0", 0),
        ("0.70", 0.7),
        ("1e3", 1000.0),
        (".5", 0.5),
        ("9007199254740991", 9007199254740991),
        # Text, though YAML 1.1 reads some of them otherwise.
        ("yes", "yes"),
        ("no", "no"),
        ("on", "on"),
        ("Off", "Off"),
        ("y", "y"),
        ("2026-12-01", "2026-12-01"),
        ("2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z"),
        ("0x1F", "0x1F"),
        ("0o17", "0o17"),
        ("1_000", "1_000"),
        ("12:30", "12:30"),
        ("1.2.3", "1.2.3"),
        (".inf", ".inf"),
        (".nan", ".nan"),
        ("nULL", "nULL"),
        ("'12'", "12"),
        ('"true"', "true"),
        ('""', ""),
        ("|\n    12", "12\n"),
        (">-\n    one\n    two", "one two"),
    ],
)
def test_what_a_word_means(text, value):
    got = read(f"key: {text}\n")[0]["key"]
    assert got == value and type(got) is type(value)


def test_every_value_has_its_line():
    value, places = read(
        "a: 1\nb:\n  - x\n  -\n    c: |\n      one\n      two\n    'd e': {f: [1, 2]}\n"
    )
    assert value == {"a": 1, "b": ["x", {"c": "one\ntwo\n", "d e": {"f": [1, 2]}}]}
    assert places == {
        (): 1,
        ("a",): 1,
        ("b",): 3,
        ("b", 0): 3,
        ("b", 1): 5,
        ("b", 1, "c"): 5,
        ("b", 1, "d e"): 8,
        ("b", 1, "d e", "f"): 8,
        ("b", 1, "d e", "f", 0): 8,
        ("b", 1, "d e", "f", 1): 8,
    }


def test_the_example_plan_is_read_with_the_lines_the_documents_name(example):
    value, places = read(example[1]["plan.yaml"])
    assert places["nodes", 1, "config", "code"] == 21
    assert places["nodes", 2, "config", "threshold"] == 31
    assert places["nodes", 4, "config", "fields", 1] == 63
    assert value["nodes"][0]["config"]["source"] == "assistant-prod"
    assert value["description"] == decode(example.plan_json[1])["description"]


@pytest.mark.parametrize(
    "text, line, words",
    [
        ("a: 1\nb: &x 2\n", 2, "anchors"),
        ("a: 1\nb: *x\n", 2, "anchors"),
        ("a: &x {}\n", 1, "anchors"),
        ("? &x k\n: 2\n", 1, "anchors"),
        ("a:\n  <<: {b: 1}\n", 2, "merge keys"),
        ("a: !!python/object/apply:os.system ['true']\n", 1, "tags"),
        ("a: 1\nb: !!str 2\n", 2, "tags"),
        ("a: ! 2\n", 1, "tags"),
        ("a: !x [1]\n", 1, "tags"),
        ("a: 1\n---\nb: 2\n", 2, "a second one"),
        ("1: a\n", 1, "write it in quotes"),
        ("a: 1\ntrue: a\n", 2, "write it in quotes"),
        ("? [a]\n: 1\n", 1, "a key must be text"),
        ("?\n: 1\n", 1, "a key must be text"),
        ("a: 1\nb: 2\na: 3\n", 3, "the key a is there twice"),
        ("a: 012\n", 1, "write this in quotes"),
        ("a: -007.5\n", 1, "write this in quotes"),
        ("a: 9007199254740992\n", 1, "too large"),
        ("a: 1\nb: -1e300\n", 2, "too large"),
        ("a: 1e999\n", 1, "too large"),
        ("a: " + "9" * 5000 + "\n", 1, "too large"),
        ("a: b: c\n", 1, "mapping values are not allowed here"),
        ("a: 1\nb: [1, 2\nc: 3\n", 3, "expected"),
        ("a: 1\n\tb: 2\n", 2, "cannot start any token"),
        ("a: 1\nb: 'x\x07'\n", 2, "not allowed in YAML"),
        ("a: %x\n", 1, "cannot start any token"),
        ('a: 1\nb: "\\U00110000"\n', 2, "out of range"),
        ('a: 1\nb: "x\n  y \\Uffffffff"\n', 3, "out of range"),
        ("%YAML 1." + "9" * 5000 + "\n---\na: 1\n", 1, "out of range"),
    ],
)
def test_what_a_plan_does_not_need_is_refused_with_its_line(text, line, words):
    at, message = refused(text)
    assert at == line and words in message


def test_an_empty_file_is_nothing():
    assert read("") == (None, {}) and read("# only a comment\n") == (None, {})


def test_sizes_are_limited(monkeypatch):
    deep = yamlread.MAX_LEVELS
    read("[" * deep + "]" * deep)
    assert "levels deep" in refused("[" * (deep + 1) + "]" * (deep + 1))[1]
    assert "levels deep" in refused("[" * 100_000)[1]
    assert "larger than 256 KB" in refused("a: " + "é" * 140_000)[1]
    many = "[" + "1," * yamlread.MAX_VALUES + "]"
    line, message = refused(many)
    assert line == 1 and "20,000 values" in message


def test_the_largest_file_is_read_in_a_few_seconds():
    text = "a:\n" + "  - {b: c}\n" * 9_000
    started = time.process_time()
    assert len(read(text)[0]["a"]) == 9_000
    assert time.process_time() - started < 10
