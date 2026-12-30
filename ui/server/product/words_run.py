"""The sentences about runs and the data they read. The five stages
stand here once, with how the six recorded stages map to them.

What a run may claim comes from ``runs.claims``. A sentence about a simulated run says
"attested", "verified" or "encrypted" only to say that it was not done."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from server.display import day, number, plural
from server.product.activity import STAGE_OF
from server.product.models import Party, RunRecord, RunScope, RunSignature
from server.product.raw import Failure, Message
from server.product.render import moment
from server.product.review import Standing
from server.product.views import RunStageText
from server.product.words import KIND_NAMES, Names, both, box_release, of, spent, values

# ---------------------------------------------------------------- the five stages

STAGES = (
    RunStageText(
        1,
        "Check the signatures",
        "Snoopy checks that both organisations signed this exact version.",
        "Nothing runs unless both agreed to these bytes.",
    ),
    RunStageText(
        2,
        "Attest the box",
        "Snoopy checks which software the box runs, before any data is sent.",
        "Data only goes to software both organisations expect.",
    ),
    RunStageText(
        3,
        "Seal and send the data",
        "The lab's logger encrypts the month's records for the box and sends them.",
        "Only the box can read them. The auditor never receives them.",
    ),
    RunStageText(
        4,
        "Run the plan",
        "Inside the box, the plan reads the records and writes the agreed values.",
        "Only the values the plan names come out.",
    ),
    RunStageText(
        5,
        "Verify the report",
        "Snoopy checks the box's signature on the report.",
        "The result you read is the one the box produced.",
    ),
)
StageState = Literal["done", "running", "next", "not_done", "simulated", "failed"]
STATE_WORDS: dict[str, str] = {
    "done": "Done",
    "running": "Under way",
    "next": "Next",
    "not_done": "Not done",
    "simulated": "Simulated",
    "failed": "Failed",
}


@dataclass(frozen=True)
class RunStage5:
    """One of the five, as a run has it."""

    n: int
    state: StageState
    key: str  # the recorded stage that says it: the failed one, else the last that ended
    code: str | None  # why it failed

    @property
    def word(self) -> str:
        """A stage the server's restart cut short did not fail."""
        return STATE_WORDS["not_done" if self.code == "interrupted" else self.state]


def five(run: RunRecord) -> tuple[RunStage5, ...]:
    """The six recorded stages as the five that people read. While a run is in progress one of
    them is under way, unless the first has not begun. A simulated run does only the first: at
    another it is "simulated", never under way."""
    found = []
    for text in STAGES:
        parts = [stage for stage in run.stages if STAGE_OF[stage.key] == text.n]
        states = {part.state for part in parts}
        failed = next((part for part in parts if part.state == "failed"), None)
        state: StageState = "not_done"
        if failed is not None:
            state = "failed"
        elif "running" in states or {"done", "waiting"} <= states:
            state = "running"
        elif "waiting" in states:
            state = "next"
        elif states == {"done"}:
            state = "done"
        elif "simulated" in states:
            state = "simulated"
        ended = [part.key for part in parts if part.state not in ("waiting", "running")]
        key = failed.key if failed else (ended or [parts[0].key])[-1]
        found.append(RunStage5(text.n, state, key, failed.code if failed else None))
    states = [stage.state for stage in found]
    if run.status == "running" and "running" not in states and "next" in states[1:]:
        at = states.index("next")  # between two stages: the one before has just ended
        if at:
            found[at] = RunStage5(at + 1, "running", found[at].key, None)
    if run.mode == "demo":
        found = [
            replace(one, state="simulated") if one.state == "running" and one.n > 1 else one
            for one in found
        ]
    return tuple(found)


def _current(run: RunRecord) -> int:
    """The stage of five that a run in progress is at. 0: the first has not begun."""
    left = (stage for stage in run.stages if stage.state in ("running", "waiting"))
    first = next(left, None)
    if first is None:
        return len(STAGES)
    return 0 if first == run.stages[0] and first.state == "waiting" else STAGE_OF[first.key]


