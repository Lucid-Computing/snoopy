"""The sprite of the product, from Tabler Icons (MIT, assets/product/icons-LICENSE): writes
assets/product/icons.svg and the same symbols in server/product/templates/_ui.html, between
the marks icons:start and icons:end. From ui/:

    python3 tools/product/icons.py [<folder of Tabler's outline svgs>]

Without a folder it reads tools/product/icons/, where the drawings it used are kept. With one,
it copies the drawings it uses there."""

import re
import shutil
import sys
from pathlib import Path

UI = Path(__file__).resolve().parents[2]
KEPT = Path(__file__).resolve().parent / "icons"
NAMES = {  # the name a template uses: the Tabler drawing
    "home": "home", "plans": "file-text", "runs": "player-play", "data": "database",
    "activity": "activity", "how": "book-2", "settings": "settings",
    "chevron-right": "chevron-right", "chevron-down": "chevron-down",
    "chevron-left": "chevron-left", "chevron-up": "chevron-up", "chevrons": "selector",
    "arrow-right": "arrow-right", "arrow-left": "arrow-left", "arrow-up-right": "arrow-up-right",
    "external": "external-link", "check": "check", "check-disc": "circle-check", "x": "x",
    "x-disc": "circle-x", "plus": "plus", "minus": "minus", "dot": "circle-dot",
    "ring": "circle", "pending": "clock", "loader": "loader-2", "clock": "clock",
    "timer": "stopwatch", "info": "info-circle", "alert": "alert-triangle", "flag": "flag",
    "box": "server", "box-solid": "server", "box-sim": "server",
    "hatch": "flask", "leaves": "arrow-bar-right", "enters": "arrow-bar-to-right",
    "lock": "lock", "shield": "shield", "sign": "signature", "key": "key", "eye": "eye",
    "review": "eye-check", "comment": "message", "comment-plus": "message-plus",
    "changes": "git-compare", "request": "message-2-exclamation", "commit": "git-commit",
    "branch": "git-branch", "pull": "git-pull-request", "tag": "tag", "repo": "git-branch",
    "file": "file-text", "file-code": "file-code", "folder": "folder", "code": "code",
    "braces": "braces", "filter": "filter", "model": "cpu", "count": "sum",
    "combine": "arrow-merge", "report": "report-analytics", "hash": "hash",
    "calendar": "calendar", "chart": "chart-bar", "table": "table", "list": "list",
    "history": "history", "play": "player-play", "refresh": "refresh", "undo": "arrow-back-up",
    "trash": "trash", "link": "link", "search": "search", "download": "download",
    "upload": "upload", "print": "printer", "copy": "copy", "org": "building", "user": "user",
    "sun": "sun", "moon": "moon", "panel": "layout-sidebar-right", "more": "dots",
    "help": "help-circle", "menu": "menu-2", "signout": "logout-2",
}  # fmt: skip
SHAPE = re.compile(r"<(path|circle|line|rect|polyline)([^>]*)/>")


def drawing(file: Path) -> str:
    shapes = SHAPE.findall(file.read_text())
    return "".join(f"<{t}{a.rstrip()}/>" for t, a in shapes if 'stroke="none"' not in a)


def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else KEPT
    KEPT.mkdir(parents=True, exist_ok=True)
    symbols = []
    for name, tabler in NAMES.items():
        file = source / f"{tabler}.svg"
        if source != KEPT:
            shutil.copy(file, KEPT / file.name)
        shape = drawing(file)
        symbols.append(f'<symbol id="i-{name}" viewBox="0 0 24 24">{shape}</symbol>')
    text = "\n".join(symbols)
    sprite = f'<svg xmlns="http://www.w3.org/2000/svg">\n{text}\n</svg>\n'
    (UI / "assets/product/icons.svg").write_text(sprite)
    sheet = UI / "server/product/templates/_ui.html"
    marks = r"(\{# icons:start #\}\n).*?(\{# icons:end #\})"
    page = re.sub(marks, lambda m: m[1] + text + "\n" + m[2], sheet.read_text(), flags=re.S)
    sheet.write_text(page)
    print(len(symbols), "icons")


main()
