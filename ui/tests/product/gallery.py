"""Every sample of ``samples/``, drawn by its template: no login, no data, no network.

    cd ui && PYTHONPATH=. uv run --locked python tests/product/gallery.py --port 8099 --only f3

``/`` lists the samples by screen. ``/s/<name>?theme=light`` draws one, with the headers of
the real pages, so a style or a script that the product's content policy blocks is blocked here
too. ``/data/<name>`` prints the fields the template receives. ``/help/<topic>`` answers
as on the server. A template is read again at each request, and
the samples when one of their files changes. While a template does not exist, its samples show
their data instead.

A page that breaks a rule of ``pages_html.rules`` is not drawn: the gallery says which rule.
``?rules=off`` draws it all the same.

``--only f3`` loads the samples of one group of screens: a half-written file of another stops
nobody.
``--shoot <folder>`` starts nothing for you to look at: it takes a picture of each sample, dark
and light, 1440 and 390 px wide, and ends. It needs Playwright (see ``tests/browser/``).

Start it as a file. ``python -m tests.product.gallery`` finds the ``tests`` package of
``static/`` first."""

from __future__ import annotations

import argparse
import importlib
import os
import re
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import fields, is_dataclass, replace
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, urlsplit

import uvicorn
from fastapi import FastAPI, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import TemplateNotFound
from markupsafe import Markup, escape

HERE = Path(__file__).resolve().parent
UI_ROOT = HERE.parents[1]
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0, str(UI_ROOT))

from pages_html import parse, rules  # noqa: E402  (beside this file)

from server.product import render  # noqa: E402

FRAGMENTS = ("help.html",)  # what the side panel fetches: no page around it

STYLE = Markup("""<style>
:root { color-scheme: light dark }
body { font: 14px/20px system-ui, sans-serif }
body { max-width: 1120px; margin: 32px auto; padding: 0 24px }
h1 { font-size: 24px; line-height: 30px } h2 { font-size: 16px; margin: 32px 0 8px }
table { border-collapse: collapse; width: 100% }
td { border-top: 1px solid #8886; padding: 6px 12px 6px 0 }
td:last-child, .no { white-space: nowrap } pre, code { font: 12px/20px ui-monospace, monospace }
dl { margin: 0 0 0 16px } dt { font-weight: 600 } dd { margin: 0 0 4px 16px; white-space: pre-wrap }
.no { color: #b9251a }
</style>""")


def own_page(title: str, body: Markup, status: int = 200) -> HTMLResponse:
    """A page of the gallery itself. It says so, since it is not a page of the product."""
    html = Markup(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        "<title>{0}</title>{1}</head><body><h1>{0}</h1>{2}</body></html>"
    ).format(title, STYLE, body)
    return HTMLResponse(html, status, {"Cache-Control": "no-store"})


def printed(value: object) -> Markup:
    """The fields of a view-model, as nested lists."""
    if is_dataclass(value):
        rows = Markup("").join(
            Markup("<dt>{}</dt><dd>{}</dd>").format(f.name, printed(getattr(value, f.name)))
            for f in fields(value)
        )
        return Markup("<details open><summary>{}</summary><dl>{}</dl></details>").format(
            type(value).__name__, rows
        )
    if isinstance(value, tuple):
        if not value:
            return Markup("()")
        return Markup("").join(Markup("<div>{}</div>").format(printed(item)) for item in value)
    if isinstance(value, Markup):
        return Markup("Markup: {}").format(str(value))
    return escape(value if isinstance(value, str) else repr(value))


class Samples:
    """The package ``samples``, imported again when a file of it changes."""

    def __init__(self) -> None:
        self.folder = HERE / "samples"
        self.stamp: tuple = ()
        self.found = None

    def now(self):
        stamp = tuple((p.name, p.stat().st_mtime_ns) for p in sorted(self.folder.glob("*.py")))
        if self.found is None or (self.stamp and stamp != self.stamp):
            if self.stamp:
                for name in [n for n in sys.modules if n.split(".")[0] == "samples"]:
                    del sys.modules[name]
            self.found = None
            self.found = importlib.import_module("samples")
        self.stamp = stamp
        return self.found


