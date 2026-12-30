"""Addresses of the first round. A page that moved answers 301 to a signed-in reader, and "Not
found" when what it names does not exist or is not for them. The answers keep "no-store", so a
browser asks again. A form of a page that was left open across the change does nothing."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from server.product import access
from server.product.models import Person
from server.product.pages.context import Moved
from server.product.routes.base import (
    RUN_ID,
    Both,
    Number,
    PlanId,
    address,
    has_version,
    known,
    matching,
    number,
    plain,
)

if TYPE_CHECKING:
    from server.product import Product

STALE = ("Open the page again", "Nothing was done. Open the page again.")
FORMS = ("new-run", "reviews/{k}/comments", "reviews/{k}/threads", "reviews/{k}/request")
THREAD_FORMS = ("replies", "resolve")

OldRun = Annotated[str, Depends(matching("run_id", RUN_ID))]


def _moved(path: str, *query: tuple[str, str | None]) -> Moved:
    return Moved(address(path, *((k, v) for k, v in query if v)), permanent=True)


def plan_query(product: Product, request: Request, plan_id: str) -> None:
    """The first round's addresses that share the path of a plan's Overview. Called by its
    handler first; it raises ``Moved``, or nothing for an address of today."""
    asked = request.query_params
    if "view" not in asked and "version" not in asked:
        return
    plan = product.store.plan(plan_id)
    if plan is None or not plan.versions:
        raise access.NotFound
    n = number(asked.get("version"))
    if asked.get("version"):
        if n is None:
            raise access.NotFound
        has_version(product, plan_id, n)
    there = f"/plans/{plan_id}"
    # The plan's files and its steps are read on the Plan tab, which shows the agreed version,
    # else the newest, unless ``v`` names another.
    shown = plan.agreed[-1].n if plan.agreed else plan.current
    version = ("v", str(n) if n and n != shown else None)
    if asked.get("view") == "files":
        raise _moved(there, version, ("item", "file-plan-yaml"))
    if asked.get("step"):
        raise _moved(there, version, ("item", f"step-{asked['step']}"))
    raise _moved(f"{there}/versions/{n}" if n else there)


def settings_query(product: Product, request: Request, person: Person) -> None:
    """The answer of a plan's button, which stood on Settings. A plan has its own Settings now,
    for the lab."""
    asked = request.query_params
    plan_id = asked.get("plan")
    if plan_id and asked.get("m"):
        if person.party != "lab":
            raise access.NotFound
        known(product, plan_id)
        raise _moved(f"/plans/{plan_id}/settings", ("m", asked["m"]))


def add(routes: APIRouter, product: Product) -> None:
    @routes.get("/plans/{plan_id}/reviews/{n}")
    def review(request: Request, person: Both, plan_id: PlanId, n: Number) -> Response:
        """``n``: the number of the review, a proposal today."""
        known(product, plan_id)
        found = product.store.proposal(plan_id, n)
        if found is None:
            raise access.NotFound
        there = f"/plans/{plan_id}/versions/{found.current}"  # the last one it proposed
        tab = request.query_params.get("tab")
        if tab == "files":  # the files are in the review's Changes tab
            raise _moved(there, ("base", request.query_params.get("base")))
        raise _moved(f"{there}/discussion" if tab == "conversation" else there)

    @routes.get("/plans/{plan_id}/new-run")
    def new_run(request: Request, person: Both, plan_id: PlanId) -> Response:
        known(product, plan_id)
        period = request.query_params.get("period")
        raise _moved(f"/plans/{plan_id}/runs/new", ("period", period))

    def run_page(run_id: str) -> str:
        found = product.runs.run(run_id)
        if found is None or product.store.plan(found.plan.plan_id) is None:
            raise access.NotFound
        return f"/plans/{found.plan.plan_id}/runs/{found.number}"

    @routes.get("/plan-runs/{run_id}")
    @routes.get("/plan-runs/{run_id}/report")
    def run(person: Both, run_id: OldRun) -> Response:
        raise _moved(run_page(run_id))

    @routes.get("/plan-runs/{run_id}/report.json")
    def report_file(person: Both, run_id: OldRun) -> Response:
        raise _moved(f"{run_page(run_id)}/report.json")

    @routes.get("/log-sources")
    def log_sources(person: Both) -> Response:
        raise _moved("/data")

    @routes.get("/how-this-works")
    def how(person: Both) -> Response:
        raise _moved("/how-it-works")

    # -------------------------------- forms

    def stale(request: Request, person: Both) -> Response:
        return plain(request, STALE, 422)

    for form in FORMS:
        routes.post(f"/plans/{{plan_id}}/{form}")(stale)
    for form in THREAD_FORMS:
        routes.post(f"/plans/{{plan_id}}/reviews/{{k}}/threads/{{thread}}/{form}")(stale)
