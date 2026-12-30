"""The list of plans, Connect, a plan's Settings and its buttons, and the webhook. The data a run
reads is chosen on New run (routes/runs.py): a plan has no such setting."""

from __future__ import annotations

import hashlib
import hmac
from typing import TYPE_CHECKING, Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from server.product import access, views, words
from server.product.gitrepo import GitError
from server.product.pages import connect as connect_page
from server.product.pages import plan_settings as settings_page
from server.product.pages import plans as plans_page
from server.product.routes.base import (
    MAX_POST,
    Both,
    Lab,
    PlanId,
    Text,
    answer,
    asked_from,
    back,
    go,
    known,
    said,
)
from server.product.store import Refused

if TYPE_CHECKING:
    from server.product import Product

CHECKS = {  # Outcome.kind to the code in the address
    "none": "check-none",
    "same": "check-same",
    "failed": "check-failed",
    "reverted": "check-reverted",
    "busy": "check-busy",
    "unreachable": "check-unreachable",
}


async def raw_body(request: Request) -> bytes:
    """The body as it was signed. A plain handler cannot read a stream."""
    parts, size = [], 0
    async for part in request.stream():
        size += len(part)
        if size > MAX_POST:
            raise access.NotFound
        parts.append(part)
    return b"".join(parts)


def add(routes: APIRouter, product: Product) -> None:
    @routes.get("/plans")
    def plans(request: Request, person: Both) -> Response:
        page = plans_page.plans(product.context(), person)
        return answer(request, person, "plans.html", page, say=said(product, person))

    # -------------------------------- connecting

    @routes.get("/connect")
    def connect_form(request: Request, person: Lab) -> Response:
        """ "Cancel" goes back to the page that its button was on: Home or Plans."""
        asked = asked_from(request)
        came = "/" if asked is not None and asked[0] == "/" else "/plans"
        page = connect_page.connect(product.context(), person, None, cancel=came)
        return answer(request, person, "connect.html", page)

    @routes.post("/connect")
    def connect(
        request: Request, person: Lab, url: Text = "", branch: Text = "", folder: Text = ""
    ) -> Response:
        try:
            job = product.sync.connect(person, url, branch, folder)
        except (GitError, Refused) as error:
            refusal = words.not_connected(error.code, getattr(error, "info", {}))
            kept = "" if error.code == "token_in_address" else url
            typed = (kept, branch, folder)
            field = words.CONNECT_FIELDS.get(error.code, "")
            page = connect_page.connect(product.context(), person, None, typed, refusal, field)
            return answer(request, person, "connect.html", page, status=422)
        return go(f"/connect/{job}")

    @routes.get("/connect/{job}")
    def connecting(request: Request, person: Lab, job: str) -> Response:
        """The person who started it, and nobody else."""
        found = product.sync.job(job, person)
        if found is None:
            raise access.NotFound
        page = connect_page.connect(product.context(), person, found)
        done = page.state == "connected" and not request.query_params.get("m")
        message = views.Message("ok", words.CONNECTED) if done else None
        say = said(product, person, found.plan_id)
        return answer(request, person, "connect.html", page, message=message, say=say)

    # -------------------------------- one plan

    @routes.get("/plans/{plan_id}/settings")
    def plan_settings(request: Request, person: Lab, plan_id: PlanId, dialog: str = "") -> Response:
        known(product, plan_id)
        ctx = product.context()
        page = settings_page.plan_settings(ctx, person, plan_id, dialog)
        told = said(product, person, plan_id)

        def say(code: str) -> views.Message | None:
            return settings_page.with_its_version(ctx, person, plan_id, code, told(code))

        return answer(request, person, "plan_settings.html", page, say=say)

    @routes.post("/plans/{plan_id}/check")
    def check(request: Request, person: Lab, plan_id: PlanId) -> Response:
        known(product, plan_id)
        found = product.sync.check(plan_id)
        code = CHECKS.get(found.kind, "check-built")
        if found.kind == "version" and found.commit is not None:
            made = product.store.commit(plan_id, found.commit)
            code = "check-built" if made is None or made.result == "built" else "check-back"
        return back(request, f"/plans/{plan_id}/versions", m=code)  # it has the line of this answer

    @routes.post("/plans/{plan_id}/remove")
    def remove(request: Request, person: Lab, plan_id: PlanId) -> Response:
        known(product, plan_id)
        try:
            product.store.remove_plan(plan_id, person, wait=False)
        except Refused as error:
            code = "remove-busy" if error.code == "busy" else "remove-refused"
            return go(f"/plans/{plan_id}/settings", m=code)
        return go("/plans", m="removed")

    # -------------------------------- the webhook

    @routes.post("/hooks/push/{plan_id}")
    def pushed(
        request: Request, plan_id: str, body: Annotated[bytes, Depends(raw_body)]
    ) -> Response:
        """It says "look", never what to build. Every refusal is the same 404."""
        secret = product.config.webhook_secret
        plan = product.store.plan(plan_id)
        if not secret or not _signed_by(secret, request, body) or plan is None:
            return JSONResponse({"detail": "Not Found"}, 404)
        product.sync.look(plan_id)
        return Response(status_code=202)


def _signed_by(secret: str, request: Request, body: bytes) -> bool:
    """GitHub, Gitea and Forgejo sign the body; GitLab sends the secret. Compared as bytes:
    compare_digest raises for text outside ASCII."""
    signed = request.headers.get("x-hub-signature-256")
    if signed is not None:
        wanted = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(signed.encode("latin-1"), wanted.encode())
    token = request.headers.get("x-gitlab-token")
    return token is not None and hmac.compare_digest(token.encode("latin-1"), secret.encode())