def reached(run: RunRecord) -> int:
    """The stage of five a run is at, or stopped at. 0: it is starting."""
    states = [stage.state for stage in five(run)]
    if "failed" in states:
        return states.index("failed") + 1
    return _current(run) if run.status == "running" else len(states)


OF_FIVE = f"of {len(STAGES)}"
STARTING = "Starting."


def status(run: RunRecord) -> str:
    """The status line under a run's title."""
    at = reached(run)
    if run.status == "running":
        return f"Stage {at} {OF_FIVE}. {STAGES[at - 1].title}." if at else STARTING
    if run.status == "completed":
        took = spent(run.created, run.finished)
        return f"{'Simulated run finished' if run.mode == 'demo' else 'Finished'} in {took}."
    return f"{_stopped(run)}."


def _stopped(run: RunRecord) -> str:
    word = "Interrupted" if run.status == "interrupted" else "Stopped"
    return f"{word} at stage {reached(run)} {OF_FIVE}"


def row_sentence(run: RunRecord) -> str:
    """The same in a list: nothing for a run whose values are there."""
    at = reached(run)
    if run.status == "running":
        return f"Stage {at} {OF_FIVE}: {STAGES[at - 1].title}" if at else STARTING
    if run.status == "interrupted":
        return f"{_stopped(run)}."
    if run.status != "failed":
        return ""
    why = _why(run)
    return f"{_stopped(run)}. {why[:1].upper()}{why[1:]}."


def took(run: RunRecord, n: int) -> str:
    """How long one of the five took: from the first start to the last end of its recorded
    stages. "" for a stage with no times: it was not done, or it has not ended."""
    parts = [stage for stage in run.stages if STAGE_OF[stage.key] == n]
    started = [part.started for part in parts if part.started]
    ended = [part.finished for part in parts if part.finished]
    if not started or not ended or any(part.state == "running" for part in parts):
        return ""
    return spent(min(started), max(ended))


def row_stage(run: RunRecord) -> tuple[str, str] | None:
    """The stage under way, apart from its label: "Stage 3 of 5", "Seal and send the data"."""
    at = reached(run) if run.status == "running" else 0
    return (f"Stage {at} {OF_FIVE}", STAGES[at - 1].title) if at else None


# ---------------------------------------------------------------- what stopped a run

_OURS = ("internal_error", "timeout")
_SIGNATURES = ("invalid_signature", "invalid_certificate", "signature")
_NO_ANSWER = (  # the auditor tool had no connection to the box it had attested, or lost it
    "model_unavailable",
    "identity_changed",
    "identity_mismatch",
    "policy_mismatch",
    "release_mismatch",
    "report_unavailable",
)
_NOT_THIS_RUN = ("report_binding_mismatch", "invalid_signature", "invalid_report")
_SHORT = {  # what a list says of a stage that failed
    "verify": "this server refused the signed version",
    "attest": "the box did not prove which software it runs",
    "export": "the data could not be sealed",
    "submit": "the box did not accept the data",
    "report": "the plan gave no result",
    "offline": "the report's signature could not be verified",
}


def _failed_stage(run: RunRecord) -> tuple[str, str | None]:
    """The recorded stage that failed, and its code."""
    stage = next(stage for stage in run.stages if stage.state == "failed")
    return stage.key, stage.code


def _no_report(run: RunRecord, key: str, code: str | None) -> bool:
    return key == "report" and run.report is None and code in _NO_ANSWER


def _why(run: RunRecord) -> str:
    key, code = _failed_stage(run)
    if code in _OURS:
        return "this server could not finish it"
    if key == "verify":
        if code == "damaged":
            return "the version does not match its plan digest"
        if code in _SIGNATURES:
            return "a signature is not valid"
    if key == "submit" and code == "scope_mismatch":
        return "the box refused the data"
    if key == "report":
        if run.mode == "demo":
            return "the sample values do not fit the plan's report"
        if _no_report(run, key, code):
            return "no report came back from the box"
        if run.report is None and code in _NOT_THIS_RUN:
            return "the report could not be verified"
        if code == "model_unavailable":
            return "the model did not answer"
    return _SHORT[key]


