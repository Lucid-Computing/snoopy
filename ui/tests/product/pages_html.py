"""A page as the tests read it: its elements and their attributes, from the standard parser.
Text inside a quoted attribute value stays a value, so a hostile text is never mistaken for an
attribute or an element, and a real one is never missed."""

from __future__ import annotations

import re
from html.parser import HTMLParser

VOID = {
    "area", "base", "br", "circle", "col", "embed", "hr", "img", "input", "line", "link", "meta",
    "path", "rect", "source", "track", "use", "wbr",
}  # fmt: skip


class Node:
    def __init__(self, tag: str, attrs: dict[str, str | None], parent: Node | None) -> None:
        self.tag, self.attrs, self.parent = tag, attrs, parent
        self.children: list[Node | str] = []

    @property
    def classes(self) -> list[str]:
        return (self.attrs.get("class") or "").split()

    @property
    def text(self) -> str:
        """The text as a reader gets it: two things are apart only where the page has a space."""
        parts = [c if isinstance(c, str) else c.raw for c in self.children]
        return re.sub(r"\s+", " ", "".join(parts)).strip()

    @property
    def raw(self) -> str:
        return "".join(c if isinstance(c, str) else c.raw for c in self.children)

    def walk(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.walk()

    def all(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> list[Node]:
        return [
            node
            for node in self.walk()
            if (tag is None or node.tag == tag)
            and (cls is None or cls in node.classes)
            and all(node.attrs.get(k.replace("_", "-")) == v for k, v in attrs.items())
        ]

    def one(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> Node:
        found = self.all(tag, cls, **attrs)
        assert len(found) == 1, (tag, cls, attrs, len(found))
        return found[0]

    def has(self, name: str) -> list[Node]:
        return [node for node in self.walk() if name in node.attrs]

    def inside(self, tag: str) -> bool:
        at = self.parent
        while at is not None:
            if at.tag == tag:
                return True
            at = at.parent
        return False


class Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {}, None)
        self.at = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, dict(attrs), self.at)
        self.at.children.append(node)
        if tag not in VOID:
            self.at = node

    def handle_startendtag(self, tag, attrs):
        self.at.children.append(Node(tag, dict(attrs), self.at))

    def handle_endtag(self, tag):
        at = self.at
        while at is not None and at.tag != tag:
            at = at.parent
        if at is not None and at.parent is not None:
            self.at = at.parent

    def handle_data(self, data):
        self.at.children.append(data)


def parse(html: str) -> Node:
    reader = Reader()
    reader.feed(html)
    return reader.root


def rules(page: Node, fragment: bool = False) -> list[str]:
    """What breaks the content policy or the structure of a page: nothing, on a good one.
    ``fragment``: a part without a page around it, such as a help topic."""
    wrong = []
    if len(page.all("h1")) != (0 if fragment else 1):
        wrong.append("an h1 in a part of a page" if fragment else "not exactly one h1")
    # One thing on a page is lit. A dialog stands over the page and has its own.
    beams = [node for node in page.all(cls="beam") if not node.inside("template")]
    if len([node for node in beams if not node.inside("dialog")]) > 1:
        wrong.append("more than one beam")
    for dialog in page.all("dialog"):
        if len(dialog.all(cls="beam")) > 1:
            wrong.append(f"more than one beam in the dialog {dialog.attrs.get('id')}")
    for node in page.walk():
        wrong += [f"<{node.tag}> has {a}" for a in node.attrs if a == "style" or a[:2] == "on"]
        if node.tag == "script" and not node.attrs.get("src"):
            wrong.append("a script without src")
        if node.tag == "style":
            wrong.append("a style element")
    ids = [node.attrs["id"] for node in page.has("id")]
    wrong += [f"the id {i} twice" for i in sorted({i for i in ids if ids.count(i) > 1})]
    for label in page.all("label"):
        if "for" in label.attrs and label.attrs["for"] not in ids:
            wrong.append(f"a label for {label.attrs['for']}, which is not there")
    return wrong
