"""plan.yaml to plain values and a map from each value to its line. It walks
PyYAML's events and builds the values itself: no tag makes an object."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import yaml

Place = tuple[str | int, ...]  # ("nodes", 2, "config", "threshold")

MAX_BYTES = 256 * 1024
MAX_LEVELS = 40
MAX_VALUES = 20_000
MAX_NUMBER = 2**53  # from here on, JSON readers do not agree on a whole number

_WORDS = {
    **dict.fromkeys(("", "~", "null", "Null", "NULL")),
    **dict.fromkeys(("true", "True", "TRUE"), True),
    **dict.fromkeys(("false", "False", "FALSE"), False),
}
_WHOLE = re.compile(r"[-+]?[0-9]+")
_DECIMAL = re.compile(r"[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?")
_LEADING_ZERO = re.compile(r"[-+]?0[0-9]")


class BadYaml(Exception):
    def __init__(self, line: int | None, message: str) -> None:
        super().__init__(message)
        self.line, self.message = line, message


def read(text: str) -> tuple[Any, dict[Place, int]]:
    """The one document of ``text`` as dicts, lists, text, numbers, booleans and None, and the
    line of each of its values, containers included. BadYaml for anything a plan does not
    need: anchors, tags, two documents, a key twice, sizes above the limits."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_BYTES:
        raise BadYaml(None, f"the file is larger than {MAX_BYTES // 1024} KB")
    loader = None
    try:
        loader = yaml.SafeLoader(text)
        return _Reader(_events(loader)).document()
    except yaml.reader.ReaderError as error:  # it knows a position and no line
        raise BadYaml(
            text.count("\n", 0, error.position) + 1, "a character here is not allowed in YAML"
        ) from None
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        raise BadYaml(
            mark.line + 1 if mark else None, error.problem or "this is not YAML"
        ) from None
    except yaml.YAMLError:
        raise BadYaml(None, "this is not YAML") from None
    except (ValueError, OverflowError):  # PyYAML does not catch what chr() and int() raise
        line = loader.line + 1 if loader is not None else None
        raise BadYaml(line, "an escape or a number here is out of range") from None


def _events(loader: yaml.SafeLoader) -> Iterator[yaml.Event]:
    while loader.check_event():
        yield loader.get_event()


class _Reader:
    def __init__(self, events: Iterator[yaml.Event]) -> None:
        self.events = events
        self.places: dict[Place, int] = {}
        self.values = 0

    def document(self) -> tuple[Any, dict[Place, int]]:
        next(self.events)  # the stream starts
        event = next(self.events)
        if isinstance(event, yaml.StreamEndEvent):
            return None, {}
        value = self.value(next(self.events), ())
        next(self.events)  # the document ends
        event = next(self.events)
        if not isinstance(event, yaml.StreamEndEvent):
            raise BadYaml(_line(event), "a plan is one YAML document: a second one starts here")
        return value, self.places

    def value(self, event: yaml.Event, place: Place) -> Any:
        line = self.places[place] = self.bare(event)
        self.values += 1
        if self.values > MAX_VALUES:
            raise BadYaml(line, f"the file holds more than {MAX_VALUES:,} values")
        if isinstance(event, yaml.ScalarEvent):
            return event.value if event.style else _plain(event.value, line)
        if len(place) >= MAX_LEVELS:
            raise BadYaml(line, f"the file is more than {MAX_LEVELS} levels deep")
        if isinstance(event, yaml.SequenceStartEvent):
            return self.sequence(place)
        return self.mapping(place)

    def sequence(self, place: Place) -> list:
        found: list = []
        while not isinstance(event := next(self.events), yaml.SequenceEndEvent):
            found.append(self.value(event, (*place, len(found))))
        return found

    def mapping(self, place: Place) -> dict[str, Any]:
        found: dict[str, Any] = {}
        while not isinstance(event := next(self.events), yaml.MappingEndEvent):
            key = self.key(event)
            if key in found:
                raise BadYaml(_line(event), f"the key {key[:80]} is there twice")
            found[key] = self.value(next(self.events), (*place, key))
        return found

    def key(self, event: yaml.Event) -> str:
        line = self.bare(event)
        if not isinstance(event, yaml.ScalarEvent):
            raise BadYaml(line, "a key must be text")
        if event.style:
            return event.value
        if event.value == "<<":
            raise BadYaml(line, "merge keys (<<) are not allowed: write it out")
        if not isinstance(_plain(event.value, line), str):
            raise BadYaml(line, "a key must be text: write it in quotes")
        return event.value

    def bare(self, event: yaml.Event) -> int:
        """The line of a value or key that has no anchor, alias or tag."""
        line = _line(event)
        if isinstance(event, yaml.AliasEvent) or event.anchor is not None:
            raise BadYaml(line, "anchors and aliases (& and *) are not allowed: write it out")
        if event.tag is not None:
            raise BadYaml(line, "tags (!) are not allowed")
        return line


def _line(event: yaml.Event) -> int:
    return event.start_mark.line + 1


def _plain(text: str, line: int) -> Any:
    """What a word without quotes means. Text, unless it is null, a boolean or a number: a
    date, ``no`` and ``0x1F`` stay what the author wrote."""
    if text in _WORDS:
        return _WORDS[text]
    if not _DECIMAL.fullmatch(text):
        return text
    if _LEADING_ZERO.match(text):
        raise BadYaml(line, "a number does not start with a zero: write this in quotes, as text")
    number = float(text)
    if abs(number) >= MAX_NUMBER:
        raise BadYaml(line, "this number is too large: 2^53 or more cannot be written exactly")
    return int(text) if _WHOLE.fullmatch(text) else number
