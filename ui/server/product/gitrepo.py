"""The plan's repository: the address check, the git commands and reading a commit.
One function starts git. A file is read from git's objects, never from a
work tree, and nothing git prints on stderr is stored, shown or logged."""

from __future__ import annotations

import base64
import ipaddress
import logging
import os
import re
import resource
import selectors
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from server.product.config import Config

log = logging.getLogger("snoopy.git")

MB = 1024 * 1024
MAX_ADDRESS = 500  # characters
LS_REMOTE_SECONDS, FETCH_SECONDS, LOCAL_SECONDS = 20.0, 60.0, 10.0
LOOK_SECONDS = 0.2  # between two readings of the repository's size during a fetch
MAX_LIST_BYTES = 4 * MB  # what ls-remote, ls-tree and diff-tree may print
MAX_LOG_BYTES = 64 * 1024
MAX_STDERR_BYTES = 64 * 1024  # the rest is read and dropped
MAX_ENTRIES = 20_000  # files in a commit
MAX_BLOB_BYTES = MB  # above every limit of build.py
MAX_NAMED = 8  # branches or folders named in an error
# A pack of 1 MB can hold an object of gigabytes, which git would read whole to apply a change
# to it. Git refuses a single piece above the first; the second bounds the process, on Linux.
MAX_PIECE = "64m"
MEMORY_BYTES = 1024 * MB
# False in the build's own process, so that the group its parent ends holds git too.
OWN_GROUP = True

SHA = re.compile(r"[0-9a-f]{40}")
REGULAR = ("100644", "100755")
SYMLINK, SUBMODULE = "120000", "160000"

# Characters a reader cannot see, or that show a line in another order than it is read:
# controls but tab and line feed, direction marks, invisible characters and blank letters
# (some are names Python accepts), the line separators only some programs honour, variation
# selectors but the two emoji use, tags and halves of a character.
HIDDEN = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\xad"
    "\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202e\u2060-\u206f"
    "\u2800\u3164\ufe00-\ufe0d\ufeff\uffa0\ufff0-\ufffb\ud800-\udfff\U000e0000-\U000e0fff]"
)
REPLACEMENT = "\ufffd"


def clean_text(text: str, lines: bool = False) -> str:
    """Text a stranger wrote, with each hidden character shown as U+FFFD. ``lines`` keeps tab
    and line feed; without it they are replaced too."""
    if lines:
        return HIDDEN.sub(REPLACEMENT, text.replace("\r\n", "\n"))
    return HIDDEN.sub(REPLACEMENT, text).replace("\n", REPLACEMENT).replace("\t", REPLACEMENT)


