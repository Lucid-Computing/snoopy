"""The state folder: records, version folders, locks, and what a crash or a second server
leaves. ``connect`` and ``push`` write what Sync writes, without git; the
review and signing tests use them too."""

import json
import os
import shutil
import signal
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest
from aiab.baked.bundle import load_bundle
from conftest import INES, SAMIR

from server.config import UI_ROOT
from server.product.models import (
    Check,
    CommitRecord,
    PendingComment,
    PendingReview,
    Person,
    PlanRecord,
    Repository,
    ReviewPass,
)
from server.product.review import apply
from server.product.store import Damaged, Refused, Store, Taken, stamp

ID = "subscription-use"


def sha(number: int) -> str:
    return f"{number:040x}"


def commit_record(store: Store, number: int, subject: str = "Change the plan") -> CommitRecord:
    now = stamp(store.now())
    return CommitRecord(
        sha=sha(number),
        seen=now,
        committed=now,
        author="Ines Moreau",
        subject=subject,
        body="",
        result="built",
        version=None,
        changed=(),
        changed_more=0,
        stage=None,
        reasons=(),
    )


def push(store: Store, built, number: int, subject: str = "Change the plan"):
    """What a check writes for a commit that built: commit, version, proposal, plan."""
    commit = commit_record(store, number, subject)
    with store.lock(built.plan_id):
        plan = store.plan(built.plan_id)
        proposal = store.proposal(plan.plan_id, plan.proposals[-1]) if plan.proposals else None
        if proposal is not None and proposal.closed:
            proposal = None
        after, proposal = apply(plan, proposal, built, commit, store.signed(plan.plan_id))
        store.save_commit(plan.plan_id, commit)
        if len(after.versions) > len(plan.versions):
            store.add_version(plan.plan_id, after.current, built, commit.sha)
        if proposal is not None:
            store.save_proposal(plan.plan_id, proposal)
        store.save_plan(after)
    return after, proposal


def new_plan(store: Store, plan_id: str = ID) -> PlanRecord:
    return PlanRecord(
        plan_id=plan_id,
        created=stamp(store.now()),
        created_by=INES,
        repository=Repository("https://h.invalid/a.git", "h.invalid/a", "main", ""),
        source_id=None,
        head="",
        failing=None,
        current=0,
        versions=(),
        agreed=(),
        proposals=(),
        last_run=0,
        check=Check(),
    )


def create(store: Store, plan_id: str = ID) -> PlanRecord:
    """A plan with an empty folder for its repository."""
    repo = store.root / "connect" / "job" / "repo.git"
    repo.mkdir(parents=True)
    (repo / "HEAD").write_text("ref: refs/heads/main\n")
    plan = new_plan(store, plan_id)
    store.create_plan(plan, repo)
    return plan


def connect(store: Store, built):
    create(store, built.plan_id)
    return push(store, built, 1, "Add the audit plan")


@pytest.fixture
def store(config):
    made = Store(config.data_dir, config.now)
    assert made.open(wait=0)
    yield made
    made.close()


def tree(root):
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


# ---------------------------------------------------------------- the folder and its lock


def test_nothing_is_on_disk_before_open_and_a_missing_folder_reads_as_empty(config):
    store = Store(config.data_dir, config.now)
    assert store.plans() == ([], 0) and store.plan(ID) is None
    assert store.commits(ID) == [] and store.signed(ID) == frozenset()
    assert store.version(ID, 1) is None and store.proposal(ID, 1) is None
    assert store.pending(ID, 1, SAMIR) is None and store.run_of(ID, 1) is None
    assert not config.data_dir.exists()


def test_a_second_server_does_not_get_the_folder_until_the_first_has_gone(store, config):
    second = Store(config.data_dir, config.now)
    assert second.open(wait=0) is False
    assert store.open(wait=0) is True  # the one that holds it may ask again
    waiting = threading.Timer(0.2, store.close)
    waiting.start()
    assert second.open(wait=10) is True  # a reload: the old process goes while this one waits
    second.close()


def test_a_state_of_another_format_stops_the_start(config):
    config.data_dir.mkdir()
    (config.data_dir / "format.json").write_text('{"format": "snoopy-state/v9"}')
    store = Store(config.data_dir, config.now)
    with pytest.raises(ValueError, match="not the state of this version"):
        store.open(wait=0)
    (config.data_dir / "format.json").unlink()
    assert store.open(wait=0)  # the refusal let the lock go
    store.close()


