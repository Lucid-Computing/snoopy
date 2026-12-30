"""The address of a repository, how git is started, and reading a commit. Repositories are
local; the https cases talk to a server on this machine."""

import base64
import datetime
import hashlib
import http.server
import json
import os
import resource
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import zlib
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from server.product import gitrepo
from server.product.gitrepo import GitError, GitTree, clean_branch, clean_folder, parse_url

TOKEN = "token-of-the-tests"
PUBLIC = "93.184.215.14"


@pytest.fixture
def names(monkeypatch):
    """``names["host"] = [addresses]``: what a lookup answers."""
    known: dict[str, list[str]] = {}

    def look(host, port, *args, **kwargs):
        if host not in known:
            raise OSError("no such name")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port)) for a in known[host]]

    monkeypatch.setattr(socket, "getaddrinfo", look)
    known["git.example.org"] = [PUBLIC]
    return known


def code_of(act, *args) -> str:
    with pytest.raises(GitError) as refused:
        act(*args)
    assert TOKEN not in f"{refused.value} {refused.value.info}"
    return refused.value.code


# ---------------------------------------------------------------- the address


def test_an_https_address_is_split_and_its_addresses_are_kept(config, names):
    names["git.example.org"] = ["2606:2800:21f::1", PUBLIC, PUBLIC]
    made = parse_url("  HTTPS://Git.Example.org:8443/lab/subscription-use.git/ ", config)
    assert made.url == "https://git.example.org:8443/lab/subscription-use.git"
    assert made.shown == "git.example.org:8443/lab/subscription-use"
    assert (made.scheme, made.host, made.port) == ("https", "git.example.org", 8443)
    assert made.addresses == ("2606:2800:21f::1", PUBLIC)


@pytest.mark.parametrize(
    "text, code",
    [
        ("", "bad_address"),
        ("git@git.example.org:lab/plan.git", "scheme"),
        ("ssh://git@git.example.org/lab/plan.git", "scheme"),
        ("http://git.example.org/lab/plan.git", "scheme"),
        ("ext::sh -c touch% /tmp/x", "bad_address"),
        ("ext::sh", "scheme"),
        ("-oProxyCommand=x", "scheme"),
        ("https://git.example.org/a b", "bad_address"),
        ("https://git.example.org/a\\b", "bad_address"),
        ("https://git.example.org/a\nb", "bad_address"),
        ("https://git.example.org/\u202eab", "bad_address"),
        ("https://git.example.org/" + "a" * 500, "bad_address"),
        ("https://git.example.org/a%2e%2e/b", "bad_address"),
        ("https://git.example.org/a?b=c", "bad_address"),
        ("https://git.example.org/a#b", "bad_address"),
        ("https://git.example.org/", "bad_address"),
        ("https:///lab/plan", "bad_address"),
        ("https://-git.example.org/a", "bad_address"),
        ("https://git.example.org./a", "bad_address"),
        ("https://git_x.example.org/a", "bad_address"),
        ("https://[::1]/a", "bad_address"),
        ("https://[::1/a", "bad_address"),
        ("https://git.example.org:99999/a", "bad_address"),
        ("https://git.example.org:0/a", "bad_address"),
        (f"https://{TOKEN}@git.example.org/a", "token_in_address"),
        (f"https://x:{TOKEN}@git.example.org/a", "token_in_address"),
        (f"http://x:{TOKEN}@git.example.org/a b", "token_in_address"),
        ("https://unknown.example.org/a", "unreachable"),
    ],
)
def test_an_address_that_cannot_be_used_is_refused_by_name(config, names, text, code):
    assert code_of(parse_url, text, config) == code


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.1.1",
        "::1",
        "fe80::1%en0",
        "fd00::1",
        "::ffff:127.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "fec0::1",
        "::127.0.0.1",
        "::10.0.0.1",
        "::ffff:0:127.0.0.1",
    ],
)
def test_a_private_address_is_refused_even_beside_a_public_one(config, names, address):
    names["git.example.org"] = [PUBLIC, address]
    url = "https://git.example.org/lab/plan"
    assert code_of(parse_url, url, config) == "host_not_allowed"
    trusted = replace(config, private_hosts=("git.example.org",))
    assert len(parse_url(url, trusted).addresses) == 2


