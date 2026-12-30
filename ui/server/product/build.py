"""From the files of a commit to plan.json, and the box's own check of it. Plan Python
is parsed, never executed."""

from __future__ import annotations

import ast
import json
import os
import re
import signal
import subprocess
import sys
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from aiab.audit.protocol import AuditError, canonical
from aiab.baked.bundle import PLAN_FILE, Bundle, check_bundle, file_digest

from server.config import UI_ROOT
from server.product import yamlread
from server.product.gitrepo import (
    HIDDEN,
    REGULAR,
    SUBMODULE,
    SYMLINK,
    Entry,
    GitError,
    clean_environment,
    clean_text,
    is_part,
)
from server.product.models import Reason
from server.product.yamlread import BadYaml, Place

SOURCE = "plan.yaml"
SAMPLE_FILE = "demo/results.json"
KB = 1024
MAX_FILE_BYTES = 64 * KB
MAX_FILES = 32
MAX_FILES_BYTES = 512 * KB  # the named files together
MAX_LINES = 2000
MAX_PLAN_BYTES = 1024 * KB
MAX_PATH = 200
MAX_REASONS = 20
MAX_MESSAGE = 300
MAX_EXCERPT_LINE = 1000
AROUND = 8  # lines before and after the one a reason names
CHILD = (sys.executable, "-m", "server.product.buildproc")
CHILD_SECONDS = 20.0

MORE = "More follow."
UNFINISHED = "Snoopy could not finish reading this commit."
TOO_COMPLEX = "This step is too complex to read."
UNEXPECTED = "The box's check stopped with an unexpected error."
FULL_DATES = "Write dates as full UTC times, such as 2026-12-01T00:00:00Z."
WINDOW_ORDER = "The window must start before it ends."


class Tree(Protocol):
    """A tree may also have ``where``, such as "in the repository at 1c7d2e9": the end of the
    sentence about a file that is not there."""

    def entry(self, path: str) -> Entry | None: ...

    def read(self, path: str) -> bytes: ...


@dataclass(frozen=True)
class Built:
    raw: bytes
    digest: str
    plan_id: str
    title: str
    files: dict[str, str]  # plan.yaml first, then in the plan's order
    steps: dict[str, str]  # step id to file
    places: dict[str, tuple[str, int]]  # "nodes/2/config/threshold" to file and line
    step_count: int
    sample: bytes | None  # demo/results.json, None also when demo.read_sample refuses it


@dataclass(frozen=True)
class Failed:
    stage: Literal["build", "box", "error"]
    reasons: tuple[Reason, ...]  # excerpt: up to 8 lines before and after
    size: int = 0  # of the plan.json that was built, when the box refused it
    step_files: int = 0


# ---------------------------------------------------------------- the build


class _Refusal(Exception):
    """One reason why plan.json cannot be built."""

    def __init__(self, file: str, line: int | None, message: str, path: Place = ()) -> None:
        super().__init__(message)
        self.file, self.line, self.message, self.path = file, line, message, path


@dataclass
class _Source:
    """What was read so far."""

    tree: Tree
    files: dict[str, str] = field(default_factory=dict)
    places: dict[Place, int] = field(default_factory=dict)
    named: dict[Place, str] = field(default_factory=dict)  # where a $file stood: its path
    named_bytes: int = 0

    def line(self, place: Place) -> int | None:
        """The line of a value of plan.yaml, or of the closest one that holds it."""
        while place not in self.places:
            if not place:
                return None
            place = place[:-1]
        return self.places[place]