def test_start_removes_what_a_crash_left_and_nothing_else(store, config, built):
    connect(store, built(1))
    create(store, "never-finished")  # killed before the record got its first version
    store.add_version("never-finished", 1, built(2), sha(2))
    plan = config.data_dir / "plans" / ID
    before = tree(plan)
    for left in (
        plan / ".tmp-1",
        plan / "versions" / "1" / "signatures" / ".tmp-2",
        config.data_dir / ".tmp-3",
    ):
        left.write_text("half")
    for folder in (plan / "versions" / ".tmp-4", config.data_dir / "plans" / ".tmp-5" / "deep"):
        folder.mkdir(parents=True)
    (plan / "repo.git" / ".tmp-6").write_text("git's own")
    (config.data_dir / "connect" / "old" / "repo.git").mkdir(parents=True)
    assert [p.plan_id for p in store.plans()[0]] == ["never-finished", ID]  # .tmp- is skipped
    store.close()
    again = Store(config.data_dir, config.now)
    assert again.open(wait=0)
    assert tree(plan) == before | {"repo.git/.tmp-6": b"git's own"}
    assert not (config.data_dir / "connect").exists()
    assert [p.name for p in (config.data_dir / "plans").iterdir()] == [ID]
    again.close()


def test_files_are_for_the_server_alone(store, config, built):
    connect(store, built(1))
    shutil.rmtree(config.data_dir / "connect")  # this test's, not the store's
    for path in config.data_dir.rglob("*"):
        if "repo.git" not in str(path):  # git's files; the folder above them is closed
            assert path.stat().st_mode & 0o077 == 0, path


def test_a_time_has_one_form():
    summer = datetime(2026, 7, 1, 12, tzinfo=timezone(timedelta(hours=2)))
    assert stamp(summer) == "2026-07-01T10:00:00Z"
    assert stamp(datetime(2026, 7, 1, 10, 0, 0, 999, tzinfo=UTC)) == "2026-07-01T10:00:00Z"


# ---------------------------------------------------------------- plans


def test_a_plan_is_created_whole_and_read_back(store, built):
    plan, proposal = connect(store, built(1))
    assert store.plan(ID) == plan and store.plans() == ([plan], 0)
    assert store.proposal(ID, 1) == proposal and store.proposals(ID) == [proposal]
    assert (store.repo(ID) / "HEAD").exists() and not (store.root / "connect/job/repo.git").exists()
    assert json.loads((store.root / "plans" / ID / "plan.json").read_bytes())["schema"] == (
        "snoopy-plan/v2"
    )


def test_an_id_in_use_is_taken_in_any_case(store):
    create(store)
    repo = store.root / "another"
    repo.mkdir()
    before = tree(store.root)
    for plan_id in (ID, "Subscription-USE"):
        with pytest.raises(Taken):
            store.create_plan(new_plan(store, plan_id), repo)
    assert repo.exists() and tree(store.root) == before
    assert store.plan("Subscription-USE") is None  # also where folders have no case


