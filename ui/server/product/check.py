"""``python -m server.product.check <folder>``: build a plan folder on its author's machine
and print the reasons, the plan digest and what leaves the box. No network, no login."""

from __future__ import annotations

import argparse
import os
import stat
import sys
import warnings
from collections.abc import Sequence
from pathlib import Path

from aiab.audit.protocol import AuditError, decode

from server.product.build import Built, Failed, box_check, build
from server.product.config import COMMITTED_TRUST, PLAIN_NAMES
from server.product.gitrepo import MAX_BLOB_BYTES, SUBMODULE, SYMLINK, Entry, GitError
from server.product.models import Reason, SourceFile, VersionRecord


class FolderTree:
    """A folder on disk as the Tree of build.py, with the refusals of a git tree."""

    where = "in the folder"

    def __init__(self, path: Path) -> None:
        self.path = path

    def entry(self, path: str) -> Entry | None:
        """None for what git would not list under this name: a folder, a file behind a link
        or in another repository, and a name that differs in case, which a Mac would open."""
        folder, parts = self.path, path.split("/")
        for i, name in enumerate(parts):
            try:
                if name not in os.listdir(folder):
                    return None
                found = os.lstat(folder / name)
            except OSError:
                return None
            folder, last = folder / name, i == len(parts) - 1
            if stat.S_ISLNK(found.st_mode):
                return Entry(SYMLINK, 0, "") if last else None
            if stat.S_ISDIR(found.st_mode):
                if (folder / ".git").exists():
                    return Entry(SUBMODULE, 0, "") if last else None
                if last:
                    return None
            elif stat.S_ISREG(found.st_mode) and last:
                mode = "100755" if found.st_mode & stat.S_IXUSR else "100644"
                return Entry(mode, found.st_size, "")
            else:
                return None
        return None

    def read(self, path: str) -> bytes:
        try:
            fd = os.open(self.path / path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as file:
                raw = file.read(MAX_BLOB_BYTES + 1)
        except OSError:
            raise GitError("failed") from None
        if len(raw) > MAX_BLOB_BYTES:
            raise GitError("too_large")
        return raw


def place(reason: Reason) -> str:
    """``plan.yaml, line 31, nodes[2].config.threshold``"""
    line = f"line {reason.line}" if reason.line else None
    return ", ".join(part for part in (reason.file, line, reason.path) if part)


def _refused(failed: Failed) -> None:
    if failed.stage == "build":
        print("Snoopy could not build plan.json.")
    elif failed.stage == "box":
        print("The box would refuse this plan.")
    for reason in failed.reasons:
        print(f"\n{place(reason)}\n  {reason.message}")
        for i, text in enumerate(reason.excerpt, reason.excerpt_from):
            print(f"  {'>' if i == reason.line else ' '} {i:4}  {text}")
    if failed.stage == "box":
        print(
            "\nThe box checks a plan in stages and stops at the first stage that fails."
            " Other problems may show once these are fixed."
        )


def _accepted(built: Built, trust: dict) -> None:
    from server.product.meaning import Side, leaves

    print(f"{built.plan_id}: {built.title}")
    print(f"plan.json   {len(built.raw):,} bytes, from {', '.join(built.files)}")
    print(f"Plan digest {built.digest}")
    bundle, _, _ = box_check(built.raw, trust)
    assert bundle is not None  # the build has just asked
    version = VersionRecord(
        n=1,
        digest=built.digest,
        bytes=len(built.raw),
        commit="",
        built="",
        source="",
        files=tuple(SourceFile(p, len(t.splitlines())) for p, t in built.files.items()),
        steps=built.steps,
        places=built.places,
        sample=built.sample is not None,
    )
    found = leaves(Side(bundle.plan, bundle, version, built.files, dict(PLAIN_NAMES)))
    print(f"\nWhat leaves the box, at most {found.bits} bits a run:")
    for row in found.values:
        meaning = f"  {row.meaning}" if row.has_meaning else ""
        print(f"  {row.name} ({row.type}){meaning}")
    for note in found.notes:
        print(f"  {note}")


def main(argv: Sequence[str] | None = None) -> int:
    """0: the box would accept the plan. 1: a reason was printed. 2: nothing to check."""
    parser = argparse.ArgumentParser(prog="python -m server.product.check", description=__doc__)
    parser.add_argument("folder", type=Path, help="the folder that holds plan.yaml")
    parser.add_argument(
        "--trust",
        type=Path,
        default=COMMITTED_TRUST,
        help="the trust file whose models the plan may name (default: the committed one)",
    )
    args = parser.parse_args(argv)
    warnings.simplefilter("ignore", SyntaxWarning)  # a step's text, not this program's code
    if not args.folder.is_dir():
        print(f"{args.folder} is not a folder.", file=sys.stderr)
        return 2
    try:
        trust = decode(args.trust.read_bytes())
    except (OSError, AuditError):
        print(f"{args.trust} is not a trust file that can be read.", file=sys.stderr)
        return 2
    try:
        built = build(FolderTree(args.folder.resolve()), trust)
    except GitError:
        print("A file of the plan could not be read.", file=sys.stderr)
        return 2
    if isinstance(built, Failed):
        _refused(built)
        return 1
    _accepted(built, trust)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
