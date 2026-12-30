"""The whole journey, on the whole server (``server.app``): two people who sign in, one local
repository, real git, real builds, real signatures with test keys, and simulated runs over
synthetic logs. They move with the links and the forms of the pages, as a browser without
scripts would; only a signature is posted by the test, because a browser makes it in a script.
"""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urljoin, urlsplit

import pytest
from conftest import INES, SAMIR
from fastapi.testclient import TestClient
from pages_html import Node, parse, rules
from test_product_addresses import OLD

from server import app as web
from server import product as product_app
from server.auth import Account, hash_password, save_account
from server.product import store as storage

LINE = "Count the share over labelled sessions, and say so in the meaning."
OTHER = "Say which month this covers."
REQUEST = "The share divides by every session, also those the model could not label."
ANSWER = "Version 2 counts them apart."


class Browser:
    """A person: the page in front of them, and what they can press on it."""

    def __init__(self, name: str) -> None:
        self.http = TestClient(web.app, follow_redirects=False)
        self.at = "/"
        self.page: Node
        self.go("/")
        assert urlsplit(self.at).path == "/login"
        self.press("Sign in", username=name, password="only-for-tests")
        assert self.at == "/"

    def go(self, address: str) -> Browser:
        """Open an address and follow its redirects, as a browser does."""
        for _ in range(5):
            answer = self.http.get(address)
            if answer.status_code not in (301, 303):
                break
            address = answer.headers["location"]
        assert answer.status_code == 200, (address, answer.status_code)
        self.at, self.page = address, parse(answer.text)
        assert rules(self.page) == [], address
        return self

    @property
    def text(self) -> str:
        return self.page.one("main").text

    @property
    def message(self) -> str:
        return " ".join(node.text for node in self.page.all(cls="message"))

    @property
    def pills(self) -> list[str]:
        return [node.text for node in self.page.one("main").all(cls="pill")]

    def follow(self, text: str) -> Browser:
        """The link that says exactly this, or whose name starts so: a row, a card or a tab."""
        links = [a for a in self.page.all("a") if a.text == text] or [
            a for a in self.page.one("main").all("a") if a.text.startswith(text)
        ]
        assert links, (self.at, text, [a.text for a in self.page.all("a")])
        assert len({a.attrs["href"] for a in links}) == 1, (self.at, text)
        return self.go(urljoin(self.at, links[0].attrs["href"]).partition("#")[0])

    def button(self, text: str, near: str = "") -> tuple[str, dict[str, str]]:
        """The address and the fields of the form of this button, as the page has them. ``near``:
        a text of the thread or the file the form is in."""

        def around(form: Node) -> str:
            at = form
            while at is not None and not {"thread", "file"} & set(at.classes):
                at = at.parent
            return at.text if at else form.text

        forms = [
            (form, button)
            for form in self.page.all("form")
            for button in form.all("button")
            if button.text == text and near in around(form)
        ]
        assert forms, (self.at, text)
        form, button = forms[0]
        fields = {
            field.attrs["name"]: field.attrs.get("value") or ""
            for field in form.all("input")
            if field.attrs.get("name")
            and (field.attrs.get("type") not in ("radio", "checkbox") or "checked" in field.attrs)
        }
        fields |= {area.attrs["name"]: area.raw for area in form.all("textarea")}
        if button.attrs.get("name"):
            fields[button.attrs["name"]] = button.attrs.get("value") or ""
        return urljoin(self.at, form.attrs.get("action") or self.at), fields

    def press(self, text: str, near: str = "", **typed: str) -> Browser:
        address, fields = self.button(text, near)
        assert set(typed) <= set(fields) | {"source", "period", "outcome"}, (self.at, fields)
        answer = self.http.post(address, data=fields | typed)
        assert answer.status_code == 303, (address, answer.status_code, parse(answer.text).text)
        return self.go(answer.headers["location"].partition("#")[0])


