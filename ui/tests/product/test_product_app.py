"""The router on an application: headers, sizes, scripts, the theme, the sign-in page, the
webhook, the start and the end of the server. ``asked`` puts samples in the place of the page
builders, so these tests are about the routes alone."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from dataclasses import replace

import pytest
from conftest import INES, SAMIR, START
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from product_server import STATES, advance, create, make_repository

from server import product
from server.config import UI_ROOT
from server.product import render, routes, words
from server.product.pages import home as home_page
from server.product.pages import shell as shell_page
from server.product.store import Store

HTML = {"accept": "text/html,application/xhtml+xml"}


# ---------------------------------------------------------------- a script


def test_a_script_gets_the_address_with_its_fragment(journey, asked):
    """A browser hides the fragment of a redirect from the script that follows it."""
    j = journey.connect()
    form = {"file": "steps/summary.py", "line": "3", "body": "Look."}
    at = f"{j.plan}/versions/1/lines"
    answer = j.lab.post(at, data=form, headers={"x-flow": "1"})
    assert answer.status_code == 200
    there = f"{j.plan}/versions/1#file-steps-summary-py-L3"
    assert answer.headers["x-flow-location"] == there
    assert "location" not in answer.headers
    empty = j.lab.post(at, data=form | {"body": " "}, headers={"x-flow": "1"})
    assert empty.status_code == 422
    assert empty.headers["content-type"].startswith("text/html")


# ---------------------------------------------------------------- every answer


def test_the_headers_of_every_answer(journey, asked):
    j = journey
    form = {"url": "ftp://x", "branch": "main"}
    answers = [
        j.lab.get("/"),
        j.lab.get("/plans/none"),
        j.lab.get("/none", headers=HTML),
        j.lab.post("/connect", data=form),
        j.lab.post("/connect", data=form, headers={"origin": "https://elsewhere.example"}),
        j.lab.post("/theme", data={"theme": "light"}),
        j.site.anyone.get("/"),
    ]
    assert [a.status_code for a in answers] == [200, 404, 404, 422, 403, 303, 303]
    for answer in answers:
        for name, value in render.HEADERS.items():
            assert answer.headers[name] == value
    policy = render.HEADERS["Content-Security-Policy"]
    assert "unsafe" not in policy
    assert "frame-ancestors 'none'" in policy


def test_a_post_says_its_size_before_it_is_read(journey):
    lab = journey.lab

    def chunks():
        yield b"body=x"

    assert lab.post("/theme", content=chunks()).status_code == 411
    read = []

    def endless():
        read.append(1)
        yield b"x" * 100

    big = lab.post("/theme", content=endless(), headers={"content-length": "1000001"})
    assert big.status_code == 413
    odd = lab.post("/theme", content=b"", headers={"content-length": "-1"})
    assert odd.status_code == 411
    assert lab.post("/theme", data={"theme": "x" * 1_000_001}).status_code == 413


def test_a_mistake_of_the_server_shows_no_detail(journey, monkeypatch, asked):
    def fail(*args):
        raise RuntimeError("a secret of the server")

    monkeypatch.setattr(home_page, "home", fail)
    page = journey.lab.get("/")
    assert page.status_code == 500
    assert words.WENT_WRONG[1] in page.text
    assert "secret" not in page.text
    # Not even when the shell of the page cannot be made.
    monkeypatch.setattr(shell_page, "shell", fail)
    bare = journey.lab.get("/")
    assert bare.status_code == 500
    assert words.WENT_WRONG[1] in bare.text
    assert "secret" not in bare.text


def test_an_unknown_address(settings, config, logs):
    """A browser gets the page; a script, and an old route's own refusal, keep their JSON."""
    app = FastAPI()
    product.create(lambda: logs, lambda request: None, config).install(app)

    @app.get("/old")
    def old():
        raise HTTPException(404, "No such agreement.")

    @app.get("/old-page")
    def old_page():
        return HTMLResponse("gone", 404)

    client = TestClient(app)
    page = client.get("/nowhere", headers=HTML)
    assert page.status_code == 404
    assert words.NOT_FOUND[0] in page.text
    assert client.get("/nowhere").json() == {"detail": "Not Found"}
    assert client.get("/old", headers=HTML).json() == {"detail": "No such agreement."}
    assert client.get("/old-page", headers=HTML).text == "gone"


# ---------------------------------------------------------------- small acts


