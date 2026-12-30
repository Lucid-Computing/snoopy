"""What the tests of the words share: the texts and the codes of a module, read from its source,
and the words the product does not use."""

from __future__ import annotations

import ast
import re

from server.config import UI_ROOT

NAMES = {"lab": "Northwind Labs", "auditor": "Halden Assurance"}
PRODUCT = UI_ROOT / "server" / "product"

CLAIMS = (  # AGENTS.md, hard rule 5, and words that sell or reassure
    "provably", "unhackable", "trustless", "guaranteed", "tamper-proof", "seamless", "powerful",
    "simply", "easily", "all clear",
)  # fmt: skip


RETIRED = (  # words the product does not use
    "candidate",
    "preflight",
    "abstention",
    "pull request",
    "attestation bundle",
    "go-ahead",
    "greenlight",
)


def codes(files: str, call: str = "Refused") -> set[str]:
    """The codes these modules raise, read from their source."""
    found = set()
    for name in files.split():
        for node in ast.walk(ast.parse((PRODUCT / f"{name}.py").read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == call
                and node.args
                and isinstance(node.args[0], ast.Constant)
            ):
                found.add(node.args[0].value)
    return found


def literals(name: str) -> list[str]:
    """Every text of a module, without its docstrings and comments."""
    tree = ast.parse((PRODUCT / name).read_text(encoding="utf-8"))
    skipped = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Module | ast.FunctionDef | ast.ClassDef)
        and node.body
        and isinstance(node.body[0], ast.Expr)
    }
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skipped
    ]


def wrong(text: str) -> list[str]:
    """What this text must not hold."""
    found = re.findall("[\u2013\u2014\u2026]", text)
    return found + [
        w for w in (*CLAIMS, *RETIRED) if re.search(rf"\b{re.escape(w)}\b", text.lower())
    ]
