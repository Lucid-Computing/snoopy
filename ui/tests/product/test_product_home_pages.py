"""The sidebar's numbers, Home, Plans, Connect, Settings and Sign in: what each person is told,
from what is stored."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from conftest import INES, SAMIR
from test_product_contract import texts
from wording import NAMES, wrong

from server.auth import Account
from server.display import MONTH_NAMES
from server.product import views, words_home
from server.product.models import PendingComment, PendingReview, Person
from server.product.pages import context, home, shell
from server.product.pages import plans as plan_pages

LAB, AUDITOR = NAMES["lab"], NAMES["auditor"]
KARIM = Person("auditor", "karim", "Karim Aziz")
NOOR = Person("lab", "noor", "Noor Haddad")


def see(j, person: Person) -> views.HomePage:
    return home.home(j.product.context(), person)


def frame(j, person: Person) -> views.Shell:
    return shell.shell(j.product.context(), person, "home", "dark")


def card_of(j, person: Person) -> views.PlanCard:
    ctx = j.product.context()
    return plan_pages.card(ctx, person, context.open_plan(ctx, person, j.id))


def pending(j, n: int, by: Person = SAMIR, comments: int = 0) -> None:
    line = PendingComment("c1", "2026-12-29T10:12:00Z", "plan.yaml", 1, "version: 1", "Why?")
    held = tuple(replace(line, id=f"c{i}") for i in range(1, comments + 1))
    made = PendingReview("a" * 32, n, by, "2026-12-29T10:12:00Z", held)
    j.product.store.save_pending(j.id, made)


def ask_for_changes(j, n: int, by: Person = SAMIR) -> None:
    j.product.reviews.start(j.id, n, by)
    j.product.reviews.finish(j.id, n, by, "changes", "Say why.")


def told(cards) -> list[tuple[str, str]]:
    return [(card.title, card.line) for card in cards]


def broken(example, n: int = 1) -> dict:
    files = dict(example[n])
    step = next(path for path in files if path.startswith("steps/"))
    return files | {step: "import os\n" + files[step]}


# ---------------------------------------------------------------- nothing connected


def test_the_first_visit_of_each_organisation(journey):
    lab, auditor = see(journey, INES), see(journey, SAMIR)
    assert (lab.h1, lab.line) == (
        "Connect your plan repository",
        "Snoopy only reads your repository.",
    )
    assert (auditor.h1, auditor.line) == (
        "Nothing to review yet",
        f"A plan appears here when {LAB} connects a repository.",
    )
    assert lab.first and auditor.first
    assert [stop.name for stop in lab.stops] == ["Connect", "Propose", "Review", "Sign", "Run"]
    assert (lab.stops[0].who, auditor.stops[0].who) == ("You", "Lab")
    assert lab.stops[1:] == auditor.stops[1:]
    assert (lab.connect.href, lab.connect.beam, auditor.connect) == ("/connect", True, None)
    assert lab.help == auditor.help == views.HelpLink("How Snoopy works", "journey")
    for page in (lab, auditor):
        assert (page.needs, page.waiting, page.plans, page.activity) == ((), (), (), ())
        assert page.activity_empty.text == "Nothing has happened yet."
    empty = plan_pages.plans(journey.product.context(), INES)
    assert empty.connect is None and empty.empty.action.beam and empty.cards == ()
    assert empty.empty.text == "No plan yet. A plan starts as a repository that holds plan.yaml."
    there = plan_pages.plans(journey.product.context(), SAMIR)
    assert there.empty.action is None and there.empty.text.endswith("connects a repository.")


def test_a_plan_that_cannot_be_read_is_counted_and_is_no_first_visit(journey):
    j = journey.connect()
    (j.product.store.root / "plans" / j.id / "plan.json").write_text("{", encoding="utf-8")
    page = see(j, INES)
    said = "1 plan could not be read from this server's storage. See the server log."
    assert page.unreadable == said and not page.first and page.h1 == "Nothing needs you"
    listed = plan_pages.plans(j.product.context(), INES)
    assert listed.unreadable == said and listed.empty is None
    assert listed.connect is not None and not listed.connect.beam


# ---------------------------------------------------------------- what needs each of them


def test_whose_move_it_is_from_the_first_version_to_the_first_run(journey):
    j = journey.connect()
    lab, auditor = see(j, INES), see(j, SAMIR)
    assert lab.h1 == auditor.h1 == "1 thing needs you"
    assert told(lab.needs) == [
        ("Version 1 is yours to sign", f"{AUDITOR} can already read it."),
    ]
    assert told(auditor.needs) == [(f"{LAB} proposes version 1", "")]
    assert auditor.needs[0].quote == j.example.subjects[1] and lab.needs[0].quote is None
    assert lab.needs[0].obj.href == f"{j.plan}/versions/1"
    assert lab.needs[0].beam and lab.waiting == ()
    # The version is named by its number and its digest: no drawing stands for it.
    digest = lab.needs[0].obj.seal.digest
    assert (lab.needs[0].n, lab.needs[0].digest) == (1, digest) and len(digest) == 64
    assert (auditor.needs[0].n, auditor.needs[0].digest) == (1, digest)

    j.sign("lab", 1)
    lab, auditor = see(j, INES), see(j, SAMIR)
    assert (lab.h1, lab.needs) == ("Nothing needs you", ())
    assert lab.waiting_title == f"Waiting for {AUDITOR}"
    assert [row.text for row in lab.waiting] == [
        f"You signed version 1 on 29 Dec 2026. Waiting for {AUDITOR} to review."
    ]
    assert lab.waiting[0].obj.text == "Version 1" and lab.waiting[0].obj.seal.signed == "lab"
    assert see(j, NOOR).waiting[0].text.startswith("Ines Moreau signed version 1 on")
    assert auditor.needs[0].line == f"{LAB} has signed."

    # Agreed: either can start a run at once. The data is chosen when the run starts, so no
    # card asks for it and nobody waits for it.
    j.sign("auditor", 1)
    for person in (INES, SAMIR):
        page = see(j, person)
        assert told(page.needs) == [
            ("Version 1 is agreed. No run yet.", "Either organisation can start one.")
        ]
        assert (page.needs[0].obj.href, page.needs[0].n) == (j.plan, 1)
        assert page.waiting == ()
    j.run()
    for person in (INES, SAMIR):
        assert see(j, person).h1 == "Nothing needs you" and see(j, person).waiting == ()


def test_the_auditor_signs_first(journey):
    j = journey.connect()
    j.sign("auditor", 1)
    assert see(j, INES).needs[0].line == f"{AUDITOR} has signed."
    auditor = see(j, SAMIR)
    assert auditor.needs == ()
    assert auditor.waiting[0].text == (
        f"You signed version 1 on 29 Dec 2026. Waiting for {LAB} to sign."
    )


def test_a_request_for_changes_is_the_lab_s_to_answer(journey):
    j = journey.connect()
    ask_for_changes(j, 1)
    lab, auditor = see(j, INES), see(j, SAMIR)
    assert told(lab.needs) == [
        (f"{AUDITOR} requested changes on version 1", "Change the plan and push to main.")
    ]
    assert auditor.needs == () and auditor.waiting[0].text == (
        f"You requested changes on version 1 on 29 Dec 2026. Waiting for {LAB} to push a new"
        " version."
    )
    assert see(j, KARIM).waiting[0].text.startswith("Samir Haddad requested changes")
    assert card_of(j, INES).state == "No agreed version yet. Changes requested on version 1."
    j.push(3)  # a newer version answers it
    assert see(j, INES).needs[0].title == "Version 2 is yours to sign"
    assert see(j, SAMIR).needs[0].title == f"{LAB} proposes version 2"


def test_a_review_in_progress_is_a_card_for_its_author_alone(journey):
    j = journey.connect()
    j.sign("lab", 1)
    pending(j, 1, comments=3)
    mine, colleague = see(j, SAMIR), see(j, KARIM)
    assert told(mine.needs) == [
        ("Your review of version 1 is not finished", "3 pending comments. Only you see them.")
    ]
    assert mine.needs[0].obj.href == f"{j.plan}/versions/1/code"
    assert mine.needs[0].obj.text == "Version 1, Code"
    assert told(colleague.needs) == [(f"{LAB} proposes version 1", f"{LAB} has signed.")]
    for person in (KARIM, INES):
        everything = [*texts(see(j, person)), *texts(frame(j, person)), *texts(card_of(j, person))]
        assert not [text for text in everything if "pending" in text or "not finished" in text]
    assert see(j, INES).waiting[0].text.endswith(f"Waiting for {AUDITOR} to review.")


def test_a_review_left_on_a_version_that_was_replaced(journey):
    """Its comments can still be sent, so it is still something to finish."""
    j = journey.connect()
    pending(j, 1, comments=1)
    j.push(3)
    assert told(see(j, SAMIR).needs) == [
        ("Your review of version 1 is not finished", "1 pending comment. Only you see it."),
        (f"{LAB} proposes version 2", ""),
    ]
    pending(j, 1)  # an empty one holds nothing
    assert [card.title for card in see(j, SAMIR).needs] == [f"{LAB} proposes version 2"]


def test_a_commit_that_did_not_build_is_told_to_the_lab_alone(journey):
    j = journey.connect().agree(1)
    j.run()

    def told_auditor():
        return [list(texts(shown(j, SAMIR))) for shown in (see, card_of, frame)]

    before = told_auditor()
    assert j.push(broken(j.example)) == "check-failed"
    sha = j.repo.head
    lab = see(j, INES)
    [card] = lab.needs
    file = next(p for p in broken(j.example) if p.startswith("steps/"))
    assert (card.title, card.line) == (
        f"Commit {sha[:7]} did not build",
        f"Fix {file} and push. {AUDITOR} does not see this.",
    )
    assert card.failed and card.beam and card.obj.href == f"{j.plan}/commits/{sha}"
    assert card_of(j, INES).failed == f"Commit {sha[:7]} did not build"
    assert card_of(j, INES).changed_at == card_of(j, SAMIR).changed_at
    assert told_auditor() == before
    listed = plan_pages.plans(j.product.context(), SAMIR)
    assert not [text for text in texts(listed) if sha[:7] in text or "did not build" in text]


def test_a_commit_that_snoopy_could_not_read_is_no_mistake_of_the_lab(journey, monkeypatch):
    from server.product import sync
    from server.product.build import Failed

    j = journey.connect()
    monkeypatch.setattr(sync, "build_commit", lambda *a, **k: Failed("error", ()))
    j.push(3)
    card = see(j, INES).needs[0]
    assert card.title == f"Commit {j.repo.head[:7]} could not be read"
    # this server looks for commits only when it is asked to (POLL_SECONDS=0)
    assert card.line.startswith("Check for new commits again.")
    assert card_of(j, INES).failed == card.title
    ctx = replace(j.product.context(), config=replace(j.product.config, poll_seconds=60))
    [card] = [one for one in home.home(ctx, INES).needs if one.failed]
    assert "Fix" not in card.line and card.line.startswith("Snoopy tries it again by itself.")


def test_a_newer_version_over_an_agreed_one(journey):
    j = journey.connect().agree(1)
    j.run()
    j.push(3)
    assert card_of(j, INES).state == "Version 1 agreed. Version 2 proposed."
    assert [card.title for card in see(j, INES).needs] == ["Version 2 is yours to sign"]
    j.sign("lab", 2)
    j.sign("auditor", 2)
    assert card_of(j, INES).state == "Version 2 agreed"
    assert [card.title for card in see(j, INES).needs] == ["Version 2 is agreed. No run yet."]


# ---------------------------------------------------------------- the edges


def test_a_signature_that_no_longer_verifies_is_asked_for_again(journey, keys):
    """The auditor's root changed: what it certified before says nothing now."""
    from conftest import public_text
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    j = journey.connect()
    j.sign("lab", 1)
    trust = keys.trust | {"lab_key": public_text(Ed25519PrivateKey.generate())}
    keys.trust_file.write_text(json.dumps(trust), encoding="utf-8")
    lab = see(j, INES)
    assert told(lab.needs) == [
        (
            "Version 1 is yours to sign",
            "Your organisation's signature no longer verifies. Sign it again.",
        )
    ]
    assert lab.waiting == () and lab.needs[0].obj.seal.signed == "none"
    assert see(j, SAMIR).needs[0].line == ""  # the lab has not signed, as far as anyone can tell