@pytest.fixture
def server(logs, config, clock, monkeypatch):
    """The real application on a state folder of its own. ``start()`` makes a new server on the
    same folder, as a restart does: it takes the folder and mends it, but nothing polls."""
    for person in (INES, SAMIR):
        hashed = hash_password("only-for-tests")
        save_account(
            logs.accounts_file, Account(person.username, person.party, person.name, hashed)
        )
    monkeypatch.setattr(web, "settings", logs)
    it = SimpleNamespace(clock=clock, config=config, product=None)

    def start() -> None:
        stop()
        it.product = product_app.create(
            lambda: web.settings, lambda request: web.user_of(request), replace(config)
        )
        it.product.start()
        for name, part in vars(it.product).items():  # the routes hold the server's own product
            monkeypatch.setattr(web.product, name, part)

    def stop() -> None:
        if it.product is not None:
            it.product.stop()
            it.product = None

    it.start, it.stop = start, stop
    start()
    yield it
    stop()


@dataclass
class Signer:
    """What the script of the signing dialog sends for one person."""

    server: SimpleNamespace
    member: object
    browser: Browser
    plan_id: str

    def __call__(self, n: int, body: str | None = None):
        record = self.server.product.store.version(self.plan_id, n)
        given = {
            "digest": record.digest,
            "signature": self.member.sign(record.digest),
            "certificate": self.member.certificate,
        }
        if body is not None:
            given["review"] = {"body": body}
        return self.browser.http.post(f"/plans/{self.plan_id}/versions/{n}/signature", json=given)