def create(templates: Path = render.TEMPLATES) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/assets", StaticFiles(directory=UI_ROOT / "assets"), name="assets")
    env = render.environment(templates)
    source = Samples()

    @app.exception_handler(Exception)
    def broken(_: Request, error: Exception) -> Response:
        """A samples file that cannot be imported: its author reads why."""
        trace = "".join(traceback.format_exception(error))
        return own_page("The samples could not be read", Markup("<pre>{}</pre>").format(trace), 500)

    @app.get("/")
    def index() -> Response:
        found = source.now()
        screens: dict[str, list[str]] = {}
        for name in found.PART:
            template = found.SAMPLES[name][0]
            screens.setdefault(template, []).append(name)
        body = [
            Markup("<p>{} samples of {} templates. Dark and light are the same page.</p>").format(
                len(found.PART), len(screens)
            )
        ]
        for template, names in screens.items():
            exists = (templates / template).is_file()
            missing = Markup("") if exists else Markup(' <span class="no">not written yet</span>')
            rows = Markup("").join(
                Markup(
                    '<tr><td><a href="/s/{0}"><code>{0}</code></a></td><td>{1}</td><td>'
                    '<a href="/s/{0}?theme=dark">Dark</a> <a href="/s/{0}?theme=light">Light</a>'
                    ' <a href="/data/{0}">Data</a></td></tr>'
                ).format(name, found.STATES[name])
                for name in names
            )
            body.append(Markup("<h2>{}{}</h2><table>{}</table>").format(template, missing, rows))
        return own_page("Product samples", Markup("").join(body))

    @app.get("/data/{name}")
    def data(name: str) -> Response:
        found = source.now()
        if name not in found.SAMPLES:
            return own_page("No such sample", Markup('<p><a href="/">All samples</a></p>'), 404)
        template, shell, page = found.SAMPLES[name]
        return own_page(name, about(found, name, template, shell, page))

    def about(found, name: str, template: str, shell: object, page: object) -> Markup:
        return Markup(
            '<p><a href="/">All samples</a></p><p>{}</p><p>Template <code>{}</code></p>'
            "<h2>page</h2>{}<h2>message</h2>{}<h2>shell</h2>{}"
        ).format(
            found.STATES[name],
            template,
            printed(page),
            printed(found.MESSAGES.get(name)),
            printed(shell),
        )

    @app.get("/s/{name}")
    def sample(
        request: Request,
        name: str,
        theme: str = "",
        check: Annotated[str, Query(alias="rules")] = "",
    ) -> Response:
        found = source.now()
        if name not in found.SAMPLES:
            return own_page("No such sample", Markup('<p><a href="/">All samples</a></p>'), 404)
        template, shell, page = found.SAMPLES[name]
        theme = theme if theme in render.THEMES else render.theme_of(request.cookies)
        if shell is not None:
            shell = replace(shell, theme=theme, assets=render.asset_version())
        try:
            html = render.draw(env, template, shell, page, found.MESSAGES.get(name), theme)
        except TemplateNotFound as missing:
            note = Markup("<p class='no'>{} does not exist yet.</p>").format(missing.name)
            return own_page(name, note + about(found, name, template, shell, page))
        except Exception:  # noqa: BLE001 - the designer reads the error in the page
            trace = Markup('<p><a href="/">All samples</a></p><pre>{}</pre>')
            return own_page(f"{name}: {template} failed", trace.format(traceback.format_exc()), 500)
        wrong = [] if check == "off" else rules(parse(html), template in FRAGMENTS)
        if wrong:
            items = Markup("").join(Markup("<li>{}</li>").format(what) for what in wrong)
            body = Markup(
                '<p><a href="/">All samples</a></p><ul class="no">{}</ul>'
                '<p><a href="?rules=off">Draw it all the same</a></p>'
            ).format(items)
            return own_page(f"{name}: {template} breaks a rule", body, 500)
        return HTMLResponse(html, headers=render.HEADERS)

    @app.get("/help/{key}")
    def help_topic(request: Request, key: str) -> Response:
        """What the side panel fetches: a topic, or an entry of Words."""
        source.now()
        topics = importlib.import_module("samples.f1").TOPICS
        topic = topics.get(key)
        if topic is None and any(term.key == key for term in topics["words"].terms):
            topic = replace(topics["words"], open=key)
        if topic is None:
            return own_page("No such topic", Markup(""), 404)
        try:
            html = render.draw(
                env, "help.html", None, topic, None, render.theme_of(request.cookies)
            )
        except TemplateNotFound as missing:
            return own_page(topic.title, Markup("{} does not exist yet.").format(missing.name))
        return HTMLResponse(html, headers=render.HEADERS)

    @app.post("/theme")
    async def choose_theme(request: Request) -> Response:
        """The account menu's form: a cookie, as on the real server, then back."""
        sent = parse_qs((await request.body()).decode("utf-8", "replace"))
        chosen = (sent.get("theme") or [""])[0]
        came_from = urlsplit(request.headers.get("referer", "")).path
        back = came_from if re.fullmatch(r"/s/[a-z0-9-]+", came_from) else "/"
        answer = RedirectResponse(back, 303)
        if chosen in render.THEMES:
            answer.set_cookie(render.THEME_COOKIE, chosen, samesite="lax", path="/")
        return answer

    @app.api_route("/{path:path}", methods=["GET", "POST"])
    def elsewhere(path: str) -> Response:
        """A link or a button of a sample: the address of a real page, which is not here."""
        body = Markup(
            '<p>On the server this is <code>/{}</code>.</p><p><a href="/">All samples</a></p>'
        ).format(path)
        return own_page("The gallery holds samples only", body, 404)

    return app


def shoot(app: FastAPI, port: int, folder: Path, names: list[str]) -> int:
    """A picture of each sample, twice by twice, by the browser of ``tests/browser``."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started and thread.is_alive():
        time.sleep(0.05)
    if not server.started:
        return 1
    folder.mkdir(parents=True, exist_ok=True)
    command = ["node", str(HERE / "shoot.cjs"), f"http://127.0.0.1:{port}", str(folder.resolve())]
    try:
        return subprocess.run([*command, *names]).returncode
    except FileNotFoundError:
        print("no picture was taken: node is not installed", file=sys.stderr)
        return 1
    finally:
        server.should_exit = True
        thread.join(5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw every sample of the product's pages.")
    parser.add_argument("--port", type=int, default=8099)
    parser.add_argument("--only", metavar="FILE", help="kit, f1, f2, f3 or f4: that file alone")
    parser.add_argument("--shoot", type=Path, metavar="FOLDER", help="take pictures, then end")
    parser.add_argument("names", nargs="*", help="with --shoot: these samples only")
    args = parser.parse_args()
    if args.only:
        os.environ["SNOOPY_SAMPLES"] = args.only
    if args.shoot:
        found = Samples().now()
        unknown = [name for name in args.names if name not in found.SAMPLES]
        if unknown:
            parser.error(f"no such sample: {', '.join(unknown)}")
        sys.exit(shoot(create(), args.port, args.shoot, args.names or list(found.PART)))
    print(f"samples: http://127.0.0.1:{args.port}/")
    uvicorn.run(create(), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