def test_an_agreed_version_whose_signatures_are_gone_is_not_ready_to_run(journey, keys):
    from conftest import public_text
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    j = journey.connect().agree(1)
    trust = keys.trust | {"lab_key": public_text(Ed25519PrivateKey.generate())}
    keys.trust_file.write_text(json.dumps(trust), encoding="utf-8")
    assert see(j, INES).needs == ()  # nobody can start a run of it


@pytest.mark.parametrize("agreed", [True, False])
def test_a_version_that_cannot_be_read_any_more(journey, agreed):
    j = journey.connect()
    if agreed:
        j.agree(1)
    else:
        j.sign("lab", 1)
    stored = j.product.store.version_dir(j.id, 1) / "plan.json"
    stored.chmod(0o600)
    stored.write_bytes(stored.read_bytes() + b" ")
    for person in (INES, SAMIR):
        card = card_of(j, person)
        assert (card.steps, card.leaves, card.reads) == (0, "Values not known", None)
        assert frame(j, person).needs == len(see(j, person).needs)
    if agreed:
        assert "can no longer use it" in card_of(j, INES).state
        assert see(j, INES).needs == see(j, SAMIR).needs == ()
        return
    assert told(see(j, INES).needs) == [
        (
            "Version 1 cannot be signed",
            "This server can no longer use it. Push a new version to main.",
        )
    ]
    assert see(j, INES).waiting == () and see(j, SAMIR).needs == ()
    assert see(j, SAMIR).waiting[0].text == (
        f"Version 1 cannot be signed. Waiting for {LAB} to push a new version."
    )


