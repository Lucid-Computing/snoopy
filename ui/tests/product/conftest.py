"""What the product's tests share. Everything is made in a temporary folder: keys, a trust
file, a log source, a git repository. All of it is synthetic. No test reaches the network.

Fixtures: ``keys``, ``trust``, ``settings``, ``clock``, ``config``, ``member``, ``repo``,
``example``, ``built``, ``logs``, ``site``, ``pages``, ``asked`` and ``journey``."""

from __future__ import annotations

import base64
import functools
import importlib
import inspect
import json
import os
import socket
import subprocess
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from aiab.audit.protocol import decode, sign_bytes
from aiab.baked.bundle import file_digest, make_certificate
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
from markupsafe import escape

from server import plan_view as pv
from server import product
from server.config import LogSource, load_settings
from server.product import render
from server.product.build import Built
from server.product.config import COMMITTED_TRUST, DEMO_NAMES, Config
from server.product.models import Person

FIXTURES = Path(__file__).resolve().parent / "fixtures"
START = datetime(2026, 12, 29, 10, 12, tzinfo=UTC)  # the clock of every test
INES = Person("lab", "ines", "Ines Moreau")
SAMIR = Person("auditor", "samir", "Samir Haddad")


@pytest.fixture(scope="session", autouse=True)
def templates_compiled_once():
    """The tests draw thousands of pages. One environment for each folder of templates, so a
    template is compiled once in a run and not at each draw. The server itself makes one
    environment when it starts; a template that changes on disk is still read again."""
    made = functools.cache(render.environment)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(render, "environment", made)
        yield


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A name is never looked up. A test of the address check puts its own function here."""
    real = socket.getaddrinfo

    def refuse(host, *args, **kwargs):
        if host in ("localhost", "127.0.0.1", "::1", None):
            return real(host, *args, **kwargs)
        raise OSError("the tests have no network")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)


# ---------------------------------------------------------------- the clock


class Clock:
    """``config.now`` of the tests: it stands still until ``tick``."""

    def __init__(self, at: datetime = START) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at

    def tick(self, seconds: float = 60) -> datetime:
        self.at += timedelta(seconds=seconds)
        return self.at


@pytest.fixture
def clock() -> Clock:
    return Clock()


# ---------------------------------------------------------------- test keys


def public_text(key: Ed25519PrivateKey) -> str:
    return base64.b64encode(key.public_key().public_bytes_raw()).decode()


def private_text(key: Ed25519PrivateKey) -> str:
    return base64.b64encode(key.private_bytes_raw()).decode()


def sign_digest(key: Ed25519PrivateKey, digest: str) -> str:
    """The signature a browser makes and the box checks, over one plan digest."""
    return base64.b64encode(key.sign(sign_bytes("plan-bundle", {"plan_digest": digest}))).decode()


@dataclass(frozen=True)
class Keys:
    roots: dict[str, Ed25519PrivateKey]  # by party
    signing: dict[str, Ed25519PrivateKey]
    certificates: dict[str, dict]  # each party's root certifies its signing key
    trust: dict
    trust_file: Path

    def sign(self, party: str, digest: str) -> str:
        return sign_digest(self.signing[party], digest)


@pytest.fixture
def keys(tmp_path) -> Keys:
    """Fresh roots and signing keys, and a trust file that names the roots."""
    roots = {party: Ed25519PrivateKey.generate() for party in ("lab", "auditor")}
    signing = {party: Ed25519PrivateKey.generate() for party in ("lab", "auditor")}
    trust = decode(COMMITTED_TRUST.read_bytes())
    trust.update({f"{party}_key": public_text(root) for party, root in roots.items()})
    trust["logger_key"] = public_text(Ed25519PrivateKey.generate())
    folder = tmp_path / "keys"
    folder.mkdir()
    trust_file = folder / "trust.json"
    trust_file.write_text(json.dumps(trust, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    certificates = {
        party: make_certificate(roots[party], party, public_text(signing[party])) for party in roots
    }
    return Keys(roots, signing, certificates, trust, trust_file)


@pytest.fixture
def trust(keys) -> dict:
    return keys.trust


# ---------------------------------------------------------------- settings and configuration


@pytest.fixture
def settings(tmp_path, keys):
    """The server's settings with every folder in the temporary one, test keys, and both
    roots held by the server, as ``make demo`` starts it. No log source: see ``logs``."""
    return replace(
        load_settings(),
        plan_dir=tmp_path / "old-plan",
        agreements_dir=tmp_path / "agreements",
        git_dir=tmp_path,
        trust_file=keys.trust_file,
        trust_follows_production=False,
        box_url=None,
        accounts_file=tmp_path / "accounts" / "accounts.json",
        runs_dir=tmp_path / "old-runs",
        demo_keys_dir=tmp_path / "demo-keys",
        logs_dir=tmp_path / "logs",
        log_sources=(),
        feedback_dir=tmp_path / "feedback",
        lab_root_key=private_text(keys.roots["lab"]),
        auditor_root_key=private_text(keys.roots["auditor"]),
        lab_signing_key=None,
        lab_signing_certificate=None,
        push_drafts=False,
        auto_pull=False,
        anthropic_api_key=None,
        oidc_issuer=None,
        oidc_client_id=None,
        oidc_client_secret=None,
        signin_emails=None,
    )


@pytest.fixture
def config(tmp_path, clock) -> Config:
    repositories = tmp_path / "repositories"
    repositories.mkdir()
    return Config(
        data_dir=tmp_path / "product",
        run_mode="demo",
        names=dict(DEMO_NAMES),
        synthetic_logs=True,
        poll_seconds=0,
        file_roots=(repositories.resolve(),),
        now=clock,
    )


@dataclass(frozen=True)
class Member:
    """A person with a signing key of their own, certified by this server."""

    person: Person
    key: Ed25519PrivateKey
    signing_key: str
    certificate: str  # the JSON text a browser sends

    def sign(self, digest: str) -> str:
        return sign_digest(self.key, digest)


@pytest.fixture
def member(settings):
    """``member(INES)``: the key a browser would make for this person, certified as ``POST
    /sign/certificate`` certifies it, and so also in the log of issued certificates."""

    def make(person: Person) -> Member:
        key = Ed25519PrivateKey.generate()
        actor = {"username": person.username, "display_name": person.name}
        state, certificate = pv.issue_certificate(settings, person.party, public_text(key), actor)
        assert state == "ok", certificate
        return Member(person, key, public_text(key), json.dumps(certificate))

    return make


# ---------------------------------------------------------------- a local repository


@dataclass
class Repo:
    """A bare repository on disk, and a copy of its files to push from."""

    path: Path  # <file root>/<name>.git
    work: Path
    branch: str
    clock: Clock
    head: str = ""
    heads: list[str] = field(default_factory=list)  # every commit pushed, oldest first

    @property
    def url(self) -> str:
        return f"file://{self.path}"

    def git(self, *args: str, env: dict[str, str] | None = None) -> str:
        """git in the copy: for what ``push`` cannot do (a symlink, a submodule, a mode)."""
        clean = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.work.parent),
            "LC_ALL": "C",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
        }
        done = subprocess.run(
            ["git", *args],
            cwd=self.work,
            env=clean | (env or {}),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def push(
        self,
        files: dict[str, str | bytes | None],
        message: str,
        author: str = "Ines Moreau",
        *,
        branch: str | None = None,
    ) -> str:
        """Commit these files over the ones there and push. None removes a file. The commit's
        time is the clock's. Gives the commit id."""
        for name, content in files.items():
            path = self.work / name
            if content is None:
                path.unlink()
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        self.git("add", "--all")
        return self.commit(message, author, branch=branch)

    def commit(
        self, message: str, author: str = "Ines Moreau", *, branch: str | None = None
    ) -> str:
        """Commit what ``git`` staged, and push it."""
        when = self.clock().isoformat()
        person = {"NAME": author, "EMAIL": "author@example.invalid", "DATE": when}
        env = {f"GIT_{role}_{k}": v for role in ("AUTHOR", "COMMITTER") for k, v in person.items()}
        self.git("commit", "--quiet", "--allow-empty", "--message", message, env=env)
        sha = self.git("rev-parse", "HEAD")
        self.git("push", "--quiet", "origin", f"HEAD:refs/heads/{branch or self.branch}")
        if branch in (None, self.branch):
            self.head = sha
            self.heads.append(sha)
        return sha


