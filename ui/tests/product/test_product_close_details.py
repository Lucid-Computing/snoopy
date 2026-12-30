"""Small facts of the last look: a chart's drawing names its own gradient, so that no style file
points into a page, and the version picker says what it is set to."""

from __future__ import annotations

import re
from pathlib import Path

from server.product import drawing

HTML = {"accept": "text/html"}
SHEETS = Path(__file__).parents[2] / "assets" / "product"
TEMPLATES = Path(__file__).parents[2] / "server" / "product" / "templates"


def test_a_chart_names_its_gradient_and_every_page_has_it():
    svg, most = drawing.bars([3, 0, None, 12], "Sessions a day", "s")
    assert most == 12
    assert re.match(r'<svg class="daybars daybars-s" fill="url\(#bar-ink\)"', str(svg))
    assert 'id="bar-ink"' in (TEMPLATES / "base.html").read_text()
    for sheet in SHEETS.rglob("*.css"):
        assert "#bar-ink)" not in sheet.read_text(), sheet.name


def test_the_version_picker_says_what_it_is_set_to(journey):
    j = journey.connect().agree()
    page = j.lab.get(f"/plans/{j.id}", headers=HTML).text
    label = re.search(r'<summary aria-label="(Version shown in the Plan tab[^"]*)"', page)
    assert label and re.fullmatch(r"Version shown in the Plan tab: Version 1\b.*", label.group(1))