def test_the_theme(journey, pages, asked):
    j = journey.connect()
    j.lab.get(j.plan)
    assert pages[-1].shell.theme == "dark"
    here = f"http://testserver{j.plan}/versions/1/code?show=all&m=check-none"
    answer = j.lab.post("/theme", data={"theme": "light"}, headers={"referer": here})
    assert answer.headers["location"] == f"{j.plan}/versions/1/code?show=all"
    cookie = answer.headers["set-cookie"].lower()
    assert "max-age=31536000" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    j.lab.get(j.plan)
    assert pages[-1].shell.theme == "light"
    odd = j.lab.post("/theme", data={"theme": '"><script>'})
    assert "set-cookie" not in odd.headers
    for elsewhere in ("https://elsewhere.example/plans", "http://testserver/a/demo", "x"):
        answer = j.lab.post("/theme", data={"theme": "dark"}, headers={"referer": elsewhere})
        assert answer.headers["location"] == "/"


def test_the_check_answers_in_the_line_of_its_button(journey, pages, asked):
    j = journey.connect()
    for page in ("/versions", "/settings", "/versions/1"):
        here = f"http://testserver{j.plan}{page}?m=removed"
        there = j.lab.post(f"{j.plan}/check", headers={"referer": here}).headers["location"]
        assert there == f"{j.plan}{page}?m=check-none"
        j.lab.get(there)
        told = pages.page
        line = told.head.request.check if page == "/versions/1" else told.check
        assert line.answer.text == f"No new commit on main since {j.repo.head[:7]}."
        assert pages.message is None


def test_the_answer_of_a_check_is_said_also_where_its_line_has_gone(journey, pages, asked):
    """The button stood on a request that this very commit answered."""
    j = journey.connect()
    assert j.push(2) == "check-built"
    j.lab.get(f"{j.plan}?m=check-built")  # a page that has no such line
    assert "version 2" in pages.message.lower()


def test_a_plan_saves_no_data_source(journey, pages, asked):
    """The data a run reads is chosen on New run: the address that saved it for a plan is gone,
    for whatever it is sent."""
    j = journey.connect(source=None)
    for given in ({"source": "prod"}, {"source": "../prod"}, {"source": "prod", "from": "connect"}):
        assert j.lab.post(f"{j.plan}/source", data=given).status_code == 404
    assert j.record().source_id is None


def test_a_plan_with_a_signature_is_not_removed(journey, pages, asked):
    j = journey.connect()
    j.sign("lab", 1)
    kept = j.lab.post(f"{j.plan}/remove")
    assert kept.headers["location"] == f"{j.plan}/settings?m=remove-refused"
    j.lab.get(kept.headers["location"])
    assert pages.message == words.KEPT
    assert j.record() is not None


def test_a_plan_without_a_signature_is_removed(journey, pages, asked):
    j = journey.connect()
    gone = j.lab.post(f"{j.plan}/remove")
    assert gone.headers["location"] == "/plans?m=removed"
    j.lab.get("/plans?m=removed")
    assert pages.message == "The plan was removed. Your repository was not touched."
    assert j.record() is None
    assert j.lab.get(j.plan).status_code == 404


def test_a_plan_is_not_removed_while_its_repository_is_read(journey, pages, asked):
    """The answer comes at once: a request that waited would hold a thread of the server for
    as long as the repository's host likes."""
    j = journey.connect()
    with j.product.store.git_lock(j.id):
        kept = j.lab.post(f"{j.plan}/remove")
    assert kept.headers["location"] == f"{j.plan}/settings?m=remove-busy"
    j.lab.get(kept.headers["location"])
    assert pages.message.startswith("The plan was not removed: Snoopy is reading its repository")
    assert j.record() is not None
    assert j.lab.post(f"{j.plan}/remove").headers["location"] == "/plans?m=removed"


def fail_once(monkeypatch, when):
    """No room on the disk for one write of the plan."""
    real, left = Store.save_plan, [1]

    def save(self, plan):
        if left and when(plan):
            left.pop()
            raise OSError(28, "No space left on device")
        return real(self, plan)

    monkeypatch.setattr(Store, "save_plan", save)


@pytest.mark.parametrize("then", ["a push", "another press"])
def test_an_agreement_whose_last_write_failed_is_completed_by_the_next_act(
    journey, monkeypatch, then
):
    """Both signatures are stored and the proposal says "agreed": only plan.json lacks it."""
    j = journey.connect()
    assert j.sign("lab", 1).status_code == 200
    fail_once(monkeypatch, lambda plan: bool(plan.agreed))
    assert j.sign("auditor", 1).status_code == 500
    assert j.product.store.proposal(j.id, 1).closed.why == "agreed" and not j.record().agreed
    if then == "a push":
        assert j.push(2) == "check-built"
        assert j.product.store.proposal(j.id, 2).base == 1
    else:
        assert j.sign("auditor", 1).status_code == 409
    assert [agreed.n for agreed in j.record().agreed] == [1]