def build(tree: Tree, trust: dict, keep_id: str | None = None) -> Built | Failed:
    """Pure. ``keep_id`` is the id the plan must keep, None for a new connection. A GitError
    of the tree passes through: then nothing is known about the plan."""
    source = _Source(tree)
    try:
        document = _document(source)
        raw = _plan_json(document)
        _same_id(document, keep_id, source)
    except _Refusal as refusal:
        path = _dotted(refusal.path) if refusal.path else None
        reason = _reason(source, refusal.file, refusal.line, path, refusal.message, None)
        return Failed("build", (reason,))
    bundle, issues, code = box_check(raw, trust)
    if bundle is None:
        return Failed(
            # Then nothing is wrong with the plan: the commit is built again later.
            "error" if code == "invalid_trust_roots" else "box",
            _box_reasons(source, document, issues, code),
            size=len(raw),
            step_files=len(source.files) - 1,
        )
    nodes = bundle.plan["nodes"]
    return Built(
        raw=raw,
        digest=bundle.digest,
        plan_id=bundle.plan["plan_id"],
        title=bundle.plan["title"],
        files=source.files,
        steps={
            node["id"]: source.named["nodes", i, "config", "code"]
            for i, node in enumerate(nodes)
            if node["type"] == "run_python" and ("nodes", i, "config", "code") in source.named
        },
        places={
            "/".join(map(str, place)): (SOURCE, line)
            for place, line in source.places.items()
            if place
        },
        step_count=len(nodes),
        sample=_sample(tree),
    )


def _document(source: _Source) -> Any:
    """plan.yaml with each $file replaced by the text of its file."""
    tree = source.tree
    if tree.entry(SOURCE) is None:
        raise _Refusal(SOURCE, None, f"plan.yaml is not {_where(tree)}.")
    text = _read(tree, SOURCE, "plan.yaml is", yamlread.MAX_BYTES, None)
    source.files[SOURCE] = text
    _check_text(SOURCE, text)
    try:
        value, source.places = yamlread.read(text)
    except BadYaml as error:
        raise _Refusal(SOURCE, error.line, error.message) from None
    return _with_files(value, (), source)


def _with_files(value: Any, place: Place, source: _Source) -> Any:
    """A file's own text is never searched for a $file."""
    if isinstance(value, dict):
        for key in value:
            _check_value(key, (*place, key), source)
        if "$file" in value:
            return _named_file(value, place, source)
        return {key: _with_files(item, (*place, key), source) for key, item in value.items()}
    if isinstance(value, list):
        return [_with_files(item, (*place, i), source) for i, item in enumerate(value)]
    if isinstance(value, str):
        _check_value(value, place, source)
    return value


def _named_file(value: dict, place: Place, source: _Source) -> str:
    line, path, tree = source.places[place], value["$file"], source.tree

    def refuse(message: str) -> _Refusal:
        return _Refusal(SOURCE, line, message)

    if len(value) > 1:
        raise refuse("$file stands alone: no other key beside it")
    if not isinstance(path, str):
        raise refuse("$file takes the path of a file, as text")
    names = f"plan.yaml names {path[:MAX_PATH]}"
    if len(path) > MAX_PATH or not all(map(is_part, path.split("/"))):
        raise refuse(
            f"{names}, which is not a path inside the plan folder. Letters, digits, dots,"
            " dashes and underscores can be used."
        )
    source.named[place] = path
    if path in source.files:
        return source.files[path]
    other = next((p for p in source.files if p.casefold() == path.casefold()), None)
    if other:
        raise refuse(f"plan.yaml names {other} and {path}: on some computers they are one file.")
    if len(source.files) > MAX_FILES:  # plan.yaml is one of them
        raise refuse(f"plan.yaml names more than {MAX_FILES} files.")
    text = _read(tree, path, f"{names}, which is", MAX_FILE_BYTES, line)
    source.named_bytes += len(text.encode())
    if source.named_bytes > MAX_FILES_BYTES:
        raise refuse(f"The files plan.yaml names hold more than {MAX_FILES_BYTES // KB} KB.")
    source.files[path] = text
    _check_text(path, text)
    return text


def _where(tree: Tree) -> str:
    return getattr(tree, "where", "in the repository")


def _read(tree: Tree, path: str, subject: str, limit: int, line: int | None) -> str:
    """The text of a regular file. ``subject`` begins the sentence that refuses it, and
    ``line`` is the line of plan.yaml that asks for it."""
    entry = tree.entry(path)
    why = None
    if entry is None:
        why = f"not {_where(tree)}."
    elif entry.mode == SYMLINK:
        why = "a symbolic link. Snoopy reads files only."
    elif entry.mode == SUBMODULE:
        why = "a submodule. Snoopy reads files only."
    elif entry.mode not in REGULAR:
        why = "not a file."
    elif entry.size > limit:
        why = f"larger than {limit // KB} KB."
    if why:
        raise _Refusal(SOURCE, line, f"{subject} {why}")
    raw = tree.read(path)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as error:
        at = raw.count(b"\n", 0, error.start) + 1
        raise _Refusal(path, at, f"{path} is not UTF-8 text.") from None


