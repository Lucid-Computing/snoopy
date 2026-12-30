"""Connecting a repository, and looking for new commits: the button, the poller and the
webhook. Local repositories, the real store and the real build. The clock stands still."""

import os
import threading
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from conftest import INES, SAMIR

from server.product import gitrepo, review
from server.product import sync as syncing
from server.product.build import Failed
from server.product.gitrepo import GitError
from server.product.models import Agreed, Person, Reason
from server.product.store import Refused, Store, stamp
from server.product.sync import Sync

PLAN = "subscription-use"
OTHER = Person("lab", "omar", "Omar Diaz")


@pytest.fixture
def store(config, clock):
    made = Store(config.data_dir, clock)
    assert made.open()
    yield made
    made.close()


@pytest.fixture
def sync(store, config, trust):
    return Sync(store, config, lambda: trust)


@pytest.fixture
def connected(sync, repo, example):
    """The example's first version, connected: its repository."""
    made = repo(example[1], example.subjects[1])
    job = connect(sync, made)
    assert job.plan_id == PLAN, job
    return made


def connect(sync, made, person=INES, branch="main", folder="/"):
    job_id = sync.connect(person, made if isinstance(made, str) else made.url, branch, folder)
    sync.wait(job_id)
    return sync.job(job_id, person)


def states(job) -> str:
    return " ".join(stage.state for stage in job.stages)


# ---------------------------------------------------------------- connecting


def test_a_repository_is_connected_in_four_stages(sync, store, repo, example, clock):
    made = repo(example[1], example.subjects[1])
    job = connect(sync, made)
    assert (states(job), job.error, job.plan_id) == ("done done done done", None, PLAN)
    assert [stage.info for stage in job.stages] == [
        {"shown": "file: subscription-use"},
        {"commit": made.head},
        {"bytes": "3814", "files": "2"},
        {"steps": "5"},
    ]
    plan = store.plan(PLAN)
    assert (plan.head, plan.failing, plan.current, plan.source_id) == (made.head, None, 1, None)
    assert [v.digest for v in plan.versions] == [example.digests[1]]
    assert (plan.created_by, plan.proposals, plan.agreed) == (INES, (1,), ())
    assert (plan.repository.url, plan.repository.branch) == (made.url, "main")
    assert (plan.check.ok, plan.check.at) == (True, stamp(clock()))
    assert store.plan_bytes(PLAN, 1) == example.plan_json[1]
    assert store.source(PLAN, 1)["steps/summary.py"] == example[1]["steps/summary.py"]
    opened = store.proposal(PLAN, 1)
    assert (opened.title, opened.base, opened.current) == (example.subjects[1], None, 1)
    commit = store.commit(PLAN, made.head)
    assert (commit.result, commit.version, commit.author) == ("built", 1, "Ines Moreau")
    assert not os.path.exists(store.root / "connect" / job.id)


def test_a_plan_in_a_folder_and_on_another_branch(sync, store, repo, example):
    files = {f"audit/{name}": text for name, text in example[1].items()}
    made = repo(files, branch="release")
    assert connect(sync, made, branch="release", folder="audit/").plan_id == PLAN
    assert store.plan(PLAN).repository.folder == "audit"
    made.push({"README.md": "secret name", "audit/plan.yaml": example[2]["plan.yaml"]}, "Two")
    outcome = sync.check(PLAN)
    # The auditor sees the plan folder and nothing else of the repository, not even names.
    assert outcome.kind == "version" and outcome.changed == ("plan.yaml",)


@pytest.mark.parametrize(
    "url, branch, folder, code",
    [
        ("http://git.example.org/a", "main", "", "scheme"),
        ("https://x:token@git.example.org/a", "main", "", "token_in_address"),
        ("file:///etc", "main", "", "file_not_allowed"),
        (None, "a..b", "", "bad_branch"),
        (None, "main", "../x", "bad_folder"),
    ],
)
def test_a_field_that_cannot_be_used_starts_nothing(
    sync, store, repo, example, url, branch, folder, code
):
    made = repo(example[1])
    with pytest.raises(GitError, match=code):
        sync.connect(INES, url or made.url, branch, folder)
    assert not (store.root / "connect").exists() and not sync._jobs