def test_nothing_is_said_of_a_version_the_plan_does_not_hold_yet(journey, asked, monkeypatch):
    """A check that stopped half way: the next one builds the version again, and what was said
    of it would go with it. A page cannot open it, so nothing can be said."""
    j = journey.connect()
    fail_once(monkeypatch, lambda plan: plan.current == 2)
    assert j.push(2) == "check-unreachable"
    at, said = f"{j.plan}/versions/2/comments", {"body": "Explain the count."}
    assert j.auditor.post(at, data=said).status_code == 404
    j.clock.tick(600)
    j.lab.post(f"{j.plan}/check")
    assert j.auditor.post(at, data=said).status_code == 303
    events = j.product.store.proposal(j.id, 1).events
    assert [(e.kind, e.n) for e in events] == [("version", 1), ("version", 2), ("comment", 2)]


def test_the_downloads(journey):
    j = journey.connect().agree(1)
    plan = j.auditor.get(f"{j.plan}/versions/1/plan.json")
    assert plan.content == j.example.plan_json[1]
    assert plan.headers["content-disposition"] == 'attachment; filename="plan.json"'
    for browser, party in ((j.lab, "lab"), (j.auditor, "auditor")):
        own = browser.get(f"{j.plan}/versions/1/signature")
        assert f'filename="{j.id}-v1-{party}.sig"' in own.headers["content-disposition"]
        stored = j.product.signing.signatures(j.id, 1)[party]
        assert own.text.strip() == j.keys[party].sign(j.example.digests[1])
        assert stored is not None


def test_a_connection_stops_at_the_check_that_failed(site, repo, example, asked):
    made, there = site(), repo(example[1])
    form = {"url": there.url, "branch": "nowhere", "folder": "/"}
    job = made.lab.post("/connect", data=form).headers["location"]
    made.product.sync.wait(job.rsplit("/", 1)[1])
    made.lab.get(job)
    told = asked[-1].given["job"]
    assert told.error == "no_branch"
    assert [stage.state for stage in told.stages] == [
        "done",
        "failed",
        "waiting",  # nothing will come of it: the page says "not done"
        "waiting",
    ]


def test_a_connection_that_is_refused_keeps_what_was_typed(journey, asked):
    lab = journey.lab
    typed = {"url": "http://git.example.invalid/x", "branch": "main", "folder": "/audit"}
    assert lab.post("/connect", data=typed).status_code == 422
    given = asked[-1].given
    assert given["typed"] == tuple(typed.values())
    assert given["said"].text == (
        "The address must start with https:// or file://. Nothing was connected."
    )
    secret = "https://someone:hunter2@git.example.invalid/x"  # noqa: S105 (invented)
    refused = lab.post("/connect", data={"url": secret, "branch": "main"})
    assert refused.status_code == 422
    assert asked[-1].given["typed"][0] == ""
    assert "hunter2" not in refused.text and "hunter2" not in str(asked)


@pytest.mark.parametrize(
    ("end", "form", "kind", "tab"),
    [
        ("/comments", {"body": "x" * 10_001}, "comment", "discussion"),
        ("/lines", {"file": "plan.yaml", "line": "4", "body": ""}, "line", "changes"),
        ("/lines", {"file": "x.py", "line": "4", "body": "Hm"}, "line", "changes"),
        ("/lines", {"file": "plan.yaml", "line": "x", "body": "Hm"}, "line", "changes"),
        ("/threads/t1/replies", {"body": " "}, "reply", "discussion"),
    ],
)
def test_a_refused_text_is_still_in_its_field(journey, asked, end, form, kind, tab):
    j = journey.connect()
    there = f"{j.plan}/versions/1"
    first = {"file": "plan.yaml", "line": "4", "body": "One."}
    assert j.lab.post(f"{there}/lines", data=first).status_code == 303
    before = j.product.store.proposal(j.id, 1)
    assert j.lab.post(there + end, data=form).status_code == 422
    given = asked[-1].given
    assert asked[-1].builder == "version.version" and given["tab"] == tab
    typed = given["typed"]
    assert (typed.form, typed.text) == (kind, form["body"])
    assert typed.file == form.get("file", "") and typed.error.endswith(".")
    assert typed.line == {"4": 4}.get(form.get("line", ""))
    assert "\u2014" not in typed.error
    assert j.product.store.proposal(j.id, 1) == before