def test_the_whole_journey(server, repo, example, member):
    lab, auditor = Browser("ines"), Browser("samir")
    made = repo(example[1], example.subjects[1])
    lab_signs = Signer(server, member(INES), lab, example.plan_id)
    auditor_signs = Signer(server, member(SAMIR), auditor, example.plan_id)
    plan = f"/plans/{example.plan_id}"

    def later(seconds: int = 60) -> None:
        server.clock.tick(seconds)

    def push(files, subject: str) -> str:
        later(600)
        return made.push(files, subject)

    # 1. The lab connects its repository: the page is then the plan's, which says so. The
    #    auditor is asked to act.
    assert auditor.page.one("h1").text == "Nothing to review yet"
    assert lab.page.one("h1").text == "Connect your plan repository"
    lab.follow("Connect a repository")
    lab.press("Connect repository", url=made.url)
    server.product.sync.wait(lab.at.rsplit("/", 1)[1])
    lab.go(lab.at)
    assert "Connected. Version 1 is built." in lab.text
    assert urlsplit(lab.at).path == plan
    assert auditor.go("/").page.one("h1").text == "1 thing needs you"
    assert "Northwind Labs proposes version 1" in auditor.text

    # 2. The lab signs version 1. The auditor writes two comments that the lab cannot see
    #    until the review is finished, with a request for changes.
    later()
    assert "Version 1 is proposed. Yours to sign." in lab.text
    lab.follow("Version 1")  # the line above the explorer leads to the review
    assert urlsplit(lab.at).path == f"{plan}/versions/1"
    answer = lab_signs(1)
    assert answer.status_code == 200
    assert "Signed. Waiting for Halden Assurance to sign." in answer.json()["message"]
    auditor.follow("Version 1")
    assert urlsplit(auditor.at).path == f"{plan}/versions/1"
    later()
    auditor.press("Start review")
    assert urlsplit(auditor.at).path == f"{plan}/versions/1"  # the files are in Changes
    for near, line, body in (("summary.py", "10", LINE), ("plan.yaml", "3", OTHER)):
        later()
        auditor.press("Add to review", near=near, line=line, body=body)
        assert body in auditor.text
    assert "2 pending comments" in auditor.text
    for path in ("", "?show=all", "/discussion"):
        shown = lab.go(f"{plan}/versions/1{path}").text
        assert LINE not in shown and OTHER not in shown and "pending" not in shown
    assert "pending" not in lab.go("/activity").text
    auditor.follow("Finish review")
    later()
    auditor.press("Send comments", outcome="changes", body=REQUEST)
    assert "Changes requested on version 1." in auditor.message

    # 3. No signature while the request is open, from either. The lab answers in a thread.
    lab.go("/")
    assert "Halden Assurance requested changes on version 1" in lab.text
    lab.go(f"{plan}/versions/1")
    assert "Changes requested" in lab.pills and REQUEST in lab.text
    for sign in (lab_signs, lambda n: auditor_signs(n, "")):
        refused = sign(1)
        assert (refused.status_code, refused.json()["ok"]) == (409, False)
    lab.follow("Discussion, 2 open")
    assert LINE in lab.text and OTHER in lab.text
    later()
    lab.press("Reply", near=LINE, body=ANSWER)
    assert ANSWER in lab.text
    assert ANSWER in auditor.go(f"{plan}/versions/1/discussion").text

    # 4. A push makes version 2, which answers the request. The open comments are on it. A
    #    commit that does not build is the lab's to see.
    push(example[2], example.subjects[2])
    lab.go(f"{plan}/versions").press("Check for new commits")
    assert "Built version 2." in lab.text
    first = auditor.go(f"{plan}/versions/1")
    assert "Replaced" in first.pills and "Answered by version 2" in first.text
    assert LINE in auditor.go(f"{plan}/versions/2/discussion").text and OTHER in auditor.text
    broken = example[2]["plan.yaml"].replace("steps/sessions.py", "steps/none.py")
    bad = push({"plan.yaml": broken}, "Match customer names")
    lab.go(f"{plan}/versions").press("Check for new commits")
    lab.follow(f"Commit {bad[:7]}")
    assert "steps/none.py" in lab.text
    assert auditor.http.get(f"{plan}/commits/{bad}").status_code == 404
    for path in ("/", "/plans", plan, f"{plan}/versions", f"{plan}/versions/2", "/activity"):
        html = auditor.http.get(path).text
        for word in (bad[:7], "Match customer names", "none.py", "did not build"):
            assert word not in html, (path, word)
    push(example[2], "Go back to the files that build")
    lab.go(f"{plan}/versions").press("Check for new commits")

    # 5. The lab signs, the auditor approves and signs, and every page says "Agreed".
    later()
    lab.go(f"{plan}/versions/2")
    assert lab_signs(2).status_code == 200
    auditor.go(f"{plan}/versions/2").press("Start review")
    later()
    assert auditor_signs(2, "This answers it.").status_code == 200
    for who in (lab, auditor):
        for path in (plan, f"{plan}/versions", f"{plan}/versions/2", f"{plan}/versions/2?show=all"):
            assert "Agreed" in who.go(path).pills, path
        assert "v2 agreed" in who.go("/plans").text  # the list of plans names a version by its tag
    assert "This answers it." in lab.go(f"{plan}/versions/2/discussion").text

    # 6. Two simulated runs over December 2026.
    for number in (1, 2):
        later()
        auditor.go(plan).follow("New run")
        auditor.press("Start simulated run", period="2026-12")
        assert urlsplit(auditor.at).path == f"{plan}/runs/{number}"
        assert auditor.page.one("h1").text == f"Run {number}"
        assert "Simulated" in auditor.pills and "28" in auditor.text
        assert "was attested" not in auditor.text and "was verified" not in auditor.text
    # One page a run: its five stages stand under its output, each with its state in a word.
    states = [node.text for node in auditor.page.one("main").all(cls="stage-state")]
    assert states == ["Done", "Not done", "Not done", "Simulated", "Not done"]
    report = auditor.go(f"{plan}/runs/2").http.get(f"{plan}/runs/2/report.json").json()
    assert report["simulated"] is True

    # 7. Version 3 is proposed over version 2, which still runs. The auditor requests changes,
    #    then withdraws.
    push(example[3], example.subjects[3])
    lab.go(f"{plan}/versions").press("Check for new commits")
    assert "Version 2 is agreed and still runs. Version 3 is yours to sign." in lab.go(plan).text
    assert "Version 3 is proposed and does not run yet." in lab.follow("New run").text
    auditor.go(plan).follow("Version 3")
    auditor.press("Start review").follow("Finish review")
    later()
    auditor.press("Send comments", outcome="changes", body="One more thing.")
    assert lab_signs(3).status_code == 409
    later()
    auditor.press("Withdraw request")
    assert "Request withdrawn. Version 3 can be signed again." in auditor.message
    assert "Yours to sign" in lab.go(f"{plan}/versions/3").text

    # 8. The newest commit goes back to version 2.
    push(example[2], "Go back")
    lab.go(f"{plan}/versions").press("Check for new commits")
    for who in (lab, auditor):
        assert "Not agreed" in who.go(f"{plan}/versions/3").pills
        assert "goes back to version 2" in who.text
        assert "Agreed" in who.go(f"{plan}/versions/2").pills

    # 9. Activity holds each act once, in order. What is the lab's alone is not the auditor's.
    acts = f"""
Ines Moreau connected Subscription use.
Northwind Labs proposed version 1.
Ines Moreau signed version 1 for Northwind Labs.
Samir Haddad requested changes on version 1.
Northwind Labs proposed version 2. It replaces version 1.
Commit {bad[:7]} did not build.
Ines Moreau signed version 2 for Northwind Labs.
Samir Haddad approved and signed version 2 for Halden Assurance.
Version 2 is agreed. Both organisations signed it.
Samir Haddad started simulated run 1 over December 2026.
Simulated run 1 finished with 4 values.
Samir Haddad started simulated run 2 over December 2026.
Simulated run 2 finished with 4 values.
Northwind Labs proposed version 3.
Samir Haddad requested changes on version 3.
Samir Haddad withdrew the request for changes on version 3.
Northwind Labs went back to version 2. The proposal of version 3 ended.
""".strip().splitlines()
    for who in (lab, auditor):
        rows = [node.text for node in who.go("/activity").page.all(cls="act-text")][::-1]
        wanted = [act for act in acts if who is lab or "did not build" not in act]
        assert len(rows) == len(wanted)
        for row, act in zip(rows, wanted, strict=True):
            assert row.startswith(act), (row, act)

    # 10. The old addresses, then a new server on the same folder: the same pages.
    run = server.product.store.run_of(example.plan_id, 1)
    for old, _ in OLD:  # where each leads is in test_product_addresses.py
        for who in (lab, auditor):
            old = old.format(plan=plan, run=run)
            assert who.http.get(old).status_code == 301, old
            if not old.endswith(".json"):
                who.go(old)
                assert not re.search(r"/reviews/|/new-run|/plan-runs/|view=", who.at), who.at
    paths = ["/", "/plans", plan, f"{plan}/versions", f"{plan}/runs", "/plan-runs", "/activity"]
    paths += [
        f"{plan}/versions/{n}{t}" for n in (1, 2, 3) for t in ("", "?show=all", "/discussion")
    ]
    paths += [f"{plan}?v={n}&item={item}" for n in (1, 2, 3) for item in ("data", "file-plan-json")]
    paths += [f"{plan}/runs/1", f"{plan}/runs/2", "/data"]
    before = [(who.go(path).text, path) for who in (lab, auditor) for path in paths]
    server.start()
    assert [(who.go(path).text, path) for who in (lab, auditor) for path in paths] == before


