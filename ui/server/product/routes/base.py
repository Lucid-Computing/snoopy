"""What every route of the product shares: who may ask, where a button goes back to, the page of
an answer, and the class around each handler. It checks where a POST comes from and its size,
turns the errors of access.py into pages, or into JSON for a script, and sets the headers. A
handler names its party with a dependency and calls the other modules: it decides nothing
itself."""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import TYPE_CHECKING, Annotated, Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from fastapi import Depends, Form, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from server.product import access, render, views, words
from server.product.models import Person
from server.product.pages import context
from server.product.render import HEADERS

if TYPE_CHECKING:
    from server.product import Product

MAX_POST = 1_000_000  # bytes
FLOW = "x-flow"  # flow.js sends it, and reads the address with its fragment from the answer
FLOW_LOCATION = "X-Flow-Location"
FORGOTTEN = ("m", "seen", "dialog", "before")  # of a page's query, when a button leads back to it
Say = Callable[[str], views.Message | None]

log = logging.getLogger("snoopy.product")


# ---------------------------------------------------------------- addresses

PLAN = r"/plans/[A-Za-z0-9_-]{1,128}"
N = r"[1-9][0-9]{0,8}"
RUN_ID = r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{6}"
_VERSION = rf"{PLAN}/versions/{N}"
_PAGES = re.compile(
    rf"/|/plans|/connect|/connect/[0-9a-f-]{{1,64}}|{PLAN}(/versions|/runs|/settings)?"
    rf"|{_VERSION}(/code|/discussion)?|{PLAN}/commits/[0-9a-f]{{40}}"
    rf"|{PLAN}/runs/(new|{N}(/how-it-ran)?)"
    r"|/plan-runs|/data|/activity|/how-it-works|/settings"
    # Addresses of the first round. They lead to the pages above.
    rf"|{PLAN}/new-run|{PLAN}/reviews/{N}|/plan-runs/{RUN_ID}(/report)?|/log-sources"
    r"|/how-this-works"
)
_BUTTONS = (  # an address without a page of its own, and the page it belongs to
    (re.compile(rf"({PLAN})/(check|source|remove)"), r"\1"),
    (re.compile(rf"({_VERSION})/(lines|review(/.*)?)"), r"\1/code"),
    (re.compile(rf"({_VERSION})/(comments|threads/.*)"), r"\1/discussion"),
    (re.compile(rf"({_VERSION})/(plan\.json|signature|requests/.*)"), r"\1"),
    (re.compile(rf"({PLAN}/runs/{N})/report\.json"), r"\1"),
    (re.compile(r"/theme|/help/.*"), "/"),
    (re.compile(rf"({PLAN}/reviews/{N})/(comments|threads(/.*)?|request)"), r"\1"),
    (re.compile(rf"(/plan-runs/{RUN_ID})/report\.json"), r"\1"),
)


def page_for(path: str) -> str | None:
    """The page an address of the product belongs to, where a person goes after signing in;
    None for any other address."""
    if _PAGES.fullmatch(path):
        return path
    for pattern, page in _BUTTONS:
        if found := pattern.fullmatch(path):
            return found.expand(page)
    return None


def matching(name: str, pattern: str) -> Callable[[Request], str]:
    """A dependency: this part of the path, or the "Not found" page."""
    wanted = re.compile(pattern)

    def read(request: Request) -> str:
        value = request.path_params[name]
        if not wanted.fullmatch(value):
            raise access.NotFound
        return value

    return read


def _number_in(name: str) -> Callable[[Request], int]:
    read = matching(name, N)

    def found(request: Request) -> int:
        return int(read(request))

    return found


def number(text: str | None) -> int | None:
    """A number from a query or a form; None for anything else."""
    return int(text) if text and re.fullmatch(N, text) else None


Both = Annotated[Person, Depends(access.person)]
Lab = Annotated[Person, Depends(access.only("lab"))]
Auditor = Annotated[Person, Depends(access.only("auditor"))]
PlanId = Annotated[str, Depends(matching("plan_id", r"[A-Za-z0-9_-]{1,128}"))]
Number = Annotated[int, Depends(_number_in("n"))]
RunNumber = Annotated[int, Depends(_number_in("r"))]
ThreadId = Annotated[str, Depends(matching("thread", rf"t{N}"))]
PendingId = Annotated[str, Depends(matching("comment", rf"c{N}"))]
RequestId = Annotated[str, Depends(matching("request_id", rf"q{N}"))]
Sha = Annotated[str, Depends(matching("sha", r"[0-9a-f]{40}"))]
Text = Annotated[str, Form()]


