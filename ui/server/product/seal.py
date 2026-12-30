"""What is left of the seal: no picture of a version is drawn any more. A version is named by
its number and, where identity matters, the first characters of its digest in mono
(``ui.version`` and ``ui.seal`` of ``templates/_ui.html``).

Three small things other modules use stay here under their names: the bare digest, who has
signed, and the 256 bits of a digest as squares, which the signing dialog shows so that two
people can compare their screens."""

from __future__ import annotations

import re
from collections.abc import Collection
from functools import lru_cache
from typing import Literal

Signed = Literal["none", "lab", "auditor", "both"]


def bare(digest: str) -> str:
    """The 64 characters of a digest, or ValueError."""
    text = digest.lower().removeprefix("sha256:")
    if not re.fullmatch(r"[0-9a-f]{64}", text):
        raise ValueError("a digest has 64 hex characters")
    return text


@lru_cache(maxsize=512)
def bits(digest: str) -> str:
    """The 256 bits of a digest as squares: one column a byte, its highest bit on top. The
    squares that are 1 have the class ``b1``, the others ``b0``."""
    found = bytes.fromhex(bare(digest))
    paths = ["", ""]
    for x, byte in enumerate(found):
        for y in range(8):
            paths[byte >> (7 - y) & 1] += f"M{x * 4} {y * 4}h3v3h-3z"
    return (
        '<svg class="bits" viewBox="0 0 127 31" width="381" height="93" aria-hidden="true"'
        f' focusable="false"><path class="b0" d="{paths[0]}"/><path class="b1" d="{paths[1]}"/>'
        "</svg>"
    )


def signed(parties: Collection[str]) -> Signed:
    """Which of the two organisations have signed."""
    lab, auditor = "lab" in parties, "auditor" in parties
    return "both" if lab and auditor else "lab" if lab else "auditor" if auditor else "none"
