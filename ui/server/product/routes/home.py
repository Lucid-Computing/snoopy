"""Home, Activity, How it works and its topics, Settings, the theme."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter, Request
from fastapi.responses import Response

from server.product import render
from server.product.pages import activity as activity_page
from server.product.pages import help as help_pages
from server.product.pages import home as home_page
from server.product.pages import settings as settings_page
from server.product.routes import old
from server.product.routes.base import Both, Text, answer, back, said

if TYPE_CHECKING:
    from server.product import Product

YEAR = 365 * 24 * 3600


def add(routes: APIRouter, product: Product) -> None:
    @routes.get("/")
    def home(request: Request, person: Both) -> Response:
        page = home_page.home(product.context(), person)
        return answer(request, person, "home.html", page, say=said(product, person))

    @routes.get("/activity")
    def activity(
        request: Request,
        person: Both,
        plan: str | None = None,
        kind: str | None = None,
        before: str | None = None,
    ) -> Response:
        page = activity_page.activity(product.context(), person, plan, kind, before)
        return answer(request, person, "activity.html", page)

    @routes.get("/how-it-works")
    def how(request: Request, person: Both) -> Response:
        return answer(request, person, "how.html", help_pages.how(product.context(), person))

    @routes.get("/help/{topic}")
    def help_topic(request: Request, person: Both, topic: str) -> Response:
        """One topic without a page around it, for the side panel."""
        page = help_pages.topic(product.context(), person, topic)
        return answer(request, person, "help.html", page)

    @routes.get("/settings")
    def settings(request: Request, person: Both, dialog: str = "") -> Response:
        old.settings_query(product, request, person)
        page = settings_page.settings(product.context(), person, dialog)
        return answer(request, person, "settings.html", page, say=said(product, person))

    @routes.post("/theme")
    def theme(request: Request, person: Both, theme: Text = "") -> Response:
        response = back(request, "/")
        if theme in render.THEMES:
            response.set_cookie(
                render.THEME_COOKIE, theme, max_age=YEAR, httponly=True, samesite="lax"
            )
        return response