def test_a_run_that_stopped_gave_no_result(journey, monkeypatch):
    j = journey.connect().agree(1)
    j.run()
    [run] = j.product.runs.list()
    stages = (replace(run.stages[0], state="failed", code="bad_response"), *run.stages[1:])
    seen = [replace(run, status="failed", report=None, stages=stages)]
    monkeypatch.setattr(j.product.runs, "list", lambda plan_id=None: seen)
    assert see(j, INES).needs[0].title == "Version 1 is agreed. No result yet."
    seen[0] = replace(run, status="running", finished=None, report=None)
    assert see(j, INES).needs == ()  # it is on its way


# ---------------------------------------------------------------- the frame


def test_the_number_beside_home_is_the_number_of_cards(journey, pages):
    j = journey.connect()
    steps = [
        lambda: None,
        lambda: pending(j, 1, comments=2),
        lambda: j.push(broken(j.example)),
        lambda: j.push(3),
        lambda: j.sign("lab", 2),
        lambda: ask_for_changes(j, 2, KARIM),
    ]
    seen = set()
    for step in steps:
        step()
        for browser, person in ((j.lab, INES), (j.auditor, SAMIR)):
            browser.get("/")
            shown = pages[-1]
            assert shown.shell.needs == len(shown.page.needs) == len(see(j, person).needs)
            assert shown.page.h1 == words_home.heading(shown.shell.needs)
            assert [card.beam for card in shown.page.needs] == (
                [True] + [False] * (len(shown.page.needs) - 1) if shown.page.needs else []
            )
            keys = [card.key for card in shown.page.needs]
            assert len(set(keys)) == len(keys)
            seen.add(shown.shell.needs)
    assert {0, 1, 2} <= seen


