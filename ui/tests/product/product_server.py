"""The product alone on a server, with synthetic logs, test keys and a local repository, all in
a temporary folder: to look at the pages and to try the scripts in a browser. The old pages
and the sign-in page's accounts are not here; ``make demo`` starts the whole server.

    cd ui && PYTHONPATH=. uv run --locked python tests/product/product_server.py --port 8103

``--state`` says how far the example is: ``empty`` (nothing connected), ``connected``,
``commented`` (version 1 proposed, with a comment on a line), ``agreed`` (version 1 signed by
both), ``run`` (and a run over December 2026) or ``newer`` (and a version 2 proposed, with a
comment on a line). ``--port 0`` takes a free one; the start prints it. Add ``?as=lab`` or
``?as=auditor`` to an address to become that person: the cookie belongs to the host, so
``127.0.0.1`` can be one and ``localhost`` the other. The start prints the folder of the
repository: commit there and push.

Start it as a file, as gallery.py."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import tempfile
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

UI_ROOT = Path(__file__).resolve().parents[2]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from conftest import (  # noqa: E402  (beside this file)
    INES,
    SAMIR,
    Repo,
    log_source,
    public_text,
    read_example,
    sign_digest,
    write_plant,
    write_prod,
)

from server import plan_view as pv  # noqa: E402
from server import product  # noqa: E402
from server.config import load_settings  # noqa: E402
from server.devkeys import main as make_keys  # noqa: E402
from server.product.config import DEMO_NAMES, Config  # noqa: E402
from server.product.models import Person  # noqa: E402

STATES = (
    "empty",
    "connected",
    "commented",
    "agreed",
    "run",
    "newer",
    "reviewing",  # version 2, with the auditor's review in progress
    "requested",  # that review asked for changes
)
COOKIE = "test_user"
PEOPLE = {"lab": INES, "auditor": SAMIR}


def now() -> datetime:
    return datetime.now(UTC)


def make_settings(folder: Path):
    """Test keys made here, both roots held by the server, and the two synthetic sources."""
    keys = folder / "keys"
    make_keys([str(keys)])
    write_prod(folder / "logs" / "prod")
    write_plant(folder / "logs" / "plant")
    return replace(
        load_settings(),
        plan_dir=folder / "old-plan",
        agreements_dir=folder / "agreements",
        git_dir=folder,
        trust_file=keys / "trust.json",
        trust_follows_production=False,
        box_url=None,
        accounts_file=folder / "accounts.json",
        runs_dir=folder / "old-runs",
        logs_dir=folder / "logs",
        log_sources=(log_source("prod"), log_source("plant")),
        feedback_dir=folder / "feedback",
        lab_root_key=(keys / "lab-root.key").read_text().strip(),
        auditor_root_key=(keys / "auditor-root.key").read_text().strip(),
        lab_signing_key=None,
        lab_signing_certificate=None,
        push_drafts=False,
        auto_pull=False,
        anthropic_api_key=None,
        oidc_issuer=None,
        oidc_client_id=None,
        oidc_client_secret=None,
        signin_emails=None,
    )


def make_repository(folder: Path, branch: str = "main") -> Repo:
    root, work = folder / "repositories", folder / "work" / "subscription-use"
    root.mkdir()
    work.mkdir(parents=True)
    made = Repo(root / "subscription-use.git", work, branch, now)  # type: ignore[arg-type]
    made.git("init", "--quiet", "--bare", f"--initial-branch={branch}", str(made.path))
    made.git("init", "--quiet", f"--initial-branch={branch}")
    made.git("remote", "add", "origin", str(made.path))
    example = read_example()
    made.push(example[1], example.subjects[1])
    return made


def create(folder: Path, person_of: Callable[[Request], Person | None]) -> FastAPI:
    """The product's own application: its router, the assets and the certificate route."""
    settings = make_settings(folder)
    config = Config(
        data_dir=folder / "product",
        run_mode="demo",
        names=dict(DEMO_NAMES),
        synthetic_logs=True,
        poll_seconds=15,
        file_roots=((folder / "repositories").resolve(),),
    )

    def user_of(request: Request) -> dict[str, str] | None:
        person = person_of(request)
        if person is None:
            return None
        return {
            "party": person.party,
            "username": person.username,
            "display_name": person.name,
        }

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    made = product.create(lambda: settings, user_of, config)
    made.install(app)
    app.mount("/assets", StaticFiles(directory=UI_ROOT / "assets"), name="assets")

    @app.post("/sign/certificate")
    async def certificate(request: Request) -> Response:
        """As the route of server.app: a member's own organisation only."""
        user, body = user_of(request), await request.json()
        if user is None or body.get("party") != user["party"]:
            return JSONResponse({"error": "Only your own organisation's key."}, 403)
        state, result = pv.issue_certificate(
            settings, user["party"], str(body.get("signing_key")), user
        )
        if state != "ok":
            return JSONResponse({"error": result}, 409)
        return JSONResponse({"certificate": result})

    @app.get("/login")
    def login(request: Request) -> Response:
        return made.login(request, next=request.query_params.get("next", "/"))

    return app


