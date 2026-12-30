"""A state folder of the first round becomes one of this round. The
folder is ``fixtures/state-v1``: synthetic, in the formats the first round wrote."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest
from conftest import INES, SAMIR
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import product
from server.product import migrate as module
from server.product.models import Person
from server.product.review import version_state
from server.product.runs import Runs
from server.product.signing import Signing
from server.product.store import BACKUP, Store

OLD = Path(__file__).resolve().parent / "fixtures" / "state-v1"
ID = "subscription-use"
FIRST, SECOND, THIRD = (  # the first two began in the same second
    "20261228T110900Z-3f2b1c",
    "20261228T110900Z-a1b2c3",
    "20261228T111400Z-0d9e8f",
)
LINE = (
    "product: state moved to snoopy-state/v2: 2 plans, 3 proposals, 3 runs. 2 files could not"
    " be read. The old files are in backup-v1."
)


def files(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and path.name != "server.lock"
    }


def old_folder(target: Path) -> None:
    """The fixture as the first round left it: its ``ran/`` is ``runs/``, a name git ignores."""
    shutil.copytree(OLD, target)
    (target / "ran").rename(target / "runs")


def old_files() -> dict[str, bytes]:
    return {name.replace("ran/", "runs/", 1): content for name, content in files(OLD).items()}


@pytest.fixture
def folder(config) -> Path:
    old_folder(config.data_dir)
    return config.data_dir


@pytest.fixture
def moved(folder, config):
    store = Store(folder, config.now)
    assert store.open(wait=0)
    yield store
    store.close()


def old_review(k: int) -> dict:
    return json.loads((OLD / "plans" / ID / "reviews" / f"{k}.json").read_bytes())


# ---------------------------------------------------------------- what is in the new records


def test_the_start_says_in_one_line_what_was_moved(moved):
    assert moved.moved.line == LINE
    assert json.loads((moved.root / "format.json").read_bytes()) == {"format": "snoopy-state/v2"}
    assert not list(moved.root.glob("plans/*/reviews"))


@pytest.mark.parametrize("k", [1, 2, 3])
def test_every_old_event_is_told_in_order(moved, k):
    old, new = old_review(k), moved.proposal(ID, k)
    assert [(e.id, e.at) for e in new.events] == [(e["id"], e["at"]) for e in old["events"]]
    for was, now in zip(old["events"], new.events, strict=True):
        assert now.by == (Person(**was["by"]) if was["by"] else None)
        if was["kind"] != "request":
            assert (now.kind, now.body, now.commit) == (was["kind"], was["body"], was["commit"])
            assert (now.replaces, now.author, now.party) == (
                was["replaces"],
                was["author"],
                was["party"],
            )
            assert now.thread == was["thread"] and now.review is now.request is None
            continue
        said = next(one for one in new.reviews if one.id == now.review)
        assert (now.kind, now.n, now.body) == ("reviewed", was["n"], "")
        assert (said.n, said.by, said.body) == (was["n"], now.by, was["body"])
        assert (said.started, said.finished, said.outcome) == (was["at"], was["at"], "changes")
        assert said.old and said.threads == () and said.token == ""
    for name in ("title", "description", "author", "base", "current", "opened"):
        assert getattr(new, name) == old[name]


@pytest.mark.parametrize("k", [1, 2, 3])
def test_every_thread_and_reply_is_there(moved, k):
    old, new = old_review(k)["threads"], moved.proposal(ID, k).threads
    assert [(t.id, t.file, t.line, t.text, t.n, t.open) for t in new] == [
        (t["id"], t["file"], t["line"], t["text"], t["n"], t["open"]) for t in old
    ]
    for was, now in zip(old, new, strict=True):
        assert [(c.id, c.at, c.by.name, c.body) for c in now.comments] == [
            (c["id"], c["at"], c["by"]["name"], c["body"]) for c in was["comments"]
        ]
        assert now.review is None


def test_a_comment_is_on_the_version_that_was_proposed_when_it_was_written(moved):
    """The old record did not say which."""
    first, second, third = moved.proposals(ID)
    assert [(e.kind, e.n) for e in first.events if e.kind in ("thread", "comment")] == [
        ("thread", 2),
        ("comment", 2),
    ]
    assert {e.n for e in second.events if e.kind in ("thread", "resolved")} == {3}
    assert {e.n for e in third.events} == {3}


def test_what_became_of_each_request(moved):
    first, second, third = moved.proposals(ID)
    ends = [(q.id, q.n, q.state, q.ended_how, q.answered_by) for q in first.requests]
    assert ends == [
        ("q1", 1, "ended", "newer_request", None),
        ("q2", 1, "answered", "version", 2),
        ("q3", 2, "withdrawn", "signed", None),
    ]
    withdrawn = first.requests[2]
    signed = next(e for e in first.events if e.kind == "signed" and e.party == "auditor")
    assert (withdrawn.ended_by, withdrawn.ended_at) == (SAMIR, signed.at)
    (reverted,) = second.requests
    assert (reverted.state, reverted.ended_how) == ("ended", "reverted")
    (waiting,) = third.requests
    assert (waiting.state, waiting.ended_at, waiting.ended_how) == ("open", None, "")
    assert all(q.review == f"r{q.id[1:]}" for p in (first, second, third) for q in p.requests)


def test_the_state_of_each_version(moved):
    plan, proposals = moved.plan(ID), moved.proposals(ID)
    states = {n: version_state(plan, proposals, n).kind for n in (1, 2, 3)}
    assert states == {1: "replaced", 2: "agreed", 3: "changes"}
    assert version_state(plan, proposals, 2).signed == {"lab", "auditor"}


def test_a_plan_keeps_everything_and_gains_its_counters(moved):
    old = json.loads((OLD / "plans" / ID / "plan.json").read_bytes())
    new = json.loads((moved.root / "plans" / ID / "plan.json").read_bytes())
    assert new.pop("proposals") == old.pop("reviews") == [1, 2, 3]
    assert (new.pop("last_run"), new.pop("schema"), old.pop("schema")) == (
        3,
        "snoopy-plan/v2",
        "snoopy-plan/v1",
    )
    assert new == old
    assert moved.plan("session-lengths").last_run == 0


def test_runs_are_numbered_by_their_start_and_change_in_nothing_else(moved):
    for number, run_id in enumerate((FIRST, SECOND, THIRD), 1):
        old = json.loads((OLD / "ran" / run_id / "run.json").read_bytes())
        new = json.loads((moved.root / "runs" / run_id / "run.json").read_bytes())
        assert new.pop("number") == number and moved.run_of(ID, number) == run_id
        assert (old.pop("schema"), new.pop("schema")) == ("snoopy-run/v1", "snoopy-run/v2")
        assert new == old
    assert moved.take_run_number(ID) == 4


def test_the_runs_are_read_and_the_signatures_still_verify(moved, settings, config):
    trusted = replace(settings, trust_file=OLD / "ran" / SECOND / "trust.json")
    signing = Signing(moved, lambda: trusted, config)
    held = signing.signatures(ID, 2)
    assert {party: made.by for party, made in held.items()} == {"lab": INES, "auditor": SAMIR}
    runs = Runs(moved, signing, lambda: trusted, config)
    assert [(run.number, run.status) for run in runs.list(ID)] == [
        (3, "interrupted"),
        (2, "completed"),
        (1, "completed"),
    ]
    assert runs.broken(runs.run(SECOND)) == ()
    assert signing.heal(ID) is False  # nothing was lost on the way


def test_nothing_else_is_written(moved):
    """Versions, their signatures and the commits, byte for byte."""
    before, after = old_files(), files(moved.root)
    rewritten = ("plan.json", "run.json", "format.json")
    for name, content in before.items():
        path = Path(name)
        if "reviews" in path.parts or (path.name in rewritten and "versions" not in path.parts):
            continue
        if path.name != "plan.json" or "versions" in path.parts or "plan" in path.parts:
            assert after[name] == content, name


def test_what_cannot_be_read_stays_as_it_was(moved):
    for name in ("plans/weekly-totals/plan.json",):
        assert (moved.root / name).read_bytes() == (OLD / name).read_bytes()
    kept = moved.root / "plans" / "session-lengths" / "proposals" / "1.json"
    assert kept.read_bytes() == (OLD / "plans/session-lengths/reviews/1.json").read_bytes()
    plans, unreadable = moved.plans()
    assert [plan.plan_id for plan in plans] == ["session-lengths", ID] and unreadable == 1
    assert moved.proposal("session-lengths", 1) is None


def test_activity_tells_the_past(moved):
    told, more = moved.activity.read(INES, plan_id=ID, limit=100)
    assert more is None
    kinds = [(one.group, one.kind) for one in reversed(told)]
    assert kinds.count(("reviews", "requested")) == 5
    assert kinds[:2] == [("versions", "connected"), ("versions", "proposed")]
    assert ("versions", "not_built") in kinds and ("reviews", "withdrew") not in kinds
    assert [one.run for one in told if one.kind == "started"] == [3, 2, 1]
    assert [(one.kind, one.stage) for one in told if one.key.endswith("ended")][0] == (
        "interrupted",
        4,
    )
    assert all(one.simulated for one in told if one.group == "runs")
    assert "source" not in {one.kind for one in told}  # its time was never recorded
    seen = moved.activity.read(SAMIR, plan_id=ID, limit=100)[0]
    assert [one for one in told if one.seen_by == "both"] == seen
    assert len(told) - len(seen) == 1


# ---------------------------------------------------------------- safe to interrupt, to repeat


def test_the_backup_is_the_old_files(moved):
    kept, old = files(moved.root / BACKUP), old_files()
    assert set(kept) == {
        name
        for name in old
        if name == "format.json"
        or (name.endswith("/plan.json") and name.count("/") == 2)
        or "/reviews/" in name
        or name.endswith("/run.json")
    }
    assert all(old[name] == content for name, content in kept.items())
    assert (moved.root / BACKUP).stat().st_mode & 0o777 == 0o700
    assert (moved.root / BACKUP / "format.json").stat().st_mode & 0o777 == 0o600


def test_a_second_start_changes_no_file(moved, config):
    moved.close()
    before = {p: p.stat().st_mtime_ns for p in moved.root.rglob("*") if p.name != "server.lock"}
    again = Store(moved.root, config.now)
    assert again.open(wait=0) and again.moved is None
    again.close()
    assert before == {
        p: p.stat().st_mtime_ns for p in moved.root.rglob("*") if p.name != "server.lock"
    }


class Killed(BaseException):
    """Not an Exception: nothing on the way may catch it."""


def test_a_start_killed_after_any_write_is_done_again_from_the_same_bytes(
    config, monkeypatch, tmp_path
):
    def start(root: Path) -> None:
        store = Store(root, config.now)
        try:
            assert store.open(wait=0)
        finally:
            store.close()

    whole = tmp_path / "whole"
    old_folder(whole)
    writes, real = [], module.write_file

    def counted(path, data):
        writes.append(path)
        real(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(module, "write_file", counted)
        start(whole)
    wanted = files(whole)
    assert len(writes) > 15 and writes[-1].name == "format.json"

    for at in range(len(writes)):
        root, left = tmp_path / f"killed-{at}", [at]
        old_folder(root)

        def dying(path, data, left=left):
            if not left[0]:
                raise Killed
            left[0] -= 1
            real(path, data)

        with monkeypatch.context() as patch:
            patch.setattr(module, "write_file", dying)
            with pytest.raises(Killed):
                start(root)
        assert json.loads((root / "format.json").read_bytes()) == {"format": "snoopy-state/v1"}
        start(root)
        assert files(root) == wanted, f"killed before write {at}: {writes[at].name}"
        shutil.rmtree(root)


def test_a_start_killed_before_it_tidied_leaves_nothing_of_the_old_reviews(
    folder, config, monkeypatch
):
    real = shutil.rmtree

    def die(path, *args, **more):
        if Path(path).name == "reviews":
            raise Killed
        real(path, *args, **more)

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "rmtree", die)
        with pytest.raises(Killed):
            module.migrate(folder)
    assert json.loads((folder / "format.json").read_bytes()) == {"format": "snoopy-state/v2"}
    assert list(folder.glob("plans/*/reviews"))
    store = Store(folder, config.now)
    assert store.open(wait=0) and not list(folder.glob("plans/*/reviews"))
    assert len(store.proposals(ID)) == 3
    store.close()


def test_old_files_put_back_by_hand_are_moved_again_with_what_was_done_since(moved, config):
    """Somebody went back to the first round, worked, and came forward again."""
    moved.close()
    root, saved = moved.root, moved.root / BACKUP
    for path in [p for p in saved.rglob("*") if p.is_file()]:
        target = root / path.relative_to(saved)
        target.parent.mkdir(exist_ok=True)
        shutil.copy(path, target)
    for folder in root.glob("plans/*/proposals"):
        shutil.rmtree(folder)
    (root / "activity.jsonl").unlink()
    path = root / "plans" / ID / "reviews" / "3.json"
    value = json.loads(path.read_bytes())
    value["events"].append(value["events"][1] | {"id": "e9", "body": "Written since."})
    path.write_text(json.dumps(value))
    again = Store(root, config.now)
    assert again.open(wait=0)
    assert again.proposal(ID, 3).events[-1].body == "Written since."
    assert (root / f"{BACKUP}-before-1").is_dir()  # the first backup is still there
    again.close()


@pytest.mark.parametrize("content", ['{"format": "snoopy-state/v3"}', "{", '{"format": 1}'])
def test_a_folder_of_another_format_is_refused_and_left_alone(folder, config, content):
    (folder / "format.json").write_text(content)
    before = files(folder)
    store = Store(folder, config.now)
    with pytest.raises(ValueError, match="not the state of this version"):
        store.open(wait=0)
    assert files(folder) == before


# ---------------------------------------------------------------- the server on such a folder


def test_the_server_starts_on_it_and_says_so_once(folder, settings, config, capsys):
    user = {"party": "lab", "username": INES.username, "display_name": INES.name}

    def started() -> dict[str, str]:
        app = FastAPI()
        product.create(lambda: settings, lambda request: user, config).install(app)
        with TestClient(app, follow_redirects=False) as client:
            answer = client.get(f"/plan-runs/{SECOND}")
            assert (answer.status_code, answer.headers["location"]) == (301, f"/plans/{ID}/runs/2")
            answer = client.get(f"/plans/{ID}/reviews/2?tab=conversation")
            assert answer.headers["location"] == f"/plans/{ID}/versions/3/discussion"
        kept = files(folder)
        return {name: hashlib.sha256(content).hexdigest() for name, content in kept.items()}

    first = started()
    assert capsys.readouterr().out.count("state moved to") == 1
    assert started() == first  # Activity too: what is told is not told again
    assert "state moved to" not in capsys.readouterr().out