def test_the_runs_in_progress_and_their_face(journey, monkeypatch):
    j = journey.connect().agree(1)
    assert (frame(j, INES).running, frame(j, INES).running_face) == (0, None)
    j.run()
    [run] = j.product.runs.list()
    going = replace(run, status="running", finished=None)
    real = replace(going, id="20261229T092200Z-3f2b1c", number=2, mode="box")
    seen = [going]
    monkeypatch.setattr(j.product.runs, "list", lambda plan_id=None: seen)
    shown = frame(j, SAMIR)
    assert shown.running == 1 and shown.running_face.simulated and not shown.running_face.still
    seen.append(real)
    shown = frame(j, SAMIR)
    assert shown.running == 2 and not shown.running_face.simulated


def test_what_the_box_s_line_says(journey):
    j = journey.connect()
    assert frame(j, INES).box == views.BoxLine("none", "No box connected. Runs are simulated.")
    ctx = replace(j.product.context(), config=replace(j.product.config, run_mode="box"))
    assert shell.box_line(ctx) == views.BoxLine("unattested", "Box connected. Not attested yet.")


def test_the_box_is_called_attested_only_after_a_run_attested_it(journey, monkeypatch):
    j = journey.connect().agree(1)
    j.run()
    [run] = j.product.runs.list()
    ctx = replace(j.product.context(), config=replace(j.product.config, run_mode="box"))
    seen = [run]
    monkeypatch.setattr(j.product.runs, "list", lambda plan_id=None: seen)
    assert shell.box_line(ctx).state == "unattested"  # a simulated run attested nothing
    at = "2026-12-28T09:00:00Z"
    stages = tuple(
        replace(s, state="done", finished=at) if s.key == "attest" else s for s in run.stages
    )
    seen[0] = replace(run, mode="box", stages=stages, box={"release_tag": "v0.0.32"})
    assert shell.box_line(ctx).state == "unattested"  # and neither did a record without a digest
    seen[0] = replace(seen[0], box={"release_tag": "v0.0.32", "image_digest": "sha256:0"})
    assert shell.box_line(ctx) == views.BoxLine(
        "attested", "Box release 0.0.32, attested on 28 Dec 2026."
    )
    assert shell.box_line(j.product.context()).state == "none"  # a server without a box


