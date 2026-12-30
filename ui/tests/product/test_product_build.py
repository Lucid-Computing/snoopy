"""From the files of a commit to plan.json, and every reason why not, with its file and line.
Plan Python is read here and never run."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from aiab.baked.bundle import file_digest

from server.product import build as building
from server.product import buildproc, check
from server.product.build import Built, Failed, box_check, build, build_commit
from server.product.gitrepo import GitError, GitTree, fetch, parse_url
from server.product.models import Reason

UI = Path(building.__file__).resolve().parents[2]


@pytest.fixture
def folder(tmp_path):
    """``folder(files)``: the files on disk, as a Tree."""

    def make(files: dict[str, str | bytes]) -> check.FolderTree:
        root = tmp_path / f"plan-{os.urandom(4).hex()}"
        root.mkdir()
        for name, content in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        return check.FolderTree(root)

    return make


@pytest.fixture
def attempt(example, folder, trust):
    """``attempt(changes)``: build version 1 of the example with some files replaced, or with
    text replaced in one: ``{"plan.yaml": ("old", "new")}``."""

    def make(changes: dict[str, str | bytes | tuple[str, str] | None], **options) -> object:
        files: dict[str, str | bytes] = dict(example[1])
        for name, change in changes.items():
            if isinstance(change, tuple):
                assert files[name].count(change[0]) == 1, change[0]
                files[name] = files[name].replace(*change)
            elif change is None:
                del files[name]
            else:
                files[name] = change
        return build(folder(files), trust, **options)

    return make


def only(result, stage: str) -> Reason:
    assert isinstance(result, Failed), result
    assert result.stage == stage, result
    assert len(result.reasons) == 1, result.reasons
    return result.reasons[0]


def line_of(text: str, part: str) -> int:
    (found,) = [i for i, line in enumerate(text.split("\n"), 1) if part in line]
    return found


# ---------------------------------------------------------------- the example


@pytest.mark.parametrize("n", [1, 2, 3])
def test_the_example_builds_to_the_bytes_both_parties_sign(example, folder, trust, n):
    made = build(folder(example[n]), trust, keep_id="subscription-use")
    assert isinstance(made, Built), made
    assert made.raw == example.plan_json[n] and made.digest == example.digests[n]
    assert (made.plan_id, made.step_count) == ("subscription-use", 5)
    assert made.title == "Is the assistant subscription used for company work?"
    assert made.files == {k: v for k, v in example[n].items() if not k.startswith("demo/")}
    assert next(iter(made.files)) == "plan.yaml"
    assert made.steps == {"sessions": "steps/sessions.py", "summary": "steps/summary.py"}
    assert made.places["nodes/2/config/threshold"][0] == "plan.yaml"
    assert made.sample == example[n]["demo/results.json"].encode()


def test_the_first_version_has_the_digest_and_lines_of_the_documents(example, folder, trust):
    made = build(folder(example[1]), trust)
    assert made.digest.startswith("sha256:95d08eed") and len(made.raw) == 3814
    assert made.places["nodes/1/config/code"] == ("plan.yaml", 21)
    assert made.places["nodes/2/config/threshold"] == ("plan.yaml", 31)


def test_a_comment_in_the_plan_changes_no_byte(attempt, example):
    made = attempt({"plan.yaml": ("nodes:\n", "nodes:   # the steps\n")})
    assert made.digest == example.digests[1]


def test_a_repository_builds_to_the_same_bytes_in_a_child_process(
    example, repo, config, tmp_path, trust
):
    made = repo({f"audit/{name}": text for name, text in example[1].items()})
    target = tmp_path / "state" / "repo.git"
    info = fetch(parse_url(made.url, config), "main", target, config)
    result = build_commit(target, info.sha, "audit", trust, None)
    assert result == build(GitTree(target, info.sha, "audit"), trust)
    assert result.digest == example.digests[1]
    with pytest.raises(GitError, match="failed"):
        build_commit(target, "0" * 40, "audit", trust, None)


# ---------------------------------------------------------------- refused by the build


def test_a_plan_without_plan_yaml(attempt):
    reason = only(attempt({"plan.yaml": None}), "build")
    assert reason == Reason("plan.yaml", None, None, "plan.yaml is not in the folder.", None, 1, ())


def test_yaml_that_does_not_parse_has_its_line_and_the_lines_around(attempt, example):
    reason = only(attempt({"plan.yaml": ("threshold: 0.7", "threshold: 0.7: 0.8")}), "build")
    assert (reason.file, reason.line) == ("plan.yaml", 31)
    assert reason.message == "mapping values are not allowed here"
    lines = example[1]["plan.yaml"].replace("threshold: 0.7", "threshold: 0.7: 0.8").split("\n")
    assert reason.excerpt_from == 23 and reason.excerpt == tuple(lines[22:39])
    assert (reason.path, reason.code) == (None, None)


@pytest.mark.parametrize(
    "written, message",
    [
        ("{ $file: steps/gone.py }", "plan.yaml names steps/gone.py, which is not in the folder."),
        ("{ $file: steps }", "plan.yaml names steps, which is not in the folder."),
        ("{ $file: steps/Sessions.py }", "names steps/Sessions.py, which is not in the folder."),
        ("{ $file: steps/link.py }", "names steps/link.py, which is a symbolic link."),
        ("{ $file: linked/sessions.py }", "names linked/sessions.py, which is not in the folder."),
        ("{ $file: ../secret.py }", "which is not a path inside the plan folder."),
        ("{ $file: steps/../plan.yaml }", "which is not a path inside the plan folder."),
        ("{ $file: /etc/passwd }", "names /etc/passwd, which is not a path inside the plan"),
        ("{ $file: ./steps/sessions.py }", "which is not a path inside the plan folder."),
        ("{ $file: steps//sessions.py }", "which is not a path inside the plan folder."),
        ("{ $file: -x.py }", "which is not a path inside the plan folder."),
        ("{ $file: 'a b.py' }", "which is not a path inside the plan folder."),
        ('{ $file: "steps/x\\n.py" }', "which is not a path inside the plan folder."),
        ("{ $file: 'é.py' }", "which is not a path inside the plan folder."),
        ("{ $file: '' }", "which is not a path inside the plan folder."),
        ("{ $file: " + "a" * 201 + " }", "which is not a path inside the plan folder."),
        ("{ $file: big.py }", "plan.yaml names big.py, which is larger than 64 KB."),
        ("{ $file: 3 }", "$file takes the path of a file, as text"),
        ("{ $file: [a] }", "$file takes the path of a file, as text"),
        ("{ $file: steps/sessions.py, x: 1 }", "$file stands alone"),
    ],
)
def test_a_file_that_cannot_be_named(example, folder, trust, tmp_path, written, message):
    files = example[1] | {"big.py": "#" * (64 * 1024 + 1)}
    files["plan.yaml"] = files["plan.yaml"].replace("{ $file: steps/sessions.py }", written)
    tree = folder(files)
    (tree.path / "steps" / "link.py").symlink_to("/etc/passwd")
    (tree.path / "linked").symlink_to("steps")
    (tree.path.parent / "secret.py").write_text("secret")
    reason = only(build(tree, trust), "build")
    assert (reason.file, reason.line) == ("plan.yaml", 21)
    assert message in reason.message and "secret" not in reason.message.replace("secret.py", "")
    assert "{ $file:" in reason.excerpt[8]


def test_links_and_submodules_of_a_commit_are_refused_by_name(
    example, repo, config, tmp_path, trust
):
    files = example[1]
    files["plan.yaml"] = files["plan.yaml"].replace("steps/sessions.py", "steps/link.py", 1)
    made = repo(files)
    remote, target = parse_url(made.url, config), tmp_path / "state" / "repo.git"
    said = {}
    for mode, kind in (("120000", "a symbolic link"), ("160000", "a submodule")):
        sha = made.git("rev-parse", "HEAD:plan.yaml" if mode == "120000" else "HEAD")
        made.git("update-index", "--add", "--cacheinfo", f"{mode},{sha},steps/link.py")
        made.commit(kind)
        info = fetch(remote, "main", target, config)
        reason = only(build_commit(target, info.sha, "", trust, None), "build")
        said[kind] = (reason.line, reason.message)
        assert reason.message.startswith(f"plan.yaml names steps/link.py, which is {kind}.")
    assert {line for line, _ in said.values()} == {21}
    made.git("update-index", "--force-remove", "steps/link.py")
    made.commit("Gone")
    info = fetch(remote, "main", target, config)
    reason = only(build_commit(target, info.sha, "", trust, None), "build")
    where = f"which is not in the repository at {info.sha[:7]}."
    assert reason.message == f"plan.yaml names steps/link.py, {where}"


def test_files_are_counted_and_weighed_together(folder, trust, monkeypatch):
    names = [f"f{i}.txt" for i in range(33)]
    plan = "a:\n" + "".join(f"  - {{ $file: {name} }}\n" for name in names)
    reason = only(build(folder({"plan.yaml": plan} | dict.fromkeys(names, "x")), trust), "build")
    assert (reason.line, reason.message) == (34, "plan.yaml names more than 32 files.")
    big = {name: "x" * 60_000 for name in names}
    reason = only(build(folder({"plan.yaml": plan} | big), trust), "build")
    assert reason.line == 10 and "more than 512 KB" in reason.message
    twice = "a:\n" + "  - { $file: f0.txt }\n" * 40
    assert build(folder({"plan.yaml": twice, "f0.txt": "x"}), trust).stage == "box"


def test_two_names_that_are_one_file_on_a_mac_are_refused(example, repo, config, tmp_path, trust):
    """In a git tree both exist: this is why files never take their names on this server."""
    files = example[1]
    files["plan.yaml"] = files["plan.yaml"].replace("steps/summary.py", "steps/Sessions.py", 1)
    made = repo(files)
    blob = made.git("rev-parse", "HEAD:steps/summary.py")
    made.git("update-index", "--add", "--cacheinfo", f"100644,{blob},steps/Sessions.py")
    made.commit("Two names")
    target = tmp_path / "state" / "repo.git"
    info = fetch(parse_url(made.url, config), "main", target, config)
    reason = only(build_commit(target, info.sha, "", trust, None), "build")
    assert reason.line == line_of(files["plan.yaml"], "steps/Sessions.py")
    assert "names steps/sessions.py and steps/Sessions.py" in reason.message


STEP = "steps/summary.py"


@pytest.mark.parametrize(
    "file, text, line, message",
    [
        (STEP, "a = 1\r\nb = 2\r\n", 1, f"Use line feeds (LF) in {STEP}."),
        (STEP, "a = 1\n# note\rimport os\n", 2, "U+000D (a control character) is not allowed"),
        (STEP, "a = 1\nb = '\u202e'\n", 2, "U+202E (RIGHT-TO-LEFT OVERRIDE) is not allowed"),
        (STEP, "a = 1\n\nb = '\u200b'\n", 3, "U+200B (ZERO WIDTH SPACE) is not allowed"),
        (STEP, "a\u2028b\n", 1, "U+2028 (LINE SEPARATOR)"),
        (STEP, "a\x0cb\n", 1, "U+000C (a control character)"),
        (STEP, "a\x85b\n", 1, "U+0085 (a control character)"),
        (STEP, "a = '\U000e0041'\n", 1, "U+E0041 (TAG LATIN CAPITAL LETTER A)"),
        (STEP, "\u3164 = 1\n", 1, "U+3164 (HANGUL FILLER)"),
        (STEP, "a = 'p\xadq'\n", 1, "U+00AD (SOFT HYPHEN)"),
        (STEP, "\ufeffa = 1\n", 1, "U+FEFF (ZERO WIDTH NO-BREAK SPACE)"),
        (STEP, b"a = 1\nb = '\xff'\n", 2, f"{STEP} is not UTF-8 text."),
        (STEP, "\n" * 2001, None, f"{STEP} has more than 2,000 lines."),
        ("plan.yaml", "a: 1\r\n", 1, "Use line feeds (LF) in plan.yaml."),
        ("plan.yaml", "a: 1\nb: x # \u202e\n", 2, "U+202E"),
        ("plan.yaml", b"\xff\xfea\x00", 1, "plan.yaml is not UTF-8 text."),
        ("plan.yaml", "\n" * 60_000, None, "plan.yaml has more than 2,000 lines."),
        ("plan.yaml", "a: '" + "x" * 256 * 1024 + "'\n", None, "plan.yaml is larger than 256 KB."),
        ("plan.yaml", 'a: 1\nb:\n  - "x\\u202ey"\n', 3, "U+202E"),
        ("plan.yaml", 'a: 1\nb:\n  "x\\ry": 1\n', 3, "U+000D"),
        ("plan.yaml", 'a: "\\ud800"\n', 1, "U+D800"),
        ("plan.yaml", "a: 012\n", 1, "write this in quotes"),
        ("plan.yaml", "a: 1\na: 2\n", 2, "the key a is there twice"),
    ],
)
def test_text_a_reader_would_not_see_as_it_is(attempt, file, text, line, message):
    reason = only(attempt({file: text}), "build")
    assert (reason.file, reason.line) == (file, line) and message in reason.message
    assert not any(building.HIDDEN.search(shown) for shown in (reason.message, *reason.excerpt))
    assert "\ufffd" not in reason.message


def test_a_plan_keeps_its_id(attempt):
    change = {"plan.yaml": ("plan_id: subscription-use", "plan_id: customer-data")}
    reason = only(attempt(change, keep_id="subscription-use"), "build")
    assert (reason.file, reason.line) == ("plan.yaml", 2)
    assert reason.message == (
        "plan_id changed from subscription-use to customer-data. A plan keeps its id."
        " Connect the other plan as its own folder."
    )
    assert isinstance(attempt(change), Built)


def test_a_plan_above_one_megabyte(folder, trust, monkeypatch):
    monkeypatch.setattr(building, "MAX_PLAN_BYTES", 1000)
    tree = folder({"plan.yaml": "a: { $file: x }\n", "x": "x" * 1000})
    assert "larger than 1 MB" in only(build(tree, trust), "build").message


# ---------------------------------------------------------------- refused by the box


@pytest.mark.parametrize(
    "code, line, message",
    [
        ("import re\nimport os\n\ndef run(labels):\n    pass\n", 2, "import os is not allowed"),
        ("def run(labels):\n    return open('x')\n", 2, "open is not allowed"),
        ("print(1)\ndef run(labels):\n    pass\n", 1, "only imports, constants and functions"),
        ("def run(labels):\n    pass\n\nx = (\n", 4, "syntax error: '(' was never closed"),
        ("X = 1\n\n\ndef run(other):\n    pass\n", 4, "run(other) does not match the inputs"),
        ("X = 1\n", None, "define run(...) taking the step's inputs"),
    ],
)
def test_a_step_the_box_refuses_is_shown_at_its_own_line(attempt, code, line, message):
    reason = only(attempt({STEP: code}), "box")
    assert (reason.file, reason.line, reason.path) == (STEP, line, None)
    assert reason.message.startswith(message) and reason.code == "invalid_plan"
    if line:
        assert reason.excerpt[line - reason.excerpt_from] == code.split("\n")[line - 1]
    else:
        assert reason.excerpt == ()


def test_code_inside_plan_yaml_is_counted_from_its_block(attempt, example):
    inline = "|\n        import os\n        def run(labels):\n            pass\n"
    reason = only(attempt({"plan.yaml": (f"{{ $file: {STEP} }}\n", inline)}), "box")
    start = line_of(example[1]["plan.yaml"], f"$file: {STEP}")
    assert (reason.file, reason.line) == ("plan.yaml", start + 1)
    assert reason.message == "import os is not allowed"
    assert reason.excerpt[8] == "        import os"
    folded = '"import os\\ndef run(labels):\\n    pass"\n'
    reason = only(attempt({"plan.yaml": (f"{{ $file: {STEP} }}\n", folded)}), "box")
    assert (reason.file, reason.line) == ("plan.yaml", start)


@pytest.mark.parametrize(
    "old, new, at, path, message",
    [
        (
            "threshold: 0.7",
            "threshold: 7",
            "threshold: 7",
            "nodes[2].config.threshold",
            "7 is greater than the maximum of 1",
        ),
        (
            "      window: 12\n",
            "",
            "model: { id: gpt-oss",
            "nodes[2].config.window",
            "'window' is a required property",
        ),
        (
            "id: gpt-oss-safeguard-120b,",
            "id: another-model,",
            "id: another-model",
            "nodes[2].config.model.id",
            'model "another-model" is not one of',
        ),
        (
            "from: not_work_share",
            "from: gone",
            "from: gone",
            "nodes[4].config.fields[1].from",
            '"summary" declares no field "gone"',
        ),
        (
            "inputs: { labels: work_related.results }",
            "inputs: { labels: gone.results }",
            "labels: gone.results",
            "nodes[3].inputs.labels",
            'no node "gone"',
        ),
        (
            "plan_id: subscription-use",
            "plan_id: a plan",
            "plan_id: a plan",
            "plan_id",
            "'a plan' does not match",
        ),
        (
            "title: Is the",
            "titel: Is the",
            "version: aiab-plan-ir",
            None,
            "Additional properties are not allowed ('titel' was unexpected)",
        ),
    ],
)
def test_a_value_the_box_refuses_is_shown_at_its_line(
    attempt, example, old, new, at, path, message
):
    result = attempt({"plan.yaml": (old, new)})
    assert isinstance(result, Failed) and result.stage == "box"
    text = example[1]["plan.yaml"].replace(old, new)
    (reason,) = [r for r in result.reasons if r.message.startswith(message)]
    assert (reason.file, reason.line) == ("plan.yaml", line_of(text, at))
    assert (reason.path, reason.code) == (path, "invalid_plan")
    assert result.step_files == 2 and result.size > 3000


@pytest.mark.parametrize(
    "start, end, line, message",
    [
        ("not a date", "2026-12-02T00:00:00Z", 1, building.FULL_DATES),
        ("2026-12-01T00:00:00Z", "2026-12-02", 2, building.FULL_DATES),
        ("2026-12-01T00:00:00", "2026-12-02T00:00:00Z", 1, building.FULL_DATES),
        ("2026-12-01T00:00:00", "2026-12-02T00:00:00", 1, building.FULL_DATES),
        ("2026-12-02T00:00:00Z", "2026-12-01T00:00:00Z", 1, building.WINDOW_ORDER),
    ],
)
def test_a_date_the_box_cannot_read(attempt, example, start, end, line, message):
    old = "input_scope: { agents: [] }"
    lines = ("input_scope:", f"window_start: {start}", f"window_end: {end}", "agents: [a]")
    new = "\n        ".join(lines)
    reason = only(attempt({"plan.yaml": (old, new)}), "box")
    at = line_of(example[1]["plan.yaml"], old) + line
    assert (reason.file, reason.line, reason.message) == ("plan.yaml", at, message)
    assert reason.code == ("invalid_scope" if message == building.WINDOW_ORDER else None)


def test_a_step_too_complex_to_read_is_a_reason_and_not_a_crash(attempt):
    code = "def run(labels):\n    pass\n\nX = " + "-" * 60_000 + "1\n"
    reason = only(attempt({STEP: code}), "box")
    assert (reason.file, reason.message) == (STEP, building.TOO_COMPLEX)
    deep = "def run(labels):\n    pass\n\nX = " + "1+" * 30_000 + "1\n"
    reason = only(attempt({STEP: deep}), "box")
    assert (reason.file, reason.message) == (STEP, building.TOO_COMPLEX)


def test_a_long_chain_of_steps_is_a_reason_and_not_a_crash(folder, trust):
    step = (
        "  - {{id: a{0}, type: combine_logs, inputs: {{a: a{1}.records}}, config: {{op: and}}}}\n"
    )
    plan = "version: aiab-plan-ir/v0\nplan_id: x\ntitle: x\nnodes:\n"
    plan += "".join(step.format(i, i + 1) for i in range(1900))
    source = "{source: x, input_scope: {agents: []}, filter: {kinds: [request], keywords: []}}"
    plan += f"  - {{id: a1900, type: input_logs, inputs: {{}}, config: {source}}}\n"
    result = build(folder({"plan.yaml": plan}), trust)
    assert isinstance(result, Failed) and result.stage == "box"


@pytest.mark.parametrize("text", ["", "- a\n", "word\n", "a: 1\n"])
def test_a_file_that_is_no_plan(folder, trust, text):
    result = build(folder({"plan.yaml": text}), trust, keep_id="x")
    assert isinstance(result, Failed) and result.stage == "box"
    assert all(reason.file == "plan.yaml" for reason in result.reasons)


def test_many_long_reasons_are_cut(folder, trust):
    long = "x" * 3000
    nodes = "".join(f"  - {{ id: {long}{i} }}\n" for i in range(40))
    plan = f"version: aiab-plan-ir/v0\nplan_id: x\ntitle: x\nnodes:\n{nodes}"
    result = build(folder({"plan.yaml": plan}), trust)
    assert len(result.reasons) == 21 and result.reasons[-1].message == "More follow."
    assert max(len(reason.message) for reason in result.reasons) <= 300
    assert max(len(line) for reason in result.reasons for line in reason.excerpt) == 1000


def test_a_trust_file_at_fault_is_not_the_plans_fault(example, folder, trust):
    broken = trust | {"lab_key": trust["auditor_key"]}
    assert build(folder(example[1]), broken).stage == "error"


def test_the_boxs_check_alone(example, trust):
    bundle, issues, code = box_check(example.plan_json[1], trust)
    assert (bundle.digest, issues, code) == (example.digests[1], [], None)
    assert box_check(b"{", trust) == (None, [], "invalid_json")
    assert box_check(b"[]", trust)[2] == "invalid_plan"
    assert box_check(b'{"a":1,"a":2}', trust)[2] == "invalid_json"
    bundle, issues, code = box_check(example.plan_json[1], {})
    assert (bundle, code) == (None, None) and issues[0]["message"] == building.UNEXPECTED


# ---------------------------------------------------------------- sample results


@pytest.mark.parametrize(
    "text, used",
    [
        ('{"default": {"sessions": 3}}', True),
        ('{"other": {}}', False),
        ("not json", False),
        ('{"default": {"a": "' + "x" * 65_536 + '"}}', False),
        ('{"default": {}}'.encode("utf-16"), False),
        (None, False),
    ],
)
def test_sample_results_are_kept_when_they_can_be_used(attempt, example, text, used):
    made = attempt({"demo/results.json": text})
    assert made.digest == example.digests[1]
    assert made.sample == (text.encode() if used else None)


# ---------------------------------------------------------------- the child process


@pytest.fixture
def commit(example, repo, config, tmp_path):
    made = repo(example[1])
    target = tmp_path / "state" / "repo.git"
    return target, fetch(parse_url(made.url, config), "main", target, config).sha


UNFINISHED = Failed(
    "error",
    (Reason("plan.yaml", None, None, "Snoopy could not finish reading this commit.", None, 1, ()),),
)


@pytest.mark.parametrize(
    "program",
    [
        "import os; os.abort()",
        "raise SystemExit(3)",
        "print('no json')",
        "print('{}')",
        "import time; time.sleep(60)",
        'print(\'{"built": {"raw": "x", "digest": "sha256:0"}}\')',
    ],
)
def test_a_child_that_does_not_end_well_is_an_error_and_the_server_goes_on(
    commit, trust, monkeypatch, program
):
    monkeypatch.setattr(building, "CHILD", (sys.executable, "-c", program))
    monkeypatch.setattr(building, "CHILD_SECONDS", 1.0)
    assert build_commit(*commit, "", trust, None) == UNFINISHED


def test_an_ended_build_leaves_no_git(repo, config, trust, tmp_path, monkeypatch):
    """A commit of 10^9 empty folders, which git takes minutes to list. The child's time is
    short here, so that it ends while its git runs."""
    made = repo({"plan.yaml": "a: b\n"})

    def git(*args: str, given: bytes = b"") -> str:
        who = {
            f"GIT_{role}_{key}": "a@example.invalid"
            for role in ("AUTHOR", "COMMITTER")
            for key in ("NAME", "EMAIL")
        }
        asked = ["git", f"--git-dir={made.path}", *args]
        done = subprocess.run(
            asked, input=given, env=os.environ | who, capture_output=True, check=True
        )
        return done.stdout.decode().strip()

    tree = git("hash-object", "-t", "tree", "-w", "--stdin")
    for _ in range(9):
        entries = b"".join(b"40000 d%d\0" % i + bytes.fromhex(tree) for i in range(10))
        tree = git("hash-object", "-t", "tree", "-w", "--stdin", given=entries)
    git("update-ref", "refs/heads/main", git("commit-tree", tree, "-m", "x"))
    target = tmp_path / "state" / "repo.git"
    sha = fetch(parse_url(made.url, config), "main", target, config).sha

    monkeypatch.setattr(building, "CHILD_SECONDS", 3.0)
    assert build_commit(target, sha, "", trust, None) == UNFINISHED
    time.sleep(0.5)  # until the system has buried it
    running = subprocess.run(["ps", "-axwwo", "command="], capture_output=True, text=True).stdout
    assert [line for line in running.splitlines() if str(target) in line] == []


def test_the_child_gets_no_secret(commit, trust, monkeypatch):
    monkeypatch.setenv("AIAB_GIT_TOKEN", "token-of-the-tests")
    monkeypatch.setenv("PYTHONPATH", "/somewhere")
    started = []
    real = subprocess.Popen

    def popen(argv, **options):
        started.append((argv, options))
        return real(argv, **options)

    monkeypatch.setattr(subprocess, "Popen", popen)
    assert isinstance(build_commit(*commit, "", trust, None), Built)
    ((argv, options),) = started
    assert "token-of-the-tests" not in f"{argv} {options}"
    assert "PYTHONPATH" not in options["env"] and options["cwd"] == UI


def test_the_child_does_not_load_the_web_application(commit, trust):
    asked = {
        "repo": str(commit[0]),
        "sha": commit[1],
        "folder": "",
        "trust": trust,
        "keep_id": None,
    }
    program = (
        "import sys; from server.product import buildproc; buildproc.main();"
        "print(); print(sorted(set(sys.modules) & {'fastapi', 'starlette', 'server.app'}))"
    )
    done = subprocess.run(
        [sys.executable, "-c", program],
        input=json.dumps(asked).encode(),
        capture_output=True,
        cwd=UI,
        timeout=60,
    )
    answer, loaded = done.stdout.decode().split("\n")[:2]
    assert "built" in json.loads(answer) and loaded == "[]"


def test_the_limits_of_the_child_are_set_on_linux_only(monkeypatch):
    import resource

    given = {}
    monkeypatch.setattr(resource, "setrlimit", lambda what, limits: given.update({what: limits}))
    monkeypatch.setattr(sys, "platform", "darwin")
    buildproc.limit()
    assert given == {}
    monkeypatch.setattr(sys, "platform", "linux")
    buildproc.limit()
    assert given[resource.RLIMIT_AS] == (1024**3, 1024**3)
    assert given[resource.RLIMIT_CPU] == (15, 15)


def test_nothing_of_a_plan_is_run(attempt, tmp_path):
    ran = tmp_path / "ran"
    code = (
        f"import re\nX = re.compile('a')\nY = open({str(ran)!r}, 'w')\ndef run(labels):\n    pass\n"
    )
    assert only(attempt({STEP: code}), "box").line == 3
    code = f"X = [].append\nY = print('x', file={str(ran)!r})\ndef run(labels):\n    pass\n"
    assert isinstance(attempt({STEP: code}), Built)
    assert not ran.exists()


# ---------------------------------------------------------------- the local command


def test_the_command_prints_the_digest_and_what_leaves(example, folder, keys, capsys, monkeypatch):
    from types import SimpleNamespace as Row

    from server.product import meaning

    asked = []

    def leaves(side):
        asked.append(side)
        row = Row(name="sessions", type="integer", meaning="Sessions examined", has_meaning=True)
        return Row(values=(row,), bits=98, notes=("No free text.",))

    monkeypatch.setattr(meaning, "leaves", leaves)
    tree = folder(example[1])
    assert check.main([str(tree.path), "--trust", str(keys.trust_file)]) == 0
    out = capsys.readouterr().out
    assert f"Plan digest {example.digests[1]}" in out and "3,814 bytes" in out
    assert "at most 98 bits" in out and "sessions (integer)  Sessions examined" in out
    assert asked[0].bundle.digest == example.digests[1] and asked[0].source["plan.yaml"]


def test_the_command_prints_the_reasons(example, folder, capsys):
    files = example[1] | {STEP: "import os\ndef run(labels):\n    pass\n"}
    assert check.main([str(folder(files).path)]) == 1
    out = capsys.readouterr().out
    assert "The box would refuse this plan." in out
    assert f"{STEP}, line 1\n  import os is not allowed" in out
    assert "  >    1  import os\n       2  def run(labels):\n" in out
    assert check.main([str(folder({}).path)]) == 1
    assert "plan.yaml is not in the folder." in capsys.readouterr().out
    assert check.main(["/nowhere/at/all"]) == 2


def test_a_folder_is_read_as_git_would_list_it(example, folder):
    tree = folder({"plan.yaml": "a: 1\n", "sub/.git/HEAD": "x", "sub/x.py": "x", "d/x.py": "xy"})
    (tree.path / "d" / "x.py").chmod(0o755)
    (tree.path / "link").symlink_to("plan.yaml")
    os.mkfifo(tree.path / "pipe")
    assert tree.entry("d/x.py").mode == "100755" and tree.entry("d/x.py").size == 2
    assert tree.entry("link").mode == "120000" and tree.entry("sub").mode == "160000"
    for path in ("sub/x.py", "D/x.py", "d", "gone", "plan.yaml/x", "pipe"):
        assert tree.entry(path) is None, path
    with pytest.raises(GitError):
        tree.read("link")


def test_a_digest_is_the_framed_one_of_the_box(example, folder, trust):
    made = build(folder(example[1]), trust)
    assert made.digest == file_digest({"plan.json": made.raw})