NO_REPORT = "No report."
_RUN_AGAIN = "Nothing in the plan needs to change. Run again."
_CHANGE = "Change the plan in the repository, then sign the new version."
_TEAM = "Tell the Snoopy team."
_KNOWN = {  # the box's own codes, and those of the server's side of a run
    "model_unavailable": ("The box got no answer from the model.", _RUN_AGAIN),
    "model_output_truncated": (
        "The model's answer was longer than the plan allows.",
        "Raise max_output_tokens in the plan, then sign the new version.",
    ),
    "model_output_invalid": (
        "The model's answer did not have the form the plan asks for.",
        _CHANGE,
    ),
    "input_too_large": ("One question to the model was too long for it.", _CHANGE),
    "invalid_output": ("The plan gave values that do not fit its report.", _CHANGE),
    "plan_query_failed": ("The plan stopped while it chose the records to read.", _CHANGE),
    "plan_classify_failed": ("The plan stopped in a model step.", _CHANGE),
    "plan_metric_failed": (
        "A Python step failed, or returned something else than it declares.",
        _CHANGE,
    ),
    "plan_report_failed": ("The plan stopped while it made the report.", _CHANGE),
    "execution_timeout": ("The plan ran too long and the box stopped it.", _CHANGE),
    "scope_mismatch": ("The box refused the data: a record lies outside the period.", _RUN_AGAIN),
    "too_many_records": (
        "The period holds more data than this server sends in one run.",
        "Choose another period, or raise the server's limit.",
    ),
    "no_records": ("The period holds no records any more.", "Choose another period."),
    "no_encryption_key": (
        "The box gives no key to encrypt the records to. Nothing was sent.",
        "Ask the box's operator.",
    ),
    "wrong_logger_key": (
        "The logger's key on this server is not the one the box trusts.",
        "Check the server's keys.",
    ),
    "invalid_key_file": (
        "The logger's key file on this server cannot be used.",
        "Make it readable by the server's user only, mode 0600.",
    ),
    "timeout": ("The stage took too long and was stopped.", "Run again."),
    "internal_error": (
        "This server could not finish the stage.",
        "Run again. Tell the Snoopy team if it happens twice.",
    ),
}


def _whose(broken: Sequence[Party], names: Names) -> str:
    return both([of(names[party]) for party in broken])


def failure(run: RunRecord, names: Names, broken: Sequence[Party]) -> Failure | None:
    """What happened, what came out and what to do. ``broken``: whose signature on the run's
    copy does not verify (``Runs.broken``)."""
    if run.status == "interrupted":
        return Failure(
            "The server restarted while this run was in progress. It was not resumed.",
            None,
            NO_REPORT,
            "Run again.",
        )
    if run.status != "failed":
        return None
    (key, code), n = _failed_stage(run), run.plan.n
    came_out = NO_REPORT
    if run.report is not None and run.report.status == "failed":
        came_out = "The box signed a report that says only: failed. No values came out."
    if key == "offline":
        came_out = "The box's report. Do not rely on its values."
        if code not in _OURS:
            return Failure(
                "This server could not verify the signature of the box's report.",
                code,
                came_out,
                _TEAM,
            )
    if key == "verify" and code not in _OURS:
        return Failure(*_refused_version(code, n, names, broken))
    if key == "attest" and code not in _OURS:
        return Failure(
            "The box did not prove which software it runs. Nothing was sent.",
            code,
            came_out,
            "Run again, or ask the box's operator.",
        )
    if key == "submit" and code in _NO_ANSWER:
        return Failure(
            "This server could not reach the box, or the box was not ready.",
            code,
            came_out,
            _RUN_AGAIN,
        )
    if key == "report" and run.mode == "demo" and code == "invalid_output":
        # The record holds no values here, so the answer names both ways they are made.
        return Failure(
            "The values of this simulated run do not fit the plan's report.",
            code,
            came_out,
            "Correct demo/results.json in the repository, or remove it.",
        )
    if _no_report(run, key, code):
        return Failure("No report came back from the box.", code, came_out, _RUN_AGAIN)
    if key == "report" and run.report is None and code in _NOT_THIS_RUN:
        return Failure(
            "The report that came back could not be verified. It was not kept.",
            code,
            came_out,
            _TEAM,
        )
    known = _KNOWN.get(code or "")
    if known is None:
        text = f"Stage {STAGE_OF[key]} failed: {_SHORT[key]}."
        return Failure(text, code, came_out, _TEAM)
    return Failure(known[0], code, came_out, known[1])