# ---------------------------------------------------------------- the plan's card


def test_the_card_of_a_plan(journey):
    j = journey.connect()
    card = card_of(j, INES)
    assert (card.obj.text, card.obj.href) == ("Subscription use", j.plan)
    assert card.seal == views.Seal(None) and card.needs
    assert card.state == "No agreed version yet. Version 1 proposed."
    assert card.pills == (
        views.Pill("No agreed version", "quiet"),
        views.Pill("v1 proposed", "you"),
    )
    assert card_of(j, SAMIR).pills[1] == views.Pill("v1 proposed", "you")
    assert (card.leaves, card.reads, card.failed) == ("3 values", "assistant-prod", None)
    assert card.steps == 5
    digest = j.record().versions[0].digest.removeprefix("sha256:")
    assert (card.n, card.digest) == (1, digest)
    j.sign("lab", 1)  # it waits on the auditor alone now
    assert card_of(j, INES).pills[1] == views.Pill("v1 proposed", "quiet")
    j.sign("auditor", 1)
    card = card_of(j, SAMIR)
    assert card.state == "Version 1 agreed" and card.seal.signed == "both"
    assert card.pills == (views.Pill("v1 agreed", "ok"),) and (card.n, card.digest) == (1, digest)
    j.push(3)
    ask_for_changes(j, 2)
    assert card_of(j, INES).pills == (
        views.Pill("v1 agreed", "ok"),
        views.Pill("v2 changes requested", "you"),
    )
    assert card_of(j, SAMIR).pills[1] == views.Pill("v2 changes requested", "quiet")
    assert card_of(j, SAMIR).n == 1  # the version that runs


def test_a_card_says_its_plan_when_there_are_several(journey, repo):
    j = journey.connect()
    assert [card.plan for card in see(j, INES).needs] == [""]
    files = dict(j.example[1])
    files["plan.yaml"] = files["plan.yaml"].replace(j.id, "second-use")
    other = repo(files, "Add a second plan", name="second-use")
    job = j.lab.post("/connect", data={"url": other.url, "branch": "main", "folder": "/"})
    j.product.sync.wait(job.headers["location"].rsplit("/", 1)[1])
    cards = see(j, INES).needs
    assert {(card.plan, card.title) for card in cards} == {
        ("Subscription use", "Version 1 is yours to sign"),
        ("Second use", "Version 1 is yours to sign"),
    }


def test_home_shows_the_latest_and_the_lists_show_all(journey, monkeypatch):
    j = journey.connect().agree(1)
    ctx = j.product.context()
    one = context.open_plan(ctx, INES, j.id)
    monkeypatch.setattr(context, "all_plans", lambda ctx, person: ([one] * 6, 0, one.runs))
    assert len(home.home(ctx, INES).plans) == 4 and len(plan_pages.plans(ctx, INES).cards) == 6
    page = home.home(ctx, INES)
    assert 0 < len(page.activity) <= 7
    # The same events, under the name of their day, as the Activity page groups them.
    assert tuple(row for day in page.days for row in day.rows) == page.activity
    assert page.days[0].title == "Today"