@pytest.fixture
def repo(tmp_path, config, clock):
    """``repo(files)``: a new repository under the one folder ``config`` allows, with one
    commit of these files on ``main``."""

    def make(
        files: dict[str, str | bytes | None],
        message: str = "Add the audit plan",
        *,
        name: str = "subscription-use",
        branch: str = "main",
        author: str = "Ines Moreau",
    ) -> Repo:
        path = config.file_roots[0] / f"{name}.git"
        work = tmp_path / "work" / name
        work.mkdir(parents=True)
        made = Repo(path, work, branch, clock)
        made.git("init", "--quiet", "--bare", f"--initial-branch={branch}", str(path))
        made.git("init", "--quiet", f"--initial-branch={branch}")
        made.git("remote", "add", "origin", str(path))
        made.push(files, message, author)
        return made

    return make


# ---------------------------------------------------------------- the example plan


@dataclass(frozen=True)
class Example:
    """The example plan's three versions. ``example[1]`` holds the files of its commit."""

    versions: dict[int, dict[str, str]]
    plan_json: dict[int, bytes]  # what the build must give, byte for byte
    digests: dict[int, str]
    subjects: dict[int, str]
    plan_id: str = "subscription-use"

    def __getitem__(self, n: int) -> dict[str, str]:
        return dict(self.versions[n])