def _refused_version(
    code: str | None, n: int, names: Names, broken: Sequence[Party]
) -> tuple[str, str | None, str, str]:
    if code == "damaged":
        text = f"Version {n} on this server does not match its plan digest."
        return text, code, NO_REPORT, "Tell the operator of this server."
    text = f"This server's check refused version {n}."
    if broken:
        many = "signatures" if len(broken) > 1 else "signature"
        text = (
            f"{_whose(broken, names)} {many} on version {n} {'are' if len(broken) > 1 else 'is'}"
            " not valid with this server's root keys."
        )
    return text, code, NO_REPORT, "Sign the version again, or check the server's keys."


def no_result(run: RunRecord) -> str:
    """The title of a run that ended without a result."""
    said = "was interrupted" if run.status == "interrupted" else "stopped"
    return f"No result. Run {run.number} {said} at stage {reached(run)} {OF_FIVE}."


NOT_TO_USE = "Do not use these values."  # before what else to do, when some came out
UNVERIFIED = "This server could not verify the report's signature. Do not rely on these values."

# ---------------------------------------------------------------- what each stage did


def simulated_run(run: RunRecord) -> str:
    """Above the stages of a simulated run. The check of the signatures is real when it was
    made: also when it found one that is not valid."""
    first = run.stages[0]
    if first.state == "failed" and first.code in (*_OURS, "interrupted"):
        return "Simulated. No box is contacted. The counts are real."
    return "Simulated. No box is contacted. The signature check and the counts are real."


def recorded(
    run: RunRecord,
    stage: RunStage5,
    names: Names,
    broken: Sequence[Party],
    release: str | None,
    attested: bool,
) -> tuple[str, ...]:
    """What the run wrote down for one of the five. ``release`` and ``attested`` are those of
    ``runs.claims``."""
    demo, held = run.mode == "demo", {part.key: part.state for part in run.stages}
    if stage.state == "failed":
        why = failure(run, names, broken)
        said = "The server restarted during this stage."
        if run.status != "interrupted" and why is not None:
            said = why.happened
        return (*_sealed(run, held, names), said) if stage.n == 3 else (said,)
    if stage.n == 3:
        if demo:
            return (counted(run.scope),) if stage.state in ("simulated", "not_done") else ()
        return _sealed(run, held, names)
    if stage.state == "simulated":  # stage 4 once its values are there; else it is shown now
        return (_sample_values(run),) if stage.n == 4 and run.report else ()
    if stage.state != "done":
        return ()
    if stage.n == 1:
        keys = f"{run.signatures.lab.key}, {run.signatures.auditor.key}"
        return (f"Both valid: {keys}.{' Test keys.' if run.signatures.test_keys else ''}",)
    if stage.n == 2:
        if not attested:
            return (NOT_ATTESTED,)
        named = box_release(release)
        return (
            f"{named[:1].upper()}{named[1:]}, as recorded."
            if named
            else "The record names no release.",
        )
    return ("Report received.",) if stage.n == 4 else ("Signature valid.",)


def _sealed(run: RunRecord, held: dict[str, str], names: Names) -> tuple[str, ...]:
    """Of a real run: what was sealed, and whether the box took it."""
    said = []
    if held["export"] == "done":
        records = plural(run.scope.records, "record")
        said.append(f"{records} encrypted and signed by {of(names['lab'])} logger.")
    if held["submit"] == "done":
        said.append("Accepted by the box.")
    return tuple(said)


def counted(scope: RunScope) -> str:
    """1,198 records counted, 415 the plan reads."""
    text = f"{plural(scope.records, 'record')} counted"
    if scope.kept_records is not None:
        text += f", {number(scope.kept_records)} the plan reads"
    return f"{text}."


