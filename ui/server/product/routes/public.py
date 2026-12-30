"""What anyone may ask for. It reads no store.

Nothing is left here: the one route of this module served the inks of a seal
(``/inks/<digest>.css``), and no drawing stands for a version any more. The sign-in page and
the assets are served elsewhere. The module keeps its name and its ``add`` so that the next
address anyone may ask for has its place."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import APIRouter

if TYPE_CHECKING:
    from server.product import Product


def add(routes: APIRouter, product: Product) -> None:
    """No public route of its own today."""