def read_example() -> Example:
    versions, raw = {}, {}
    for n in (1, 2, 3):
        folder = FIXTURES / "example" / f"v{n}"
        raw[n] = (folder / "plan.json").read_bytes()
        names = ("plan.yaml", "steps/sessions.py", "steps/summary.py", "demo/results.json")
        versions[n] = {name: (folder / name).read_bytes().decode() for name in names}
    return Example(
        versions,
        raw,
        {n: file_digest({"plan.json": content}) for n, content in raw.items()},
        {
            1: "Add the subscription-use audit plan",
            2: "Release the count of unsure sessions, raise the threshold to 0.8",
            3: "Count the share over labelled sessions only",
        },
    )


@pytest.fixture(scope="session")
def example() -> Example:
    return read_example()


@pytest.fixture(scope="session")
def built(example):
    """``built(1)``: what ``build.build`` gives for a version of the example, made from the
    fixture files, for the lanes that need a version before the build exists. ``places`` holds
    two entries only."""

    def make(n: int) -> Built:
        files, raw = example[n], example.plan_json[n]
        plan = decode(raw)
        return Built(
            raw=raw,
            digest=example.digests[n],
            plan_id=plan["plan_id"],
            title=plan["title"],
            files={k: v for k, v in files.items() if not k.startswith("demo/")},
            steps={"sessions": "steps/sessions.py", "summary": "steps/summary.py"},
            places={
                "nodes/1/config/code": ("plan.yaml", 21),
                "nodes/2/config/threshold": ("plan.yaml", 31),
            },
            step_count=len(plan["nodes"]),
            sample=files["demo/results.json"].encode(),
        )

    return make


# ---------------------------------------------------------------- a log source


def _call(number: int, when: datetime, who: str, session: str, tools: int, empty=False) -> str:
    """One line of the logging proxy: a request, an answer and ``tools`` tool calls."""
    asked = [] if empty else [{"role": "user", "content": f"Synthetic request {number}."}]
    answer = [] if empty else [{"type": "text", "text": f"Synthetic answer {number}."}]
    answer += [
        {"type": "tool_use", "id": f"t{number}-{i}", "name": "bash", "input": {"command": "true"}}
        for i in range(tools)
    ]
    return json.dumps(
        {
            "id": f"req-synthetic-{number:05}",
            "time": when.timestamp(),
            "who": who,
            "status": 200,
            "duration_s": 1.0,
            "path": "/v1/messages",
            "request_headers": {"x-claude-code-session-id": session},
            "request_raw": {"text": json.dumps({"model": "synthetic", "messages": asked})},
            "response_raw": {"text": json.dumps({"content": answer, "stop_reason": "end_turn"})},
        }
    )