def _character(char: str) -> str:
    name = unicodedata.name(char, "a control character")
    return f"U+{ord(char):04X} ({name}) is not allowed: a reader would not see it."


def _check_text(path: str, text: str) -> None:
    """A file may hold no character that shows a reader something else than what a program
    reads: Python takes a lone carriage return for a new line."""
    if found := HIDDEN.search(text):
        at = text.count("\n", 0, found.start()) + 1
        windows = text.startswith("\r\n", found.start())
        message = f"Use line feeds (LF) in {path}." if windows else _character(found[0])
        raise _Refusal(path, at, message)
    lines = text.count("\n") + (not text.endswith("\n"))
    if lines > MAX_LINES:
        raise _Refusal(path, None, f"{path} has more than {MAX_LINES:,} lines.")


def _check_value(text: str, place: Place, source: _Source) -> None:
    """The same for a value: quoted text in YAML can write any character as an escape."""
    if found := HIDDEN.search(text):
        raise _Refusal(SOURCE, source.line(place), _character(found[0]))


def _plan_json(document: Any) -> bytes:
    try:
        raw = canonical(document) + b"\n"
    except (AuditError, RecursionError):
        raise _Refusal(SOURCE, None, "A value here cannot be written as JSON.") from None
    if len(raw) > MAX_PLAN_BYTES:
        raise _Refusal(SOURCE, None, "plan.json would be larger than 1 MB.")
    return raw


def _same_id(document: Any, keep_id: str | None, source: _Source) -> None:
    given = document.get("plan_id") if isinstance(document, dict) else None
    if keep_id is not None and isinstance(given, str) and given != keep_id:
        raise _Refusal(
            SOURCE,
            source.line(("plan_id",)),
            f"plan_id changed from {keep_id} to {given[:128]}. A plan keeps its id."
            " Connect the other plan as its own folder.",
        )


def _sample(tree: Tree) -> bytes | None:
    """The values the author wrote in advance for a simulated run. No part of the plan."""
    from server.product.demo import read_sample

    entry = tree.entry(SAMPLE_FILE)
    if entry is None or entry.mode not in REGULAR or entry.size > MAX_FILE_BYTES:
        return None
    raw = tree.read(SAMPLE_FILE)
    try:
        raw.decode("utf-8")  # JSON in another encoding could be read, and not stored as text
    except UnicodeDecodeError:
        return None
    return raw if read_sample(raw) is not None else None


# ---------------------------------------------------------------- the box's check


def box_check(raw: bytes, trust: dict) -> tuple[Bundle | None, list[dict], str | None]:
    """The box's loader on these bytes: the bundle, or its issues and its error code.

    An issue has ``message``, ``node`` and ``path``. The loader's code raises more than its
    own error on a hostile plan (a bad date, a chain of a thousand signs); then the issue is
    written here and the code is None."""
    try:
        bundle = check_bundle({PLAN_FILE: raw}, trust)
        # The loader takes two dates without a time zone, and no run over them can start:
        # the box cannot compare them with a record's time.
        loose = [path for path, text in _dates(raw) if text and not _is_full(text)]
        if loose:
            return None, [_issue(FULL_DATES, loose[0])], None
        return bundle, [], None
    except AuditError as error:
        issues = list(getattr(error, "issues", []))
        if error.code == "invalid_scope":
            issues = [_issue(WINDOW_ORDER, path) for path, _ in _dates(raw)[:1]]
        return None, issues, error.code
    except (RecursionError, MemoryError):
        path = _complex_step(raw)
        return None, [_issue(TOO_COMPLEX if path else UNEXPECTED, path)], None
    except (ValueError, TypeError, KeyError):
        dates = _dates(raw)
        if not dates:
            return None, [_issue(UNEXPECTED, [])], None
        path = next((path for path, text in dates if not _is_full(text)), dates[0][0])
        return None, [_issue(FULL_DATES, path)], None


