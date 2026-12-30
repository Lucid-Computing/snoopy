"""Who may do what. One dependency per route: no handler checks a party
by hand. A dependency raises one of the three errors below; the route class of routes/base.py turns
it into a page or, for a script, into JSON."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from fastapi import Request

from server.product.models import (
    Check,
    CommitRecord,
    Party,
    Person,
    PlanRecord,
    Repository,
)

if TYPE_CHECKING:
    from server.product import Product

PORTS = {"http": "80", "https": "443"}


class SignedOut(Exception):
    """Nobody is signed in."""


class NotFound(Exception):
    """Unknown, or not for this person: the answer is the same."""


class Foreign(Exception):
    """A POST that this server's own pages did not send."""


def product_of(request: Request) -> Product:
    """The product this application installed."""
    return request.app.state.snoopy_product


def who(request: Request) -> Person | None:
    user = product_of(request).get_user(request)
    if user is None:
        return None
    name = user.get("display_name") or user["username"]
    return Person(user["party"], user["username"], name)


def person(request: Request) -> Person:
    """The signed-in person, else the sign-in page, or 401 as JSON for a script's POST."""
    found = who(request)
    if found is None:
        raise SignedOut
    return found


def only(party: Party) -> Callable[[Request], Person]:
    """A dependency: a member of this party, else the "Not found" page."""

    def member(request: Request) -> Person:
        found = person(request)
        if found.party != party:
            raise NotFound
        return found

    return member


def _place(scheme: str, netloc: str) -> str:
    """Host and port, the port also when the address leaves it out."""
    host, colon, port = netloc.lower().rpartition(":")
    if not colon or not port.isdigit():
        host, port = netloc.lower(), PORTS.get(scheme, "")
    return f"{host}:{port}"


def same_origin(request: Request) -> None:
    """403 for a POST that another site or another local port sent. The cookies are Lax, and
    every port of one host is the same site to a browser, so they do not stop those."""
    origin = request.headers.get("origin")
    if origin is None:
        if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
            raise Foreign
        return
    sent = urlsplit(origin)
    host = request.headers.get("host", "")
    if sent.scheme not in PORTS or not sent.netloc or not host:
        raise Foreign
    if _place(sent.scheme, sent.netloc) != _place(sent.scheme, host):
        raise Foreign


def view_of(
    plan: PlanRecord, commits: Sequence[CommitRecord], person: Person
) -> tuple[PlanRecord, list[CommitRecord]]:
    """What this person may know of the plan. For the auditor: no failing commit, no head, no
    check, a blank repository, and only the commits that made a version."""
    if person.party == "lab":
        return plan, list(commits)
    hidden = replace(
        plan, repository=Repository("", "", "", ""), head="", failing=None, check=Check()
    )
    return hidden, [c for c in commits if c.result == "built" and c.version is not None]