def asked_from(request: Request) -> tuple[str, list[tuple[str, str]]] | None:
    """The product's page a button was pressed on, and its query, from ``Referer``."""
    came = urlsplit(request.headers.get("referer", ""))
    if not came.netloc or came.netloc.lower() != request.headers.get("host", "").lower():
        return None
    if page_for(came.path) != came.path:
        return None
    return came.path, [(k, v) for k, v in parse_qsl(came.query) if k not in FORGOTTEN]


def address(path: str, *query: tuple[str, str]) -> str:
    return f"{path}?{urlencode(query)}" if query else path


def go(path: str, fragment: str = "", **query: str) -> Response:
    """303 to a page of the product."""
    there = address(path, *query.items())
    return RedirectResponse(f"{there}#{fragment}" if fragment else there, 303)


def back(request: Request, default: str, **query: str) -> Response:
    """To the page and the tab the button was on, with what its address chose, else to
    ``default``."""
    path, kept = asked_from(request) or (default, [])
    kept = [(key, value) for key, value in kept if key not in query]
    return RedirectResponse(address(path, *kept, *query.items()), 303)


# ---------------------------------------------------------------- the page of an answer


def answer(
    request: Request,
    person: Person,
    template: str,
    page: Any,
    *,
    status: int = 200,
    message: views.Message | None = None,
    say: Say | None = None,
) -> Response:
    """The page, or "Not found" for None. ``say`` gives the sentence of ``?m=<code>``: what the
    last act did. The answer of "Check for new commits" stands in the line of its button. A page
    that has no such line any more, a version that this very check replaced, says it under its
    title: an answer is never lost."""
    if page is None:
        raise access.NotFound
    code = request.query_params.get("m", "")
    if message is None and say is not None and code:
        message = say(code)
        if code.startswith("check-"):
            page, message = _in_its_line(page, message)
    return render.page(request, template, page, status=status, message=message)


def _in_its_line(page: Any, message: views.Message | None) -> tuple[Any, views.Message | None]:
    """The page with this answer in its ``CheckLine``, wherever that page has one; and what is
    left to say under the title."""
    if message is None:
        return page, None
    if isinstance(getattr(page, "check", None), views.CheckLine):
        return replace(page, check=replace(page.check, answer=message)), None
    if isinstance(page, views.VersionPage) and page.head.request and page.head.request.check:
        asked = page.head.request
        asked = replace(asked, check=replace(asked.check, answer=message))
        return replace(page, head=replace(page.head, request=asked)), None
    return page, message


def said(product: Product, person: Person, plan_id: str | None = None) -> Say:
    """The sentences of words.py, for ``answer``: about the server, and for the lab about this
    plan."""

    def say(code: str) -> views.Message | None:
        ctx = product.context()
        plan = ctx.store.plan(plan_id) if plan_id and person.party == "lab" else None
        newest = ctx.store.commit(plan.plan_id, plan.head) if plan and plan.head else None
        source = None
        if plan is not None and plan.source_id is not None:
            source = (context.source_name(ctx, plan), plan.source_id)
        return context.message(words.message(code, person, plan, newest, source))

    return say


def known(product: Product, plan_id: str) -> None:
    """ "Not found" for a plan that does not exist, or has not made its first version."""
    plan = product.store.plan(plan_id)
    if plan is None or not plan.versions:
        raise access.NotFound


def has_version(product: Product, plan_id: str, n: int) -> None:
    plan = product.store.plan(plan_id)
    if plan is None or all(version.n != n for version in plan.versions):
        raise access.NotFound


def download(name: str, content: bytes, kind: str) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(content, media_type=kind, headers=headers)


def script(request: Request) -> bool:
    """A POST that a script sent, which reads JSON."""
    if request.method != "POST":
        return False
    kind = request.headers.get("content-type", "")
    mode = request.headers.get("sec-fetch-mode", "navigate")
    return kind.startswith("application/json") or FLOW in request.headers or mode != "navigate"