def _issue(message: str, path: list | None) -> dict:
    return {"message": message, "node": None, "path": path or []}


def _steps(raw: bytes, kind: str) -> Iterator[tuple[int, dict]]:
    """The steps of this type in bytes whose shape nobody has accepted yet."""
    try:
        nodes = json.loads(raw)["nodes"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return
    for i, node in enumerate(nodes if isinstance(nodes, list) else []):
        if isinstance(node, dict) and node.get("type") == kind:
            if isinstance(node.get("config"), dict):
                yield i, node["config"]


def _dates(raw: bytes) -> list[tuple[list, Any]]:
    """The dates of the plan's scope, each with its path."""
    found = []
    for i, config in _steps(raw, "input_logs"):
        scope = config.get("input_scope")
        for key in ("window_start", "window_end"):
            if isinstance(scope, dict) and key in scope:
                found.append((["nodes", i, "config", "input_scope", key], scope[key]))
    return found


def _is_full(text: Any) -> bool:
    try:
        return datetime.fromisoformat(text).tzinfo is not None
    except (ValueError, TypeError):
        return False


def _complex_step(raw: bytes) -> list | None:
    for i, config in _steps(raw, "run_python"):
        try:
            ast.parse(config.get("code"))
        except (RecursionError, MemoryError):
            return ["nodes", i, "config", "code"]
        except (SyntaxError, ValueError, TypeError):
            continue
    return None


# ---------------------------------------------------------------- reasons with file and line

_AT_LINE = re.compile(r"line (\d+): (.*)", re.DOTALL)
_MISSING = re.compile(r"'([^']{1,80})' is a required property")
_BLOCK = re.compile(r"\|[0-9+-]*\s*(#.*)?$")  # the end of a line that opens a | block


def _dotted(path: Place | list) -> str:
    """``nodes[2].config.threshold``, as the box writes it in its messages."""
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else ("." if out else "") + str(part)
    return out


def _reason(
    source: _Source,
    file: str,
    line: int | None,
    path: str | None,
    message: str,
    code: str | None,
) -> Reason:
    first, excerpt = 1, ()
    if line is not None and file in source.files:
        lines = source.files[file].split("\n")
        first = max(1, line - AROUND)
        excerpt = tuple(
            clean_text(text[:MAX_EXCERPT_LINE], lines=True)
            for text in lines[first - 1 : line + AROUND]
        )
        if first - 1 + len(excerpt) == len(lines) and excerpt and not excerpt[-1]:
            excerpt = excerpt[:-1]  # what follows the last line feed is no line
    return Reason(
        file=file,
        line=line,
        path=clean_text(path)[:MAX_MESSAGE] if path else None,
        message=_cut(clean_text(message)),
        code=code,
        excerpt_from=first,
        excerpt=excerpt,
    )


def _cut(message: str) -> str:
    return message if len(message) <= MAX_MESSAGE else message[: MAX_MESSAGE - 3] + "..."


def _box_reasons(
    source: _Source, document: Any, issues: list[dict], code: str | None
) -> tuple[Reason, ...]:
    if not issues:
        return (_reason(source, SOURCE, None, None, f"The box's check says {code}.", code),)
    found = [_box_reason(source, document, issue, code) for issue in issues[:MAX_REASONS]]
    if len(issues) > MAX_REASONS:
        found.append(_reason(source, SOURCE, None, None, MORE, None))
    return tuple(found)


def _box_reason(source: _Source, document: Any, issue: dict, code: str | None) -> Reason:
    """One issue of the box, at the file and line it is about."""
    path, node = tuple(issue["path"]), issue.get("node")
    message = _without_path(issue["message"], path, node)
    if len(path) == 4 and path[0] == "nodes" and path[2:] == ("config", "code"):
        text = document["nodes"][path[1]]["config"]["code"]
        if isinstance(text, str):
            line, message = _code_line(text, message)
            if path in source.named:
                return _reason(source, source.named[path], line, None, message, code)
            # Code inside plan.yaml: a | block begins on the line after its sign.
            start = source.line(path)
            opens = source.files[SOURCE].split("\n")[start - 1]
            if line is not None and _BLOCK.search(opens):
                start += line
            return _reason(source, SOURCE, start, _dotted(path), message, code)
    if missing := _MISSING.fullmatch(message):
        path = (*path, missing[1])
    return _reason(source, SOURCE, source.line(path), _dotted(path) or None, message, code)


def _without_path(message: str, path: Place, node: str | None) -> str:
    """The message without the path or the step's name the box puts before it: a reason
    shows its place already."""
    head, colon, rest = message.partition(": ")
    dotted = (_dotted(path) or "plan") + ": "
    if message.startswith(dotted):
        return message[len(dotted) :]
    if colon and node and (head == node or head.startswith(node + ".")):
        return rest
    return message


def _code_line(code: str, message: str) -> tuple[int | None, str]:
    """The line a message about code is about, counted from the start of that code."""
    if at := _AT_LINE.fullmatch(message):
        return int(at[1]), at[2]
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        return error.lineno or None, message
    except (RecursionError, MemoryError):
        return None, TOO_COMPLEX
    except ValueError:
        return None, message
    if message.startswith("run("):  # its parameters are not the step's inputs
        found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run"]
        return found[-1].lineno if found else None, message
    return None, message


# ---------------------------------------------------------------- in a child process


def to_wire(result: Built | Failed) -> dict:
    """The result as the child process prints it. ``raw`` and ``sample`` are UTF-8 text."""
    if isinstance(result, Failed):
        return {"failed": {**vars(result), "reasons": [vars(r) for r in result.reasons]}}
    sample = result.sample.decode() if result.sample is not None else None
    return {"built": {**vars(result), "raw": result.raw.decode(), "sample": sample}}


def from_wire(value: dict) -> Built | Failed:
    if "failed" in value:
        given = value["failed"]
        reasons = tuple(Reason(**{**r, "excerpt": tuple(r["excerpt"])}) for r in given["reasons"])
        return Failed(**{**given, "reasons": reasons})
    given = value["built"]
    raw = given["raw"].encode()
    if file_digest({PLAN_FILE: raw}) != given["digest"]:
        raise ValueError("the child's digest is not that of its bytes")
    sample = given["sample"]
    return Built(
        **{
            **given,
            "raw": raw,
            "sample": sample.encode() if sample is not None else None,
            "places": {key: (file, line) for key, (file, line) in given["places"].items()},
        }
    )


def build_commit(
    repo: Path, sha: str, folder: str, trust: dict, keep_id: str | None
) -> Built | Failed:
    """``build`` on a GitTree, in a child process with limits (buildproc.py): a commit that
    crashes Python's parser, or keeps it busy, costs that child and nothing else. GitError
    when the commit cannot be read or is too large."""
    asked = {"repo": str(repo), "sha": sha, "folder": folder, "trust": trust, "keep_id": keep_id}
    said = _in_child(json.dumps(asked).encode(), repo / "home")
    try:
        answer = json.loads(said)
        if "git" in answer:
            raise GitError(answer["git"]["code"], answer["git"]["info"])
        return from_wire(answer)
    except (ValueError, KeyError, TypeError):
        return Failed("error", (Reason(SOURCE, None, None, UNFINISHED, None, 1, ()),))


def _in_child(asked: bytes, home: Path) -> bytes:
    """What the child printed, or nothing when it did not end well. It gets no secret: its
    environment is the one of git's children, without a token."""
    child = subprocess.Popen(
        CHILD,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=clean_environment(home) | {"PYTHONDONTWRITEBYTECODE": "1"},
        cwd=UI_ROOT,
        start_new_session=True,
    )
    try:
        out, _ = child.communicate(asked, timeout=CHILD_SECONDS)
        return out if child.returncode == 0 else b""
    except subprocess.TimeoutExpired:
        return b""
    finally:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                child.kill()
            child.communicate()
