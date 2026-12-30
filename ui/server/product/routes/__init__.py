"""The product's routes: one module an area, in one router.
Each module has ``add(routes, product)``. The old addresses come last."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import APIRouter, FastAPI
from fastapi.concurrency import run_in_threadpool

from server.product.routes import home, old, plans, public, runs, versions
from server.product.routes.base import ProductRoute, SignInGuard, page_for, unknown_address

if TYPE_CHECKING:
    from server.product import Product

__all__ = ["SignInGuard", "page_for", "router", "unknown_address"]


def router(product: Product) -> APIRouter:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await run_in_threadpool(product.start)
        try:
            yield
        finally:
            await run_in_threadpool(product.stop)

    routes = APIRouter(route_class=ProductRoute, lifespan=lifespan, include_in_schema=False)
    for module in (public, home, plans, versions, runs, old):
        module.add(routes, product)
    return routes
