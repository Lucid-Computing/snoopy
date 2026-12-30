"""The product: plans that live in a git repository, reviewed and signed here, and runs of
the agreed version. Templates are in ``templates/``, assets in ``ui/assets/product/``.

This file imports nothing of the server at module level. ``python -m server.product.buildproc``
runs it first, and that child must not load the web application. ``create`` reads nothing
from disk either: the state folder, its lock and the polling thread belong to the
application's lifespan."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from fastapi import FastAPI, Request
    from fastapi.responses import Response

    from server.config import Settings
    from server.product.config import Config
    from server.product.pages.context import Context


class Product:
    """The product on one server. ``get_settings`` and ``get_user`` are called at each use:
    the old tests replace ``app.settings`` and ``app.user_of`` while they run."""

    def __init__(
        self,
        get_settings: Callable[[], Settings],
        get_user: Callable[[Request], dict[str, str] | None],
        config: Config,
    ) -> None:
        from server.product.review import Reviews
        from server.product.runs import Runs
        from server.product.signing import Signing
        from server.product.store import Store
        from server.product.sync import Sync

        self.get_settings = get_settings
        self.get_user = get_user
        self.config = config
        self.locked = False  # another server holds the state folder: every page says so
        self.store = Store(config.data_dir, config.now)
        self.signing = Signing(self.store, get_settings, config)
        self.reviews = Reviews(self.store)
        self.runs = Runs(self.store, self.signing, get_settings, config)
        self.sync = Sync(self.store, config, self.trust, self.signing.heal)

    def trust(self) -> dict:
        """The trust file in use, read at each use: it can change while the server runs."""
        from server import plan_view

        return plan_view.load_trust(self.get_settings())

    def context(self) -> Context:
        """What the page builders read for one request."""
        from server.product.pages.context import Context

        return Context(
            store=self.store,
            sync=self.sync,
            reviews=self.reviews,
            signing=self.signing,
            runs=self.runs,
            config=self.config,
            settings=self.get_settings(),
            trust=self.trust(),
            activity=self.store.activity,
        )

    def start(self) -> None:
        """With the application: take the state folder, move one of the format before, mend what
        a crash left, tell Activity what it did not hear, then poll."""
        from server.product.activity import derive

        self.locked = not self.store.open()
        if self.locked:
            print("product: another server uses the state folder; its pages answer 503 here")
            return
        if self.store.moved is not None:
            print(self.store.moved.line)
        self.runs.recover()
        for plan in self.store.plans()[0]:
            self.signing.heal(plan.plan_id)
        self.store.activity.add(*derive(self.store, self.runs.list()))
        self.sync.start()

    def stop(self) -> None:
        if not self.locked:
            self.sync.stop()
            self.store.close()

    def install(self, app: FastAPI) -> None:
        """Include the router, with its lifespan, check where the sign-in form comes from, and
        answer the product's "Not found" page for an unknown address that a browser asked
        for."""
        from server.product import routes

        app.state.snoopy_product = self
        app.include_router(routes.router(self))
        app.add_middleware(routes.SignInGuard)
        app.add_exception_handler(404, routes.unknown_address)

    def login(
        self,
        request: Request,
        *,
        next: str = "/",
        local: bool = False,
        err: str | None = None,
        status: int = 200,
        username: str = "",
    ) -> Response:
        """The sign-in page, for the login routes of ``server.app``. ``username``: the name to
        keep in its field after a refusal."""
        from server.product import render, words
        from server.product.pages import context, settings

        message = context.message(words.message(request.query_params.get("m", ""), None))
        page = settings.login(self.context(), next=next, local=local, err=err, username=username)
        return render.page(request, "login.html", page, status=status, message=message)

    def page_for(self, path: str) -> str | None:
        """The page a button's address belongs to, or None for an address of the old pages.
        The address of a page is its own."""
        from server.product import routes

        return routes.page_for(path)


def load_config(env: Mapping[str, str], settings: Settings) -> Config:
    from server.product import config

    return config.load_config(env, settings)


def create(
    get_settings: Callable[[], Settings],
    get_user: Callable[[Request], dict[str, str] | None],
    config: Config,
) -> Product:
    return Product(get_settings, get_user, config)
