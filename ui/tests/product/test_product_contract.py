"""What the tests of the pages build on: the records, the samples, the fixtures and the gallery."""

import ast
import json
import os
import re
import socket
import subprocess
import sys
import types
import typing
from collections import Counter
from dataclasses import fields, is_dataclass
from pathlib import Path

import pytest
from aiab.audit.protocol import AuditError, canonical, decode
from aiab.baked.bundle import certified_key, check_bundle, load_bundle, write_certificate
from aiab.baked.output import capacity
from conftest import INES, SAMIR
from fastapi import Request
from fastapi.testclient import TestClient
from gallery import create as create_gallery
from jinja2 import UndefinedError
from markupsafe import Markup
from samples import HOSTILE, MESSAGES, PART, SAMPLES, STATES, common

from server import product, proxylogs
from server.config import UI_ROOT
from server.product import demo, models, render, store, views
from server.product.signing import key_name

PACKAGE = UI_ROOT / "server" / "product"
TEMPLATES = {  # a page's template to the view it receives
    "login.html": views.LoginPage,
    "home.html": views.HomePage,
    "plans.html": views.PlansPage,
    "connect.html": views.ConnectPage,
    "runs.html": views.RunsPage,
    "data.html": views.DataPage,
    "activity.html": views.ActivityPage,
    "settings.html": views.SettingsPage,
    "how.html": views.HowPage,
    "help.html": views.HelpTopic,
    "plain.html": views.PlainPage,
    "plan.html": views.PlanPage,
    "versions.html": views.VersionsPage,
    "plan_runs.html": views.PlanRunsPage,
    "plan_settings.html": views.PlanSettingsPage,
    "commit.html": views.CommitPage,
    "version.html": views.VersionPage,
    "new_run.html": views.NewRunPage,
    "run.html": views.RunPage,
}
PAGES = [name for name, (template, _, _) in SAMPLES.items() if template != "_kit.html"]


def problems(value, hint, where: str):
    """Where a value does not fit its annotation in ``views``: a sample must be what a
    template will really receive."""
    origin, args = typing.get_origin(hint), typing.get_args(hint)
    if is_dataclass(hint):
        if type(value) is not hint:
            yield f"{where}: {type(value).__name__}, not {hint.__name__}"
            return
        hints = typing.get_type_hints(hint)
        for f in fields(hint):
            yield from problems(getattr(value, f.name), hints[f.name], f"{where}.{f.name}")
    elif origin in (typing.Union, types.UnionType):
        if value is not None or type(None) not in args:
            (only,) = [arg for arg in args if arg is not type(None)]
            yield from problems(value, only, where)
    elif origin is typing.Literal:
        if value not in args:
            yield f"{where}: {value!r} is not one of {args}"
    elif origin is tuple:
        if not isinstance(value, tuple):
            yield f"{where}: not a tuple"
        elif len(args) == 2 and args[1] is Ellipsis:
            for i, item in enumerate(value):
                yield from problems(item, args[0], f"{where}[{i}]")
        elif len(value) != len(args):
            yield f"{where}: {len(value)} items"
        else:
            for i, (item, arg) in enumerate(zip(value, args, strict=True)):
                yield from problems(item, arg, f"{where}[{i}]")
    elif type(value) is not hint:
        yield f"{where}: {type(value).__name__}, not {hint.__name__}"


def texts(value):
    if is_dataclass(value):
        for f in fields(value):
            yield from texts(getattr(value, f.name))
    elif isinstance(value, tuple):
        for item in value:
            yield from texts(item)
    elif isinstance(value, str):
        yield value


# ---------------------------------------------------------------- the package


def test_a_child_process_of_the_build_does_not_load_the_web_application():
    code = (
        "import sys, server.product.buildproc, server.product.build\n"
        "print([m for m in ('fastapi', 'jinja2', 'server.app') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], cwd=UI_ROOT, capture_output=True, text=True, timeout=60
    )
    assert done.stdout.strip() == "[]", done.stderr


def test_making_the_product_reads_and_writes_nothing(config, settings):
    made = product.create(lambda: settings, lambda request: None, config)
    assert made.config is config and not config.data_dir.exists()


def test_nothing_of_the_package_waits_to_be_built():
    """No page is a placeholder, and no part of the server takes a sample for real data."""
    for path in [*PACKAGE.rglob("*.py"), *PACKAGE.rglob("*.html")]:
        text = path.read_text()
        for word in ("NotImplementedError", "being built", "import samples", "tests.product"):
            assert word not in text, (path.name, word)