def test_a_name_is_looked_up_by_the_job_and_not_by_the_request(sync, monkeypatch):
    """A slow name server holds one job, not a thread of the server a press."""
    asked = []

    def look(host, *args, **kwargs):
        asked.append(threading.current_thread())
        return [(0, 0, 0, "", ("10.0.0.1", 443))]

    monkeypatch.setattr(gitrepo.socket, "getaddrinfo", look)
    job = connect(sync, "https://git.example.org/lab/plan")
    assert (states(job), job.error) == ("failed waiting waiting waiting", "host_not_allowed")
    assert job.info == {"host": "git.example.org"}
    assert len(asked) == 1 and asked[0] is not threading.current_thread()


def test_each_stage_says_why_it_stopped_and_nothing_is_left(sync, store, repo, example):
    gone = connect(sync, repo(example[1], name="one").url.replace("one.git", "gone.git"))
    assert (states(gone), gone.error) == ("failed waiting waiting waiting", "unreachable")

    unknown = connect(sync, "https://git.example.org/lab/plan")  # no name is looked up here
    assert (states(unknown), unknown.error) == ("failed waiting waiting waiting", "unreachable")
    assert unknown.info["host"] == "git.example.org"

    branch = connect(sync, repo(example[1], name="two", branch="master"))
    assert (states(branch), branch.error) == ("done failed waiting waiting", "no_branch")
    assert branch.info["found"] == "master"

    elsewhere = connect(sync, repo({"audit/plan.yaml": "a: 1\n"}, name="three"))
    assert (states(elsewhere), elsewhere.error) == ("done failed waiting waiting", "no_plan")
    assert elsewhere.info == {"folder": "", "branch": "main", "found": "audit"}
    root = connect(sync, repo({"plan.yaml": "a: 1\n"}, name="four"), folder="audit")
    assert (root.error, root.info["found"]) == ("no_plan", "/")
    nowhere = connect(sync, repo({"x": "1"}, name="five"))
    assert (nowhere.error, "found" in nowhere.info) == ("no_plan", False)

    yaml = connect(sync, repo({"plan.yaml": "a: b: c\n"}, name="six"))
    assert (states(yaml), yaml.error) == ("done done failed waiting", "build")
    assert (yaml.reasons[0].file, yaml.reasons[0].line) == ("plan.yaml", 1)

    refused = example[1] | {"steps/summary.py": "import os\ndef run(labels):\n    pass\n"}
    box = connect(sync, repo(refused, name="seven"))
    assert (states(box), box.error) == ("done done done failed", "box")
    assert (box.reasons[0].file, box.reasons[0].line) == ("steps/summary.py", 1)
    assert box.stages[2].info["files"] == "2" and int(box.stages[2].info["bytes"]) > 3000

    assert store.plans() == ([], 0) and os.listdir(store.root / "connect") == []


def test_a_plan_id_is_connected_once_whatever_its_case(sync, store, repo, example, connected):
    files = example[2]
    files["plan.yaml"] = files["plan.yaml"].replace(f"plan_id: {PLAN}", "plan_id: Subscription-Use")
    job = connect(sync, repo(files, name="again"))
    assert (states(job), job.error) == ("done done done failed", "taken")
    assert (job.info, job.plan_id) == ({"plan_id": PLAN}, None)
    plans, unreadable = store.plans()
    assert [p.head for p in plans] == [connected.head] and unreadable == 0


def test_a_failure_while_the_plan_is_written_leaves_no_plan(
    sync, store, repo, example, monkeypatch
):
    def full(*args):
        raise OSError("the disk is full")

    monkeypatch.setattr(store, "save_proposal", full)
    job = connect(sync, repo(example[1]))
    assert (states(job), job.error) == ("done done done failed", "internal_error")
    assert store.plans() == ([], 0) and store.plan(PLAN) is None


def test_a_build_that_breaks_and_an_unreadable_trust_file(sync, repo, example, monkeypatch):
    reason = Reason("plan.yaml", None, None, "x", None, 1, ())
    with monkeypatch.context() as patch:
        patch.setattr(syncing, "build_commit", lambda *a: Failed("error", (reason,)))
        job = connect(sync, repo(example[1], name="one"))
    assert (states(job), job.error) == ("done done failed waiting", "error")
    sync.trust = lambda: {}["trust"]
    job = connect(sync, repo(example[1], name="two"))
    assert (states(job), job.error) == ("done done failed waiting", "internal_error")


