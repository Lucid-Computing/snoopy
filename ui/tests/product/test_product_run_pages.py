"""Runs as pages: New run with its data source, a run on its one page in all its states, and the
lists.
The demo pages go through the product's own addresses; the pages of a box run are built from the
records that the stand-in of test_product_boxrun.py leaves.

Nothing here reads a template."""

from __future__ import annotations

import json
import re
import shutil
import threading
from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from samples import SAMPLES
from test_product_boxrun import desk as boxed  # noqa: F401  (a fixture)
from test_product_boxrun import follow
from test_product_contract import beams, problems, texts
from test_product_migrate import OLD, SECOND, old_folder
from test_product_runs import ID

from server.product import counts, meaning, render, views, words_run
from server.product.pages import context, data, new_run, plan, runs
from server.product.pages import run as run_page
from server.product.runs import Runs
from server.product.signing import Signing
from server.product.store import Damaged, Refused, Store

PLAN = f"/plans/{ID}"
BOTH = (INES, SAMIR)
KINDS = {
    views.NewRunPage: "new_run.html",
    views.RunPage: "run.html",
    views.RunsPage: "runs.html",
    views.PlanRunsPage: "plan_runs.html",
}


@pytest.fixture(autouse=True)
def neighbours(monkeypatch):
    """The head of a plan is another page's work: these tests read what is under it."""
    head = SAMPLES["plan-runs-a"][2].head
    monkeypatch.setattr(plan, "head", lambda ctx, person, seen, tab: head)


def checked(page):
    """The page, after the rules that every page keeps."""
    assert type(page) in KINDS
    assert not list(problems(page, type(page), "page"))
    assert len(list(beams(page))) <= 1
    assert not [text for text in texts(page) if re.search("[\u2013\u2014]", text)]
    return page


def desk_context(desk) -> context.Context:
    return context.Context(
        store=desk.store,
        sync=None,
        reviews=None,
        signing=desk.signing,
        runs=desk.runs,
        config=desk.config,
        settings=desk.settings,
        trust=json.loads(desk.keys.trust_file.read_text()),
        activity=desk.store.activity,
    )


def seen_by_both(desk, number=1):
    """The page of a run. Both organisations read the same."""
    ctx = desk_context(desk)
    lab, auditor = (checked(run_page.run(ctx, who, ID, number)) for who in BOTH)
    assert lab == auditor
    return lab


def facts(page) -> dict:
    """The facts of a run's band, by their label."""
    return {fact.label: fact for fact in page.head.facts}


def states(page) -> list[str]:
    return [stage.state for stage in page.stages.stages]


def pills(page) -> list[str]:
    """The state of a run, then "Simulated" when it is."""
    return [pill.text for pill in (page.head.state, *page.head.pills)]


def box_mode(j) -> None:
    """The journey's server, from here on with a box, and with data that may be real."""
    j.product.config = replace(j.product.config, run_mode="box", synthetic_logs=False)
    j.product.runs.config = j.product.config


# ---------------------------------------------------------------- the flow, on a demo server


def test_from_new_run_to_the_result_and_back(journey, pages):
    """A simulated run, with the data source chosen on New run."""
    j = journey.connect(source=None).agree(1)
    j.auditor.get(f"{j.plan}/runs/new")
    form = checked(pages.page)
    assert (form.blocked, form.error) == (None, None)
    assert (form.plan.text, form.plan.href, form.version.text) == (
        "Subscription use",
        j.plan,
        "Version 1",
    )
    assert form.tag == (1, j.product.store.version(j.id, 1).digest)
    assert [(s.id, s.chosen) for s in form.sources] == [("prod", True), ("plant", False)]
    assert form.sources[0].line == "59 sessions, 1,911 records, 9 Nov to 27 Dec 2026"
    assert form.sources[1].href == f"{j.plan}/runs/new?source=plant"
    assert form.source == "prod"
    assert [card.chosen for card in form.periods] == [False, False]
    assert form.start.off == "Choose a month first."
    assert form.frame.crumbs[1].href == f"{j.plan}/runs"

    j.auditor.get(f"{j.plan}/runs/new?period=2026-12")
    form = checked(pages.page)
    december, november = form.periods
    assert december.chosen and not november.chosen
    assert december.details == ("The plan reads 415 of the 1,198 records: requests only.",)
    assert (december.sessions, december.records, december.pill.text) == (28, 1198, "Not over yet")
    assert december.days.svg.count("chart-bar") + december.days.svg.count("chart-zero") == 29
    assert december.days.caption.startswith("Sessions per day, UTC. Most in a day: ")
    assert november.pill is None and len(november.details) == 1
    assert form.start.off is None and form.start.href == f"{j.plan}/runs/new"
    assert (form.start.text, form.start_names) == ("Start simulated run", None)
    assert [field.name for field in form.fields] == ["sessions", "not_work_share", "over_threshold"]
    assert form.kind_text == (
        "No box is connected. Nothing is encrypted or sent. The values are sample values written"
        " by Northwind Labs, not measured."
    )
    assert form.sources[1].href == f"{j.plan}/runs/new?source=plant&period=2026-12"

    answer = j.auditor.post(form.start.href, data={"period": december.id, "source": form.source})
    done = answer.headers["location"]
    assert (answer.status_code, done) == (303, f"{j.plan}/runs/1")
    j.auditor.get(done)
    page = checked(pages.page)
    assert (page.live, page.failed) == (False, None)
    assert page.head.question == "Is the assistant subscription used for company work?"
    assert (page.head.plan.text, page.head.plan.href) == ("Subscription use", j.plan)
    # A table in the plan's order: nothing is picked out as a headline figure.
    assert [(f.name, f.text, f.released_as) for f in page.output.figures] == [
        ("sessions", "28", None),
        ("not_work_share", "0.071", None),
        ("over_threshold", "No", "released as false"),
    ]
    assert all(f.has_meaning and not f.headline for f in page.output.figures)
    assert (page.output.sample, page.output.released) == ("Sample values", False)
    assert [action.kind for action in page.head.actions] == ["download", "print"]
    assert (facts(page)["Data source"].values, facts(page)["Data source"].note) == (
        ("prod",),
        "assistant-prod in the plan",
    )
    assert (facts(page)["Period"].values, facts(page)["Period"].note) == (
        ("December 2026",),
        "Not over yet",
    )
    assert facts(page)["Records"].note == "415 read by the plan"
    assert facts(page)["Started by"].values == (f"{SAMIR.name}, Halden Assurance",)

    # A run has one page. The address of its old second tab leads there.
    old = j.lab.get(f"{done}/how-it-ran")
    assert (old.status_code, old.headers["location"]) == (303, done)
    assert j.lab.get(page.head.actions[0].href).status_code == 200
    j.lab.get(page.frame.crumbs[1].href)
    assert [row.obj.text for row in checked(pages.page).runs.rows] == ["Run 1"]