def test_the_state_folder_stays_out_of_git_and_out_of_the_image():
    assert "product-data/" in (UI_ROOT / ".gitignore").read_text().splitlines()
    ignored = (UI_ROOT / "Dockerfile.dockerignore").read_text().splitlines()
    assert "ui/product-data" in ignored
    entry = (UI_ROOT / "docker-entrypoint.sh").read_text()
    assert 'export AIAB_PRODUCT_DIR="$DATA/product"' in entry


@pytest.mark.parametrize(
    "path", sorted(PACKAGE.rglob("*.py")), ids=lambda path: str(path.relative_to(PACKAGE))
)
def test_no_module_of_the_product_runs_the_code_of_a_plan(path):
    """Plan Python is parsed. A literal is read with ast.literal_eval."""
    called = {
        node.func.id
        for node in ast.walk(ast.parse(path.read_text()))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert not called & {"eval", "exec", "compile", "__import__"}


# ---------------------------------------------------------------- records


PLAN_JSON = {
    "plan_id": "subscription-use",
    "created": "2026-12-28T09:12:00Z",
    "created_by": {"party": "lab", "username": "ines", "name": "Ines Moreau"},
    "repository": {"url": "https://h/a.git", "shown": "h/a", "branch": "main", "folder": ""},
    "source_id": None,
    "head": "1c7d2e9",
    "failing": None,
    "current": 1,
    "versions": [{"n": 1, "digest": "sha256:95", "commit": "1c7d2e9", "built": "2026-12-28"}],
    "agreed": [],
    "proposals": [1],
    "last_run": 0,
    "check": {
        "at": None,
        "ok": True,
        "error": None,
        "reached": None,
        "failures": 0,
        "next": None,
    },
}


def test_a_record_comes_back_from_json_as_it_was():
    plan = store.from_json(models.PlanRecord, PLAN_JSON)
    assert plan.created_by == INES and plan.versions[0].n == 1
    assert json.loads(json.dumps(store.to_json(plan))) == PLAN_JSON
    version = models.VersionRecord(
        n=1,
        digest="sha256:95",
        bytes=3814,
        commit="1c7d2e9",
        built="2026-12-28",
        source="sha256:00",
        files=(models.SourceFile("plan.yaml", 65),),
        steps={"sessions": "steps/sessions.py"},
        places={"nodes/2/config/threshold": ("plan.yaml", 31)},
        sample=True,
    )
    written = json.loads(json.dumps(store.to_json(version)))
    assert store.from_json(models.VersionRecord, written) == version


@pytest.mark.parametrize(
    "change",
    [
        {"extra": 1},
        {"current": "1"},
        {"current": True},
        {"versions": {}},
        {"created_by": {"party": "box", "username": "x", "name": "x"}},
        {"created_by": None},
        {"proposals": ["1"]},
        {"last_run": None},
    ],
)
def test_a_damaged_record_is_refused_whole(change):
    with pytest.raises(ValueError):
        store.from_json(models.PlanRecord, PLAN_JSON | change)
    with pytest.raises(ValueError):
        store.from_json(models.PlanRecord, {k: v for k, v in PLAN_JSON.items() if k != "head"})


def test_a_file_is_written_whole_or_not_at_all(tmp_path, monkeypatch):
    path = tmp_path / "plan.json"
    store.write_file(path, b"one")
    assert path.read_bytes() == b"one" and path.stat().st_mode & 0o777 == 0o600

    def killed(*_):
        raise OSError("killed")

    monkeypatch.setattr(store.os, "replace", killed)
    with pytest.raises(OSError):
        store.write_file(path, b"two")
    assert path.read_bytes() == b"one" and [p.name for p in tmp_path.iterdir()] == ["plan.json"]


def test_a_folder_appears_complete_or_not_at_all(tmp_path):
    with store.new_folder(tmp_path / "versions" / "1") as folder:
        (folder / "plan.json").write_text("{}")
        assert folder.name.startswith(".tmp-") and not (tmp_path / "versions" / "1").exists()
    assert (tmp_path / "versions" / "1" / "plan.json").is_file()
    with pytest.raises(RuntimeError), store.new_folder(tmp_path / "versions" / "2"):
        raise RuntimeError
    with pytest.raises(FileExistsError), store.new_folder(tmp_path / "versions" / "1"):
        pass
    assert [p.name for p in (tmp_path / "versions").iterdir()] == ["1"]


def test_sample_results_need_a_default_and_a_reasonable_size(example):
    assert set(demo.read_sample(example[1]["demo/results.json"].encode())) == {"2026-11", "default"}
    for raw in (b"", b"[]", b"{}", b'{"2026-11": {}}', b'{"default": 1}', b"\xff", b"[" * 60_000):
        assert demo.read_sample(raw) is None
    assert demo.read_sample(b'{"default": {}}' + b" " * demo.MAX_SAMPLE_BYTES) is None


# ---------------------------------------------------------------- the fixtures


def test_the_example_is_the_plan_of_the_documents(example, trust, built):
    found = {}
    for n in (1, 2, 3):
        bundle = check_bundle({"plan.json": example.plan_json[n]}, trust)
        found[n] = (len(built(n).raw), built(n).digest[7:15], capacity(bundle.config))
        assert built(n).raw == canonical(decode(built(n).raw)) + b"\n"
        for step, path in built(n).steps.items():
            node = next(x for x in bundle.plan["nodes"] if x["id"] == step)
            assert node["config"]["code"] == built(n).files[path]
    assert found == {
        1: (3814, "95d08eed", 98),
        2: (4032, "f795ebca", 131),
        3: (4075, "e637936c", 131),
    }


def test_two_members_sign_and_the_box_accepts_their_signatures(
    example, member, keys, tmp_path, settings
):
    folder = tmp_path / "version"
    (folder / "signatures").mkdir(parents=True)
    (folder / "plan.json").write_bytes(example.plan_json[1])
    for person in (INES, SAMIR):
        who = member(person)
        certificate = json.loads(who.certificate)
        assert certified_key(certificate, person.party, keys.trust) == who.signing_key
        assert re.fullmatch("[A-Z2-7]{4}", key_name(who.signing_key))
        write_certificate(folder / "signatures" / f"{person.party}.cert", certificate)
        signature = folder / "signatures" / f"{person.party}.sig"
        signature.write_text(who.sign(example.digests[1]))
    assert load_bundle(folder, keys.trust, signed=True).digest == example.digests[1]
    signature.write_text(who.sign(example.digests[2]))
    with pytest.raises(AuditError):
        load_bundle(folder, keys.trust, signed=True)


def test_the_repository_holds_what_was_pushed(repo, example, config, clock):
    made = repo(example[1], example.subjects[1])
    first = made.head
    clock.tick(3600)
    second = made.push(example[2] | {"README.md": "Synthetic.\n"}, example.subjects[2], "Another")
    assert made.path.is_relative_to(config.file_roots[0]) and made.url.startswith("file:///")
    assert made.heads == [first, second] and first != second

    def bare(*args):
        return made.git(f"--git-dir={made.path}", *args)

    assert bare("rev-parse", "refs/heads/main") == second
    assert bare("log", "-1", "--format=%an|%ct|%s", second) == (
        f"Another|{int(clock().timestamp())}|{example.subjects[2]}"
    )
    assert "config/threshold" not in bare("show", f"{second}:plan.yaml")
    assert bare("show", f"{second}:steps/summary.py") == example[2]["steps/summary.py"].strip()
    made.push({"README.md": None}, "Remove the readme", branch="other")
    assert bare("rev-parse", "refs/heads/main") == second == made.head


def test_the_synthetic_logs_hold_the_counts_of_the_documents(logs):
    counted = {}
    for source in logs.log_sources:
        kept = proxylogs.sessions(proxylogs.load_index(logs, source))
        for session in kept:
            for record in session.records:
                month = record.when[:7]
                parts = record.parts
                sessions, kinds = counted.setdefault((source.id, month), (set(), Counter()))
                if parts:
                    sessions.add(session.id)
                    kinds.update(kind for kind, _ in parts)
    totals = {
        key: (len(sessions), kinds.total(), kinds["request"])
        for key, (sessions, kinds) in counted.items()
    }
    assert totals == {
        ("prod", "2026-11"): (31, 713, 252),
        ("prod", "2026-12"): (28, 1198, 415),
        ("plant", "2026-12"): (13, 828, 207),
    }


def test_the_site_signs_two_people_in_and_leaves_the_third_out(site, monkeypatch):
    """With a stand-in for ``Product.install``: the fixture, not the product, is tested."""

    def install(self, app):
        app.get("/who")(who)

    def who(request: Request):
        return made.product.get_user(request)

    monkeypatch.setattr(product.Product, "install", install)
    made = site()
    assert made.lab.get("/who").json()["username"] == "ines"
    assert made.auditor.get("/who").json()["party"] == "auditor"
    assert made.anyone.get("/who").json() is None
    assert [s.id for s in made.product.get_settings().log_sources] == ["prod", "plant"]


def test_no_test_looks_a_name_up():
    with pytest.raises(OSError, match="no network"):
        socket.getaddrinfo("git.example.org", 443)


# ---------------------------------------------------------------- the samples


# The names of the samples that the screens and their tests count on.
PROMISED = {
    "f1": """login login-refused login-sso home-first-l home-first-a home-needs-l home-needs-a
        home-reviewing-a home-nothing-l home-nothing-a home-running-a home-unreadable-l plans-l
        plans-a plans-empty-l plans-empty-a connect-form connect-refused connect-checking
        connect-failed-reach connect-failed-build connect-taken runs-a
        runs-two-plans-l runs-real-a runs-empty-l data-l data-a data-empty-a activity-l
        activity-a activity-filter-empty-a activity-empty-l settings-l settings-a
        settings-forget-l how-demo-a how-box-l help-journey help-plan help-seal help-signing
        help-box help-run help-data help-limits help-demo help-words help-check-seal
        not-found-a not-found-out went-wrong-l not-sent-here-a locked""",
    "f2": """plan-proposed-l plan-proposed-a plan-lab-signed-l plan-changes-l plan-changes-a
        plan-agreed-new-l plan-agreed-runs-a plan-newer-l plan-newer-a plan-version-2-a
        plan-failed-commit-l plan-went-back-l plan-damaged-a plan-item-data-a
        plan-item-python-a plan-item-model-l plan-item-report-a plan-item-value-a
        plan-item-file-l plan-item-built-a versions-l versions-a
        versions-checked-l plan-runs-a plan-runs-failed-l plan-runs-empty-a plan-runs-unsigned-l
        plan-settings-l plan-settings-unsigned-l plan-settings-remove-l
        commit-build-l commit-box-l commit-unread-l""",
    "f3": """version-first-l version-first-a version-lab-signed-l version-lab-signed-a
        version-auditor-signed-l version-auditor-signed-a version-reviewing-a version-changes-l
        version-changes-a version-withdrawn-a version-agreed-new-l version-agreed-a
        version-was-agreed-l version-replaced-a version-replaced-open-l
        version-replaced-reviewing-a version-ended-l version-damaged-a version-no-root-l
        version-answers-a version-same-values-a version-only-code-a version-sign-l
        version-sign-second-l version-finish-a version-finish-off-a version-finish-refused-a
        version-finish-sign-a version-discard-a code-changed-l code-changed-a code-reviewing-a
        code-all-a code-first-l code-read-only-a code-refused-l discussion-l discussion-a
        discussion-earlier-l discussion-moved-a discussion-empty-l discussion-closed-a""",
    "f4": """new-run-demo-l new-run-demo-a new-run-chosen-a new-run-covered-l new-run-box-l
        new-run-newer-a new-run-refused-a new-run-not-agreed-a new-run-choose-l new-run-choose-a
        new-run-signature-l new-run-damaged-a new-run-empty-l new-run-outside-a
        new-run-unknown-l run-starting-a run-stage-1-l run-stage-2-a run-stage-3-l run-stage-4-a
        run-stage-5-a run-real-stage-3-l run-real-stage-4-a result-demo-a
        result-demo-generated-l result-real-l result-unverified-a result-many-values-a
        run-failed-l run-failed-real-a run-failed-report-a run-interrupted-l""",
}


@pytest.mark.parametrize("part", PROMISED)
def test_every_promised_sample_is_in_its_file(part):
    assert not [name for name in PROMISED[part].split() if PART.get(name) != part]


def test_every_template_has_samples_one_of_them_hostile():
    by_template = {}
    for name in PAGES:
        by_template.setdefault(SAMPLES[name][0], []).append(name)
    assert set(by_template) == set(TEMPLATES)
    for template, names in by_template.items():
        assert any(name.endswith("-hostile") for name in names), template
    assert set(STATES) == set(SAMPLES) == set(PART) and set(MESSAGES) <= set(SAMPLES)


@pytest.mark.parametrize("name", PAGES)
def test_a_sample_is_what_its_template_will_receive(name):
    template, shell, page = SAMPLES[name]
    found = list(problems(page, TEMPLATES[template], "page"))
    if shell is not None:
        found += problems(shell, views.Shell, "shell")
        assert shell.org.party == {"l": "lab", "a": "auditor"}.get(name[-1], shell.org.party)
        # What the server lights in the sidebar for this template is what the sample lights.
        assert shell.active == render.SCREENS.get(template, "") or name.endswith("-hostile")
    if name in MESSAGES:
        found += problems(MESSAGES[name], views.Message, "message")
    assert not found
    said = [*texts(page), STATES[name], *texts(MESSAGES.get(name, ()))]
    assert not [text for text in said if "\u2014" in text or "\u2013" in text]
    if template == "version.html":  # Changes: what changes and the files. Discussion: itself
        shown = [part is not None for part in (page.summary, page.code, page.discussion)]
        assert shown == ([True, True, False] if page.tab == "changes" else [False, False, True])


def beams(value):
    """The things a page lights. A dialog has a beam of its own, so it does not count here."""
    if isinstance(value, views.SignDialog | views.FinishDialog | views.ConfirmDialog):
        return
    if is_dataclass(value):
        if getattr(value, "beam", False) or isinstance(value, views.VersionHead) and value.yours:
            yield type(value).__name__
        for f in fields(value):
            yield from beams(getattr(value, f.name))
    elif isinstance(value, tuple):
        for item in value:
            yield from beams(item)


@pytest.mark.parametrize("name", PAGES)
def test_a_sample_lights_one_thing_at_most(name):
    assert len(list(beams(SAMPLES[name][2]))) <= 1


@pytest.mark.parametrize("name", PAGES)
def test_a_sample_of_a_demo_server_claims_nothing_of_a_box(name):
    """No page of a simulated run says that something was attested or verified."""
    _, shell, page = SAMPLES[name]
    if shell is None or not shell.demo or name.endswith("-hostile"):
        return
    said = " ".join(texts(page))
    assert "Signature verified" not in said and "Signature valid" not in said
    assert "attested before" not in said and "encrypted and signed" not in said
    if isinstance(page, views.RunPage):
        # One page a run: the stages say what the block "Evidence" said. Of the five, a
        # simulated run does the first at most, and its output is never what a box released.
        assert "Simulated" in said and page.head.simulated
        states = [stage.state for stage in page.stages.stages]
        assert "done" not in states[1:]
        if page.output:
            assert (page.output.released, page.output.verified) == (False, None)
            assert page.output.sample


def test_a_hostile_sample_reaches_a_template_as_text_and_its_markup_is_escaped_already():
    for name in PAGES:
        if not name.endswith("-hostile"):
            continue
        found = list(texts(SAMPLES[name][2]))
        assert HOSTILE in found and any(len(t) == 400 for t in found), name
        assert not [t for t in found if isinstance(t, Markup) and "<script" in t], name


def test_the_seals_of_the_samples_are_those_of_the_example(example):
    for n in (1, 2, 3):
        assert common.mark(n).digest == example.digests[n].removeprefix("sha256:")


# ---------------------------------------------------------------- drawing


def test_the_filters_write_one_form_each(example):
    env = render.environment()
    line = (
        "{{ at | day }}|{{ at | moment }}|{{ at | hm }}|{{ 1198 | number }}|{{ digest | short }}"
        "|{{ digest | groups | join(' ') }}|{{ asset('base.css') }}"
    )
    _, shell, _ = SAMPLES["home-first-l"]
    drawn = env.from_string(line).render(
        at="2026-12-29T10:12:03Z", digest=example.digests[1], shell=shell
    )
    assert drawn == (
        "29 Dec 2026|29 Dec 2026, 10:12 UTC|10:12 UTC|1,198|95d08eed"
        "|95d08eedf0d29f06 73ba0bd341072332 82c148ab409a4507 ebbc7f1ccd5888ac"
        "|/assets/product/base.css?v=1"
    )
    with pytest.raises(UndefinedError):
        env.from_string("{{ page.missing }}").render(page=shell)


@pytest.fixture
def gallery(tmp_path):
    folder = tmp_path / "templates"
    folder.mkdir()
    return TestClient(create_gallery(folder), follow_redirects=False), folder


def test_the_gallery_lists_every_sample_and_shows_its_data_until_the_template_exists(gallery):
    browser, _ = gallery
    index = browser.get("/")
    assert index.status_code == 200 and index.text.count("not written yet") == len(
        {template for template, _, _ in SAMPLES.values()}
    )
    for name, (template, _, _) in SAMPLES.items():
        assert f'href="/s/{name}?theme=light"' in index.text
        page = browser.get(f"/s/{name}")
        assert page.status_code == 200 and f"{template} does not exist yet" in page.text
        assert "<script" not in page.text and "<script" not in browser.get(f"/data/{name}").text


def test_the_gallery_draws_a_template_with_the_headers_of_the_product(gallery):
    browser, folder = gallery
    (folder / "plain.html").write_text("{{ theme }} <h1>{{ page.title }}</h1>{{ asset('a.css') }}")
    page = browser.get("/s/plain-hostile?theme=light")
    assert page.text.startswith("light <h1>&lt;script&gt;")
    assert page.headers["content-security-policy"] == render.HEADERS["Content-Security-Policy"]
    assert browser.get("/s/not-found-out").text.startswith("dark ")
    back = browser.post(
        "/theme", data={"theme": "light"}, headers={"referer": "http://x/s/how-box-l"}
    )
    assert (back.status_code, back.headers["location"]) == (303, "/s/how-box-l")
    assert browser.get("/s/not-found-out").text.startswith("light ")
    (folder / "plain.html").write_text("{{ page.missing }}")  # a template is read again
    broken = browser.get("/s/went-wrong-l")
    assert broken.status_code == 500 and "missing" in broken.text
    assert browser.get("/s/none").status_code == 404
    assert browser.post("/plans/subscription-use/check").status_code == 404


def test_the_gallery_draws_no_page_that_breaks_a_rule(gallery):
    browser, folder = gallery
    lit = '<a class="btn beam">x</a>'
    for body, rule in {
        "<p>no title</p>": "not exactly one h1",
        "<h1>x</h1><h1>y</h1>": "not exactly one h1",
        '<h1 style="color: red">x</h1>': "&lt;h1&gt; has style",
        '<h1 onclick="x">x</h1>': "&lt;h1&gt; has onclick",
        "<h1>x</h1><script>1</script>": "a script without src",
        '<h1 id="a">x</h1><p id="a">y</p>': "the id a twice",
        f"<h1>x</h1>{lit}{lit}": "more than one beam",
    }.items():
        (folder / "plain.html").write_text(body)
        found = browser.get("/s/not-found-a")
        assert found.status_code == 500 and f"<li>{rule}</li>" in found.text, body
        assert browser.get("/s/not-found-a?rules=off").text == body
    dialog = f'<dialog id="sign">{lit}</dialog>'  # it stands over the page and has its own
    (folder / "plain.html").write_text(f"<h1>x</h1>{lit}{dialog}<template>{lit}</template>")
    assert browser.get("/s/not-found-a").status_code == 200


def test_the_gallery_answers_what_the_panel_and_the_seals_ask_for(gallery, example):
    browser, folder = gallery
    (folder / "help.html").write_text("<h2>{{ page.title }}</h2>{{ page.open }}")
    assert browser.get("/help/seal").text == "<h2>Versions and digests</h2>"
    assert browser.get("/help/bits").text == "<h2>Words</h2>bits"
    assert browser.get("/help/nothing").status_code == 404
    # The inks of a seal are gone with the seal: the gallery serves no such sheet.
    digest = example.digests[1].removeprefix("sha256:")
    assert browser.get(f"/inks/{digest}.css").status_code == 404


def test_the_gallery_can_load_the_samples_of_one_lane():
    code = "import samples; print(*sorted({*samples.PART.values()}), len(samples.SAMPLES))"
    done = subprocess.run(
        [sys.executable, "-c", code],
        cwd=Path(__file__).parent,
        env=os.environ | {"SNOOPY_SAMPLES": "f3", "PYTHONPATH": str(UI_ROOT)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    part, count = done.stdout.split()
    assert part == "f3" and int(count) == list(PART.values()).count("f3"), done.stderr


def test_the_gallery_starts_as_a_file():
    done = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("gallery.py")), "--help"],
        cwd=UI_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0 and "--port" in done.stdout, done.stderr