def advance(app: FastAPI, repository: Repo, state: str) -> None:
    """Bring the example to ``state`` with the modules the routes call."""
    made, example, plan_id = app.state.snoopy_product, read_example(), "subscription-use"
    settings, far = made.get_settings(), STATES.index(state)
    if not far:
        return
    job = made.sync.connect(INES, repository.url, "main", "/")
    made.sync.wait(job)
    found = made.store.plan(plan_id)
    assert found is not None, made.sync.job(job, INES)
    made.store.set_source(plan_id, "prod", INES)
    text = "What makes a session unsure: the cut-off, or no answer from the model?"
    if far >= STATES.index("commented"):
        made.reviews.line(plan_id, 1, INES, "steps/summary.py", 8, text)
    if far >= STATES.index("agreed"):
        for party, person in PEOPLE.items():
            key = Ed25519PrivateKey.generate()
            actor = {"username": person.username, "display_name": person.name}
            state_, given = pv.issue_certificate(settings, party, public_text(key), actor)
            assert state_ == "ok", given
            signature = sign_digest(key, example.digests[1])
            body = None
            if party == "auditor":  # it signs as the outcome of a review
                made.reviews.start(plan_id, 1, person)
                body = ""
            given_text = json.dumps(given)
            made.signing.sign(
                plan_id, 1, person, example.digests[1], signature, given_text, review=body
            )
    if far >= STATES.index("run"):
        made.runs.start(plan_id, "2026-12", SAMIR)
    if far >= STATES.index("newer"):
        repository.push(example[3], example.subjects[3])
        made.sync.check(plan_id)
        made.reviews.line(plan_id, 2, INES, "steps/summary.py", 8, text)
    if far >= STATES.index("reviewing"):
        ask = "Say in the meaning what makes a session unsure."
        made.reviews.start(plan_id, 2, SAMIR, "steps/summary.py", 9, ask)
    if far >= STATES.index("requested"):
        must = "Count the share over labelled sessions, and say so in the meaning."
        made.reviews.finish(plan_id, 2, SAMIR, "changes", must)


def by_cookie(request: Request) -> Person | None:
    asked = request.query_params.get("as")
    return PEOPLE.get(asked or request.cookies.get(COOKIE, ""))


def main() -> None:
    parser = argparse.ArgumentParser(description="The product alone, on synthetic data.")
    parser.add_argument("--port", type=int, default=8103)
    parser.add_argument("--state", choices=STATES, default="newer")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="snoopy-product-") as name:
        folder = Path(name).resolve()
        app = create(folder, by_cookie)

        @app.middleware("http")
        async def become(request: Request, call_next) -> Response:
            """``?as=lab``: the same address without it, as that person."""
            asked = request.query_params.get("as")
            if request.method != "GET" or asked not in PEOPLE:
                return await call_next(request)
            url = request.url.remove_query_params("as")
            answer = RedirectResponse(f"{url.path}?{url.query}" if url.query else url.path, 303)
            answer.set_cookie(COOKIE, asked, httponly=True, samesite="lax")
            return answer

        repository = make_repository(folder)
        listening = socket.create_server(("127.0.0.1", args.port))
        port = listening.getsockname()[1]
        serve = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        made, start = app.state.snoopy_product, app.state.snoopy_product.start

        def started() -> None:
            start()
            advance(app, repository, args.state)
            print(f"product:    http://127.0.0.1:{port}/?as=lab  (or ?as=auditor)")
            print(f"repository: {repository.url}\nto push:    {repository.work}", flush=True)

        made.start = started
        serve.run(sockets=[listening])


if __name__ == "__main__":
    main()