def test_the_data_source_is_chosen_with_the_period(journey, pages):
    """By either organisation, when the run starts. It is no setting of the plan."""
    j = journey.connect(source=None).agree(1)
    for browser in (j.lab, j.auditor):
        browser.get(f"{j.plan}/runs/new?source=plant")
        form = checked(pages.page)
        assert (form.source, [s.chosen for s in form.sources]) == ("plant", [False, True])
        assert [(card.id, card.sessions, card.records) for card in form.periods] == [
            ("2026-12", 13, 828)
        ]
        assert not hasattr(form, "settings") and not hasattr(form, "question")
    answer = j.auditor.post(f"{j.plan}/runs/new", data={"period": "2026-12", "source": "plant"})
    assert answer.status_code == 303
    (run,) = j.product.runs.list()
    assert (run.scope.source_id, run.scope.sessions) == ("plant", 13)
    assert j.record().source_id is None  # nothing was saved on the plan
    j.auditor.get(answer.headers["location"])
    assert facts(checked(pages.page))["Data source"].values == ("plant",)
    # The next run of this plan starts from the source of the last one.
    j.lab.get(f"{j.plan}/runs/new")
    assert pages.page.source == "plant"
    # A source this server does not offer: not chosen on the page, refused at the start.
    j.lab.get(f"{j.plan}/runs/new?source=nowhere")
    assert pages.page.source == "plant"
    refused = j.lab.post(f"{j.plan}/runs/new", data={"period": "2026-12", "source": "nowhere"})
    assert refused.status_code == 422
    assert pages.page.error == (
        "The run could not start: this server does not hold that data source. Nothing was sent."
    )
    assert len(j.product.runs.list()) == 1


def test_one_data_source_is_a_fact_and_an_old_setting_is_the_default(journey, pages, monkeypatch):
    """A plan stored when the source was its setting keeps it as the source of its first run."""
    j = journey.connect(source=None).agree(1)
    j.product.store.set_source(j.id, "plant", INES)
    j.auditor.get(f"{j.plan}/runs/new")
    assert (pages.page.source, len(pages.page.sources)) == ("plant", 2)
    assert j.run().endswith("/runs/1") and j.product.runs.list()[0].scope.source_id == "plant"
    offered = counts.offered
    monkeypatch.setattr(counts, "offered", lambda settings: offered(settings)[:1])
    j.auditor.get(f"{j.plan}/runs/new")
    form = checked(pages.page)
    assert [(s.id, s.chosen) for s in form.sources] == [("prod", True)] and form.source == "prod"


def test_a_newer_proposal_does_not_run_yet(journey, pages):
    j = journey.connect().agree(1)
    j.push(2)
    for browser in (j.lab, j.auditor):
        browser.get(f"{j.plan}/runs/new")
        page = checked(pages.page)
        assert page.proposed == "Version 2 is proposed and does not run yet."
        assert (page.version.text, page.tag[0]) == ("Version 1", 1)


def test_a_month_that_a_result_covers_says_which_run(journey, pages):
    j = journey.connect().agree(1)
    j.run()
    j.auditor.get(f"{j.plan}/runs/new?period=2026-12")
    december, november = checked(pages.page).periods
    assert december.covered.text == "Run 1 already covered this month."
    assert december.covered.obj.href == f"{j.plan}/runs/1"
    assert november.covered is None
    # The same month of another source was not covered.
    j.auditor.get(f"{j.plan}/runs/new?source=plant&period=2026-12")
    assert [card.covered for card in checked(pages.page).periods] == [None]
    # A simulated run read nothing: a server with a box does not count it.
    box_mode(j)
    page = new_run.new_run(j.product.context(), SAMIR, j.id, "2026-12")
    assert [card.covered for card in page.periods] == [None, None]


