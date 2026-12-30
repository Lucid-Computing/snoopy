"""How it works, and one topic of it for the side panel. The texts are in help_text.py."""

from __future__ import annotations

from dataclasses import replace

from server.product import help_text, views, words_run
from server.product.config import test_keys
from server.product.models import Person
from server.product.pages import context, shell
from server.product.pages.context import Context


def _topics(ctx: Context) -> tuple[views.HelpTopic, ...]:
    return help_text.topics(
        ctx.config.names,
        words_run.STAGES,
        simulated=ctx.config.run_mode == "demo",
        test_keys=test_keys(ctx.settings, ctx.trust),
        synthetic=ctx.config.synthetic_logs,
    )


def how(ctx: Context, person: Person) -> views.HowPage:
    return views.HowPage(
        frame=context.frame(["How it works"]),
        lead=help_text.LEAD,
        captions=help_text.CAPTIONS,
        topics=_topics(ctx),
        old_ids=help_text.OLD_IDS,
    )


def topic(ctx: Context, person: Person, key: str) -> views.HelpTopic | None:
    """``key``: a topic, or an entry of the topic "words". None: there is no such one."""
    if key == help_text.CHECK:
        return help_text.CHECK_SEAL
    topics = {one.key: one for one in _topics(ctx)}
    found = topics.get(key)
    if found is None:
        terms = topics["words"]
        return replace(terms, open=key) if any(t.key == key for t in terms.terms) else None
    if key == "box":  # it was opened from the line that says what the box is here
        return replace(found, lead=shell.box_line(ctx).text)
    return found