def write_prod(folder: Path) -> None:
    """The counts of the seeded source ``prod``, which git ignores: November 2026 with 31
    sessions, 713 records and 252 requests; December with 28, 1,198 and 415. Two more
    sessions hold nothing to send. 9 Nov 2026, 13:17 to 27 Dec 2026, 16:22."""
    folder.mkdir(parents=True)
    lines: list[str] = []
    months = (
        (
            datetime(2026, 11, 9, 13, 17, tzinfo=UTC),
            datetime(2026, 11, 29, tzinfo=UTC),
            31,
            713,
            252,
        ),
        (
            datetime(2026, 12, 1, 8, tzinfo=UTC),
            datetime(2026, 12, 27, 16, 22, tzinfo=UTC),
            28,
            1198,
            415,
        ),
    )
    for first, last, sessions, records, requests in months:
        tools = records - 2 * requests  # each call is a request and an answer; the rest: tools
        for i in range(requests):
            session = i % sessions
            lines.append(
                _call(
                    len(lines),
                    first + (last - first) * i / (requests - 1),
                    f"agent-{session % 5 + 1}",
                    f"synthetic-{first:%m}-{session:02}",
                    tools // requests + (i < tools % requests),
                )
            )
    for i, when in enumerate(
        (datetime(2026, 11, 20, tzinfo=UTC), datetime(2026, 12, 12, tzinfo=UTC))
    ):
        lines.append(_call(len(lines), when, "agent-1", f"synthetic-empty-{i}", 0, empty=True))
    (folder / "live.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_plant(folder: Path) -> None:
    """The counts of the seeded source ``plant``: 13 sessions and 828 records, all in December
    2026, from 8 Dec to 26 Dec."""
    kinds = ("request", "response", "tool_call", "tool_result")
    first, last = datetime(2026, 12, 8, 9, tzinfo=UTC), datetime(2026, 12, 26, 6, 33, tzinfo=UTC)
    rows: dict[int, list[str]] = {}
    for i in range(828):
        session = i % 13
        written = rows.setdefault(session, [])
        when = first + (last - first) * i / 827
        record = {
            "stream": "proxy",
            "batch": 0,
            "offset": len(written),
            "agent_id": f"agt-demo-{session % 6 + 1}",
            "session_id": f"plant-synthetic-{session:02}",
            "ts": f"{when:%Y-%m-%dT%H:%M:%SZ}",
            "kind": kinds[i % 4],
            "content": f"Synthetic record {i}.",
        }
        written.append(json.dumps(record))
    for session, written in rows.items():
        records = folder / f"{session:02}-synthetic-run" / "records"
        records.mkdir(parents=True)
        (records / "synthetic.jsonl").write_text("\n".join(written) + "\n", encoding="utf-8")


def log_source(kind: str) -> LogSource:
    label = {"prod": "Prod Agent Logs", "plant": "Plant Logs"}[kind]
    return LogSource(
        id=kind,
        label=label,
        url="",
        header="",
        key=None,
        key_env="",
        folder=kind,
        kind="plant" if kind == "plant" else "proxy",
    )


@pytest.fixture
def logs(settings):
    """The settings with two synthetic log sources on disk, ``prod`` and ``plant``, whose
    counts by month the tests know."""
    write_prod(settings.logs_dir / "prod")
    write_plant(settings.logs_dir / "plant")
    return replace(settings, log_sources=(log_source("prod"), log_source("plant")))


# ---------------------------------------------------------------- two signed-in browsers


@dataclass(frozen=True)
class Site:
    lab: TestClient
    auditor: TestClient
    anyone: TestClient  # signed out
    app: FastAPI
    product: product.Product


USER_COOKIE = "test_user"


@pytest.fixture
def site(logs, config):
    """``site()``: a small application that holds the product alone, and three browsers on it.
    ``site(lab=Person(...))`` signs in someone else. No lifespan runs: nothing polls."""

    def make(lab: Person = INES, auditor: Person = SAMIR) -> Site:
        people = {p.party: p for p in (lab, auditor)}

        def user_of(request) -> dict[str, str] | None:
            who = people.get(request.cookies.get(USER_COOKIE, ""))
            if who is None:
                return None
            return {
                "username": who.username,
                "party": who.party,
                "display_name": who.name,
                "email": "",
            }

        app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
        made = product.create(lambda: logs, user_of, config)
        made.install(app)

        def browser(party: str | None) -> TestClient:
            client = TestClient(app, follow_redirects=False)
            if party:
                client.cookies.set(USER_COOKIE, party)
            return client

        return Site(browser("lab"), browser("auditor"), browser(None), app, made)

    return make


# ---------------------------------------------------------------- what a page was given


@dataclass(frozen=True)
class Drawn:
    template: str
    shell: object
    page: object
    message: object


class Pages(list):
    """What ``render.draw`` was asked to draw, newest last. The view-models are what the
    tests of the pages read; the HTML belongs to the templates."""

    @property
    def page(self):
        return self[-1].page

    @property
    def message(self) -> str | None:
        return self[-1].message.text if self[-1].message else None


@pytest.fixture
def pages(monkeypatch) -> Pages:
    """Every page the server draws from here on. No template is used: the answer is a stand-in
    that holds the whole view-model as text, so a test of the server passes or fails for the
    server alone. The templates have their samples."""
    seen = Pages()

    def record(env, template, shell, page, message=None, theme=render.DEFAULT_THEME) -> str:
        seen.append(Drawn(template, shell, page, message))
        return f"<!doctype html><main>{escape(repr((shell, page, message)))}</main>"

    monkeypatch.setattr(render, "draw", record)
    return seen


STAND_INS = {  # a page builder, and the sample that stands in for what it will return
    "home.home": "home-needs-l",
    "activity.activity": "activity-l",
    "help.how": "how-demo-a",
    "help.topic": "help-plan",
    "settings.settings": "settings-l",
    "settings.login": "login",
    "plans.plans": "plans-l",
    "connect.connect": "connect-form",
    "plan_settings.plan_settings": "plan-settings-l",
    "plan.explorer": "plan-proposed-l",
    "plan.versions": "versions-l",
    "plan.commit": "commit-build-l",
    "version.version": "version-changes-l",
    "runs.all_runs": "runs-a",
    "runs.plan_runs": "plan-runs-a",
    "new_run.new_run": "new-run-demo-l",
    "run.run": "result-demo-a",
    "data.data": "data-l",
}
TAB_SAMPLES = {"discussion": "discussion-l"}


@dataclass(frozen=True)
class Asked:
    builder: str  # "version.version"
    given: dict[str, Any]  # its arguments by name, without the context


@pytest.fixture
def asked(pages, monkeypatch) -> list[Asked]:
    """What the routes asked of the page builders, newest last. Each builder is replaced by its
    sample, so a test of a route does not depend on what the builder decides. ``pages``
    has what was then drawn."""
    from samples import SAMPLES

    seen: list[Asked] = []

    def stand_in(name: str, builder: Any, sample: str) -> Any:
        takes = inspect.signature(builder)

        def build(*args: Any, **more: Any) -> Any:
            given = takes.bind(*args, **more)
            given.apply_defaults()
            told = {key: value for key, value in given.arguments.items() if key != "ctx"}
            seen.append(Asked(name, told))
            wanted = TAB_SAMPLES.get(told.get("tab", ""), sample)
            return SAMPLES[wanted][2]

        return build

    for name, sample in STAND_INS.items():
        module, function = name.split(".")
        there = importlib.import_module(f"server.product.pages.{module}")
        monkeypatch.setattr(there, function, stand_in(name, getattr(there, function), sample))
    return seen


# ---------------------------------------------------------------- the example, driven


class Journey:
    """The example plan on a site, moved forward through the product's own addresses."""

    def __init__(self, site: Site, repo, example: Example, clock: Clock, member) -> None:
        self.site, self.example, self.clock = site, example, clock
        self.lab, self.auditor, self.product = site.lab, site.auditor, site.product
        self.make_repo, self.member = repo, member
        self.id, self.plan = example.plan_id, f"/plans/{example.plan_id}"
        self.repo: Repo | None = None
        self.keys: dict[str, Member] = {}

    def record(self):
        return self.product.store.plan(self.id)

    def connect(self, source: str | None = "prod") -> Journey:
        self.repo = self.make_repo(self.example[1], self.example.subjects[1])
        form = {"url": self.repo.url, "branch": "main", "folder": "/"}
        answer = self.lab.post("/connect", data=form)
        assert answer.status_code == 303, answer.text
        self.job = answer.headers["location"]
        self.product.sync.wait(self.job.rsplit("/", 1)[1])
        assert self.record() is not None, self.product.sync.job(self.job.rsplit("/", 1)[1], INES)
        # ``source`` is kept for its callers: a plan has no data source of its own any more, a
        # run names it when it starts (``run``).
        return self

    def push(self, n: int | dict, subject: str | None = None) -> str:
        """Push a version of the example, or some files, and look for it. The check's code."""
        self.clock.tick(600)
        assert self.repo is not None
        if isinstance(n, int):
            self.repo.push(self.example[n], subject or self.example.subjects[n])
        else:
            self.repo.push(n, subject or "Change the plan")
        answer = self.lab.post(f"{self.plan}/check")
        assert answer.status_code == 303
        return answer.headers["location"].partition("m=")[2]

    def review(self, n: int, *lines: tuple[str, int, str]) -> Journey:
        """Start the auditor's review of version ``n``, with these pending comments."""
        self.clock.tick(60)
        base = f"{self.plan}/versions/{n}"
        answer = self.auditor.post(f"{base}/review")
        assert answer.status_code == 303, answer.text
        for file, line, body in lines:
            form = {"file": file, "line": str(line), "body": body}
            answer = self.auditor.post(f"{base}/review/comments", data=form)
            assert answer.status_code == 303, answer.text
        return self

    def finish(self, n: int, outcome: str = "comment", body: str = ""):
        """The answer to the auditor who sends the review: "comment" or "changes"."""
        self.clock.tick(60)
        form = {"outcome": outcome, "body": body}
        return self.auditor.post(f"{self.plan}/versions/{n}/review/finish", data=form)

    def sign(self, party: str, n: int, body: str = ""):
        """The answer of the server to this party's signature on version ``n``. The auditor's is
        "Approve and sign": a review is started when none is in progress, and ``body`` is its
        overall comment."""
        self.clock.tick(60)
        person = INES if party == "lab" else SAMIR
        self.keys.setdefault(party, self.member(person))
        key, digest = self.keys[party], self.product.store.version(self.id, n).digest
        given = {
            "digest": digest,
            "signature": key.sign(digest),
            "certificate": key.certificate,
        }
        browser = self.lab if party == "lab" else self.auditor
        if party == "auditor":
            given["review"] = {"body": body}
            if self.product.store.pending(self.id, n, SAMIR) is None:
                browser.post(f"{self.plan}/versions/{n}/review")
        return browser.post(f"{self.plan}/versions/{n}/signature", json=given)

    def agree(self, n: int = 1) -> Journey:
        for party in ("lab", "auditor"):
            answer = self.sign(party, n)
            assert answer.status_code == 200, answer.text
        return self

    def run(self, period: str = "2026-12") -> str:
        """The address of a new run, "/plans/subscription-use/runs/1"."""
        self.clock.tick(60)
        answer = self.lab.post(f"{self.plan}/runs/new", data={"period": period})
        assert answer.status_code == 303, answer.text
        return answer.headers["location"]


@pytest.fixture
def journey(site, repo, example, clock, member) -> Journey:
    return Journey(site(), repo, example, clock, member)