# ---------------------------------------------------------------- a kill between any two writes


class Killed(Exception):
    """The process is gone: nothing it would write after this reaches the disk."""


class Power:
    """Every way the product changes its state folder, counted. After ``left`` changes the
    server is dead: this change and each later one fails."""

    def __init__(self, monkeypatch, root: Path) -> None:
        self.root, self.left, self.used = root, None, 0
        for owner, name in ((storage.os, "replace"), (storage.os, "rename"), (Path, "unlink")):
            monkeypatch.setattr(owner, name, self.counted(getattr(owner, name)))
        kept = storage.activity.Activity.add
        monkeypatch.setattr(storage.activity.Activity, "add", self.counted(kept, always=True))

    def counted(self, act, always: bool = False):
        def change(*given, **more):
            path = "" if always else str(given[-1] if len(given) > 1 else given[0])
            ours = always or (path.startswith(str(self.root)) and "/.tmp-" not in path)
            if ours and "repo.git" not in path and "/connect/" not in path:
                if self.left is not None and self.used >= self.left:
                    raise Killed
                self.used += 1
            return act(*given, **more)

        return change


def state_of(server, plan_id: str) -> dict:
    """What people have done, without the times."""
    store = server.product.store
    (plan,) = store.plans()[0]
    told = {"versions": [v.n for v in plan.versions], "agreed": [a.n for a in plan.agreed]}
    told["commits"] = sorted((c.sha, c.result) for c in store.commits(plan_id))
    told["signed"] = {v.n: sorted(store.signed_by(plan_id, v.n)) for v in plan.versions}
    told["pending"] = [(p.n, [c.body for c in p.comments]) for p in store.pendings(plan_id)]
    told["proposals"] = [
        (
            [(e.kind, e.n) for e in one.events],
            [(t.open, [c.body for c in t.comments]) for t in one.threads],
        )
        for one in store.proposals(plan_id)
    ]
    rows = Browser("ines").go("/activity").page.all(cls="act-text")
    told["activity"] = [node.text for node in rows]
    return told