def test_the_sessions_a_plan_reads_are_not_all_those_of_the_month(journey, pages):
    """A plan that names one session of the 28."""
    j = journey.connect()
    kinds = "filter: { kinds: [request], keywords: [] }"
    one = kinds.replace(" }", ", sessions: [synthetic-12-03] }")
    files = j.example[1]
    assert kinds in files["plan.yaml"]
    j.push(files | {"plan.yaml": files["plan.yaml"].replace(kinds, one)})
    j.agree(2)
    j.auditor.get(f"{j.plan}/runs/new?period=2026-12")
    (card,) = [card for card in pages.page.periods if card.chosen]
    assert "They come from 1 of the 28 sessions." in card.details
    j.auditor.get(j.run())
    page = checked(pages.page)
    assert (facts(page)["Sessions"].values, facts(page)["Sessions"].note) == (
        ("28",),
        "1 read by the plan",
    )
    # The example fills in $sessions_read: 1, and the plan's minimum hides a count below 5.
    assert {figure.name: figure.text for figure in page.output.figures}["sessions"] == "0"


# ---------------------------------------------------------------- a run that cannot start


def test_what_stops_a_new_run(journey, pages, keys):
    j = journey.connect(source=None)
    address = f"{j.plan}/runs/new"

    def blocked(browser):
        browser.get(address)
        page = checked(pages.page)
        assert page.periods == () and page.start.off == page.blocked and not page.start.beam
        return page

    page = blocked(j.lab)
    assert page.blocked == (
        "Runs start once both organisations have signed a version. Version 1 has 0 of 2 signatures."
    )
    assert (page.blocked_obj.text, page.version, page.tag) == ("Version 1", None, None)
    j.sign("lab", 1)
    assert blocked(j.auditor).blocked.endswith("Version 1 has 1 of 2 signatures.")
    j.sign("auditor", 1)

    # Agreed: nothing waits for a choice of data, and either organisation can start.
    for browser in (j.lab, j.auditor):
        browser.get(address)
        page = checked(pages.page)
        assert page.blocked is None and page.periods and page.source == "prod"

    # A root key that changes stops runs, and the page says whose signature it is.
    trust = keys.trust | {"auditor_key": keys.trust["logger_key"]}
    keys.trust_file.write_text(json.dumps(trust))
    page = blocked(j.lab)
    assert page.blocked == (
        "Version 1 cannot run. Halden Assurance's signature no longer verifies with this server's"
        " root keys."
    )
    assert (page.blocked_obj.text, page.blocked_obj.seal.signed) == ("Version 1", "lab")


def test_a_damaged_version_cannot_run(journey, pages):
    j = journey.connect().agree(1)
    (j.product.store.version_dir(j.id, 1) / "plan.json").write_bytes(b"{}\n")
    for browser in (j.lab, j.auditor):
        browser.get(f"{j.plan}/runs/new")
        page = checked(pages.page)
        assert page.blocked == (
            "Version 1 does not match its plan digest. It cannot be signed or run."
        )
        assert page.blocked_obj is None
    refused = j.lab.post(f"{j.plan}/runs/new", data={"period": "2026-12"})
    assert refused.status_code == 422 and pages.page.error.endswith("Nothing was sent.")
    assert j.record().last_run == 0


def test_a_source_without_records_and_one_not_counted_yet(journey, pages, monkeypatch):
    j = journey.connect().agree(1)
    said = {
        "empty": "prod holds no records. There is nothing to run on.",
        "outside_scope": (
            "The plan names its own period and senders. prod holds no records of them."
        ),
    }
    for code, sentence in said.items():
        monkeypatch.setattr(
            j.product.runs, "ready", lambda plan_id, source_id=None, code=code: code
        )
        j.lab.get(f"{j.plan}/runs/new")
        page = checked(pages.page)
        assert (page.blocked, page.periods, page.start.off) == (sentence, (), sentence)
        # The server has another source: it can still be chosen from this page.
        assert [s.id for s in page.sources] == ["prod", "plant"] and page.fields
    monkeypatch.undo()
    monkeypatch.setattr("server.product.counts.choices", lambda *args: None)
    page = new_run.new_run(j.product.context(), INES, j.id, None)
    assert page.blocked == "Counts are not known yet. Try again in a few minutes."


def test_a_server_that_holds_no_data(journey, monkeypatch):
    j = journey.connect(source=None).agree(1)
    monkeypatch.setattr("server.product.counts.offered", lambda settings: [])
    page = checked(new_run.new_run(j.product.context(), INES, j.id, None))
    assert (page.blocked, page.sources, page.source) == (
        "This server holds no data that can be run.",
        (),
        "",
    )


def test_a_box_that_is_not_ready_is_said_after_the_start(journey, pages, caplog):
    j = journey.connect().agree(1)
    box_mode(j)
    j.lab.get(f"{j.plan}/runs/new?period=2026-12")
    page = checked(pages.page)
    assert (page.blocked, page.simulated, page.kind_help) == (None, False, None)
    assert page.start.text == "Start run over December 2026"
    assert page.start_names == "Start run over "
    refused = j.lab.post(page.start.href, data={"period": "2026-12", "source": page.source})
    assert refused.status_code == 422
    page = checked(pages.page)
    assert page.error == (
        "The run could not start: this server cannot reach a box. Nothing was sent."
    )
    assert [card.id for card in page.periods if card.chosen] == ["2026-12"]
    assert "no run on a box can start: the box's" in caplog.text  # for whoever runs the server
    assert (j.record().last_run, j.product.runs.list()) == (0, [])