def test_only_the_hosts_the_operator_named_can_be_used(config, names):
    names["other.example.org"] = [PUBLIC]
    only = replace(config, hosts=("git.example.org",))
    assert parse_url("https://git.example.org/a", only).host == "git.example.org"
    assert code_of(parse_url, "https://other.example.org/a", only) == "host_not_allowed"
    assert code_of(parse_url, "https://sub.git.example.org/a", only) == "host_not_allowed"


def test_a_file_address_stays_under_the_folders_the_operator_named(config, tmp_path):
    root = config.file_roots[0]
    (root / "plan.git").mkdir()
    (tmp_path / "outside").mkdir()
    (root / "link").symlink_to(tmp_path / "outside")
    made = parse_url(f"file://localhost{root}/x/../plan.git", config)
    assert (made.url, made.shown, made.addresses) == (f"file://{root}/plan.git", "file: plan", ())
    assert str(tmp_path) not in made.shown
    for text, code in {
        f"file://{tmp_path}/outside": "file_not_allowed",
        f"file://{root}/../outside": "file_not_allowed",
        f"file://{root}/link": "file_not_allowed",
        f"file://{root}-more/x": "file_not_allowed",
        f"file://elsewhere{root}/plan.git": "file_not_allowed",
        "file:plan.git": "file_not_allowed",
        f"file://{root}/%2e%2e/outside": "bad_address",
    }.items():
        assert code_of(parse_url, text, config) == code, text
    url = f"file://{root}/plan.git"
    assert code_of(parse_url, url, replace(config, file_roots=())) == "file_not_allowed"


@pytest.fixture
def private(repo, tmp_path):
    """A bare repository outside AIAB_GIT_FILE_ROOTS, and its newest commit."""
    made = repo({"plan.yaml": "a: b\n"}, name="moved")
    (tmp_path / "private").mkdir()
    return made.path.rename(tmp_path / "private" / "secret.git"), made.head


def bare(path: Path) -> Path:
    asked = ["git", "init", "--quiet", "--bare", "--initial-branch=main", "--template=", str(path)]
    subprocess.run(asked, check=True)
    return path


@pytest.mark.parametrize(
    "way, code",
    [
        ("a link named with .git", "unreachable"),
        ("a .git file", "not_bare"),
        ("a .git link", "not_bare"),
        ("alternates", "file_not_allowed"),
        ("a common folder", "file_not_allowed"),
        ("linked objects", "file_not_allowed"),
        ("a linked pack", "file_not_allowed"),
    ],
)
def test_git_does_not_leave_the_folders_the_operator_named(way, code, config, private, tmp_path):
    """The address is inside. What git would follow from it is not."""
    (secret, sha), team = private, config.file_roots[0] / "team"
    if way == "a link named with .git":
        team.with_name("team.git").symlink_to(secret)
    elif way.startswith("a .git"):
        team.mkdir()
        if way == "a .git file":
            (team / ".git").write_text(f"gitdir: {secret}\n")
        else:
            (team / ".git").symlink_to(secret)
    else:
        bare(team)
        (team / "refs" / "heads" / "main").write_text(f"{sha}\n")
        objects = team / "objects"
        if way == "alternates":
            (objects / "info").mkdir(exist_ok=True)
            (objects / "info" / "alternates").write_text(f"{secret}/objects\n")
        elif way == "a common folder":
            (team / "commondir").write_text(f"{secret}\n")
        elif way == "linked objects":
            shutil.rmtree(objects)
            objects.symlink_to(secret / "objects")
        else:
            (objects / "pack").mkdir(exist_ok=True)
            (objects / "pack" / "pack-x.pack").symlink_to(secret / "HEAD")
    remote, target = parse_url(f"file://{team}", config), tmp_path / "state" / "repo.git"
    assert code_of(gitrepo.heads, remote, target, config) == code
    assert code_of(gitrepo.fetch, remote, "main", target, config) == code