def plain(request: Request, what: tuple[str, str], status: int) -> Response:
    """A title and a sentence: not found, went wrong, locked."""
    title, text = what
    if script(request):
        return JSONResponse({"ok": False, "message": text}, status)
    try:
        locked = access.product_of(request).locked
        home = None if locked else views.Link("Home", "/")
        page = views.PlainPage(context.frame([title]), title, text, home)
        framed = replace(page, home=None) if not locked and access.who(request) else page
        return render.page(request, "plain.html", framed, status=status)
    except Exception:  # the page that says something went wrong must not fail itself
        log.exception("the plain page could not be drawn")
        html = f"<!doctype html><title>{title}</title><h1>{title}</h1><p>{text}</p>"
        return HTMLResponse(html, status)


async def _say(request: Request, what: tuple[str, str], status: int) -> Response:
    return await run_in_threadpool(plain, request, what, status)


def _signed_out(request: Request) -> Response:
    if script(request):
        return JSONResponse({"ok": False, "message": "You are signed out. Sign in again."}, 401)
    there = page_for(request.url.path) or "/"
    if request.method == "GET" and there == request.url.path and request.url.query:
        there = f"{there}?{request.url.query}"
    return RedirectResponse(f"/login?next={quote(there, safe='/')}", 303)


# ---------------------------------------------------------------- around every handler


def _too_much(request: Request) -> Response | None:
    """A POST must say its size before it is read."""
    length = request.headers.get("content-length", "")
    if not (length.isascii() and length.isdigit()):
        return Response("Send a Content-Length.", 411)
    if len(length) > 12 or int(length) > MAX_POST:
        return Response("This is more than the server reads.", 413)
    return None


class ProductRoute(APIRoute):
    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handle = super().get_route_handler()

        async def answered(request: Request) -> Response:
            try:
                if request.method == "POST":
                    if refused := _too_much(request):
                        return refused
                    if not request.url.path.startswith("/hooks/"):
                        access.same_origin(request)
                if access.product_of(request).locked:
                    what = (words.WENT_WRONG[0], words.LOCKED)
                    return await _say(request, what, 503)
                return await handle(request)
            except access.SignedOut:
                return _signed_out(request)
            except access.NotFound:
                return await _say(request, words.NOT_FOUND, 404)
            except access.Foreign:
                return await _say(request, words.NOT_SENT_HERE, 403)
            except context.Moved as moved:
                return RedirectResponse(moved.href, 301 if moved.permanent else 303)
            except RequestValidationError:
                return await _say(request, words.NOT_UNDERSTOOD, 422)
            except HTTPException:
                raise
            except Exception:
                log.exception("%s %s failed", request.method, request.url.path)
                return await _say(request, words.WENT_WRONG, 500)

        async def guarded(request: Request) -> Response:
            response = await answered(request)
            if FLOW in request.headers and response.status_code == 303:
                # A script never sees the fragment of a redirect it follows.
                response = Response(headers={FLOW_LOCATION: response.headers["location"]})
            for name, value in HEADERS.items():
                response.headers.setdefault(name, value)
            return response

        return guarded


class SignInGuard:
    """The sign-in page and the account menu send their forms to ``/login`` and ``/logout``,
    routes of ``server.app``. The same check as every POST of the product: else another site
    could sign a person in under a name that is not theirs, or out."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"] in ("/login", "/logout")
        ):
            request = Request(scope, receive)
            try:
                access.same_origin(request)
            except access.Foreign:
                response = await _say(request, words.NOT_SENT_HERE, 403)
                for name, value in HEADERS.items():
                    response.headers.setdefault(name, value)
                return await response(scope, receive, send)
        await self.app(scope, receive, send)


async def unknown_address(request: Request, exc: HTTPException) -> Response:
    """The "Not found" page for an address nobody has, when a browser asks. An old route's
    own 404 keeps its JSON, and so does a script."""
    accepts = request.headers.get("accept", "")
    if exc.detail == "Not Found" and "text/html" in accepts:
        response = await _say(request, words.NOT_FOUND, 404)
        for name, value in HEADERS.items():
            response.headers.setdefault(name, value)
        return response
    return JSONResponse({"detail": exc.detail}, exc.status_code, headers=exc.headers)