@pytest.mark.parametrize(
    "period", ["2020-01", "", "2026-13", "../..", "\u0662\u0660\u0662\u0666-12"]
)
def test_a_month_that_is_not_there_is_refused(journey, pages, period):
    j = journey.connect().agree(1)
    j.lab.get(f"{j.plan}/runs/new", params={"period": period})
    assert not [card for card in checked(pages.page).periods if card.chosen]
    assert j.lab.post(f"{j.plan}/runs/new", data={"period": period}).status_code == 422
    assert pages.page.error.startswith("The run could not start: ")
    assert j.record().last_run == 0  # a start that is refused spends no number


# ---------------------------------------------------------------- the numbers of runs


def test_two_runs_started_at_once_have_two_numbers(journey):
    j = journey.connect().agree(1)
    ready, made = threading.Barrier(4), []

    def start():
        ready.wait()
        made.append(j.product.runs.start(j.id, "2026-12", SAMIR))

    threads = [threading.Thread(target=start) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert sorted(j.product.runs.run(run_id).number for run_id in made) == [1, 2, 3, 4]
    with pytest.raises(Refused):
        j.product.runs.start(j.id, "2020-01", SAMIR)
    assert j.record().last_run == 4


def test_a_number_nobody_has_is_no_page(journey):
    j = journey.connect().agree(1)
    j.run()
    ctx = j.product.context()
    assert run_page.run(ctx, INES, j.id, 2) is None
    assert run_page.run(ctx, INES, "another-plan", 1) is None
    assert new_run.new_run(ctx, INES, "another-plan", None) is None
    assert runs.plan_runs(ctx, INES, "another-plan") is None
    assert j.lab.get(f"{j.plan}/runs/2").status_code == 404
    assert j.lab.get(f"{j.plan}/runs/2/how-it-ran").status_code == 404


# ---------------------------------------------------------------- a simulated run


def test_a_simulated_run_never_reads_as_a_real_one(journey, pages):
    j = journey.connect().agree(1)
    done = j.run()
    for path in (done, "/plan-runs", f"{j.plan}/runs", "/data"):
        assert j.auditor.get(path).status_code == 200
        page = pages.page
        if isinstance(page, views.PlanRunsPage):
            page = page.runs  # its head is a sample
        rows = [value for value in walk(page) if isinstance(value, views.RunRow)]
        assert all(row.simulated for row in rows), path
        assert rows or isinstance(page, views.RunPage)
        text = " ".join(texts(page))
        for word in (
            " attested",
            " verified",
            "Signature",
            "ncrypted",
            " sent",
            "left the box",
            "ox release",
            "eport key",
            "ingerprint",
        ):
            assert word not in text, (path, word)
    j.auditor.get(done)
    page = pages.page
    assert page.frame.title == "Simulated, Run 1, Subscription use, Snoopy"
    assert pills(page) == ["Done", "Simulated"]
    assert page.head.status == "Simulated run finished in under 1 s."
    assert page.head.simulated == (
        "Simulated. No box was contacted. Northwind Labs wrote these values in advance: the plan"
        " did not run. They are not measured from the data."
    )
    assert page.head.simulated_help.topic == "demo"
    out = page.output
    assert (out.verified, out.alert, out.released, out.sample) == (
        None,
        None,
        False,
        "Sample values",
    )
    assert out.line == "A real run releases these 3 values and nothing else."
    assert (out.help.topic, out.limits.topic) == ("run-output", "limits")
    # What was "Evidence" is the state of the stages: one was done, none of a box.
    assert states(page) == ["done", "not_done", "not_done", "simulated", "not_done"]
    signed = {fact.label: fact for fact in page.details}["Signed by"]
    assert len(signed.values) == 2 and signed.note == "test keys"


def walk(value):
    """Every dataclass inside a page."""
    if isinstance(value, tuple):
        for item in value:
            yield from walk(item)
    elif hasattr(value, "__dataclass_fields__"):
        yield value
        for name in value.__dataclass_fields__:
            yield from walk(getattr(value, name))


def test_the_stages_of_a_simulated_run(journey, pages):
    j = journey.connect().agree(1)
    j.auditor.get(j.run())
    page = checked(pages.page)
    ran = page.stages
    assert states(page) == ["done", "not_done", "not_done", "simulated", "not_done"]
    assert [stage.word for stage in ran.stages] == [
        "Done", "Not done", "Not done", "Simulated", "Not done",
    ]  # fmt: skip
    keys = [j.product.runs.list()[0].signatures.lab.key, j.keys["auditor"]]
    assert ran.stages[0].recorded[0].startswith(f"Both valid: {keys[0]}, ")
    assert ran.stages[0].recorded[0].endswith(". Test keys.")
    assert ran.stages[1].recorded == ran.stages[4].recorded == ()
    assert ran.stages[2].recorded == ("1,198 records counted, 415 the plan reads.",)
    assert ran.stages[3].recorded == ("The 3 values come from demo/results.json.",)
    # A stage that was not done has no duration.
    assert [bool(stage.took) for stage in ran.stages] == [True, False, False, True, False]
    assert (ran.leave_note, [stage.n for stage in ran.stages if stage.current]) == (None, [])
    assert ran.help.topic == "run"


def test_the_file_of_a_simulated_run_says_what_the_page_says(journey, pages):
    j = journey.connect().agree(1)
    done = j.run()
    (run,) = j.product.runs.list()
    j.lab.get(done)
    file = j.auditor.get(f"{done}/report.json")
    assert file.json()["simulated"] is True and file.json()["signature"] is None
    assert file.json()["notice"] == pages.page.head.simulated
    assert file.json()["scope"]["source_id"] == "prod"
    name = f'filename="simulated-report-{run.id}.json"'  # the run's id, as before the numbers
    assert name in file.headers["content-disposition"]


def test_each_state_of_a_run_is_drawn_while_it_goes(journey, monkeypatch):
    """The page asked for at every save: it follows the record, and claims nothing of a box."""
    j = journey.connect().agree(1)
    product, live = j.product, []
    save = product.runs.save

    def watched(run):
        save(run)
        live.append(checked(run_page.run(product.context(), SAMIR, j.id, 1)))

    monkeypatch.setattr(product.runs, "save", watched)
    j.run()
    assert [page.live for page in live] == [True] * (len(live) - 1) + [False]
    at = []
    for page in live[:-1]:
        assert (page.head.actions, page.output, page.failed) == ((), None, None)
        assert (page.frame.refresh, page.frame.reload) == (1, 2)
        assert pills(page) == ["Running", "Simulated"]
        assert page.stages.leave_note is None and "Duration" in facts(page)
        assert facts(page)["Duration"].values == ("",)  # the band prints no empty fact
        # Only the first stage is really done here. Between the last one and the end, "Not done".
        (now,) = [stage for stage in page.stages.stages if stage.current]
        assert now.word in {1: ("Under way",), 5: ("Simulated", "Not done")}.get(
            now.n, ("Simulated",)
        )
        assert page.head.status == f"Stage {now.n} of 5. {now.title}."
        at.append(now.n)
    assert at == sorted(at)


# ---------------------------------------------------------------- a run that failed or stopped


def test_a_simulated_run_whose_values_do_not_fit(journey, pages):
    """The lab's sample breaks the report of the plan: the run fails, and says how to go on."""
    j = journey.connect()
    plan_yaml = j.example[1]["plan.yaml"].replace("title: Is the", "title: Is our", 1)
    sample = '{"default": {"sessions": "many"}}'
    j.push(j.example[1] | {"plan.yaml": plan_yaml, "demo/results.json": sample})
    j.agree(2)
    done = j.run()
    j.auditor.get(done)
    page = checked(pages.page)
    assert (page.output, page.live) == (None, False)
    assert page.failed.title == "No result. Run 1 stopped at stage 4 of 5."
    assert page.failed.happened == "The values of this simulated run do not fit the plan's report."
    assert (page.failed.code, page.failed.came_out) == ("invalid_output", "No report.")
    assert (page.failed.unverified, page.failed.figures) == (None, ())
    assert pills(page) == ["Failed", "Simulated"]
    (again,) = page.head.actions
    assert (again.text, again.look) == ("New run on the same period", "main")
    assert again.href == f"{j.plan}/runs/new?source=prod&period=2026-12"
    assert states(page) == ["done", "not_done", "not_done", "failed", "not_done"]
    assert page.stages.stages[3].recorded == (page.failed.happened,)
    assert j.auditor.get(f"{done}/report.json").status_code == 404
    j.auditor.get(f"{j.plan}/runs")
    (row,) = pages.page.runs.rows
    assert (row.state, row.figures) == ("failed", ())
    assert row.sentence == (
        "Stopped at stage 4 of 5. The sample values do not fit the plan's report."
    )


def test_a_signature_that_fails_in_the_run_is_named(journey, monkeypatch):
    j = journey.connect().agree(1)
    product = j.product

    def refuse(run):
        raise Refused("invalid_signature")

    monkeypatch.setattr(product.runs, "frozen", refuse)
    monkeypatch.setattr(product.runs, "broken", lambda run: ("lab",))
    j.run()
    page = checked(run_page.run(product.context(), INES, j.id, 1))
    assert page.failed.happened == (
        "Northwind Labs' signature on version 1 is not valid with this server's root keys."
    )
    assert page.stages.stages[0].recorded == (page.failed.happened,)
    assert states(page) == ["failed"] + ["not_done"] * 4
    # The check was made, and it failed: the line of a simulated run still says it is real.
    assert page.head.simulated == (
        "Simulated. No box is contacted. The signature check and the counts are real."
    )


def test_a_run_the_server_left_is_interrupted(boxed, monkeypatch):  # noqa: F811
    boxed.plan()
    monkeypatch.setattr("server.product.boxrun.follow", lambda runs, run_id: None)
    boxed.runs.start(ID, "2026-12", SAMIR)
    starting = seen_by_both(boxed)
    assert (starting.head.status, starting.live) == ("Starting.", True)
    assert set(states(starting)) == {"next"}
    assert not [stage for stage in starting.stages.stages if stage.current]
    boxed.runs.recover()
    page = seen_by_both(boxed)
    assert page.failed.title == "No result. Run 1 was interrupted at stage 1 of 5."
    assert page.failed.to_do == "Run again."
    assert pills(page) == ["Interrupted"]
    assert page.head.status == "Interrupted at stage 1 of 5."
    first = page.stages.stages[0]
    assert (first.state, first.word) == ("failed", "Not done")  # the stage itself did not fail
    assert first.recorded == ("The server restarted during this stage.",)


# ---------------------------------------------------------------- a run on a box


def test_a_box_run_from_the_start_to_the_result(boxed, monkeypatch):  # noqa: F811
    """The same way, with the stand-in of a box."""
    boxed.plan()
    form = checked(new_run.new_run(desk_context(boxed), SAMIR, ID, "2026-12"))
    assert form.kind_text == (
        "Northwind Labs' logger encrypts these records for the box. The box runs version 1 and"
        " signs a report with 3 values. Halden Assurance never receives the data."
    )
    live, save = [], boxed.runs.save

    def watched(run):
        save(run)
        live.append(checked(run_page.run(desk_context(boxed), SAMIR, ID, 1)))

    monkeypatch.setattr(boxed.runs, "save", watched)
    follow(boxed)
    monkeypatch.undo()
    going = [page for page in live if page.live]
    at = [[stage.n for stage in page.stages.stages if stage.current] for page in going]
    assert sorted({n for found in at for n in found}) == [1, 2, 3, 4, 5]
    for page, found in zip(going, at, strict=True):
        # The box is said to have the data only once the run is past the stage that sends it.
        accepted = "Accepted by the box." in page.stages.stages[2].recorded
        assert not accepted or found[0] > 3
        assert (page.output, page.failed, page.head.simulated) == (None, None, None)
    said = " ".join(text for page in going for text in texts(page))
    assert "left the box" not in said and "Signature verified" not in said
    assert {page.stages.leave_note for page in going} == {words_run.YOU_CAN_LEAVE}


def test_the_result_of_a_box_run_says_what_was_attested_and_verified(boxed):  # noqa: F811
    boxed.plan()
    run = follow(boxed)
    assert run.status == "completed"
    page = seen_by_both(boxed)
    assert page.frame.title == "Run 1, Subscription use, Snoopy"
    assert (pills(page), page.head.simulated) == (["Done"], None)
    assert page.head.status.startswith("Finished in ")
    out = page.output
    assert (out.sample, out.alert, out.released) == (None, None, True)
    assert out.verified == "Signature verified by this server on 29 Dec 2026, 10:12 UTC."
    assert out.line == "These 3 values are everything that left the box."
    assert {figure.name: figure.text for figure in out.figures} == {
        "sessions": "28",
        "not_work_share": "0.12",
        "over_threshold": "Yes",
    }
    labels = [fact.label for fact in page.details]
    assert labels[-3:] == ["Image", "Report key", "Fingerprint of the records"]
    assert "ynthetic" not in " ".join(texts(page))
    # The stages say what the block "Evidence" said: signed, attested, verified.
    ran = page.stages.stages
    assert states(page) == ["done"] * 5
    assert ran[0].recorded[0].startswith("Both valid: ")
    assert ran[1].recorded == ("Box release 0.0.99, as recorded.",)
    assert ran[2].recorded == (
        "1,198 records encrypted and signed by Northwind Labs' logger.",
        "Accepted by the box.",
    )
    assert (ran[3].recorded, ran[4].recorded) == (("Report received.",), ("Signature valid.",))
    assert all(stage.took for stage in ran)
    name, raw = boxed.runs.download(run, "")
    assert name == f"report-{run.id}.json" and raw.startswith(b'{"report":')


def test_a_report_that_was_not_verified_never_reads_as_one_that_was(boxed):  # noqa: F811
    boxed.plan()
    boxed.box.fail["verify-offline"] = "invalid_signature"
    real = boxed.box.fail
    assert follow(boxed).status == "failed" and real
    page = seen_by_both(boxed)
    assert (page.output, page.head.actions[0].text) == (None, "New run on the same period")
    failed = page.failed
    assert failed.title == "No result. Run 1 stopped at stage 5 of 5."
    assert failed.unverified == (
        "This server could not verify the report's signature. Do not rely on these values."
    )
    assert failed.came_out == "The box's report. Do not rely on its values."
    assert failed.to_do.startswith("Do not use these values. ")
    assert {figure.name for figure in failed.figures} == set(boxed.box.result)
    assert states(page) == ["done"] * 4 + ["failed"]
    said = " ".join(texts(page))
    assert "Signature verified" not in said and "Signature valid" not in said
    assert "left the box" not in said
    (row,) = runs.run_list(
        desk_context(boxed),
        [context.open_plan(desk_context(boxed), SAMIR, ID)],
        boxed.runs.list(),
    ).rows
    assert row.figures == ()  # its values do not travel without the warning


def test_a_completed_record_without_a_check_warns_above_its_values(boxed):  # noqa: F811
    boxed.plan()
    run = follow(boxed)
    boxed.runs.save(replace(run, verification=None))
    page = seen_by_both(boxed)
    out = page.output
    assert out.alert == (
        "The report's signature has not been checked. Do not rely on the values below."
    )
    assert (out.verified, out.released) == (None, False)
    assert "left the box" not in out.line
    # The record says the stage ended and holds no check: the page does not say "Done".
    last = page.stages.stages[4]
    assert (last.state, last.word, last.recorded) == (
        "not_done",
        "Not done",
        ("The box's signature has not been checked.",),
    )
    assert "Signature valid" not in " ".join(texts(page))


def test_a_record_that_names_no_image_is_not_said_to_be_attested(boxed):  # noqa: F811
    boxed.plan()
    run = follow(boxed)
    boxed.runs.save(replace(run, box={**run.box, "image_digest": ""}))
    second = seen_by_both(boxed).stages.stages[1]
    assert (second.state, second.word, second.recorded) == (
        "not_done",
        "Not done",
        ("The record does not show which software the box ran.",),
    )


@pytest.mark.parametrize(
    ("command", "code", "stage", "happened"),
    [
        (
            "pin-identity",
            "attestation_failed",
            2,
            "The box did not prove which software it runs. Nothing was sent.",
        ),
        (
            "submit",
            "scope_mismatch",
            3,
            "The box refused the data: a record lies outside the period.",
        ),
        ("report", "report_unavailable", 4, "No report came back from the box."),
    ],
)
def test_where_a_box_run_stops(boxed, command, code, stage, happened):  # noqa: F811
    boxed.plan()
    boxed.box.fail[command] = code
    follow(boxed)
    page = seen_by_both(boxed)
    assert page.failed.title == f"No result. Run 1 stopped at stage {stage} of 5."
    assert (page.failed.happened, page.failed.code) == (happened, code)
    assert states(page) == ["done"] * (stage - 1) + ["failed"] + ["not_done"] * (5 - stage)
    assert page.stages.stages[stage - 1].recorded[-1] == happened
    assert ("Accepted by the box." in page.stages.stages[2].recorded) is (stage > 3)
    assert page.output is None and "No box is connected" not in " ".join(texts(page))


# ---------------------------------------------------------------- what was measured and covered


def test_the_output_keeps_the_words_of_the_version_that_ran(journey, pages):
    j = journey.connect().agree(1)
    done = j.run()
    j.auditor.get(done)
    page = pages.page
    side = context.run_side(j.product.context(), j.product.runs.list()[0])
    meant = {row.name: row.meaning for row in meaning.leaves(side).values}
    assert {figure.name: figure.meaning for figure in page.output.figures} == meant
    period = {fact.label: fact for fact in page.details}["Period"]
    assert period.values == ("1 Dec 2026, 00:00 UTC, to 1 Jan 2027, 00:00 UTC",)
    assert period.note == "The period was not over: later records are not in this run."
    assert page.digest == j.product.store.version(j.id, 1).digest == page.head.tag[1]
    j.push(2)
    j.agree(2)
    j.auditor.get(done)
    assert (pages.page.output, pages.page.head.tag) == (page.output, page.head.tag)


def test_the_counts_of_a_run_are_those_it_recorded(journey, pages, logs):
    """The band says what the run counted when it started, whatever the source holds now."""
    j = journey.connect().agree(1)
    done = j.run("2026-11")
    j.lab.get(done)
    before = facts(pages.page)
    assert (before["Sessions"].values, before["Period"].values) == (("31",), ("November 2026",))
    path = logs.logs_dir / "prod" / "live.jsonl"
    lines = path.read_text().splitlines()
    path.write_text("\n".join(lines[len(lines) // 2 :]) + "\n")
    j.lab.get(done)
    assert facts(pages.page) == before


def test_a_result_outlives_the_version_it_ran(journey, pages):
    """The stored version is gone: the values stay, without the lab's words for them."""
    j = journey.connect().agree(1)
    done = j.run()
    shutil.rmtree(j.product.store.version_dir(j.id, 1))
    ctx = j.product.context()
    with pytest.raises(Damaged):
        ctx.store.plan_bytes(j.id, 1)
    for person in BOTH:
        page = checked(run_page.run(ctx, person, j.id, 1))
        assert {f.name: f.text for f in page.output.figures}["not_work_share"] == "0.071"
        assert not [figure for figure in page.output.figures if figure.has_meaning]
        assert [figure.type for figure in page.output.figures] == ["integer", "number", "boolean"]
        assert page.head.tag == (1, page.digest) and len(page.stages.stages) == 5
    assert j.lab.get(done).status_code == 200


def test_the_runs_of_the_first_round_are_read(logs, config):
    """Old runs have a number by the time they started, and all their pages.
    One was interrupted at the box's report; two ended with the values the lab had written."""
    old_folder(config.data_dir)
    store = Store(config.data_dir, config.now)
    assert store.open(wait=0)
    settings = replace(logs, trust_file=OLD / "ran" / SECOND / "trust.json")
    signing = Signing(store, lambda: settings, config)
    ctx = context.Context(
        store=store,
        sync=None,
        reviews=None,
        signing=signing,
        runs=Runs(store, signing, lambda: settings, config),
        config=config,
        settings=settings,
        trust=json.loads(settings.trust_file.read_text()),
        activity=store.activity,
    )
    for person in BOTH:
        for number, ended in ((1, True), (2, True), (3, False)):
            page = checked(run_page.run(ctx, person, ID, number))
            assert page.head.title == f"Run {number}"
            assert (page.output is not None, page.failed is not None) == (ended, not ended)
            assert len(page.stages.stages) == 5
            assert facts(page)["Data source"].values == ("prod",)
        assert page.failed.title == "No result. Run 3 was interrupted at stage 4 of 5."
        rows = checked(runs.all_runs(ctx, person, None)).runs.rows
        assert [row.obj.text for row in rows] == ["Run 3", "Run 2", "Run 1"]
        assert data.data(ctx, person).sources
        # The source the old plan was set to is where its next run starts.
        assert ctx.runs.source(ID).id == store.plan(ID).source_id == "prod"
    store.close()


# ---------------------------------------------------------------- the lists


def test_a_list_says_simulated_once_or_on_each_row(journey, pages):
    j = journey.connect().agree(1)
    j.run("2026-11")
    j.run()
    digest = j.product.store.version(j.id, 1).digest
    for path in ("/plan-runs", f"{j.plan}/runs"):
        j.auditor.get(path)
        listed = checked(pages.page).runs
        assert listed.note == "Simulated on synthetic data."
        assert [(row.obj.text, row.period, row.pills) for row in listed.rows] == [
            ("Run 2", "December 2026", ()),
            ("Run 1", "November 2026", ()),
        ]
        assert all(row.simulated and row.version.href is None for row in listed.rows)
        assert listed.rows[0].figures[0].text == "0.071"  # as it was released, not 7.1%
        # The columns of the table of runs: version tag, data source, who, how long.
        assert {(row.tag, row.source, row.by, row.took) for row in listed.rows} == {
            ((1, digest), "prod", INES.name, "under 1 s")
        }
    j.product.config = replace(j.product.config, synthetic_logs=False)
    j.auditor.get("/plan-runs")
    assert pages.page.runs.note == "Simulated."


def test_simulated_and_box_runs_in_one_list(boxed):  # noqa: F811
    boxed.plan()
    follow(boxed)
    boxed.config = boxed.runs.config = replace(boxed.config, run_mode="demo")
    boxed.runs.start(ID, "2026-11", SAMIR)
    ctx = desk_context(boxed)
    listed = checked(runs.all_runs(ctx, INES, None)).runs
    assert listed.note is None  # it would be false for one of the two
    assert [(row.obj.text, [pill.text for pill in row.pills]) for row in listed.rows] == [
        ("Run 2", ["Simulated"]),
        ("Run 1", []),
    ]
    assert [row.obj.face.simulated for row in listed.rows] == [True, False]


def test_a_list_reads_faster_while_a_run_goes(boxed, monkeypatch):  # noqa: F811
    boxed.plan()
    monkeypatch.setattr("server.product.boxrun.follow", lambda runs, run_id: None)
    boxed.runs.start(ID, "2026-12", SAMIR)
    page = checked(runs.all_runs(desk_context(boxed), INES, None))
    assert (page.frame.refresh, page.runs.rows[0].sentence) == (2, "Starting.")
    assert page.runs.rows[0].at == boxed.runs.list()[0].created
    boxed.runs.recover()
    assert runs.all_runs(desk_context(boxed), INES, None).frame.refresh == 30


def test_long_values_are_cut_in_a_row_and_whole_on_the_page(journey):
    j = journey.connect().agree(1)
    j.run()
    (run,) = j.product.runs.list()
    long = {f"value_{i}": "x" * 200 for i in range(6)}
    made = replace(run, report=replace(run.report, result=long))
    ctx = j.product.context()
    seen = context.open_plan(ctx, INES, j.id)
    row = runs.run_row(ctx, seen, made)
    assert (len(row.figures), row.more) == (4, 2)
    assert {len(figure.text) for figure in row.figures} == {60}
    assert {len(figure.text) for figure in runs.values(ctx, made, None)} == {200}
    assert [figure.name for figure in runs.values(ctx, made, None)] == list(long)


def test_the_empty_lists(journey, pages):
    j = journey
    j.lab.get("/plan-runs")
    nothing = "No run yet. A run starts from a plan once both organisations have signed a version."
    assert pages.page.runs == views.RunList(None, (), views.Empty(nothing))
    j.connect()
    j.auditor.get("/plan-runs")
    assert checked(pages.page).runs.empty == views.Empty(nothing)
    j.auditor.get(f"{j.plan}/runs")
    assert pages.page.runs.empty.text == (
        "No run yet. A run starts once both organisations have signed a version."
    )
    j.agree(1)
    j.auditor.get(f"{j.plan}/runs")
    assert pages.page.runs.empty.text == (
        "No run yet. A run reads one month of data and gives one result."
    )
    j.auditor.get("/plan-runs")
    empty = checked(pages.page).runs.empty
    assert (empty.text, empty.caption) == (nothing, "Subscription use, version 1")
    assert (empty.action.text, empty.action.href) == ("New run", f"{j.plan}/runs/new")


def test_the_runs_of_one_plan_are_chosen_by_the_address(journey, pages, monkeypatch):
    j = journey.connect().agree(1)
    j.run()
    j.lab.get(f"/plan-runs?plan={j.id}")
    assert pages.page.plans == ()  # one plan: nothing to choose
    ctx = j.product.context()
    one, _, every = context.all_plans(ctx, INES)
    other = replace(one[0], record=replace(one[0].record, plan_id="tool-use"), short="Tool use")
    monkeypatch.setattr(context, "all_plans", lambda ctx, person: ([other, one[0]], 0, every))
    page = checked(runs.all_runs(ctx, INES, None))
    assert [(c.text, c.href, c.current) for c in page.plans] == [
        ("All plans", "/plan-runs", True),
        ("Subscription use", f"/plan-runs?plan={j.id}", False),
        ("Tool use", "/plan-runs?plan=tool-use", False),
    ]
    assert len(page.runs.rows) == 1
    chosen = runs.all_runs(ctx, INES, "tool-use")
    assert [c.current for c in chosen.plans] == [False, False, True]
    assert chosen.runs.rows == () and chosen.runs.empty
    assert runs.all_runs(ctx, INES, "<script>") == page  # as if it was not asked for


@pytest.mark.parametrize("template", sorted(KINDS.values()))
def test_every_page_of_this_file_has_its_template(template):
    assert template in render.SCREENS
