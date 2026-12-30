"""New run, a run in all its states, Runs, Data."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from server.product.views.home import FilterChoice
from server.product.views.plans import ExitField
from server.product.views.shared import (
    Action,
    Empty,
    Fact,
    Figure,
    Frame,
    HelpLink,
    MonthDrawing,
    Obj,
    Pill,
    RunList,
    RunRow,
)


@dataclass(frozen=True)
class CoveredBy:
    text: str  # "Run 3 covered it."
    obj: Obj


@dataclass(frozen=True)
class SourceOption:  # a data source of this server, on New run
    id: str  # "prod", the value of `source`
    label: str  # "Prod Agent Logs"
    line: str  # "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026"
    chosen: bool
    href: str  # New run with this source chosen


@dataclass(frozen=True)
class PeriodCard:  # a radio card of New run
    id: str  # "2026-12", the value of `period`
    year: str  # "2026"
    month: str  # "December"
    text: str  # "December 2026"
    pill: Pill | None  # "Not over yet"
    sessions: int
    records: int
    days: MonthDrawing | None  # sessions per day, as bars
    chosen: bool
    details: tuple[str, ...]  # "The plan reads 415 of the 1,198 records: requests only."
    covered: CoveredBy | None


@dataclass(frozen=True)
class NewRunPage:  # new_run.html
    frame: Frame
    plan: Obj  # the plan it belongs to
    blocked: str | None  # it cannot start: this sentence, in place of the form
    blocked_obj: Obj | None
    version: Obj | None  # "Version 1"
    tag: tuple[int, str] | None  # the version as a tag: its number and its digest
    agreed: str  # "Agreed on 29 Dec 2026"
    proposed: str | None  # "Version 2 is proposed and does not run yet."
    # One: a fact. Several: a choice, and choosing one draws the page again with its months.
    sources: tuple[SourceOption, ...]
    source: str  # the id of the chosen one, posted with the period; "": none
    periods: tuple[PeriodCard, ...]  # newest first
    period_help: HelpLink
    fields: tuple[ExitField, ...]  # what comes out
    simulated: bool
    kind_text: str  # one line: "Simulated. No box is connected. ..."
    kind_help: HelpLink | None
    start: Action  # post, main, replace. `off` until a period is chosen
    start_names: str | None  # with a box: "Start run over ", the script adds the month
    cancel: Action
    error: str | None  # a refusal: "The run could not start: ... Nothing was sent."


@dataclass(frozen=True)
class RunHead:  # the band of a run
    title: str  # "Run 3"
    plan: Obj
    question: str  # the plan's title
    state: Pill  # Done, Running, Failed, Interrupted
    pills: tuple[Pill, ...]  # Simulated whenever it is
    version: Obj
    tag: tuple[int, str]  # its number and its digest
    # Data source, Period, Sessions, Records, Started by, Duration
    facts: tuple[Fact, ...]
    status: str  # "Stage 3 of 5. Seal and send the data."
    simulated: str | None  # the one honest line of a simulated run
    simulated_help: HelpLink | None
    # finished: download, print. Failed: "New run on the same period", main
    actions: tuple[Action, ...]


@dataclass(frozen=True)
class StageView:  # one of five
    n: int
    title: str
    state: Literal["done", "running", "next", "not_done", "simulated", "failed"]
    word: str  # "Done", "Under way", "Next", "Not done", "Simulated", "Failed"
    took: str  # "2 s", or "" for a stage that has no times
    recorded: tuple[str, ...]  # "Both valid: ME6V, PM5K. Test keys."
    current: bool  # the run is at it


@dataclass(frozen=True)
class RunStages:
    stages: tuple[StageView, ...]  # five
    help: HelpLink
    leave_note: str | None  # a real run in progress


@dataclass(frozen=True)
class FlowSide:  # the kit's flow_side and stage_io still take it; no page of a run uses it
    label: str  # "Goes in", "Comes out"
    figure: str  # "28 sessions", "3 values"
    state: str
    real: bool


@dataclass(frozen=True)
class RunOutput:  # the released values of a finished run
    figures: tuple[Figure, ...]
    line: str  # "These 3 values are everything that left the box."
    released: bool  # a box released them and this server verified its signature: amber
    sample: str | None  # simulated: "Sample values", said once
    verified: str | None  # real: "Signature verified by this server on ..."
    alert: str | None  # "Verification failed. Do not rely on the values below."
    help: HelpLink
    limits: HelpLink


@dataclass(frozen=True)
class RunFailed:  # failed or interrupted
    title: str  # "No result. Run 3 stopped at stage 3 of 5."
    happened: str
    code: str | None  # mono
    came_out: str
    to_do: str
    unverified: str | None  # a report came out that could not be verified
    figures: tuple[Figure, ...]  # then, under that red line


@dataclass(frozen=True)
class RunPage:  # run.html
    frame: Frame
    head: RunHead
    live: bool  # in progress: the stages advance in place
    output: RunOutput | None  # finished
    failed: RunFailed | None  # ended without a result
    stages: RunStages
    details: tuple[Fact, ...]  # the record: ids, keys, digests
    digest: str
    copy_digest: Action
    about: str  # the first line on paper: what Snoopy is


@dataclass(frozen=True)
class RunsPage:  # runs.html
    frame: Frame
    plans: tuple[FilterChoice, ...]  # () with fewer than two plans
    runs: RunList


@dataclass(frozen=True)
class PeriodRow:  # a month of a data source, on Data
    id: str  # "prod-2026-12", the DOM id
    text: str  # "December 2026"
    pill: Pill | None  # "Not over yet"
    sessions: int
    records: int
    share: int  # 0 to 100, its records beside the largest month
    days: MonthDrawing | None  # sessions per day, as bars
    runs: tuple[RunRow, ...]  # the runs that covered it, newest first
    new_runs: tuple[Action, ...]  # one a plan that can run it; note names the plan


@dataclass(frozen=True)
class DataSource:
    id: str  # "prod"
    label: str
    sessions: str  # "59", or "" when the counts are not known
    records: str
    dates: str  # "9 Nov to 27 Dec 2026"
    unknown: str | None  # "Counts are not known yet."
    without_time: str | None  # "3 records say no usable time and are not counted."
    periods: tuple[PeriodRow, ...]


@dataclass(frozen=True)
class DataPage:  # data.html
    frame: Frame
    lead: str
    help: HelpLink
    synthetic: Pill | None
    sources: tuple[DataSource, ...]
    empty: Empty | None