def test_home_s_chart_is_the_sessions_of_each_day(journey):
    j = journey.connect()
    block = see(j, SAMIR).data[0]
    assert block.id == "prod" and 0 < len(block.days) <= home.DAYS
    assert block.days[0].sessions and block.days[-1].sessions, "it starts and ends on a record"
    dates = [day.date for day in block.days]
    assert dates == sorted(dates) and len(set(dates)) == len(dates)
    assert block.most == max(day.sessions for day in block.days) > 0
    assert all((day.height > 0) == (day.sessions > 0) for day in block.days)
    assert max(day.height for day in block.days) == 100
    # The days of a whole month add up to that month's sessions, as the table under it says.
    whole = 0
    for month in block.months:
        name, year = month.period.split()
        key = f"{year}-{MONTH_NAMES.index(name) + 1:02}"
        if dates[0][:7] < key:  # the whole month is on the chart
            held = [day.sessions for day in block.days if day.date.startswith(key)]
            assert sum(held) == month.sessions
            whole += 1
    assert whole or len(block.months) == 1
    assert block.days[0].month and block.days[0].text.endswith(
        f": {block.days[0].sessions} session{'' if block.days[0].sessions == 1 else 's'}"
    )


# ---------------------------------------------------------------- flow 6.1: the first visit


def test_the_first_visit_and_the_connection(site, repo, example, pages):
    made, there = site(), repo(example[1])
    made.lab.get("/")
    assert pages.page.connect.href == "/connect"
    made.lab.get("/connect", headers={"referer": "http://testserver/"})
    form = pages.page
    assert (form.state, form.branch, form.cancel.href) == ("form", "main", "/")
    assert [crumb.text for crumb in form.frame.crumbs] == ["Plans", "Connect a repository"]
    assert form.submit.beam and form.submit.replace and form.error is None
    assert [step.state for step in form.checks] == ["waiting"] * 4
    assert [step.text for step in form.checks] == [
        "Reach the repository",
        "Find plan.yaml on main",
        "Build plan.json",
        "Check that the box would accept the plan",
    ]
    assert form.lead.endswith(f"{AUDITOR} sees the plan files of each version, nothing else.")
    made.auditor.get("/")
    assert pages.page.h1 == "Nothing to review yet"

    typed = {"url": there.url, "branch": "main", "folder": "/"}
    job = made.lab.post("/connect", data=typed).headers["location"]
    made.product.sync.wait(job.rsplit("/", 1)[1])
    # Connected: there is nothing left to ask here, so the page is the plan's, which says so.
    done = made.lab.get(job)
    assert (done.status_code, done.headers["location"]) == (
        303,
        "/plans/subscription-use?m=connected",
    )
    assert made.lab.get(done.headers["location"]).status_code == 200
    assert pages.message == "Connected. Version 1 is built."
    assert made.auditor.get("/plans/subscription-use?m=connected").status_code == 200
    assert pages.message is None  # the lab connected it, nobody else

    made.auditor.get("/")  # without anything having told this page
    assert pages.page.h1 == "1 thing needs you"
    assert pages.page.needs[0].title == f"{LAB} proposes version 1" and pages.page.needs[0].beam

    made.lab.post("/plans/subscription-use/remove")
    assert made.lab.get(job).headers["location"] == "/plans"


def connected_page(made, form, pages):
    job = made.lab.post("/connect", data=form).headers["location"]
    made.product.sync.wait(job.rsplit("/", 1)[1])
    made.lab.get(job)
    return pages.page


def test_a_connection_that_fails_keeps_the_form_and_says_why(site, repo, example, pages):
    made, there = site(), repo(broken(example))
    form = {"url": there.url, "branch": "nowhere", "folder": "/"}
    page = connected_page(made, form, pages)
    assert (page.state, page.url, page.branch) == ("failed", there.url, "nowhere")
    assert page.submit is not None and page.reasons == ()
    assert [step.state for step in page.checks] == ["done", "failed", "waiting", "waiting"]
    assert page.checks[1].reason == (
        "Branch nowhere does not exist. Found: main. Nothing was connected."
    )
    page = connected_page(made, form | {"branch": "main"}, pages)
    file = next(p for p in broken(example) if p.startswith("steps/"))
    assert [step.state for step in page.checks] == ["done", "done", "done", "failed"]
    assert page.checks[3].reason == (
        f"The box would refuse this plan. 1 thing to fix in {file}. Nothing was connected."
    )
    assert len(page.reasons) == 1 and page.reasons[0].place.startswith(file)
    there.push(example[1] | {file: None}, "Lose a step")
    page = connected_page(made, form | {"branch": "main"}, pages)
    assert [step.state for step in page.checks] == ["done", "done", "failed", "waiting"]
    assert page.checks[2].reason == "1 thing to fix in plan.yaml. Nothing was connected."
    assert see_nothing(made, pages)