class GitError(Exception):
    """``code`` is one of: bad_address, scheme, token_in_address, host_not_allowed,
    file_not_allowed, not_bare, bad_branch, bad_folder, unreachable, refused, no_branch, moved,
    too_large, timeout, git_missing, failed. ``info`` holds what the sentence names, such as
    ``host``, ``branch``, ``found`` (branches, separated by ", ") or ``limit``. Never an
    address with a token."""

    def __init__(self, code: str, info: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code, self.info = code, info or {}


@dataclass(frozen=True)
class Remote:
    url: str  # what git gets
    scheme: Literal["https", "file"]
    host: str
    port: int | None
    shown: str  # what a page prints
    addresses: tuple[str, ...] = ()  # those DNS gave, pinned for the command


@dataclass(frozen=True)
class CommitInfo:
    sha: str
    author: str
    committed: str
    subject: str
    body: str


@dataclass(frozen=True)
class Entry:
    mode: str
    size: int
    object: str


# ---------------------------------------------------------------- what a person typed

_PLAIN = re.compile(r"[!-\[\]-~]+")  # printable ASCII, no space, no backslash
_PASSWORD = re.compile(r"//[^/]*:[^/]*@")
_HOST = re.compile(r"(?!-)[a-z0-9-]+(\.(?!-)[a-z0-9-]+)*")
_BRANCH = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
_PART = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_GLOBAL6 = ipaddress.ip_network("2000::/3")  # the only part of IPv6 given to the internet


def _plain(text: str) -> bool:
    """No character that git, a page or a shell could read in another way. Git decodes
    ``%2e%2e`` after this check, so ``%`` is refused."""
    return bool(_PLAIN.fullmatch(text)) and not set("?#%") & set(text)


def parse_url(text: str, config: Config) -> Remote:
    """The address, checked, with the addresses its host has now. GitError otherwise. The
    stored address goes through here at each check, so a changed setting counts."""
    remote = clean_url(text, config)
    return _looked_up(remote, config) if remote.scheme == "https" else remote


def clean_url(text: str, config: Config) -> Remote:
    """The address, checked for its form alone: no name is looked up, so a request can wait
    for this. GitError otherwise."""
    text = text.strip()
    if _PASSWORD.search(text):  # first, whatever else is wrong with it
        raise GitError("token_in_address")
    if len(text) > MAX_ADDRESS or not _PLAIN.fullmatch(text):
        raise GitError("bad_address")
    try:
        parts = urlsplit(text)
        host, port = (parts.hostname or "").lower(), parts.port
    except ValueError:
        raise GitError("bad_address") from None
    if parts.scheme.lower() not in ("https", "file"):
        raise GitError("scheme")
    if "@" in parts.netloc:
        raise GitError("token_in_address")
    if not _plain(text):
        raise GitError("bad_address")
    if parts.scheme.lower() == "file":
        return _file_remote(host, port, parts.path, config)
    return _https_remote(host, port, parts.path, config)


def _https_remote(host: str, port: int | None, path: str, config: Config) -> Remote:
    path = path.rstrip("/")
    if not _HOST.fullmatch(host) or port == 0 or not path:
        raise GitError("bad_address")
    if config.hosts and host not in config.hosts:
        raise GitError("host_not_allowed", {"host": host})
    netloc = f"{host}:{port}" if port else host
    return Remote(
        url=f"https://{netloc}{path}",
        scheme="https",
        host=host,
        port=port,
        shown=f"{netloc}{path.removesuffix('.git')}",
    )


def _looked_up(remote: Remote, config: Config) -> Remote:
    """With the addresses of its host. It waits for the name server."""
    host = remote.host
    try:
        found = socket.getaddrinfo(host, remote.port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise GitError("unreachable", {"host": host}) from None
    addresses = tuple(dict.fromkeys(str(entry[4][0]).split("%")[0] for entry in found))
    if not addresses:
        raise GitError("unreachable", {"host": host})
    if host not in config.private_hosts and not all(map(_is_public, addresses)):
        raise GitError("host_not_allowed", {"host": host})
    return replace(remote, addresses=addresses)


def _is_public(text: str) -> bool:
    """Whether this address is one of the internet. An IPv6 address that only carries an IPv4
    one is judged by the one it carries. The older forms that do, such as ``::127.0.0.1``, are
    outside ``_GLOBAL6``, as the site-local addresses are."""
    address = ipaddress.ip_address(text)
    if isinstance(address, ipaddress.IPv6Address):
        inner = address.ipv4_mapped or address.sixtofour
        if inner is None and address in _NAT64:
            inner = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if inner is None and address not in _GLOBAL6:
            return False
        address = inner or address
    return address.is_global and not address.is_multicast


def _file_remote(host: str, port: int | None, path: str, config: Config) -> Remote:
    if host not in ("", "localhost") or port is not None or not path.startswith("/"):
        raise GitError("file_not_allowed")
    try:
        resolved = Path(path).resolve()
    except (OSError, RuntimeError, ValueError):
        raise GitError("file_not_allowed") from None
    if not _is_allowed(resolved, config):
        raise GitError("file_not_allowed")
    if not _plain(str(resolved)):  # a link that leads to a name git would read otherwise
        raise GitError("bad_address")
    shown = f"file: {resolved.name.removesuffix('.git')}"  # no home directory is printed
    return Remote(url=f"file://{resolved}", scheme="file", host="", port=None, shown=shown)


def _own_files(remote: Remote, config: Config) -> None:
    """For a file address, at each command: the folder is a bare repository, and nothing git
    reads from it lies outside the folders the operator named. ``parse_url`` checks the path
    that was typed; git would go on from there by a link, ``commondir`` or ``alternates``."""
    repo = Path(remote.url.removeprefix("file://"))
    if remote.scheme != "file" or not repo.exists():
        return  # git says that nothing is there
    if not all((repo / name).exists() for name in ("HEAD", "objects", "refs")):
        raise GitError("not_bare")
    if any(os.path.lexists(repo / name) for name in ("commondir", "objects/info/alternates")):
        raise GitError("file_not_allowed")
    for root, folders, files in os.walk(repo):
        for path in (Path(root, name) for name in (*folders, *files)):
            if path.is_symlink() and not _is_allowed(path, config):
                raise GitError("file_not_allowed")


def _is_allowed(path: Path, config: Config) -> bool:
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    return any(resolved.is_relative_to(root) for root in config.file_roots)


def clean_branch(text: str) -> str:
    """The rules of ``git check-ref-format`` that these characters can break. A test compares
    this with git's own answer."""
    text = text.strip()
    parts = text.split("/")
    if (
        not _BRANCH.fullmatch(text)
        or ".." in text
        or text.endswith(".")
        or any(not part or part.startswith(".") or part.endswith(".lock") for part in parts)
    ):
        raise GitError("bad_branch")
    return text


def clean_folder(text: str) -> str:
    """Without slashes at the ends; "" is the root."""
    text = text.strip().strip("/")
    if not text:
        return ""
    parts = text.split("/")
    if len(parts) > 10 or len(text) > MAX_ADDRESS or not all(map(is_part, parts)):
        raise GitError("bad_folder")
    return text


def is_part(part: str) -> bool:
    """Whether this can be one name in a path inside the repository."""
    return bool(_PART.fullmatch(part)) and part not in (".", "..")


# ---------------------------------------------------------------- running git

# Read in this order. A host writes some of this text, so it can choose the code it gets, and
# nothing else.
_CODES = (
    ("too_large", r"attempting to allocate \d+ over limit|out of memory|cannot allocate memory"),
    ("moved", r"returned error: 30[0-9]|unable to update url base from redirection"),
    ("no_branch", r"couldn't find remote ref"),
    (
        "refused",
        r"could not read (Username|Password)|Authentication failed|returned error: 40[134]"
        r"|repository .* not found|Repository not found|dubious ownership|Permission denied",
    ),
    ("timeout", r"Operation too slow|timed out|Timeout was reached"),
    (
        "unreachable",
        r"Could not resolve|Failed to connect|Couldn't connect|Connection (refused|reset)"
        r"|unable to access|does not appear to be a git repository|Empty reply"
        r"|remote end hung up|early EOF",
    ),
)


def _code_of(stderr: bytes) -> str:
    text = stderr.decode("utf-8", "replace")
    return next((code for code, pattern in _CODES if re.search(pattern, text, re.I)), "failed")


def clean_environment(home: Path) -> dict[str, str]:
    """The environment of every child: nothing of the server's own reaches it. ``home`` is an
    empty folder, so that no ``.netrc`` and no ``.gitconfig`` is found."""
    return {
        "PATH": os.environ.get("PATH", os.defpath),
        "HOME": str(home),
        "LC_ALL": "C",
        "GIT_CEILING_DIRECTORIES": str(home.parent),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "",  # no transport at all, but for a network command
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOC_LIMIT": MAX_PIECE,
    }


def _network(remote: Remote, config: Config) -> tuple[list[str], dict[str, str]]:
    """The options and the environment of a network command. The token is in the environment
    of this child alone, bound to its host by git itself."""
    options = {
        "http.followRedirects": "false",
        "gc.auto": "0",
        "maintenance.auto": "false",
        "fetch.unpackLimit": "1",
        "core.bigFileThreshold": "1m",
        "core.deltaBaseCacheLimit": "16m",
        "pack.threads": "1",  # each thread holds pieces of its own
        "http.lowSpeedLimit": "1000",
        "http.lowSpeedTime": "20",
    }
    env = {"GIT_ALLOW_PROTOCOL": remote.scheme}
    if remote.scheme == "https":
        pinned = ",".join(f"[{a}]" if ":" in a else a for a in remote.addresses)
        options["http.curloptResolve"] = f"{remote.host}:{remote.port or 443}:{pinned}"
        for name in ("HTTPS_PROXY", "NO_PROXY", "SSL_CERT_FILE"):
            value = os.environ.get(name) or os.environ.get(name.lower())
            if value:
                env[name] = value
        netloc = f"{remote.host}:{remote.port}" if remote.port else remote.host
        if config.token and netloc == config.token_host:
            secret = base64.b64encode(f"{config.token_user}:{config.token}".encode()).decode()
            env |= {
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": f"http.https://{netloc}/.extraHeader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {secret}",
            }
    return [word for key, value in options.items() for word in ("-c", f"{key}={value}")], env


def _strict(remote: Remote) -> list[str]:
    """For a file address: git reads the folder named and no other. Without this it also tries
    the name with ``.git`` after it, and follows a ``.git`` file."""
    return ["--upload-pack=git-upload-pack --strict"] if remote.scheme == "file" else []


def _git(
    repo: Path,
    args: list[str],
    *,
    seconds: float,
    limit: int,
    cut: bool = False,
    options: list[str] | None = None,
    env: Mapping[str, str] | None = None,
    watch: Callable[[], None] | None = None,
) -> bytes:
    """The one function that starts git, always on ``repo`` and never on a repository git
    finds by itself: the state folder lies inside a checkout whose settings must not count.

    What git prints is read up to ``limit`` bytes: more is ``too_large``, or dropped when
    ``cut``. ``watch`` is called now and then and may raise. However this ends, no process of
    the group is left."""
    home = repo / "home"  # git ignores a folder it does not know
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    argv = ["git", f"--git-dir={repo}", "-c", "core.hooksPath=/dev/null", *(options or []), *args]
    try:
        child = subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=clean_environment(home) | dict(env or {}),
            cwd=home,
            start_new_session=OWN_GROUP,
        )
    except FileNotFoundError:
        raise GitError("git_missing") from None
    except OSError:
        raise GitError("failed") from None
    _bound(child)
    until = time.monotonic() + seconds
    out, err = bytearray(), bytearray()
    try:
        with selectors.DefaultSelector() as ready:
            ready.register(child.stdout, selectors.EVENT_READ, out)
            ready.register(child.stderr, selectors.EVENT_READ, err)
            while ready.get_map():
                left = until - time.monotonic()
                if left <= 0:
                    raise GitError("timeout")
                for key, _ in ready.select(min(left, LOOK_SECONDS)):
                    read = os.read(key.fd, 65536)
                    if not read:
                        ready.unregister(key.fileobj)
                    elif key.data is out or len(err) < MAX_STDERR_BYTES:
                        key.data.extend(read)
                if len(out) > limit:
                    if cut:
                        return bytes(out[:limit])
                    raise GitError("too_large", {"limit": f"{limit // MB} MB of names"})
                if watch:
                    watch()
        try:
            code = child.wait(max(until - time.monotonic(), 0.1))
        except subprocess.TimeoutExpired:
            raise GitError("timeout") from None
    finally:
        _end(child)
    if code:
        raise GitError(_code_of(bytes(err)))
    return bytes(out)


def _bound(child: subprocess.Popen) -> None:
    """On Linux, the memory of git and of what it starts later. Set from here, since code
    between fork and exec is not safe in a server with threads: git has read nothing yet."""
    if sys.platform.startswith("linux"):
        try:
            resource.prlimit(child.pid, resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
        except (ProcessLookupError, PermissionError, ValueError):
            pass  # it has ended already, or it runs under a lower limit


def _end(child: subprocess.Popen) -> None:
    if child.poll() is None:
        try:
            os.killpg(child.pid, signal.SIGKILL)  # no such group without OWN_GROUP
        except (ProcessLookupError, PermissionError):
            child.kill()
        child.wait()
    child.stdout.close()
    child.stderr.close()


def _init(repo: Path) -> None:
    """The bare repository, with no template: no example hook is copied into it. Harmless on
    one that is there."""
    repo.mkdir(parents=True, exist_ok=True, mode=0o700)
    _git(
        repo,
        ["init", "--quiet", "--bare", "--template=", str(repo)],
        seconds=LOCAL_SECONDS,
        limit=MAX_LOG_BYTES,
    )


def _logged(verb: str, remote: Remote, act: Callable[[], bytes]) -> bytes:
    """One line in the log: the host, a code and the time. Never the address or git's words."""
    started, code = time.monotonic(), "ok"
    try:
        return act()
    except GitError as error:
        code = error.code
        error.info.setdefault("host", remote.host or remote.shown)
        raise
    finally:
        seconds = time.monotonic() - started
        log.info("git %s %s: %s, %.1f s", verb, remote.host or "file", code, seconds)


# ---------------------------------------------------------------- the network


def heads(remote: Remote, repo: Path, config: Config) -> dict[str, str]:
    """Branch to commit id. Makes the bare repository when it is absent."""
    _own_files(remote, config)
    _init(repo)
    options, env = _network(remote, config)
    raw = _logged(
        "ls-remote",
        remote,
        lambda: _git(
            repo,
            ["ls-remote", *_strict(remote), "--heads", "--", remote.url],
            seconds=LS_REMOTE_SECONDS,
            limit=MAX_LIST_BYTES,
            options=options,
            env=env,
        ),
    )
    found = {}
    for line in raw.decode("utf-8", "replace").split("\n"):
        sha, tab, name = line.partition("\t")
        if not tab or not name.startswith("refs/heads/"):
            continue
        if not SHA.fullmatch(sha):
            raise GitError("failed")
        found[clean_text(name.removeprefix("refs/heads/"))] = sha
    return found


def no_branch(branch: str, found: dict[str, str]) -> GitError:
    """The error for a branch that ``heads`` did not give."""
    names = ", ".join(name[:100] for name in list(found)[:MAX_NAMED])
    return GitError("no_branch", {"branch": branch, "found": names})


def _size(folder: Path) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.lstat(os.path.join(root, name)).st_size
            except FileNotFoundError:
                pass  # git renames its files while we look
    return total


def _clear_leftovers(repo: Path) -> None:
    """What a killed git left: a lock would stop every later fetch, and a half pack only takes
    room. The caller holds the plan's git lock, so no git runs here."""
    for path in [*repo.rglob("*.lock"), *(repo / "objects" / "pack").glob("tmp_*")]:
        path.unlink(missing_ok=True)


def fetch(remote: Remote, branch: str, repo: Path, config: Config) -> CommitInfo:
    """The newest commit of the branch, without its history. Nothing is ever collected, so a
    repository above half the limit is replaced by a fresh one. One that passes the limit is
    removed: ``heads`` makes it again."""
    _own_files(remote, config)
    limit = config.repo_max_mb * MB
    ref = f"refs/remotes/origin/{clean_branch(branch)}"
    fresh = _size(repo) > limit // 2
    target = repo.with_name(f".tmp-{os.urandom(6).hex()}") if fresh else repo

    def watch() -> None:
        if _size(target) > limit:
            raise GitError("too_large", {"limit": f"{config.repo_max_mb} MB"})

    try:
        _init(target)
        _clear_leftovers(target)
        options, env = _network(remote, config)
        refspec = f"+refs/heads/{branch}:{ref}"
        _logged(
            "fetch",
            remote,
            lambda: _git(
                target,
                ["fetch", *_strict(remote), "--quiet", "--no-tags", "--depth=1"]
                + ["--no-recurse-submodules", "--no-write-fetch-head", "--", remote.url, refspec],
                seconds=FETCH_SECONDS,
                limit=MAX_LOG_BYTES,
                options=options,
                env=env,
                watch=watch,
            ),
        )
        watch()  # a quick fetch ends before the first look
        info = _commit(target, ref)
        if fresh:
            shutil.rmtree(repo)
            target.rename(repo)
        return info
    except GitError as error:
        if error.code == "too_large":
            shutil.rmtree(target, ignore_errors=True)
        elif error.code == "no_branch":
            error.info.setdefault("branch", branch)
        raise
    finally:
        if fresh:
            shutil.rmtree(target, ignore_errors=True)


# ---------------------------------------------------------------- reading a commit


def _utc(text: str) -> str:
    """The commit's date as stored times are written. A date nobody can read, which a commit
    can hold, becomes the start of 1970, as git prints it."""
    try:
        when = datetime.fromisoformat(text).astimezone(UTC)
    except (ValueError, OverflowError):
        when = datetime(1970, 1, 1, tzinfo=UTC)
    return when.replace(tzinfo=None, microsecond=0).isoformat() + "Z"


def _commit(repo: Path, ref: str) -> CommitInfo:
    raw = _git(
        repo,
        ["log", "-1", "--no-color", "--format=%H%x00%an%x00%cI%x00%s%x00%b", ref, "--"],
        seconds=LOCAL_SECONDS,
        limit=MAX_LOG_BYTES,
        cut=True,
    )
    fields = raw.decode("utf-8", "replace").split("\0", 4)
    if not SHA.fullmatch(fields[0]):
        raise GitError("failed")
    # A subject above the limit takes the fields after it away, not the commit.
    sha, author, committed, subject, body = fields + [""] * (5 - len(fields))
    return CommitInfo(
        sha=sha,
        author=clean_text(author)[:100],
        committed=_utc(committed),
        subject=clean_text(subject).strip()[:200] or f"Commit {sha[:7]}",
        body=clean_text(body, lines=True).strip()[:4000],
    )


def changed_files(repo: Path, old: str, new: str) -> list[str]:
    """Empty when the old commit is not in the repository any more."""
    if old == new or not SHA.fullmatch(old) or not SHA.fullmatch(new):
        return []
    try:
        raw = _git(
            repo,
            ["diff-tree", "-r", "--name-only", "--no-renames", "-z", old, new],
            seconds=LOCAL_SECONDS,
            limit=MAX_LIST_BYTES,
            cut=True,
        )
    except GitError:
        return []
    return [clean_text(name.decode("utf-8", "replace")) for name in raw.split(b"\0")[:-1]]


class GitTree:
    """The files under ``folder`` at one commit: the Tree of build.py."""

    def __init__(self, repo: Path, sha: str, folder: str) -> None:
        if not SHA.fullmatch(sha):
            raise GitError("failed")
        self.repo, self.folder = repo, clean_folder(folder)
        self.where = f"in the repository at {sha[:7]}"  # for build.py's sentences
        raw = _git(
            repo, ["ls-tree", "-r", "-l", "-z", sha], seconds=LOCAL_SECONDS, limit=MAX_LIST_BYTES
        )
        listed = raw.split(b"\0")[:-1]
        if len(listed) > MAX_ENTRIES:
            raise GitError("too_large", {"limit": f"{MAX_ENTRIES:,} files"})
        self._entries: dict[str, Entry] = {}
        for line in listed:
            about, _, name = line.partition(b"\t")
            mode, _, object_id, size = about.decode("ascii").split()
            path = name.decode("utf-8", "surrogateescape")
            self._entries[path] = Entry(mode, int(size) if size.isdigit() else 0, object_id)

    def entry(self, path: str) -> Entry | None:
        return self._entries.get(f"{self.folder}/{path}" if self.folder else path)

    def read(self, path: str) -> bytes:
        """A regular file, by its object id: a link is an entry of another mode, and leads
        nowhere here."""
        entry = self.entry(path)
        if entry is None or entry.mode not in REGULAR or not SHA.fullmatch(entry.object):
            raise GitError("failed")
        if entry.size > MAX_BLOB_BYTES:
            raise GitError("too_large")
        raw = _git(
            self.repo,
            ["cat-file", "blob", entry.object],
            seconds=LOCAL_SECONDS,
            limit=entry.size,
        )
        if len(raw) != entry.size:
            raise GitError("failed")
        return raw

    def plan_folders(self) -> list[str]:
        """The folders of the commit that hold a plan.yaml, the least deep first. A folder
        that could not be typed in the form is left out."""
        found = []
        for path, entry in self._entries.items():
            folder, _, name = path.rpartition("/")
            if name == "plan.yaml" and entry.mode in REGULAR:
                try:
                    found.append(clean_folder(folder))
                except GitError:
                    continue
        return sorted(found, key=lambda folder: (folder.count("/") + bool(folder), folder))