def test_a_refused_text_is_drawn_on_the_tab_it_was_sent_from(journey, asked):
    """A thread stands in Changes and in Discussion; what the files are compared with stays."""
    j = journey.connect()
    j.push(2)
    there = f"{j.plan}/versions/2"
    j.lab.post(f"{there}/lines", data={"file": "plan.yaml", "line": "4", "body": "One."})
    here = {"referer": f"http://testserver{there}?base=1&show=all"}
    refused = j.auditor.post(f"{there}/threads/t1/replies", data={"body": ""}, headers=here)
    assert refused.status_code == 422
    given = asked[-1].given
    assert (given["tab"], given["base"], given["show"]) == ("changes", 1, "all")
    taken = j.auditor.post(f"{there}/threads/t1/replies", data={"body": "Yes."}, headers=here)
    assert taken.headers["location"] == f"{there}?base=1&show=all#t1"
    # A page left open on the tab Code of before answers on Changes, which holds its files.
    old = {"referer": f"http://testserver{there}/code?base=1"}
    again = j.auditor.post(f"{there}/threads/t1/replies", data={"body": "And."}, headers=old)
    assert again.headers["location"] == f"{there}?base=1#t1"
    talk = {"referer": f"http://testserver{there}/discussion"}
    said = j.auditor.post(f"{there}/threads/t1/replies", data={"body": "So."}, headers=talk)
    assert said.headers["location"] == f"{there}/discussion#t1"
    alone = j.auditor.post(f"{there}/threads/t1/resolve")
    assert alone.headers["location"] == f"{there}/discussion#t1"


def test_approving_without_a_script_signs_nothing_and_keeps_the_text(journey, asked):
    j = journey.connect()
    at = f"{j.plan}/versions/1/review/finish"
    answer = j.auditor.post(at, data={"outcome": "approve", "body": "Good."})
    assert answer.status_code == 422
    given = asked[-1].given
    assert (given["dialog"], given["typed"].text, given["typed"].outcome) == (
        "finish",
        "Good.",
        "approve",
    )
    assert "Nothing was signed." in given["typed"].error
    assert j.auditor.post(at, data={"outcome": "x"}).status_code == 422
    assert not j.product.store.signed(j.id)


def test_a_start_that_is_refused_keeps_the_period(journey, asked):
    j = journey.connect()
    answer = j.lab.post(f"{j.plan}/runs/new", data={"period": "2026-12"})
    assert answer.status_code == 422
    given = asked[-1].given
    assert asked[-1].builder == "new_run.new_run" and given["period"] == "2026-12"
    assert given["error"].endswith(".") and "None" not in given["error"]
    assert j.record().last_run == 0  # a start that is refused spends no number


# ---------------------------------------------------------------- signing in


def test_the_sign_in_page(site, pages, asked):
    made = site()

    @made.app.get("/login")
    def login(request: routes.base.Request):
        return made.product.login(
            request, next="/plans", err="Unknown account.", status=401, username="ines"
        )

    answer = made.anyone.get("/login?m=sso-off")
    assert answer.status_code == 401
    drawn = pages[-1]
    assert (drawn.template, drawn.shell) == ("login.html", None)
    assert drawn.message.text == "Single sign-on is not configured on this server."
    assert asked[-1].given == {
        "next": "/plans",
        "local": False,
        "err": "Unknown account.",
        "username": "ines",
    }
    made.anyone.get("/login?m=You+won")
    assert pages.message is None


# ---------------------------------------------------------------- the webhook


@pytest.fixture
def hooked(config, repo, example, clock, member, logs):
    """A site whose configuration has a webhook secret."""
    from conftest import INES as person

    secret = "synthetic-webhook-secret"  # noqa: S105
    app = FastAPI()
    user = {"party": "lab", "username": person.username, "display_name": person.name}
    made = product.create(lambda: logs, lambda r: user, replace(config, webhook_secret=secret))
    made.install(app)
    made.store.open()
    repository = repo(example[1])
    made.sync.wait(made.sync.connect(person, repository.url, "main", "/"))
    looked: list[str] = []
    made.sync.look = looked.append
    yield TestClient(app), secret, looked
    made.store.close()