def test_a_link_that_stays_inside_the_folders_is_followed(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n"})
    made.path.with_name("other.git").symlink_to(made.path)
    remote = parse_url(made.url.replace("subscription-use.git", "other.git"), config)
    assert gitrepo.heads(remote, tmp_path / "r.git", config) == {"main": made.head}


def test_a_link_to_a_name_git_would_read_otherwise_is_refused(config):
    root = config.file_roots[0]
    (root / "a%2e").mkdir()
    (root / "plain").symlink_to(root / "a%2e")
    assert code_of(parse_url, f"file://{root}/plain", config) == "bad_address"


def test_branch_names_follow_gits_own_rules():
    names = (
        "main feature/x v1.0 a.lock a.lock/b a..b a. a/ a//b a/.b -a .a /a a_b-c a.b/c.d 9".split()
    )
    names += ["a b", "a~1", "a:b", "a@{1}", "", "a\nb", "a" * 201]
    for name in names:
        asked = ["git", "check-ref-format", f"refs/heads/{name}"]
        by_git = subprocess.run(asked, check=False).returncode == 0
        try:
            ours = clean_branch(name) == name
        except GitError as error:
            assert error.code == "bad_branch"
            ours = False
        if ours:
            assert by_git, name
        elif by_git:  # what we refuse beyond git: another first character, a long name
            assert name.startswith("-") or len(name) > 200, name
    assert clean_branch(" main ") == "main"


def test_a_folder_is_a_plain_path_inside_the_repository():
    assert [clean_folder(f) for f in ("", "/", "audit/", "/a/b.c/")] == ["", "", "audit", "a/b.c"]
    for text in ("..", "a/../b", ".", "a//b", "-a", "a/-b", "a b", "a\\b", "/".join("a" * 11)):
        assert code_of(clean_folder, text) == "bad_folder", text


# ---------------------------------------------------------------- how git is started


@pytest.fixture
def fake_git(monkeypatch, tmp_path):
    """A program named git that writes down how it was called."""
    folder, told = tmp_path / "bin", tmp_path / "calls.jsonl"
    folder.mkdir()
    script = folder / "git"
    script.write_text(
        "#!/usr/bin/env python3\nimport json, os, sys\n"
        f"open({str(told)!r}, 'a').write(json.dumps([sys.argv[1:], dict(os.environ)]) + '\\n')\n"
        "sys.stderr.write(os.environ.get('GIT_CONFIG_VALUE_0', '') + ' unknown words')\n"
        "sys.exit(0 if 'init' in sys.argv else 1)\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    return lambda: [json.loads(line) for line in told.read_text().splitlines()]


def test_the_token_is_in_the_environment_of_its_hosts_command_and_nowhere_else(
    config, names, fake_git, tmp_path, caplog, monkeypatch
):
    monkeypatch.setenv("AIAB_GIT_TOKEN", TOKEN)
    monkeypatch.setenv("GIT_DIR", "/somewhere")
    monkeypatch.setenv("GIT_SSH_COMMAND", "somewhere")
    monkeypatch.setenv("UI_SESSION_SECRET", "a-secret")
    caplog.set_level("INFO")
    names["other.example.org"] = [PUBLIC]
    config = replace(config, token=TOKEN, token_host="git.example.org")
    encoded = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()

    repo = tmp_path / "state" / "repo.git"
    for host in ("git.example.org", "other.example.org", "git.example.org:8443"):
        remote = parse_url(f"https://{host}/lab/plan", config)
        assert code_of(gitrepo.heads, remote, repo, config) == "failed"
        assert code_of(gitrepo.fetch, remote, "main", repo, config) == "failed"

    calls = fake_git()
    assert len(calls) == 12  # init, then the command
    with_token = [args for args, env in calls if encoded in json.dumps(env)]
    assert len(with_token) == 2 and all("https://git.example.org/lab/plan" in a for a in with_token)
    for args, env in calls:
        assert args[0] == f"--git-dir={repo}"
        assert TOKEN not in json.dumps([args, env]) and encoded not in json.dumps(args)
        assert not set(env) & {"GIT_DIR", "GIT_SSH_COMMAND", "UI_SESSION_SECRET"}
        assert (env["GIT_CONFIG_GLOBAL"], env["GIT_CONFIG_NOSYSTEM"]) == ("/dev/null", "1")
        assert env["GIT_TERMINAL_PROMPT"] == "0" and os.listdir(env["HOME"]) == []
        assert env["GIT_ALLOW_PROTOCOL"] == ("" if "init" in args else "https")
        if "init" not in args:
            assert "http.followRedirects=false" in args and "--" in args
            assert any(a.startswith("http.curloptResolve=") and a.endswith(PUBLIC) for a in args)
    (used,) = {env.get("GIT_CONFIG_KEY_0") for _, env in calls} - {None}
    assert used == "http.https://git.example.org/.extraHeader"
    assert TOKEN not in caplog.text and encoded not in caplog.text and "/lab" not in caplog.text
    assert "git fetch git.example.org: failed, " in caplog.text
    assert not [p for p in repo.rglob("*") if p.is_file() and TOKEN in p.read_text()]


def test_every_address_of_the_host_is_pinned(config, names):
    names["git.example.org"] = ["2606:2800:21f::1", PUBLIC]
    options, _ = gitrepo._network(parse_url("https://git.example.org/a", config), config)
    assert f"http.curloptResolve=git.example.org:443:[2606:2800:21f::1],{PUBLIC}" in options


def test_a_proxy_reaches_an_https_command_only(config, names, repo, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org")
    monkeypatch.setenv("ALL_PROXY", "http://other.example.org")
    _, env = gitrepo._network(parse_url("https://git.example.org/a", config), config)
    assert env == {"GIT_ALLOW_PROTOCOL": "https", "HTTPS_PROXY": "http://proxy.example.org"}
    options, env = gitrepo._network(parse_url(repo({"x": "1"}).url, config), config)
    assert env == {"GIT_ALLOW_PROTOCOL": "file"}
    assert not any(option.startswith("http.curloptResolve") for option in options)


@pytest.mark.parametrize(
    "stderr, code",
    [
        ("fatal: could not read Username for 'https://h': terminal prompts disabled", "refused"),
        ("fatal: unable to access 'https://h/': The requested URL returned error: 403", "refused"),
        ("fatal: repository 'https://h/a/' not found", "refused"),
        ("fatal: unable to access 'https://h/': The requested URL returned error: 302", "moved"),
        (
            "fatal: unable to access 'https://h/': The requested URL returned error: 500",
            "unreachable",
        ),
        ("fatal: unable to access 'https://h/': Could not resolve host: h", "unreachable"),
        ("fatal: unable to access 'https://h/': Operation too slow.", "timeout"),
        ("fatal: couldn't find remote ref refs/heads/x", "no_branch"),
        ("fatal: attempting to allocate 1572864001 over limit 67108864", "too_large"),
        ("fatal: Out of memory, malloc failed (tried to allocate 1048577 bytes)", "too_large"),
        ("something new", "failed"),
    ],
)
def test_what_git_says_becomes_a_code(stderr, code):
    assert gitrepo._code_of(stderr.encode()) == code


def test_a_server_without_git_says_so(config, repo, tmp_path, monkeypatch):
    remote = parse_url(repo({"plan.yaml": "a: b\n"}).url, config)
    monkeypatch.setenv("PATH", str(tmp_path))
    assert code_of(gitrepo.heads, remote, tmp_path / "r.git", config) == "git_missing"


def test_a_command_that_hangs_is_ended_with_its_children(config, tmp_path, monkeypatch):
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "git").write_text(f"#!/bin/sh\nsleep 60 &\necho $! > {tmp_path}/child\nwait\n")
    (folder / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    started = time.monotonic()
    with pytest.raises(GitError, match="timeout"):
        gitrepo._git(tmp_path / "r.git", ["x"], seconds=0.5, limit=10)
    assert time.monotonic() - started < 5
    child = int((tmp_path / "child").read_text())
    for _ in range(500):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        threading.Event().wait(0.01)  # until the system has buried it
    raise AssertionError("the child of the hanging command is alive")


# ---------------------------------------------------------------- a local repository


def connect(made, config, tmp_path, branch="main"):
    remote, target = parse_url(made.url, config), tmp_path / "state" / "repo.git"
    assert gitrepo.heads(remote, target, config)[branch] == made.head
    return remote, target, gitrepo.fetch(remote, branch, target, config)


def test_the_branches_and_the_newest_commit_are_read(config, repo, tmp_path, clock):
    made = repo({"plan.yaml": "a: b\n"}, "Add the plan\n\nWhy:\r\n\tbecause.\n", author="Ines M.")
    made.push({"README.md": "x"}, "Another branch", branch="draft")
    remote, target, info = connect(made, config, tmp_path)
    assert sorted(gitrepo.heads(remote, target, config)) == ["draft", "main"]
    assert (info.sha, info.author, info.subject) == (made.head, "Ines M.", "Add the plan")
    assert (info.committed, info.body) == ("2026-12-29T10:12:00Z", "Why:\n\tbecause.")
    assert not (target / "hooks").exists() and not (target / "plan.yaml").exists()


def test_a_branch_that_is_not_there(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n"})
    remote, target, _ = connect(made, config, tmp_path)
    with pytest.raises(GitError) as missing:
        gitrepo.fetch(remote, "gone", target, config)
    assert (missing.value.code, missing.value.info["branch"]) == ("no_branch", "gone")
    error = gitrepo.no_branch("gone", {"master": "", "dev": ""})
    assert error.info == {"branch": "gone", "found": "master, dev"}
    gone = replace(remote, url=remote.url + "-gone")
    assert code_of(gitrepo.heads, gone, target, config) == "unreachable"


def test_text_of_a_commit_is_cleaned_and_cut(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n"})
    made.push(
        {}, "Fix\u202e it\x1b[31m " + "s" * 300 + "\n\n" + "b" * 5000, author="S\u200bamir" * 40
    )
    _, _, info = connect(made, config, tmp_path)
    assert info.subject.startswith("Fix\ufffd it\ufffd[31m sss") and len(info.subject) == 200
    assert info.author.startswith("S\ufffdamir") and len(info.author) == 100
    assert len(info.body) == 4000


def test_an_odd_commit_still_has_a_subject_and_a_date(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n"})
    tree = made.git("rev-parse", "HEAD^{tree}")
    who = "A <a> 99999999999999999 +0000"
    raw = f"tree {tree}\nauthor {who}\ncommitter {who}\n\n"
    path = made.work.parent / "commit"
    path.write_text(raw)
    sha = made.git("hash-object", "-t", "commit", "-w", "--literally", str(path))
    made.git("push", "--quiet", "--force", "origin", f"{sha}:refs/heads/main")
    made.head = sha
    _, _, info = connect(made, config, tmp_path)
    assert (info.subject, info.body) == (f"Commit {sha[:7]}", "")
    assert datetime.datetime.fromisoformat(info.committed).tzinfo is not None


def test_a_message_above_the_limit_is_cut_and_the_commit_is_read(
    config, repo, tmp_path, monkeypatch
):
    made = repo({"plan.yaml": "a: b\n"}, "A subject\n\n" + "b" * 3000)
    monkeypatch.setattr(gitrepo, "MAX_LOG_BYTES", 200)
    _, _, info = connect(made, config, tmp_path)
    assert info.subject == "A subject" and 0 < len(info.body) < 200


def test_the_files_two_commits_differ_in(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n", "x": "1", "old": "same text, moved"})
    remote, target, first = connect(made, config, tmp_path)
    made.push({"x": "2", "old": None, "new": "same text, moved", "odd\nname": "1"}, "Change")
    second = gitrepo.fetch(remote, "main", target, config)
    changed = gitrepo.changed_files(target, first.sha, second.sha)
    assert sorted(changed) == ["new", "odd\ufffdname", "old", "x"]
    assert gitrepo.changed_files(target, "0" * 40, second.sha) == []
    assert gitrepo.changed_files(target, "--output=x", second.sha) == []
    assert gitrepo.changed_files(target, second.sha, second.sha) == []


def test_a_branch_that_was_rewritten_is_followed(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: 1\n"})
    remote, target, _ = connect(made, config, tmp_path)
    made.git("commit", "--quiet", "--amend", "--message", "Other", env=PERSON)
    made.git("push", "--quiet", "--force", "origin", "HEAD:refs/heads/main")
    info = gitrepo.fetch(remote, "main", target, config)
    assert (info.sha, info.subject) == (made.git("rev-parse", "HEAD"), "Other")


PERSON = {
    f"GIT_{role}_{key}": value
    for role in ("AUTHOR", "COMMITTER")
    for key, value in {"NAME": "A", "EMAIL": "a@example.invalid"}.items()
}


def test_the_checkout_around_the_state_folder_does_not_count(config, repo, tmp_path):
    """Without --git-dir git would read this config: another repository, a program to run."""
    made = repo({"plan.yaml": "a: b\n"})
    other = repo({"plan.yaml": "other\n"}, name="other")
    around = tmp_path / "checkout"
    around.mkdir()
    subprocess.run(["git", "init", "--quiet", str(around)], check=True)
    ran = tmp_path / "ran"
    (around / ".git" / "config").write_text(
        f'[url "{other.url}"]\n\tinsteadOf = {made.url}\n'
        f'[credential]\n\thelper = "!touch {ran}"\n[core]\n\tfsmonitor = "touch {ran}"\n'
        f"\thooksPath = {around}\n"
    )
    _, target, info = connect(made, config, around)
    assert info.sha == made.head != other.head and not ran.exists()
    # A damaged repository is an error, and git does not walk up to the checkout.
    (target / "HEAD").unlink()
    assert gitrepo.changed_files(target, made.head, made.head.replace("0", "1")) == []
    with pytest.raises(GitError):
        GitTree(target, made.head, "")


def test_what_a_killed_git_left_does_not_stop_the_next_fetch(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: 1\n"})
    remote, target, _ = connect(made, config, tmp_path)
    for name in ("shallow.lock", "refs/remotes/origin/main.lock", "objects/pack/tmp_pack_x"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text("")
    made.push({"plan.yaml": "a: 2\n"}, "Second")
    assert gitrepo.fetch(remote, "main", target, config).sha == made.head
    assert not list(target.rglob("*.lock")) and not list(target.rglob("tmp_pack_x"))


# ---------------------------------------------------------------- limits


def test_a_repository_above_the_limit_is_refused_and_removed(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n", "big": os.urandom(2 * gitrepo.MB)})
    remote, target = parse_url(made.url, config), tmp_path / "state" / "repo.git"
    small = replace(config, repo_max_mb=1)
    gitrepo.heads(remote, target, small)
    with pytest.raises(GitError) as refused:
        gitrepo.fetch(remote, "main", target, small)
    assert (refused.value.code, refused.value.info["limit"]) == ("too_large", "1 MB")
    assert not target.exists()


def header(kind: int, size: int) -> bytes:
    """The first bytes of an object in a pack: its kind and its size."""
    first, size = kind << 4 | size & 15, size >> 4
    out = b""
    while size:
        out += bytes([first | 128])
        first, size = size & 127, size >> 7
    return out + bytes([first])


def varint(n: int) -> bytes:
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def test_a_small_pack_of_a_huge_object_is_refused_before_it_is_in_memory(config, tmp_path):
    """16 bytes stored as a change of 100 MiB of zeros: a pack of 100 KB, for which git would
    hold the 100 MiB."""

    def named(kind: str, data: bytes) -> bytes:
        return hashlib.sha1(f"{kind} {len(data)}\0".encode() + data).digest()

    huge, small, plan = bytes(100 * gitrepo.MB), bytes(16), b"a: b\n"
    delta = varint(len(huge)) + varint(16) + bytes([0b10010000, 16])
    files = {b"huge": huge, b"plan.yaml": plan, b"small": small}
    tree = b"".join(b"100644 " + n + b"\0" + named("blob", d) for n, d in files.items())
    who = b"a <a@example.invalid> 1767000000 +0000"
    commit = b"tree " + named("tree", tree).hex().encode()
    commit += b"\nauthor " + who + b"\ncommitter " + who + b"\n\nAdd the plan\n"
    objects = [
        header(3, len(huge)) + zlib.compress(huge),
        header(7, len(delta)) + named("blob", huge) + zlib.compress(delta),
        header(3, len(plan)) + zlib.compress(plan),
        header(2, len(tree)) + zlib.compress(tree),
        header(1, len(commit)) + zlib.compress(commit),
    ]
    pack = b"PACK" + struct.pack(">II", 2, len(objects)) + b"".join(objects)
    pack += hashlib.sha1(pack).digest()
    assert len(pack) < gitrepo.MB
    made = bare(config.file_roots[0] / "huge.git")
    git = ["git", f"--git-dir={made}"]
    subprocess.run([*git, "index-pack", "--stdin"], input=pack, check=True, capture_output=True)
    at = named("commit", commit).hex()
    subprocess.run([*git, "update-ref", "refs/heads/main", at], check=True)

    remote, target = parse_url(f"file://{made}", config), tmp_path / "state" / "repo.git"
    assert gitrepo.heads(remote, target, config) == {"main": at}
    assert code_of(gitrepo.fetch, remote, "main", target, config) == "too_large"
    assert not target.exists()


def test_on_linux_git_runs_under_a_limit_of_memory(config, repo, tmp_path, monkeypatch):
    """The call only: this test also runs where the system has no such limit."""
    asked = []
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(resource, "prlimit", lambda *a: asked.append(a[1:]), raising=False)
    connect(repo({"plan.yaml": "a: b\n"}), config, tmp_path)
    limit = (gitrepo.MEMORY_BYTES, gitrepo.MEMORY_BYTES)
    assert len(asked) >= 4 and set(asked) == {(resource.RLIMIT_AS, limit)}


def test_a_repository_above_half_the_limit_is_replaced_by_a_fresh_one(config, repo, tmp_path):
    made = repo({"plan.yaml": "a: b\n", "big": os.urandom(3 * gitrepo.MB // 2)})
    remote, target = parse_url(made.url, config), tmp_path / "state" / "repo.git"
    small = replace(config, repo_max_mb=2)
    first = gitrepo.fetch(remote, "main", target, small)
    made.push({"big": os.urandom(3 * gitrepo.MB // 2)}, "Another big file")
    second = gitrepo.fetch(remote, "main", target, small)
    assert second.sha == made.head and gitrepo._size(target) < 2 * gitrepo.MB
    assert gitrepo.changed_files(target, first.sha, second.sha) == []  # the old one is gone
    assert os.listdir(target.parent) == ["repo.git"]


def test_a_commit_of_too_many_files_or_names_is_refused(config, repo, tmp_path, monkeypatch):
    made = repo({"plan.yaml": "a: b\n", "x": "1", "y": "2"})
    remote, target, info = connect(made, config, tmp_path)
    monkeypatch.setattr(gitrepo, "MAX_ENTRIES", 2)
    assert code_of(GitTree, target, info.sha, "") == "too_large"
    monkeypatch.setattr(gitrepo, "MAX_LIST_BYTES", 20)
    assert code_of(GitTree, target, info.sha, "") == "too_large"
    assert code_of(gitrepo.heads, remote, target, config) == "too_large"


# ---------------------------------------------------------------- files of a commit


def test_files_come_from_gits_objects_by_mode(config, repo, tmp_path):
    made = repo({"audit/plan.yaml": "a: é\n", "audit/steps/x.py": "x", "secret": "s"})
    (made.work / "audit" / "link.py").symlink_to("/etc/passwd")
    (made.work / "audit" / "folder").symlink_to("steps")
    (made.work / "audit" / "steps" / "x.py").chmod(0o755)
    made.git("add", "--all")
    made.git("update-index", "--add", "--cacheinfo", f"160000,{made.head},audit/module")
    made.commit("Links")
    _, target, info = connect(made, config, tmp_path)
    tree = GitTree(target, info.sha, "/audit/")
    assert tree.read("plan.yaml") == "a: é\n".encode()
    assert tree.entry("steps/x.py").mode == "100755" and tree.entry("steps/x.py").size == 1
    assert tree.entry("link.py").mode == "120000" and tree.entry("module").mode == "160000"
    for path in ("link.py", "module", "gone", "steps"):
        assert code_of(tree.read, path) == "failed", path
    for path in ("folder/x.py", "../secret", "steps/../plan.yaml", "/audit/plan.yaml", "steps"):
        assert tree.entry(path) is None, path
    assert tree.where == f"in the repository at {info.sha[:7]}"
    assert code_of(GitTree, target, "main", "") == "failed"
    assert code_of(GitTree, target, info.sha, "../x") == "bad_folder"


def test_the_folders_that_hold_a_plan(config, repo, tmp_path):
    made = repo({"b/c/plan.yaml": "", "audit/plan.yaml": "", "odd name/plan.yaml": "", "x": ""})
    _, target, info = connect(made, config, tmp_path)
    assert GitTree(target, info.sha, "").plan_folders() == ["audit", "b/c"]
    made.push({"plan.yaml": ""}, "At the root")
    _, _, info = connect(made, config, tmp_path)
    assert GitTree(target, info.sha, "x").plan_folders() == ["", "audit", "b/c"]


# ---------------------------------------------------------------- https, on this machine


def certificate(folder: Path) -> tuple[Path, Path]:
    key, name = ec.generate_private_key(ec.SECP256R1()), "git.example.org"
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.UTC)
    made = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    private = key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    (folder / "cert.pem").write_bytes(made.public_bytes(pem))
    (folder / "key.pem").write_bytes(private)
    return folder / "cert.pem", folder / "key.pem"


@pytest.fixture
def https(config, names, tmp_path, monkeypatch):
    """A git host on this machine, through ``git http-backend``. ``moved``: it answers with
    a redirect. It keeps the headers it got."""
    seen: list[tuple[str, str | None]] = []
    answers = {"moved": False}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do(self):
            seen.append((self.path, self.headers.get("Authorization")))
            if answers["moved"] or not self.headers.get("Authorization"):
                self.send_response(302 if answers["moved"] else 401)
                self.send_header("Location", f"https://git.example.org:{port}/else{self.path}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            parts = urlsplit(self.path)
            env = {
                "PATH": os.environ["PATH"],
                "GIT_PROJECT_ROOT": str(config.file_roots[0]),
                "GIT_HTTP_EXPORT_ALL": "1",
                "PATH_INFO": parts.path,
                "QUERY_STRING": parts.query,
                "REQUEST_METHOD": self.command,
                "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
                "GIT_PROTOCOL": self.headers.get("Git-Protocol", ""),
            }
            body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            done = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True)
            head, _, content = done.stdout.partition(b"\r\n\r\n")
            self.send_response(200)
            for line in head.decode().split("\r\n"):
                name, _, value = line.partition(": ")
                if name != "Status":
                    self.send_header(name, value)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_POST = do

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_port
    cert, key = certificate(tmp_path)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    names["git.example.org"] = ["127.0.0.1"]
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    network = gitrepo._network

    def with_certificate(remote, config):
        options, env = network(remote, config)
        return [*options, "-c", f"http.sslCAInfo={cert}"], env

    monkeypatch.setattr(gitrepo, "_network", with_certificate)
    made = replace(
        config,
        private_hosts=("git.example.org",),
        token=TOKEN,
        token_host=f"git.example.org:{port}",
    )
    yield made, f"https://git.example.org:{port}/subscription-use.git", seen, answers
    server.shutdown()
    server.server_close()


def test_a_private_repository_is_read_with_the_token_at_the_pinned_address(https, repo, tmp_path):
    config, url, seen, _ = https
    made = repo({"plan.yaml": "a: b\n"})
    remote, target = parse_url(url, config), tmp_path / "state" / "repo.git"
    assert gitrepo.heads(remote, target, config) == {"main": made.head}
    info = gitrepo.fetch(remote, "main", target, config)
    assert GitTree(target, info.sha, "").read("plan.yaml") == b"a: b\n"
    encoded = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()
    assert {header for _, header in seen} == {f"Basic {encoded}"}
    kept = b"".join(p.read_bytes() for p in target.rglob("*") if p.is_file())
    assert encoded.encode() not in kept and TOKEN.encode() not in kept


def test_without_the_token_a_private_repository_is_refused(https, repo, tmp_path):
    config, url, seen, _ = https
    repo({"plan.yaml": "a: b\n"})
    for other in (replace(config, token=None), replace(config, token_host="git.example.org")):
        remote = parse_url(url, other)
        assert code_of(gitrepo.heads, remote, tmp_path / "r.git", other) == "refused"
    assert {header for _, header in seen} == {None}


def test_a_redirect_is_not_followed(https, repo, tmp_path):
    config, url, seen, answers = https
    repo({"plan.yaml": "a: b\n"})
    answers["moved"] = True
    remote = parse_url(url, config)
    assert code_of(gitrepo.heads, remote, tmp_path / "r.git", config) == "moved"
    assert len(seen) == 1