def test_one_job_a_person_and_four_in_all(sync, repo, example, monkeypatch):
    go, real = threading.Event(), gitrepo.heads

    def heads(*args):
        assert go.wait(30)
        return real(*args)

    monkeypatch.setattr(gitrepo, "heads", heads)
    url = repo({"x": "1"}).url
    people = [Person("lab", f"person-{i}", "A person") for i in range(5)]
    jobs = [(p, sync.connect(p, url, "main", "")) for p in people[:4]]
    with pytest.raises(Refused, match="busy"):
        sync.connect(people[0], url, "main", "")
    with pytest.raises(Refused, match="busy"):
        sync.connect(people[4], url, "main", "")
    assert states(sync.job(jobs[0][1], people[0])) == "running waiting waiting waiting"
    go.set()
    for person, job_id in jobs:
        sync.wait(job_id)
        assert sync.job(job_id, person).error == "no_plan"
    assert connect(sync, url, people[4]).error == "no_plan"


def test_a_job_belongs_to_the_person_who_started_it(sync, repo, example, store, config, trust):
    job = connect(sync, repo(example[1]))
    assert sync.job(job.id, OTHER) is None and sync.job(job.id, SAMIR) is None
    assert sync.job(job.id, INES) == job
    assert sync.job("../x", INES) is None
    assert sync.job(job.id[:9] + "0" * 16, INES) is None
    restarted = Sync(store, config, lambda: trust).job(job.id, INES)
    assert (restarted.error, restarted.by, restarted.plan_id) == ("restarted", INES, None)


def test_old_jobs_are_forgotten(sync, repo, monkeypatch):
    monkeypatch.setattr(syncing, "KEPT_JOBS", 2)
    url = repo({"x": "1"}).url
    ids = [connect(sync, url).id for _ in range(3)]
    assert [sync.job(i, INES) is not None for i in ids] == [False, True, True]


# ---------------------------------------------------------------- checking


def test_nothing_new(sync, store, connected, clock):
    clock.tick(60)
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.commit, outcome.version) == ("none", connected.head, None)
    assert store.plan(PLAN).check.at == stamp(clock())
    assert sync.check("unknown").kind == "none" and sync.check("../x").kind == "none"


def test_a_push_to_another_branch_changes_nothing(sync, store, connected, example):
    before = store.plan(PLAN)
    connected.push(example[2], "A draft", branch="draft")
    assert sync.check(PLAN).kind == "none"
    assert store.plan(PLAN) == before and len(store.commits(PLAN)) == 1


def test_a_new_commit_makes_a_version_of_the_open_proposal(sync, store, connected, example, clock):
    clock.tick(60)
    connected.push(example[2], example.subjects[2])
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.commit, outcome.version) == ("version", connected.head, 2)
    assert sorted(outcome.changed) == ["demo/results.json", "plan.yaml", "steps/summary.py"]
    plan, opened = store.plan(PLAN), store.proposal(PLAN, 1)
    assert (plan.head, plan.current, len(plan.versions)) == (connected.head, 2, 2)
    assert (opened.versions, opened.current) == ((1, 2), 2)
    assert store.version(PLAN, 2).digest == example.digests[2]
    assert store.version(PLAN, 2).built == stamp(clock())


def test_a_comment_makes_no_version(sync, store, connected, example):
    text = example[1]["plan.yaml"] + "# only a comment\n"
    connected.push({"plan.yaml": text}, "A comment")
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.version) == ("same", 1)
    plan = store.plan(PLAN)
    assert (plan.head, plan.current, len(plan.versions)) == (connected.head, 1, 1)
    assert store.commit(PLAN, connected.head).result == "same"