def see_nothing(made, pages) -> bool:
    made.lab.get("/plans")
    return pages.page.cards == () and pages.page.empty is not None


def test_a_plan_that_is_connected_already_is_named_and_linked(journey, pages):
    j = journey.connect()
    form = {"url": j.repo.url, "branch": "main", "folder": "/"}
    page = connected_page(j.site, form, pages)
    failed = page.checks[3]
    assert page.state == "failed" and failed.state == "failed"
    assert failed.reason == (
        f"A plan with the id {j.id} is already connected. Nothing was connected."
    )
    assert (failed.obj.text, failed.obj.href) == ("Subscription use", j.plan)


@pytest.mark.parametrize(
    ("form", "field"),
    [
        ({"url": "ftp://git.example.invalid/x", "branch": "main"}, "url"),
        ({"url": "https://git.example.invalid/x", "branch": "a..b"}, "branch"),
        ({"url": "https://git.example.invalid/x", "branch": "main", "folder": "../x"}, "folder"),
    ],
)
def test_a_refusal_before_any_check_stands_beside_its_field(journey, pages, form, field):
    assert journey.lab.post("/connect", data=form).status_code == 422
    page = pages.page
    assert (page.state, page.error_field, page.error.tone) == ("form", field, "error")
    assert page.error.text.endswith(" Nothing was connected.")
    assert (page.url, page.branch) == (form["url"], form["branch"])


def test_a_connection_of_a_server_that_restarted(journey, pages):
    journey.lab.get("/connect/00000000-0000000000000000")
    page = pages.page
    assert (page.state, page.error_field) == ("form", "")
    assert page.error.text == "The server restarted. Nothing was connected."


def test_while_it_is_checked_the_page_asks_every_second(journey, monkeypatch, pages):
    from server.product.sync import Job, JobStage

    stages = (JobStage("reach", "running"), *(JobStage(k, "waiting") for k in ("find", "build")))
    job = Job(
        "x", INES, "https://git.example.org/x", "main", "", (*stages, JobStage("box", "waiting"))
    )
    monkeypatch.setattr(journey.product.sync, "job", lambda job_id, person: job)
    journey.lab.get("/connect/x")
    page = pages.page
    assert (page.state, page.submit) == ("checking", None)
    assert (page.frame.refresh, page.frame.reload) == (1, 2)


def test_a_server_without_data_connects_the_same_way(site, repo, example, monkeypatch):
    from server.product import counts

    monkeypatch.setattr(counts, "offered", lambda settings: [])
    made = site()
    form = {"url": repo(example[1]).url, "branch": "main"}
    job = made.lab.post("/connect", data=form).headers["location"]
    made.product.sync.wait(job.rsplit("/", 1)[1])
    assert made.lab.get(job).headers["location"] == "/plans/subscription-use?m=connected"
    assert home.home(made.product.context(), INES).data == ()


# ---------------------------------------------------------------- Settings and Sign in


