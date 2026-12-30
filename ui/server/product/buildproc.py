"""``python -m server.product.buildproc``: one build, in a process of its own. JSON on
stdin and stdout. It may import gitrepo.py, build.py and yamlread.py, and nothing of the web
application."""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

MEMORY_BYTES = 1024 * 1024 * 1024
CPU_SECONDS = 15


def limit() -> None:
    """On Linux, where the server runs: a bound on memory and on processor time. This process
    sets it for itself, since code between fork and exec is not safe in a server with
    threads. macOS refuses the first and is left to the parent's clock."""
    if not sys.platform.startswith("linux"):
        return
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def main() -> int:
    limit()
    warnings.simplefilter("ignore", SyntaxWarning)  # a step's text, not this server's code
    from server.product import gitrepo
    from server.product.build import build, to_wire
    from server.product.gitrepo import GitError, GitTree

    gitrepo.OWN_GROUP = False  # the server ends this process with its group, git included
    asked = json.load(sys.stdin)
    try:
        tree = GitTree(Path(asked["repo"]), asked["sha"], asked["folder"])
        answer = to_wire(build(tree, asked["trust"], asked["keep_id"]))
    except GitError as error:
        answer = {"git": {"code": error.code, "info": error.info}}
    json.dump(answer, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