def _sample_values(run: RunRecord) -> str:
    count = values(len(run.report.result or {})) if run.report else "values"
    if run.report and run.report.made == "authored":
        return f"The {count} {'comes' if count == '1 value' else 'come'} from demo/results.json."
    return f"This server made up the {count}."


YOU_CAN_LEAVE = "You can leave this page. The run continues on the server."

# ---------------------------------------------------------------- starting a run


def not_started(code: str, detail: str | None = None) -> Message:
    """A run that did not start. ``detail``: why a box is not ready."""
    why = detail or {
        "not_agreed": "no version is signed by both organisations",
        "no_source": "this server does not hold that data source",
        "unknown_period": "choose a month from the list",
        "outside_scope": "the plan does not allow this period",
        "empty": "the period holds no records",
        "signature": "a signature on the agreed version no longer verifies",
        "damaged": "the agreed version does not match its plan digest",
        "not_counted": "the records of this period are not counted yet",
        "box_not_ready": "this server cannot reach a box",
    }.get(code, f"the server stopped with the code {code}")
    return Message("error", f"The run could not start: {why}. Nothing was sent.")


def agreed_on(at: str) -> str:
    return f"Agreed on {day(at)}."


def proposed(n: int) -> str:
    return f"Version {n} is proposed and does not run yet."


NOT_OVER = "Not over yet"
CHOOSE = "Choose a month first."


def kinds(plan_kinds: Sequence[str]) -> str:
    """requests only. Empty when the plan reads every kind."""
    names = [name for kind, name in KIND_NAMES.items() if kind in plan_kinds]
    return "" if len(names) in (0, len(KIND_NAMES)) else f"{both(names)} only"


def reads(who: str, kept: int | None, records: int, kinds_read: str) -> str:
    """The plan reads 415 of the 1,198 records: requests only. ``kept`` None: the plan looks
    for words, and nobody reads them outside the box."""
    if kept is None:
        return f"Which records {who[:1].lower()}{who[1:]} reads is decided inside the box."
    if not kept:
        return f"{who} reads none of the {plural(records, 'record')}."
    share = f"{number(kept)} of the {plural(records, 'record')}"
    if kept == records:
        share = "the 1 record" if records == 1 else f"all {plural(records, 'record')}"
    return f"{who} reads {share}{f': {kinds_read}' if kinds_read else ''}."


def from_sessions(kept: int | None, sessions: int) -> str | None:
    """They come from 1 of the 28 sessions. None when they come from all."""
    if not kept or kept == sessions:
        return None
    return f"They come from {number(kept)} of the {plural(sessions, 'session')}."


def covered_by(number_of: int) -> str:
    return f"Run {number_of} already covered this month."


def simulated_before(authored: bool, names: Names) -> str:
    start = "No box is connected. Nothing is encrypted or sent."
    if authored:
        return f"{start} The values are sample values written by {names['lab']}, not measured."
    return f"{start} This server makes up the values."


def real_before(n: int, count: int, names: Names, records: bool, free_text: bool) -> str:
    """``records``, ``free_text``: the report can hold these, and both organisations read it."""
    last = f"{names['auditor']} never receives the data."
    if records:
        last = "The report can include records."
    elif free_text:
        last = "The report can hold free text."
    return (
        f"{of(names['lab'])} logger encrypts these records for the box. The box runs version {n}"
        f" and signs a report with {values(count)}. {last}"
    )


START_SIMULATED = "Start simulated run"
START_OVER = "Start run over "


def not_agreed_yet(standing: Standing | None) -> str:
    text = "Runs start once both organisations have signed a version."
    if standing is None:
        return text
    signed = sum(held is not None for held in standing.signatures.values())
    return f"{text} Version {standing.n} has {signed} of 2 signatures."


def broken_signature(n: int, broken: Sequence[Party], names: Names) -> str:
    verify = "signatures no longer verify" if len(broken) > 1 else "signature no longer verifies"
    return f"Version {n} cannot run. {_whose(broken, names)} {verify} with this server's root keys."


