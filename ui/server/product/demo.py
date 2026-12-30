"""The values of a simulated run: those the plan's repository wrote in
advance, else values generated from the report's schema. Never a measurement."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any, Literal

from aiab.audit.protocol import AuditError, decode
from aiab.baked.graph import check_scalar
from aiab.baked.output import check_result

from server.product.store import Refused

if TYPE_CHECKING:  # the build reads this module in a child process: keep it light
    from aiab.baked.bundle import Bundle

    from server.product.counts import Held, Period

SAMPLE_FILE = "demo/results.json"
MAX_SAMPLE_BYTES = 64 * 1024
COUNTS = ("record_count", "session_count", "agent_count")  # a records report's own counts


def read_sample(raw: bytes) -> dict[str, dict] | None:
    """The content of ``demo/results.json``: one object of values a period, and ``default``,
    which is required. None for a file that cannot be used: it counts as absent, so that a
    page knows before a run whether the values are authored."""
    if len(raw) > MAX_SAMPLE_BYTES:
        return None
    try:
        value = decode(raw)
    except (AuditError, ValueError, RecursionError):
        return None
    if not isinstance(value, dict) or "default" not in value:
        return None
    return value if all(isinstance(entry, dict) for entry in value.values()) else None


def values(
    bundle: Bundle, sample: bytes | None, held: Held, period: Period
) -> tuple[dict, Literal["authored", "generated"]]:
    """The same plan, period and counts give the same values. ``sample`` is
    ``Store.sample``. Refused("invalid_output") for values the plan's report refuses."""
    entries = None if sample is None else read_sample(sample)
    made: Literal["authored", "generated"]
    if entries is None:
        seed = f"{bundle.digest} {period.start.isoformat()} {period.end.isoformat()}"
        chance = random.Random(seed)
        result, made = (
            _generated(bundle.config["output_schema"], chance, _sessions_read(held)),
            "generated",
        )
    else:
        result, made = _filled(entries.get(period.id, entries["default"]), held), "authored"
    result = _as_released(result, bundle.analysis.report)
    try:
        check_result(result, bundle.config)
    except AuditError:
        raise Refused("invalid_output") from None
    return result, made


def _filled(value: Any, held: Held) -> Any:
    """The author's values, with the counted numbers in place of their names. A number that
    is not known here (a plan that looks for words) cannot be filled in."""
    if isinstance(value, dict):
        return {key: _filled(item, held) for key, item in value.items()}
    if isinstance(value, list):
        return [_filled(item, held) for item in value]
    counted = {
        "$sessions": held.sessions,  # every session of the period
        "$sessions_read": held.kept_sessions,  # those with a record the plan reads
        "$records": held.records,
        "$records_read": held.kept_records,
    }
    if isinstance(value, str) and value in counted:
        if counted[value] is None:
            raise Refused("invalid_output")
        return counted[value]
    return value


def _sessions_read(held: Held) -> int:
    return held.sessions if held.kept_sessions is None else held.kept_sessions


def _generated(schema: dict, chance: random.Random, sessions: int) -> Any:
    """A value the output schema accepts, and no more than that: two of them can contradict
    each other."""
    kind = schema["type"]
    if kind == "object":
        return {k: _generated(part, chance, sessions) for k, part in schema["properties"].items()}
    if kind == "boolean":
        return chance.random() < 0.5
    if kind == "integer":
        least, most = max(0, schema["minimum"]), min(sessions, schema["maximum"])
        return chance.randint(least, max(least, most))
    if kind == "number":
        return round(chance.random(), 3)
    if kind == "array":
        return []
    return chance.choice(schema["enum"]) if "enum" in schema else "synthetic"


def _as_released(result: dict, report: dict) -> dict:
    """What the box does to a report's values: a count from 1 to the plan's minimum becomes
    0, a number is a decimal, and a value of another type than the plan's stops the run."""
    config, out = report["config"], dict(result)
    if report["type"] == "records_report":
        for name in COUNTS:
            if name in out:
                out[name] = _hidden(out[name], config["min_count"])
        if isinstance(kinds := out.get("kind_counts"), dict):
            out["kind_counts"] = {k: _hidden(n, config["min_count"]) for k, n in kinds.items()}
        return out
    for field in config["fields"]:
        name, kind = field["name"], field["type"]
        if name not in out:
            continue  # check_result refuses the whole
        if not check_scalar(kind, out[name]):
            raise Refused("invalid_output")
        if kind == "integer":
            out[name] = _hidden(out[name], config["privacy"]["min_count"])
        elif kind == "number":
            out[name] = float(out[name])
    return out


def _hidden(value: Any, least: int) -> Any:
    small = isinstance(value, int) and not isinstance(value, bool) and 0 < value < least
    return 0 if small else value