def test_a_commit_that_does_not_build_and_the_one_that_mends_it(sync, store, connected, example):
    bad = {"steps/summary.py": "import re\nimport os\ndef run(labels):\n    pass\n"}
    broken = connected.push(bad, "Use os")
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.commit, outcome.version) == ("failed", broken, None)
    plan, commit = store.plan(PLAN), store.commit(PLAN, broken)
    assert (plan.head, plan.failing, plan.current, plan.check.ok) == (broken, broken, 1, True)
    assert (commit.result, commit.stage, commit.version) == ("failed", "box", None)
    assert (commit.reasons[0].file, commit.reasons[0].line) == ("steps/summary.py", 2)
    assert sync.check(PLAN).kind == "none"  # a failing commit is built once
    connected.push({"plan.yaml": "a: b: c\n"}, "Break the file")
    sync.check(PLAN)
    assert store.commit(PLAN, connected.head).stage == "build"
    connected.push(example[1], "Mend it")
    assert sync.check(PLAN).kind == "same" and store.plan(PLAN).failing is None


def test_a_plan_that_changes_its_id_does_not_build(sync, store, connected, example):
    text = example[1]["plan.yaml"].replace(f"plan_id: {PLAN}", "plan_id: customer-data")
    connected.push({"plan.yaml": text}, "Another id")
    assert sync.check(PLAN).kind == "failed"
    message = store.commit(PLAN, connected.head).reasons[0].message
    assert message.startswith(f"plan_id changed from {PLAN} to customer-data.")


def test_an_older_version_that_was_never_agreed_comes_back(sync, store, connected, example):
    connected.push(example[2], "Two")
    sync.check(PLAN)
    connected.push(example[1], "One again")
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.version) == ("version", 1)
    plan = store.plan(PLAN)
    assert (plan.current, len(plan.versions), store.proposal(PLAN, 1).current) == (1, 2, 1)
    assert store.commit(PLAN, connected.head).result == "same"


def test_a_version_that_was_agreed_does_not_come_back(sync, store, connected, example, clock):
    first = connected.head
    plan = store.plan(PLAN)
    closed = review.Closed(stamp(clock()), "agreed", 1)
    store.save_proposal(PLAN, replace(store.proposal(PLAN, 1), closed=closed))
    store.save_plan(replace(plan, agreed=(Agreed(1, stamp(clock())),)))
    connected.push(example[2], "Two")
    assert sync.check(PLAN).kind == "version" and store.proposal(PLAN, 2).base == 1
    connected.push(example[1], "One again")
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.version) == ("reverted", 1)
    assert store.proposal(PLAN, 2).closed.why == "reverted"
    assert [a.n for a in store.plan(PLAN).agreed] == [1]
    # The branch is moved back to the first commit itself: its record stays.
    connected.git("push", "--quiet", "--force", "origin", f"{first}:refs/heads/main")
    assert sync.check(PLAN).kind == "same"
    assert store.commit(PLAN, first).result == "built"


def test_a_plan_with_all_its_versions_says_so(sync, store, connected, example, monkeypatch):
    monkeypatch.setattr(review, "MAX_VERSIONS", 1)
    head = connected.head
    connected.push(example[2], "Two")
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.error) == ("unreachable", "too_many_versions")
    plan = store.plan(PLAN)
    assert (plan.head, plan.check.error) == (head, "too_many_versions")
    assert store.commit(PLAN, connected.head) is None and store.version(PLAN, 2) is None


def test_many_changed_files_are_counted(sync, store, connected):
    connected.push({f"notes/{i:02}": "x" for i in range(25)}, "Notes")
    assert sync.check(PLAN).kind == "same"
    commit = store.commit(PLAN, connected.head)
    assert (len(commit.changed), commit.changed_more) == (20, 5)


# ---------------------------------------------------------------- when it goes wrong


def polling(sync, seconds=60):
    sync.config = replace(sync.config, poll_seconds=seconds)


def test_a_repository_that_does_not_answer_is_asked_ever_more_slowly(sync, store, connected, clock):
    polling(sync)
    sync.check(PLAN)
    before, reached = store.plan(PLAN), stamp(clock())
    assert before.check.next == stamp(clock() + timedelta(seconds=60))
    hidden = connected.path.with_name("hidden.git")
    connected.path.rename(hidden)
    waits = []
    for i in range(6):
        clock.tick(60)
        outcome = sync.check(PLAN)
        assert (outcome.kind, outcome.error) == ("unreachable", "unreachable")
        check = store.plan(PLAN).check
        assert (check.ok, check.failures, check.reached) == (False, i + 1, reached)
        waits.append((datetime.fromisoformat(check.next) - clock()).total_seconds())
    assert waits == [120, 240, 480, 900, 900, 900]
    assert replace(store.plan(PLAN), check=before.check) == before  # nothing else changed
    hidden.rename(connected.path)
    assert sync.check(PLAN).kind == "none"
    check = store.plan(PLAN).check
    assert (check.ok, check.failures, check.error) == (True, 0, None)


