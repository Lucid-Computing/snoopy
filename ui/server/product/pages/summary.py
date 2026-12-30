"""The head of the Changes tab: what a version changes, in plain words, one line each. The lines
of code behind each one are in the diffs under it."""

from __future__ import annotations

from server.display import plural
from server.product import meaning, views, words_version
from server.product.pages.claims import Reader
from server.product.pages.reading import Base, Reading

COMPARED = "Compared with"  # the picker beside it names the version


def tab(at: Reading, base: Base) -> views.SummaryTab:
    side = at.side
    assert side is not None  # version() draws Discussion without one
    read = Reader(at.evidence(base))
    values, values_same = read.values()
    claims, claims_same = read.claims()
    new, removed, changed = read.counts()
    now, count = read.change.now, len(read.change.now.values)
    compared = base.side is not None
    lead = words_version.lead(at.n, count, new, removed, changed, not compared, read.things())
    never = meaning.never_leaves(now)
    if compared and not (new or removed or changed) and not now.notes:
        never = ""  # nothing about what leaves is new
    bits = words_version.bits(now.bits)
    return views.SummaryTab(
        lead=f"{lead} {never}".strip(),
        compared=COMPARED if compared else base.sentence,
        bases=at.choices(base, at.href),
        bits=f"{bits} {words_version.bits_rest(now.bits, read.change.bits_was)}",
        bits_help=views.HelpLink("Bits", "words", "bits"),
        first=not compared,
        values=values,
        claims=claims,
        unchanged=_unchanged(len(values_same), len(claims_same)) if compared else "",
    )


def _unchanged(values: int, claims: int) -> str:
    """Unchanged: 3 values, 5 other facts."""
    parts = [plural(values, "value")] if values else []
    if claims:
        parts.append(plural(claims, "other fact" if values else "fact"))
    return f"Unchanged: {', '.join(parts)}." if parts else ""