def test_a_kill_between_any_two_writes_loses_nothing(server, repo, example, member, monkeypatch):
    """Steps 2 to 5 again. Each act is done once in full; then, from the same start, once for
    each of its writes with the server killed there. A new server on what was left draws every
    page for both. It then holds the act whole, or the person does it again and it is whole:
    nothing is lost, and nothing is there twice."""
    power = Power(monkeypatch, server.config.data_dir)
    made, plan = repo(example[1], example.subjects[1]), f"/plans/{example.plan_id}"
    lab, auditor = Browser("ines"), Browser("samir")
    lab_signs = Signer(server, member(INES), lab, example.plan_id)
    auditor_signs = Signer(server, member(SAMIR), auditor, example.plan_id)
    lab.go("/connect").press("Connect repository", url=made.url)
    server.product.sync.wait(lab.at.rsplit("/", 1)[1])
    lab.go(lab.at)
    broken = {"plan.yaml": example[2]["plan.yaml"].replace("steps/sessions.py", "steps/none.py")}
    one, two = f"{plan}/versions/1", f"{plan}/versions/2"
    line = {"file": "steps/summary.py", "line": "10", "body": LINE}
    finished = {"outcome": "changes", "body": REQUEST}

    def thread() -> str:
        (proposal,) = server.product.store.proposals(example.plan_id)
        return proposal.threads[0].id

    acts = [
        ("sign 1", None, lambda: lab_signs(1)),
        ("review 1", None, lambda: auditor.http.post(f"{one}/review")),
        ("comment", None, lambda: auditor.http.post(f"{one}/review/comments", data=line)),
        ("changes", None, lambda: auditor.http.post(f"{one}/review/finish", data=finished)),
        (
            "reply",
            None,
            lambda: lab.http.post(f"{one}/threads/{thread()}/replies", data={"body": ANSWER}),
        ),
        ("broken", broken, lambda: lab.http.post(f"{plan}/check")),
        ("version 2", example[2], lambda: lab.http.post(f"{plan}/check")),
        ("sign 2", None, lambda: lab_signs(2)),
        ("review 2", None, lambda: auditor.http.post(f"{two}/review")),
        ("approve", None, lambda: auditor_signs(2, "This answers it.")),
    ]
    root, kept = server.config.data_dir, server.config.data_dir.parent / "kept"
    pages = ["/", "/plans", plan, f"{plan}/versions", "/activity"]
    kills = {}
    for name, files, act in acts:
        server.clock.tick(600)
        if files:
            made.push(files, f"Change for {name}")
        lab.go(plan), auditor.go(plan)
        server.stop()
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(root, kept)
        server.start()
        before, power.used = state_of(server, example.plan_id), 0
        assert act().status_code in (200, 303), name
        writes, whole = power.used, state_of(server, example.plan_id)
        assert writes and whole != before, name
        kills[name] = writes
        for at in range(writes):
            server.stop()
            shutil.rmtree(root)
            shutil.copytree(kept, root)
            server.start()
            power.used, power.left = 0, at
            answer = act()
            assert answer.status_code == 500, (name, at)
            server.stop()  # what it writes when it leaves is lost too
            power.left = None
            server.start()
            for who in (lab, auditor):
                for page in [*pages, *(f"{plan}/versions/{n}/discussion" for n in whole["signed"])]:
                    assert who.http.get(page).status_code in (200, 404), (name, at, page)
                for page in pages:
                    who.go(page)
            if state_of(server, example.plan_id) != whole:
                assert act().status_code in (200, 303), (name, at)
            assert state_of(server, example.plan_id) == whole, (name, at)
    assert server.product.store.plan(example.plan_id).agreed[-1].n == 2
    assert sum(kills.values()) > 20, kills
