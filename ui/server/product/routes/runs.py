"""Runs: a plan's Runs tab, every run, New run, a run on its one page, the report file. And
Data."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import Response

from server.product import access, boxrun, words_run
from server.product.config import test_keys
from server.product.models import RunRecord
from server.product.pages import context
from server.product.pages import data as data_page
from server.product.pages import new_run as new_run_page
from server.product.pages import run as run_page
from server.product.pages import runs as runs_pages
from server.product.routes.base import (
    Both,
    PlanId,
    RunNumber,
    Text,
    answer,
    download,
    go,
    known,
    said,
)
from server.product.runs import claims
from server.product.store import Refused

if TYPE_CHECKING:
    from server.product import Product

log = logging.getLogger("snoopy.runs")


def add(routes: APIRouter, product: Product) -> None:
    @routes.get("/plan-runs")
    def all_runs(request: Request, person: Both, plan: str | None = None) -> Response:
        page = runs_pages.all_runs(product.context(), person, plan)
        return answer(request, person, "runs.html", page)

    @routes.get("/data")
    def data(request: Request, person: Both) -> Response:
        return answer(request, person, "data.html", data_page.data(product.context(), person))

    @routes.get("/plans/{plan_id}/runs")
    def plan_runs(request: Request, person: Both, plan_id: PlanId) -> Response:
        known(product, plan_id)
        page = runs_pages.plan_runs(product.context(), person, plan_id)
        return answer(request, person, "plan_runs.html", page)

    # -------------------------------- New run. Before the address of a run.

    @routes.get("/plans/{plan_id}/runs/new")
    def new_run(
        request: Request,
        person: Both,
        plan_id: PlanId,
        period: str | None = None,
        source: str | None = None,
    ) -> Response:
        """``source`` and ``period``: what is chosen when the page opens. An unknown one is
        as if it was not given."""
        known(product, plan_id)
        page = new_run_page.new_run(product.context(), person, plan_id, period, source=source)
        return answer(request, person, "new_run.html", page, say=said(product, person, plan_id))

    @routes.post("/plans/{plan_id}/runs/new")
    def start_run(
        request: Request, person: Both, plan_id: PlanId, period: Text = "", source: Text = ""
    ) -> Response:
        """The form posts the data source and the period together. Without a source the run
        reads the plan's default one."""
        known(product, plan_id)
        try:
            run_id = product.runs.start(plan_id, period, person, source or None)
        except Refused as error:
            why = _why_not(product, plan_id, error.code, source or None)
            page = new_run_page.new_run(
                product.context(), person, plan_id, period, why, source=source or None
            )
            return answer(request, person, "new_run.html", page, status=422)
        started = product.runs.run(run_id)
        assert started is not None
        return go(f"/plans/{plan_id}/runs/{started.number}")

    # -------------------------------- a run

    def found(plan_id: str, number: int) -> RunRecord:
        known(product, plan_id)
        run_id = product.store.run_of(plan_id, number)
        run = product.runs.run(run_id) if run_id else None
        if run is None:
            raise access.NotFound
        return run

    @routes.get("/plans/{plan_id}/runs/{r}")
    def run(request: Request, person: Both, plan_id: PlanId, r: RunNumber) -> Response:
        found(plan_id, r)
        page = run_page.run(product.context(), person, plan_id, r)
        return answer(request, person, "run.html", page)

    @routes.get("/plans/{plan_id}/runs/{r}/how-it-ran")
    def how_it_ran(person: Both, plan_id: PlanId, r: RunNumber) -> Response:
        """The old tab: a run has one page, and its stages are a part of it."""
        found(plan_id, r)
        return go(f"/plans/{plan_id}/runs/{r}")

    @routes.get("/plans/{plan_id}/runs/{r}/report.json")
    def report_file(person: Both, plan_id: PlanId, r: RunNumber) -> Response:
        """A simulated one says so in the file, in the words of its page. It has a file once its
        page shows the values: not while it goes on, nor when it was cut short."""
        run, notice = found(plan_id, r), ""
        if claims(run).simulated:
            if run.report is None or not context.reported(run):
                raise access.NotFound
            notice = words_run.simulated_result(run.report.made, product.config.names)
        file = product.runs.download(run, notice)
        if file is None:
            raise access.NotFound
        return download(*file, "application/json")


def _why_not(product: Product, plan_id: str, code: str, source_id: str | None) -> str:
    """The start of a run was refused: with the reason, when a box is not ready. What the
    server lacks to reach one is for whoever runs it, in the log."""
    plan, detail = product.store.plan(plan_id), None
    if code == "box_not_ready" and plan is not None:
        settings = product.get_settings()
        source = product.runs.source(plan_id, source_id)
        detail = boxrun.problem(settings, test_keys(settings, product.trust()), source)
        if lacks := boxrun.missing(settings):
            log.warning("no run on a box can start: %s", lacks)
    return words_run.not_started(code, detail).text