def test_a_setting_that_changed_counts_at_the_next_check(sync, store, connected):
    sync.config = replace(sync.config, file_roots=())
    assert sync.check(PLAN).error == "file_not_allowed"
    assert store.plan(PLAN).check.error == "file_not_allowed"


def test_a_branch_that_is_gone(sync, store, connected):
    connected.git("push", "--quiet", "origin", "HEAD:refs/heads/other")
    connected.git("--git-dir", str(connected.path), "symbolic-ref", "HEAD", "refs/heads/other")
    connected.git("push", "--quiet", "origin", ":refs/heads/main")
    assert sync.check(PLAN).error == "no_branch"


def test_a_commit_that_breaks_the_builder_is_tried_again_later(
    sync, store, connected, example, clock, monkeypatch
):
    polling(sync)
    connected.push(example[2], "Two")
    reason = Reason("plan.yaml", None, None, "Snoopy could not finish.", None, 1, ())
    seen = stamp(clock())
    with monkeypatch.context() as patch:
        patch.setattr(syncing, "build_commit", lambda *a: Failed("error", (reason,)))
        for failures in (1, 2):
            outcome = sync.check(PLAN)
            assert (outcome.kind, outcome.error) == ("failed", "failed")
            plan, commit = store.plan(PLAN), store.commit(PLAN, connected.head)
            assert (plan.head, plan.failing) == (connected.head, connected.head)
            assert (plan.check.ok, plan.check.failures) == (False, failures)
            assert (commit.result, commit.stage, commit.seen) == ("error", None, seen)
            assert len(commit.changed) == 3
            clock.tick(60)
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.version, len(outcome.changed)) == ("version", 2, 3)
    assert store.commit(PLAN, connected.head).result == "built"
    assert store.plan(PLAN).check.ok and store.plan(PLAN).failing is None


def test_what_nobody_foresaw_is_written_down_and_not_raised(
    sync, store, connected, example, caplog
):
    connected.push(example[2], "Two")
    sync.trust = lambda: {}["a secret"]
    outcome = sync.check(PLAN)
    assert (outcome.kind, outcome.error) == ("unreachable", "failed")
    assert store.plan(PLAN).check.error == "failed"
    assert "KeyError" in caplog.text and "a secret" not in caplog.text


def test_a_plan_removed_during_a_check_is_not_written_again(
    sync, store, connected, example, monkeypatch
):
    connected.push(example[2], "Two")
    real = syncing.build_commit

    def build_commit(*args):
        built = real(*args)
        folder = store.root / "plans" / PLAN
        folder.rename(folder.with_name(".tmp-gone"))  # what remove_plan does
        return built

    monkeypatch.setattr(syncing, "build_commit", build_commit)
    assert sync.check(PLAN).kind == "none"
    assert store.plan(PLAN) is None and not (store.root / "plans" / PLAN).exists()


@pytest.mark.parametrize("breaks", ["add_version", "save_proposal", "save_plan"])
def test_a_check_that_stops_half_way_is_completed_by_the_next(
    sync, store, connected, example, monkeypatch, breaks
):
    connected.push(example[2], "Two")

    class Killed(BaseException):
        pass

    def stop(*args):
        raise Killed

    with monkeypatch.context() as patch:
        patch.setattr(store, breaks, stop)
        with pytest.raises(Killed):
            sync.check(PLAN)
    assert store.plan(PLAN).current == 1
    assert (sync.check(PLAN).kind, store.plan(PLAN).current) == ("version", 2)
    assert store.plan_bytes(PLAN, 2) == example.plan_json[2]
    opened = store.proposal(PLAN, 1)
    assert opened.versions == (1, 2)
    assert [e.n for e in opened.events if e.kind == "version"] == [1, 2]
    assert store.commit(PLAN, connected.head).version == 2


