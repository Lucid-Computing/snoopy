"""One realistic instance of every page of the product, in every state and for both roles.

The gallery draws them, the screen tests read them, and the contract test checks that each is
what its template will really receive. Everything here is invented. The digests, the code and
the diffs are those of ``fixtures/example``, so a seal is the seal of real bytes.

A file for each group of screens: ``kit`` (the shared parts), ``f1`` to ``f4`` (the screens).
``common`` holds what they share. A file adds a sample with ``add`` at the top level of its file::

    add("run-failed-l", "run.html", LAB_RUNS, RUN_FAILED, "Lab. The box refused the data.")

``SNOOPY_SAMPLES=f3`` in the environment loads that file alone: the gallery's ``--only``."""

from __future__ import annotations

import os
from importlib import import_module
from importlib.util import find_spec

from server.product import views

PARTS = ("kit", "f1", "f2", "f3", "f4")

# name: (template, shell or None for a page without one, page)
SAMPLES: dict[str, tuple[str, views.Shell | None, object]] = {}
STATES: dict[str, str] = {}  # what the sample shows, in one sentence
MESSAGES: dict[str, views.Message] = {}  # the answer of the last action, on the pages with one
PART: dict[str, str] = {}  # the file a sample comes from


def add(
    name: str,
    template: str,
    shell: views.Shell | None,
    page: object,
    state: str,
    message: views.Message | None = None,
) -> None:
    """``name`` is unique, in lower case with dashes. It ends with -l for the lab, -a for the
    auditor, and -hostile for the one that holds markup."""
    if name in SAMPLES:
        raise ValueError(f"two samples are called {name}")
    SAMPLES[name] = (template, shell, page)
    STATES[name] = state
    if message is not None:
        MESSAGES[name] = message


def _load() -> None:
    wanted = os.environ.get("SNOOPY_SAMPLES", "").split(",")
    for part in PARTS:
        if wanted != [""] and part not in wanted:
            continue
        if find_spec(f"samples.{part}") is None:
            continue
        before = set(SAMPLES)
        import_module(f"samples.{part}")
        PART.update({name: part for name in SAMPLES if name not in before})


_load()

from samples.common import HOSTILE, PLAN, SOURCE  # noqa: E402,F401  (what the tests read)