def test_two_connections_of_one_id_at_once_make_one_plan(store):
    results = []

    def connect_one(number):
        repo = store.root / f"repo-{number}"
        repo.mkdir()
        try:
            store.create_plan(new_plan(store), repo)
            results.append("made")
        except Taken:
            results.append("taken")

    threads = [threading.Thread(target=connect_one, args=(i,)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["made"] + ["taken"] * 5


@pytest.mark.parametrize("plan_id", ["", ".", "..", "../x", "a/b", ".tmp-1", "a\n", "x" * 129])
def test_a_plan_id_never_leaves_its_folder(store, plan_id):
    assert store.plan(plan_id) is None
    for call in (
        lambda: store.save_plan(new_plan(store, plan_id)),
        lambda: store.version_dir(plan_id, 1),
        lambda: store.proposal(plan_id, 1),
        lambda: store.commits(plan_id),
        lambda: store.remove_plan(plan_id, INES),
    ):
        with pytest.raises(ValueError):
            call()
    for call in (  # these look for the plan first, and there is none
        lambda: store.set_source(plan_id, "prod", INES),
        lambda: store.take_run_number(plan_id),
        lambda: store.save_pending(plan_id, started(SAMIR)),
    ):
        with pytest.raises(FileNotFoundError):
            call()
    assert not [path for path in store.root.rglob("*") if path.is_dir()]


@pytest.mark.parametrize(
    "content", ["", "{", "[]", '{"schema": "snoopy-plan/v3"}', '{"schema": "snoopy-plan/v2"}']
)
def test_an_unreadable_record_is_counted_and_never_overwritten(store, built, content):
    plan, proposal = connect(store, built(1))
    folder = store.root / "plans" / ID
    (folder / "plan.json").write_text(content)
    assert store.plan(ID) is None and store.plans() == ([], 1)
    with pytest.raises(Damaged):
        store.save_plan(plan)
    with pytest.raises(Taken):
        store.create_plan(plan, folder)
    assert (folder / "plan.json").read_text() == content
    (folder / "proposals" / "1.json").write_text(content)
    assert store.proposal(ID, 1) is None
    with pytest.raises(Damaged):
        store.save_proposal(ID, proposal)
    store.recover()  # a plan that cannot be read is not one that was never finished
    assert folder.exists()


def test_a_plan_without_a_signature_goes_away_and_a_late_check_writes_nothing(store, built):
    plan, proposal = connect(store, built(1))
    store.remove_plan(ID, INES)
    assert store.plan(ID) is None and list((store.root / "plans").iterdir()) == []
    for late in (
        lambda: store.save_plan(plan),
        lambda: store.save_proposal(ID, proposal),
        lambda: store.set_source(ID, "prod", INES),
        lambda: store.take_run_number(ID),
        lambda: store.save_commit(ID, commit_record(store, 2)),
        lambda: store.add_version(ID, 2, built(2), sha(2)),
    ):
        with pytest.raises(FileNotFoundError):
            late()
    assert list((store.root / "plans").iterdir()) == []
    store.remove_plan(ID, INES)  # twice is nothing
    connect(store, built(1))  # and the id is free again


def test_a_plan_with_a_signature_stays(store, built):
    connect(store, built(1))
    (store.version_dir(ID, 1) / "signatures" / "auditor.sig").write_text("x")
    with pytest.raises(Refused, match="signed"):
        store.remove_plan(ID, INES)
    assert store.plan(ID) is not None and store.signed(ID) == {1}
    assert store.signed_by(ID, 1) == {"auditor"}


def test_a_plan_is_not_removed_under_a_running_check(store, built):
    connect(store, built(1))
    removing = threading.Thread(target=store.remove_plan, args=(ID, INES))
    with store.git_lock(ID) as held:
        assert held
        removing.start()
        removing.join(timeout=0.1)
        assert removing.is_alive() and store.plan(ID) is not None
    removing.join(timeout=10)
    assert store.plan(ID) is None


# ---------------------------------------------------------------- the data source


def test_choosing_the_data_source_is_an_event_and_the_same_choice_again_is_none(store, built):
    connect(store, built(1))
    store.set_source(ID, "prod", INES)
    before = tree(store.root)
    store.set_source(ID, "prod", INES)
    assert store.plan(ID).source_id == "prod" and tree(store.root) == before
    store.set_source(ID, "plant", INES)
    told = [one for one in store.activity.read(SAMIR)[0] if one.kind == "source"]
    assert [(one.source, one.by) for one in told] == [("plant", INES), ("prod", INES)]


# ---------------------------------------------------------------- the numbers of runs


def test_a_run_number_is_given_once_whoever_asks_and_never_again(store, config, built):
    connect(store, built(1))
    given = []
    threads = [
        threading.Thread(target=lambda: given.append(store.take_run_number(ID))) for _ in range(8)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(given) == list(range(1, 9)) and store.plan(ID).last_run == 8
    # The number is on disk before it is given: the server that starts next does not reuse it.
    store.close()
    again = Store(config.data_dir, config.now)
    assert again.open(wait=0) and again.take_run_number(ID) == 9
    again.close()


def test_a_number_leads_to_its_run_after_a_restart_too(store, config, built):
    connect(store, built(1))
    for name, number in (("20261229T101200Z-aaaaaa", 1), ("20261229T101300Z-bbbbbb", 2)):
        folder = config.data_dir / "runs" / name
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps({"plan": {"plan_id": ID}, "number": number}))
    (config.data_dir / "runs" / "20261229T101400Z-cccccc").mkdir()  # one that cannot be read
    (config.data_dir / "runs" / "20261229T101400Z-cccccc" / "run.json").write_text("{")
    assert store.run_of(ID, 1) is None  # this server did not see them made
    store.know_run(ID, 3, "20261229T101500Z-dddddd")
    assert store.run_of(ID, 3) == "20261229T101500Z-dddddd"
    store.close()
    again = Store(config.data_dir, config.now)
    assert again.open(wait=0)
    assert again.run_of(ID, 1) == "20261229T101200Z-aaaaaa"
    assert again.run_of(ID, 2) == "20261229T101300Z-bbbbbb"
    assert again.run_of(ID, 3) is again.run_of("other", 1) is None
    again.close()


# ---------------------------------------------------------------- reviews in progress


def started(person: Person, n: int = 1, token: str = "a" * 32) -> PendingReview:
    said = PendingComment("c1", "2026-12-29T09:20:00Z", "plan.yaml", 3, "title: x", "Which one?")
    return PendingReview(token, n, person, "2026-12-29T09:20:00Z", (said,))


def test_a_review_in_progress_is_given_to_its_author_only(store, built):
    connect(store, built(1))
    mine = started(SAMIR)
    store.save_pending(ID, mine)
    assert store.pending(ID, 1, SAMIR) == mine and store.pendings(ID) == [mine]
    colleague = replace(SAMIR, username="nour", name="Nour Haddad")
    namesake = replace(SAMIR, party="lab")  # the same username in the other organisation
    for other in (colleague, namesake, INES):
        assert store.pending(ID, 1, other) is None
    assert store.pending(ID, 2, SAMIR) is None
    # The folder's name does not say who reviews, and a file moved by hand is nobody's.
    (path,) = (store.root / "plans" / ID / "pending").glob("*/1.json")
    assert SAMIR.username not in str(path.relative_to(store.root))
    elsewhere = path.parent.with_name("0" * 32)
    path.parent.rename(elsewhere)
    assert store.pending(ID, 1, SAMIR) is None and store.pendings(ID) == []


def test_a_review_in_progress_survives_a_start_until_it_is_published(store, config, built):
    _, proposal = connect(store, built(1))
    kept, published = started(SAMIR), started(replace(SAMIR, username="nour"), token="b" * 32)
    store.save_pending(ID, kept)
    store.save_pending(ID, published)
    done = ReviewPass(
        id="r1",
        n=1,
        by=published.by,
        started=published.started,
        finished=stamp(store.now()),
        outcome="comment",
        body="Read.",
        threads=(),
        token=published.token,
        old=False,
    )
    store.save_proposal(ID, replace(proposal, reviews=(done,)))  # and the server dies here
    store.close()
    again = Store(config.data_dir, config.now)
    assert again.open(wait=0) and again.pendings(ID) == [kept]
    again.drop_pending(ID, 1, SAMIR)
    again.drop_pending(ID, 1, SAMIR)  # twice is nothing
    assert again.pendings(ID) == []
    again.close()


def test_a_removed_plan_takes_its_reviews_in_progress_with_it(store, built):
    connect(store, built(1))
    store.save_pending(ID, started(SAMIR))
    store.remove_plan(ID, INES)
    with pytest.raises(FileNotFoundError):
        store.save_pending(ID, started(SAMIR))
    connect(store, built(1))  # the id again, for another plan
    assert store.pending(ID, 1, SAMIR) is None


# ---------------------------------------------------------------- commits and versions


def test_commits_are_listed_newest_first(store, built, clock):
    connect(store, built(1))
    for number in (3, 2):  # in one second: the one saved last is newer
        store.save_commit(ID, commit_record(store, number))
    clock.tick()
    store.save_commit(ID, commit_record(store, 9))
    (store.root / "plans" / ID / "commits" / f"{sha(8)}.json").write_text("{")
    found = [commit.sha for commit in store.commits(ID)]
    assert found[0] == sha(9) and set(found) == {sha(1), sha(2), sha(3), sha(9)}
    assert found.index(sha(2)) < found.index(sha(3))
    assert store.commit(ID, sha(9)).subject == "Change the plan"
    assert store.commit(ID, "../plan") is None and store.commit(ID, sha(7)) is None


def test_a_version_folder_holds_what_was_built_and_is_what_the_box_reads(store, built, trust):
    connect(store, built(1))
    made, record = built(1), store.version(ID, 1)
    assert store.plan_bytes(ID, 1) == made.raw and record.digest == made.digest
    assert record.bytes == 3814 and record.commit == sha(1) and record.sample is True
    assert [(f.path, f.lines) for f in record.files] == [
        (path, text.count("\n")) for path, text in made.files.items()
    ]
    assert record.steps == made.steps and record.places == made.places
    assert list(store.source(ID, 1).items()) == list(made.files.items())
    assert store.sample(ID, 1) == made.sample
    assert load_bundle(store.version_dir(ID, 1), trust, signed=False).digest == made.digest


def test_two_paths_that_differ_in_case_keep_their_own_text(store, built):
    """On a Mac they are one file. No file of a repository becomes a file here."""
    create(store)
    files = {"plan.yaml": "a: 1\n", "steps/Run.py": "x = 1\n", "steps/run.py": "x = 2\n"}
    push(store, replace(built(1), files=files, sample=None), 1)
    assert store.source(ID, 1) == files and store.sample(ID, 1) is None
    assert not [p for p in store.root.rglob("*") if p.suffix == ".py"]


def test_a_changed_file_is_damaged(store, built):
    connect(store, built(1))
    folder = store.version_dir(ID, 1)
    for name, read in (("plan.json", store.plan_bytes), ("source.json", store.source)):
        good = (folder / name).read_bytes()
        (folder / name).write_bytes(good.replace(b"0", b"1", 1))
        with pytest.raises(Damaged):
            read(ID, 1)
        (folder / name).unlink()
        with pytest.raises(Damaged):
            read(ID, 1)
        (folder / name).write_bytes(good)
        read(ID, 1)
    (folder / "version.json").write_text("{}")
    with pytest.raises(Damaged):
        store.plan_bytes(ID, 1)
    with pytest.raises(Damaged):
        store.plan_bytes(ID, 5)


def test_a_version_is_written_once_but_a_lost_one_is_replaced(store, built):
    connect(store, built(1))
    with pytest.raises(FileExistsError):
        store.add_version(ID, 1, built(2), sha(2))
    assert store.plan_bytes(ID, 1) == built(1).raw
    store.add_version(ID, 2, built(2), sha(2))  # and the server dies before the plan record
    store.add_version(ID, 2, built(3), sha(3))
    assert store.plan_bytes(ID, 2) == built(3).raw


# ---------------------------------------------------------------- locks


def test_one_plan_is_changed_by_one_thread_at_a_time(store, built):
    connect(store, built(1))

    def count():
        for _ in range(20):
            with store.lock(ID), store.lock(ID):  # re-entrant
                plan = store.plan(ID)
                failures = plan.check.failures + 1
                store.save_plan(replace(plan, check=replace(plan.check, failures=failures)))

    threads = [threading.Thread(target=count) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert store.plan(ID).check.failures == 80


def test_a_second_check_of_a_plan_is_told_that_one_runs(store):
    with store.git_lock(ID, wait=False) as first:
        with store.git_lock(ID, wait=False) as second, store.git_lock("other") as other:
            assert (first, second, other) == (True, False, True)
        with store.git_lock(ID, wait=False) as third:
            assert third is False  # the refused one let nothing go
    with store.git_lock(ID, wait=False) as after:
        assert after is True


KILLED = """
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from server.product.store import Store
store = Store(Path(sys.argv[1]), lambda: datetime.now(UTC))
assert store.open(wait=10)
plan = store.plan(sys.argv[2])
print("writing", flush=True)
n = 0
while True:
    n += 1
    store.save_plan(replace(plan, head=str(n) * 20000))
"""


def test_a_killed_server_leaves_a_state_that_reads(store, config, built):
    """A real process, killed while it writes the plan record again and again."""
    connect(store, built(1))
    store.close()
    for _ in range(3):
        writer = subprocess.Popen(
            [sys.executable, "-c", KILLED, str(config.data_dir), ID],
            cwd=UI_ROOT,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert writer.stdout.readline() == "writing\n"
        path = config.data_dir / "plans" / ID / "plan.json"
        first = path.stat().st_ino
        while path.stat().st_ino == first and writer.poll() is None:
            pass  # until it has written at least once
        os.kill(writer.pid, signal.SIGKILL)
        writer.wait(timeout=10)
        writer.stdout.close()
        again = Store(config.data_dir, config.now)
        assert again.open(wait=0)  # the lock died with the process
        assert again.plan(ID).current == 1 and again.plan_bytes(ID, 1) == built(1).raw
        assert not [p for p in config.data_dir.rglob(".tmp-*")]
        again.close()