def test_the_webhook_only_says_look(hooked):
    client, secret, looked = hooked
    at, body = "/hooks/push/subscription-use", b'{"ref": "refs/heads/other"}'
    signed = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    foreign = {"origin": "https://git.example.invalid"}  # a host is not one of our pages
    assert client.post(at, content=body, headers={"x-hub-signature-256": signed}).status_code == 202
    assert (
        client.post(at, content=body, headers={"x-gitlab-token": secret} | foreign).status_code
        == 202
    )
    assert looked == ["subscription-use"] * 2
    refused = [
        client.post(at, content=body),
        client.post(at, content=body + b" ", headers={"x-hub-signature-256": signed}),
        client.post(at, content=body, headers={"x-hub-signature-256": "sha256="}),
        client.post(at, content=body, headers={"x-hub-signature-256": b"sha256=\xe9"}),
        client.post(at, content=body, headers={"x-gitlab-token": secret[:-1]}),
        client.post("/hooks/push/none", content=body, headers={"x-gitlab-token": secret}),
        client.post("/hooks/push/..", content=body, headers={"x-gitlab-token": secret}),
    ]
    assert [r.status_code for r in refused] == [404] * 7
    assert len({r.text for r in refused[:-1]}) == 1
    assert looked == ["subscription-use"] * 2


def test_without_a_secret_there_is_no_webhook(journey):
    journey.connect()
    answer = journey.site.anyone.post(
        f"/hooks/push/{journey.id}", content=b"", headers={"x-gitlab-token": ""}
    )
    assert answer.status_code == 404


# ---------------------------------------------------------------- the server's life


def application(settings, config):
    user = {"party": "lab", "username": INES.username, "display_name": INES.name}
    app = FastAPI()
    made = product.create(lambda: settings, lambda request: user, config)
    made.install(app)
    return app, made


def test_a_second_server_on_the_same_folder_answers_503(logs, config, pages, asked):
    first, _ = application(logs, config)
    second, made = application(logs, config)
    with TestClient(first) as one:
        assert one.get("/").status_code == 200
        with TestClient(second) as two:
            assert made.locked
            answer = two.get("/")
            assert answer.status_code == 503
            assert pages.page.text == words.LOCKED
            assert two.post("/connect", data={"url": "x"}).status_code == 503
        assert one.get("/").status_code == 200
    third, made = application(logs, config)
    with TestClient(third) as three:  # the lock ends with the server that held it
        assert three.get("/").status_code == 200
        assert not made.locked


def test_creating_the_product_touches_no_disk(logs, config):
    application(logs, config)
    assert not config.data_dir.exists()


def test_a_second_server_reads_the_state_of_the_first(journey, logs, config):
    j = journey.connect().agree(1)
    done, told = j.run(), j.product.store.activity.read(INES)
    j.push(2)
    before = j.record(), j.product.store.proposals(j.id), j.product.runs.list()
    j.product.store.close()
    app, made = application(logs, config)
    with TestClient(app) as client:
        assert (made.store.plan(j.id), made.store.proposals(j.id), made.runs.list()) == before
        again = made.store.activity.read(INES)[0]
        assert [one for one in again if one in told[0]] == told[0]
        assert len({one.key for one in again}) == len(again) == len(told[0]) + 1  # version 2
        assert client.get(done).status_code == 200
        assert client.get(f"{done}/report.json").status_code == 200


# ---------------------------------------------------------------- the launcher, and the assets


@pytest.mark.parametrize("state", STATES)
def test_the_launcher_reaches_each_state(tmp_path, state):
    app = create(tmp_path, lambda request: SAMIR)
    repository = make_repository(tmp_path)
    with TestClient(app) as client:
        advance(app, repository, state)
        assert client.get("/", headers=HTML).status_code == 200
        made = app.state.snoopy_product
        plan = made.store.plan("subscription-use")
        if state == "empty":
            assert plan is None
            return
        later = state in ("newer", "reviewing", "requested")
        assert plan.current == (2 if later else 1)
        assert len(plan.agreed) == (later or state in ("agreed", "run"))
        assert len(made.runs.list()) == (later or state == "run")
        said = [thread.n for p in made.store.proposals(plan.plan_id) for thread in p.threads]
        sent = {"connected": [], "newer": [1, 2], "reviewing": [1, 2], "requested": [1, 2, 2]}
        assert said == sent.get(state, [1])  # a pending comment is not one of them


def test_the_clock_of_the_tests_is_used(config):
    assert config.now() == START


def test_nothing_is_fetched_from_another_server():
    """The scripts and styles of the product name no other host."""
    for file in sorted((UI_ROOT / "assets" / "product").rglob("*")):
        if file.suffix in (".js", ".css"):
            text = re.sub(r"http://www\.w3\.org/\S*", "", file.read_text(encoding="utf-8"))
            assert "@import" not in text or "url(http" not in text
            assert not re.search(r"(src|url\(|fetch\()\s*[=(\"']*https?://", text), file.name
    assert json.dumps(render.HEADERS).count("http") == 0
