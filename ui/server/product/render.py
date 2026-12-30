"""The product's own Jinja environment, its filters and the headers of every page. A template
gets ``shell`` (None on a bare page), ``page``, ``message`` and ``theme``: never the settings,
never a stored record."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, Response
from jinja2 import Environment, FileSystemLoader, StrictUndefined, pass_context
from jinja2.runtime import Context
from markupsafe import Markup

from server import display
from server.config import UI_ROOT
from server.product import seal as seals
from server.product.views import Message, Shell

TEMPLATES = Path(__file__).resolve().parent / "templates"
ASSETS = UI_ROOT / "assets" / "product"
THEME_COOKIE = "snoopy_theme"
THEMES = ("dark", "light", "system")
DEFAULT_THEME = "dark"
HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self';"
        " font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}


def hm(value: Any) -> str:
    """10:12 UTC"""
    found = display.moment(value)
    return f"{found:%H:%M} UTC" if found else display.clock_short(value)


def moment(value: Any) -> str:
    """29 Dec 2026, 10:12 UTC"""
    found = display.moment(value)
    return f"{display.day(found)}, {hm(found)}" if found else display.day(value)


def groups(digest: Any) -> list[str]:
    """The 64 characters of a digest in four groups of 16, without ``sha256:``."""
    text = display.bare(digest)
    return [text[at : at + 16] for at in range(0, len(text), 16)]


def seconds(took: Any) -> float:
    """How long a stage took, from the words that say it: "1 min 12 s" is 72. "under 1 s" is
    half a second, no words are 0. For the bar of a run's stages, and nothing else."""
    text = str(took or "")
    if text.startswith("under"):
        return 0.5
    units = {"h": 3600, "min": 60, "s": 1}
    return sum(int(n) * units[unit] for n, unit in re.findall(r"(\d+) (h|min|s)\b", text))


FILTERS = {
    "day": display.day,
    "moment": moment,
    "hm": hm,
    "number": display.number,
    "short": display.short_hash,
    "groups": groups,
    "seconds": seconds,
}


def asset_version(folder: Path = ASSETS) -> int:
    """The newest change under the product's assets: Shell.assets."""
    if not folder.is_dir():
        return 0
    return int(max((p.stat().st_mtime for p in folder.rglob("*") if p.is_file()), default=0))


@pass_context
def asset(context: Context, name: str) -> str:
    shell = context.get("shell")
    version = shell.assets if shell is not None else asset_version()
    return f"/assets/product/{name}?v={version}"


def draw_bits(digest: str) -> Markup:
    """The 256 bits of a digest, to compare with another screen."""
    return Markup(seals.bits(digest))


GLOBALS = {
    "asset": asset,
    "draw_bits": draw_bits,
}


def environment(templates: Path = TEMPLATES) -> Environment:
    env = Environment(
        loader=FileSystemLoader(templates),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
    )
    env.filters.update(FILTERS)
    env.globals.update(GLOBALS)
    return env


def theme_of(cookies: Mapping[str, str]) -> str:
    chosen = cookies.get(THEME_COOKIE, "")
    return chosen if chosen in THEMES else DEFAULT_THEME


def draw(
    env: Environment,
    template: str,
    shell: Shell | None,
    page: object,
    message: Message | None = None,
    theme: str = DEFAULT_THEME,
) -> str:
    """The HTML of one page. ``theme`` is for the bare pages, which have no shell."""
    context = {
        "shell": shell,
        "page": page,
        "message": message,
        "theme": shell.theme if shell is not None else theme,
    }
    return env.get_template(template).render(context)


SCREENS = {  # a template to the item of the sidebar it belongs to
    "home.html": "home",
    "plans.html": "plans",
    "connect.html": "plans",
    "plan.html": "plans",
    "versions.html": "plans",
    "plan_runs.html": "plans",
    "plan_settings.html": "plans",
    "commit.html": "plans",
    "version.html": "plans",
    "new_run.html": "plans",
    "run.html": "plans",
    "runs.html": "runs",
    "data.html": "data",
    "activity.html": "activity",
    "how.html": "how",
    "settings.html": "settings",
}
BARE = ("login.html", "help.html")  # they have no shell

_environment: Environment | None = None


def _env() -> Environment:
    """One environment for the server. Jinja reads a template again when its file changes."""
    global _environment
    if _environment is None:
        _environment = environment()
    return _environment


def page(
    request: Request,
    template: str,
    page: object,
    *,
    status: int = 200,
    message: Message | None = None,
) -> Response:
    """One page of the product, drawn for the person who asks. Without a session, and for a
    page that needs none, there is no shell."""
    from server.product import access  # it imports nothing of this module
    from server.product.pages import shell as frame

    product, theme = access.product_of(request), theme_of(request.cookies)
    person = None if template in BARE or product.locked else access.who(request)
    shell = None
    if person is not None:
        shell = frame.shell(product.context(), person, SCREENS.get(template, ""), theme)
        shell = replace(shell, assets=asset_version())
    html = draw(_env(), template, shell, page, message, theme)
    return HTMLResponse(html, status, dict(HEADERS))