def holds_nothing(source_id: str) -> str:
    return f"{source_id} holds no records. There is nothing to run on."


def outside_scope(source_id: str) -> str:
    return f"The plan names its own period and senders. {source_id} holds no records of them."


COUNTS_UNKNOWN = "Counts are not known yet. Try again in a few minutes."
NO_SOURCES = "This server holds no data that can be run."

# ---------------------------------------------------------------- the result


def simulated_result(made: str | None, names: Names) -> str:
    """Above the values of a simulated result, on paper too, and inside its download."""
    start = "Simulated. No box was contacted."
    if made == "authored":
        return (
            f"{start} {names['lab']} wrote these values in advance: the plan did not run. They are"
            " not measured from the data."
        )
    return f"{start} This server made up these values. They may contradict each other."


def simulated_list(synthetic: bool) -> str:
    """Above a list whose runs are all simulated."""
    return "Simulated on synthetic data." if synthetic else "Simulated."


def result_line(count: int, simulated: bool, verified: bool) -> str:
    these = "this 1 value" if count == 1 else f"these {number(count)} values"
    if simulated:
        return f"A real run releases {these} and nothing else."
    if not verified:
        return f"The report holds {these}."
    are = "is" if count == 1 else "are"
    return f"{these[:1].upper()}{these[1:]} {are} everything that left the box."


def verified_here(at: str | None) -> str:
    return f"Signature verified by this server on {moment(at)}."


def alert(failed: bool) -> str:
    """Above the figures of a real result that is not verified."""
    said = "Verification failed" if failed else "The report's signature has not been checked"
    return f"{said}. Do not rely on the values below."


def sessions_kept(scope: RunScope) -> str:
    """Beside the sessions of a run: "1 read by the plan". "" when it reads them all."""
    if scope.kept_sessions in (None, scope.sessions):
        return ""
    return f"{number(scope.kept_sessions)} read by the plan"


def records_kept(scope: RunScope) -> str:
    """Beside the records of a run: "415 read by the plan"."""
    if scope.kept_records is None:
        return "which ones the plan reads is decided inside the box"
    if scope.kept_records == scope.records:
        return ""
    return f"{number(scope.kept_records)} read by the plan"


def named_in_plan(named: str) -> str:
    """Beside a data source: the plan's own name for its data."""
    return f"{named} in the plan"


SAMPLE_VALUES = "Sample values"
TEST_KEYS = "test keys"
END_EXCLUDED = "the end is not included"
LATER = "The period was not over: later records are not in this run."


NOT_ATTESTED = "The record does not show which software the box ran."
NOT_CHECKED = "The box's signature has not been checked."


def signed_by(one: RunSignature, organisation: str) -> str:
    return f"{one.name} signed for {organisation} on {moment(one.at)}, with key {one.key}."


ABOUT = (
    "Snoopy runs an audit plan that two organisations signed. Only the values the plan names come"
    " out."
)

# ---------------------------------------------------------------- the lists of runs

NO_RUN = "No run yet. A run starts from a plan once both organisations have signed a version."
NO_RUN_AGREED = "No run yet. A run reads one month of data and gives one result."
NO_RUN_UNSIGNED = "No run yet. A run starts once both organisations have signed a version."


def can_run(plan: str, n: int) -> str:
    """Subscription use, version 1: under the button that starts it."""
    return f"{plan}, version {n}"


# ---------------------------------------------------------------- Data

DATA_LEAD = "Usage logs on this server, by source and by month. Counts only."
NOT_COUNTED = "Counts are not known yet"  # a page that ends the sentence adds the full stop
SYNTHETIC = "Synthetic data"


def holds(sessions: int, records: int, dates: str) -> str:
    """59 sessions, 1,911 records, 9 Nov to 27 Dec 2026"""
    held = (plural(sessions, "session"), plural(records, "record"), dates)
    return ", ".join(part for part in held if part)


def without_time(records: int) -> str:
    says = "says no usable time and is" if records == 1 else "say no usable time and are"
    return f"{plural(records, 'record')} {says} not counted."