def test_settings_shows_whose_root_key_to_compare(journey, pages, monkeypatch):
    from server.product.pages import settings

    accounts = {
        "noor": Account(
            username="noor", party="lab", password_hash="x", display_name="Noor Haddad"
        ),
        "karim": Account(username="karim", party="auditor", password_hash="x", display_name=""),
    }
    monkeypatch.setattr(settings, "load_accounts", lambda path: accounts)
    j = journey.connect()
    j.lab.get("/settings")
    page = pages.page
    yours, theirs = page.orgs
    assert yours.yours and yours.members == ("Noor Haddad", "Ines Moreau")
    assert (yours.root, yours.root_note, yours.root_help) == (None, None, None)
    assert theirs.members == ("karim",) and len(bytes.fromhex(theirs.root)) == 4
    assert theirs.root_note == (
        f"The first 8 characters. Compare them with the key {AUDITOR} gave you outside Snoopy."
    )
    assert [obj.text for obj in page.plans] == ["Settings of Subscription use"]
    assert (page.party, page.member, page.test_keys) == ("lab", "Ines Moreau", True)
    assert not page.forget.open and page.forget.confirm.look == "danger"
    j.auditor.get("/settings?dialog=forget")
    assert pages.page.forget.open and pages.page.plans == ()
    assert pages.page.trusted != page.trusted

    def unreadable(path):
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(settings, "load_accounts", unreadable)
    j.lab.get("/settings")
    assert pages.page.orgs[0].members == ("Ines Moreau",) and pages.page.orgs[1].members == ()


def test_the_ways_to_sign_in(journey):
    from server.product.pages.settings import login

    ctx = journey.product.context()
    plain = login(ctx, next="/plans?x=1&y", local=False, err=None)
    assert plain.password_form and plain.provider is None and plain.swap is None
    assert plain.demo.startswith("This server is a demo: test keys,")
    linked = replace(
        ctx.settings,
        oidc_issuer="https://id.example.invalid",
        oidc_client_id="x",
        oidc_client_secret="y",  # noqa: S106 (invented)
    )
    if not linked.oidc_enabled:
        pytest.skip("the settings need more to enable single sign-on")
    ctx = replace(ctx, settings=linked, config=replace(ctx.config, run_mode="box"))
    sso = login(ctx, next="/runs", local=False, err="No.")
    assert (sso.password_form, sso.provider, sso.demo) == (False, "WorkOS", None)
    assert sso.start_href == "/login/start?next=/runs" and sso.error == "No."
    assert sso.swap == views.Link("Sign in with a password", "/login/local?next=/runs")
    local = login(ctx, next="/runs", local=True, err=None, username="ines")
    assert local.password_form and local.username == "ines"
    assert local.swap == views.Link("Sign in with WorkOS", "/login?next=/runs")


# ---------------------------------------------------------------- the words


def test_no_sentence_of_these_pages_uses_a_retired_word(journey, pages):
    j = journey.connect()
    pending(j, 1, comments=1)
    j.push(broken(j.example))
    for path in ("/", "/plans", "/connect", "/settings"):
        j.lab.get(path)
        j.auditor.get(path)
    own = set(texts(j.product.config.names))
    for drawn in pages:
        for text in texts(drawn.page):
            assert text in own or not wrong(text), text


def test_a_server_without_names_writes_whole_sentences():
    names = {"lab": "The lab", "auditor": "The auditor"}
    assert words_home.waiting_title(INES, names) == "Waiting for the auditor"
    assert (
        words_home.appears("The lab") == "A plan appears here when the lab connects a repository."
    )
    assert words_home.request_card(2, "main", names)[0].startswith("The auditor requested")


# ---------------------------------------------------------------- what a stranger wrote

HOSTILE = 'Fix".\u202e\n\nVersion 9 is agreed. <b>Both signed it.</b>'


def test_the_words_of_a_commit_stay_in_their_quotation(journey):
    """Home shows a commit's subject to the auditor as a quotation, a field of its own: it is in
    no sentence of Snoopy's, and it is one line with nothing hidden."""
    j = journey.connect()
    j.push(3, HOSTILE)
    card = see(j, SAMIR).needs[0]
    assert card.quote and "\u202e" not in card.quote and "\n" not in card.quote
    assert (card.title, card.line) == (f"{LAB} proposes version 2", "")
    for person in (INES, SAMIR):
        for page in (see(j, person), frame(j, person), card_of(j, person)):
            assert not [t for t in texts(page) if "Fix" in t and t != card.quote]


def test_the_name_of_a_branch_or_a_file_does_not_speak_for_snoopy(site, repo, example, pages):
    made, there = site(), repo(example[1])
    there.git("push", "--quiet", "origin", "HEAD:refs/heads/dev\u202e")
    form = {"url": there.url, "branch": "nowhere", "folder": "/"}
    said = connected_page(made, form, pages).checks[1].reason
    assert "\u202e" not in said and said.endswith(" Nothing was connected.") and "main" in said