def test_a_connection_killed_half_way_is_completed_by_a_check(sync, store, connected, example):
    plan = store.plan(PLAN)
    store.save_plan(
        replace(plan, head="", current=0, versions=(), proposals=())
    )  # as a crash leaves it
    assert sync.check(PLAN).version == 1
    now = store.plan(PLAN)
    assert (now.head, now.current, now.proposals) == (connected.head, 1, (1,))


# ---------------------------------------------------------------- one at a time, polling, webhook


def test_a_second_check_says_that_one_is_running(sync, store, connected):
    with store.git_lock(PLAN):
        said = []
        asking = threading.Thread(target=lambda: said.append(sync.check(PLAN).kind))
        asking.start()
        asking.join(10)
    assert said == ["busy"] and sync.check(PLAN).kind == "none"


def test_the_poller_checks_a_plan_when_its_time_has_come(sync, store, connected, example, clock):
    polling(sync)
    sync.check(PLAN)
    connected.push(example[2], "Two")
    clock.tick(59)
    sync._round()
    assert store.plan(PLAN).current == 1
    clock.tick(1)
    sync._round()
    assert store.plan(PLAN).current == 2


def test_a_webhook_is_looked_at_before_its_time_and_once(
    sync, store, connected, example, monkeypatch
):
    polling(sync)
    sync.check(PLAN)
    connected.push(example[2], "Two")
    for _ in range(5):
        sync.look(PLAN)
    asked, real = [], sync._check

    def check(plan_id, wait):
        asked.append(plan_id)
        return real(plan_id, wait)

    monkeypatch.setattr(sync, "_check", check)
    sync._round()
    sync._round()
    assert asked == [PLAN] and store.plan(PLAN).current == 2


def test_a_webhook_during_a_check_asks_for_another(sync, store, connected, example, monkeypatch):
    polling(sync)
    real = syncing.build_commit

    def build_commit(*args):
        connected.push(example[3], "Three")
        sync.look(PLAN)
        monkeypatch.setattr(syncing, "build_commit", real)
        return real(*args)

    monkeypatch.setattr(syncing, "build_commit", build_commit)
    connected.push(example[2], "Two")
    assert sync.check(PLAN).version == 2
    sync._round()
    assert store.version(PLAN, 3).digest == example.digests[3]


def test_a_webhook_without_polling_starts_a_check_of_its_own(sync, store, connected, example):
    connected.push(example[2], "Two")
    with store.git_lock(PLAN):  # it waits for the check that runs
        before = set(threading.enumerate())
        sync.look(PLAN)
        sync.look(PLAN)
        started = set(threading.enumerate()) - before
        assert len(started) == 1
    for thread in started:
        thread.join(30)
    assert store.plan(PLAN).current == 2 and not sync._wanted
    sync.look("unknown")
    for thread in set(threading.enumerate()) - before:
        thread.join(30)
    assert not sync._wanted


def test_a_plan_whose_record_cannot_be_written_is_left_alone_for_a_while(
    sync, store, connected, clock, monkeypatch
):
    polling(sync)
    asked = []

    def full(plan_id, wait):
        asked.append(plan_id)
        raise OSError("the disk is full")

    monkeypatch.setattr(sync, "_check", full)
    clock.tick(3600)
    sync._round()
    sync._round()
    assert asked == [PLAN]
    clock.tick(900)
    sync._round()
    assert asked == [PLAN, PLAN]


def test_the_polling_thread_starts_and_ends(sync, store, connected, example, clock, monkeypatch):
    sync.start()
    assert sync._poller is None  # poll_seconds is 0
    polling(sync)
    monkeypatch.setattr(syncing, "TICK_SECONDS", 0.01)
    checked = threading.Event()
    real = sync._check

    def check(plan_id, wait):
        outcome = real(plan_id, wait)
        checked.set()
        return outcome

    monkeypatch.setattr(sync, "_check", check)
    connected.push(example[2], "Two")
    sync.start()
    poller = sync._poller
    sync.start()
    assert sync._poller is poller and checked.wait(30)
    sync.stop()
    assert not poller.is_alive() and store.plan(PLAN).current == 2
