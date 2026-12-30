"""The product's addresses, old ones too, for the lab, the auditor and somebody signed out: the
page and the tab it opens, what it reads of its query, where an address of the first round
leads, and where a button goes back to."""

from __future__ import annotations

from dataclasses import replace

import pytest

from server.product import words
from server.product.routes.base import page_for

HTML = {"accept": "text/html"}
VERSION = "{plan}/versions/2"

# address, builder, what the builder is told besides the person, template, who
PAGES = [
    ("/", "home.home", {}, "home.html", "both"),
    ("/plans", "plans.plans", {}, "plans.html", "both"),
    ("/connect", "connect.connect", {"job": None}, "connect.html", "lab"),
    ("{plan}", "plan.explorer", {"item": None, "version": None}, "plan.html", "both"),
    (
        "{plan}?item=step-tally&v=2",
        "plan.explorer",
        {"item": "step-tally", "version": 2},
        "plan.html",
        "both",
    ),
    ("{plan}?v=x", "plan.explorer", {"version": None}, "plan.html", "both"),
    ("{plan}/versions", "plan.versions", {}, "versions.html", "both"),
    ("{plan}/runs", "runs.plan_runs", {}, "plan_runs.html", "both"),
    ("{plan}/settings", "plan_settings.plan_settings", {"dialog": ""}, "plan_settings.html", "lab"),
    (
        "{plan}/settings?dialog=remove",
        "plan_settings.plan_settings",
        {"dialog": "remove"},
        "plan_settings.html",
        "lab",
    ),
    (VERSION, "version.version", {"tab": "changes", "n": 2, "base": None}, "version.html", "both"),
    (
        VERSION + "?base=1&dialog=sign&seen=abc",
        "version.version",
        {"tab": "changes", "base": 1, "dialog": "sign", "seen": "abc"},
        "version.html",
        "both",
    ),
    (
        VERSION + "?base=1&show=all",
        "version.version",
        {"tab": "changes", "base": 1, "show": "all", "typed": None},
        "version.html",
        "both",
    ),
    (VERSION + "?base=x", "version.version", {"base": None}, "version.html", "both"),
    (
        VERSION + "/discussion?seen=abc",
        "version.version",
        {"tab": "discussion", "seen": "abc"},
        "version.html",
        "both",
    ),
    ("{plan}/commits/{bad}", "plan.commit", {}, "commit.html", "lab"),
    ("{plan}/runs/new", "new_run.new_run", {"period": None}, "new_run.html", "both"),
    (
        "{plan}/runs/new?period=2026-12",
        "new_run.new_run",
        {"period": "2026-12", "error": None},
        "new_run.html",
        "both",
    ),
    (
        "{plan}/runs/new?source=plant&period=2026-12",
        "new_run.new_run",
        {"period": "2026-12", "source": "plant"},
        "new_run.html",
        "both",
    ),
    ("{plan}/runs/1", "run.run", {"number": 1}, "run.html", "both"),
    ("/plan-runs", "runs.all_runs", {"plan": None}, "runs.html", "both"),
    ("/plan-runs?plan=x", "runs.all_runs", {"plan": "x"}, "runs.html", "both"),
    ("/data", "data.data", {}, "data.html", "both"),
    (
        "/activity?plan=x&kind=runs&before=2026-12-29T10:12:00Z",
        "activity.activity",
        {"plan": "x", "kind": "runs", "before": "2026-12-29T10:12:00Z"},
        "activity.html",
        "both",
    ),
    ("/how-it-works", "help.how", {}, "how.html", "both"),
    ("/help/seal", "help.topic", {"key": "seal"}, "help.html", "both"),
    ("/settings", "settings.settings", {"dialog": ""}, "settings.html", "both"),
    ("/settings?dialog=forget", "settings.settings", {"dialog": "forget"}, "settings.html", "both"),
]
OLD = [  # an address of the first round, and where it leads
    ("{plan}?view=diagram", "{plan}"),
    ("{plan}?view=diagram&step=tally", "{plan}?item=step-tally"),
    ("{plan}?version=1", "{plan}/versions/1"),
    ("{plan}?version=1&step=tally", "{plan}?item=step-tally"),  # 1 is agreed, 2 is proposed
    ("{plan}?version=2&step=tally", "{plan}?v=2&item=step-tally"),
    ("{plan}?view=files", "{plan}?item=file-plan-yaml"),
    ("{plan}?view=files&version=2", "{plan}?v=2&item=file-plan-yaml"),
    # the second round: a step in a side panel, and the tabs Summary and Code of a version
    ("{plan}?step=tally", "{plan}?item=step-tally"),
    ("{plan}/versions/2?step=tally", "{plan}?v=2&item=step-tally"),
    ("{plan}/versions/2/code", "{plan}/versions/2"),
    ("{plan}/versions/2/code?base=1&show=all", "{plan}/versions/2?base=1&show=all"),
    ("{plan}/reviews/1", "{plan}/versions/1"),
    ("{plan}/reviews/2?seen=5&m=commented", "{plan}/versions/2"),
    ("{plan}/reviews/2?tab=files&base=1", "{plan}/versions/2?base=1"),
    ("{plan}/reviews/2?tab=conversation", "{plan}/versions/2/discussion"),
    ("{plan}/new-run", "{plan}/runs/new"),
    ("{plan}/new-run?period=2026-12&m=source-saved", "{plan}/runs/new?period=2026-12"),
    ("/plan-runs/{run}", "{plan}/runs/1"),
    ("/plan-runs/{run}/report", "{plan}/runs/1"),
    ("/plan-runs/{run}/report.json", "{plan}/runs/1/report.json"),
    ("/log-sources", "/data"),
    ("/how-this-works", "/how-it-works"),
]
OLD_FORMS = (
    "/new-run",
    "/reviews/2/comments",
    "/reviews/2/threads",
    "/reviews/2/threads/t1/replies",
    "/reviews/2/threads/t1/resolve",
    "/reviews/2/request",
)


@pytest.fixture
def story(journey, asked):
    """Version 1 agreed, Run 1, version 2 proposed, and a commit that did not build."""
    j = journey.connect().agree(1)
    j.run()
    j.push(3)
    j.good = j.repo.head
    plan = j.example[3]["plan.yaml"].replace("steps/sessions.py", "steps/none.py")
    assert j.push({"plan.yaml": plan}) == "check-failed"
    j.old_run = j.product.store.run_of(j.id, 1)
    return j


def at(j, address: str) -> str:
    return address.format(plan=j.plan, bad=j.repo.head, run=j.old_run)


# ---------------------------------------------------------------- the pages of today


def test_an_address_opens_its_page(story, asked, pages):
    for address, builder, told, template, who in PAGES:
        here = at(story, address)
        out = story.site.anyone.get(here)
        assert out.status_code == 303 and out.headers["location"].startswith("/login?next="), here
        del asked[:]
        for browser, party in ((story.lab, "lab"), (story.auditor, "auditor")):
            answer = browser.get(here)
            if who not in ("both", party):
                assert answer.status_code == 404 and not asked, here
                continue
            assert answer.status_code == 200, here
            call = asked.pop()
            assert call.builder == builder and call.given["person"].party == party
            assert {key: call.given[key] for key in told} == told, here
            assert pages[-1].template == template
            if template == "help.html":  # one section, for the side panel
                assert pages[-1].shell is None
            else:
                assert pages[-1].shell.org.party == party


def test_every_address_draws_its_page(journey):
    """With the real builders and templates."""
    j = journey.connect().agree(1)
    j.run()
    j.push(3)
    j.old_run = j.product.store.run_of(j.id, 1)
    for address, *_, who in PAGES:
        if "{bad}" in address:
            continue
        for party, browser in (("lab", j.lab), ("auditor", j.auditor)):
            answer = browser.get(at(j, address))
            wanted = 200 if who in ("both", party) else 404
            assert answer.status_code == wanted, (address, party)
            assert answer.headers["content-type"].startswith("text/html")


def test_the_inks_of_a_seal_are_no_longer_served(story):
    """No drawing stands for a version (third iteration): its stylesheet went with the seal."""
    digest = story.example.digests[1].removeprefix("sha256:")
    assert story.lab.get(f"/inks/{digest}.css").status_code == 404


def test_a_commit_that_gave_a_version_leads_to_it(story):
    answer = story.lab.get(f"{story.plan}/commits/{story.good}")
    assert (answer.status_code, answer.headers["location"]) == (303, f"{story.plan}/versions/2")
    assert story.auditor.get(f"{story.plan}/commits/{story.good}").status_code == 404


def test_a_run_has_one_page_in_progress_or_ended(story):
    """The address of the old tab "How it ran" leads to the run's page (third iteration)."""
    runs = story.product.runs
    run = runs.run(story.old_run)
    for browser in (story.lab, story.auditor):
        answer = browser.get(f"{story.plan}/runs/1/how-it-ran")
        assert (answer.status_code, answer.headers["location"]) == (303, f"{story.plan}/runs/1")
    runs.save(replace(run, status="running", finished=None, report=None))
    answer = story.lab.get(f"{story.plan}/runs/1/how-it-ran")
    assert (answer.status_code, answer.headers["location"]) == (303, f"{story.plan}/runs/1")
    assert story.lab.get(f"{story.plan}/runs/9/how-it-ran").status_code == 404


def test_a_run_has_a_number_of_its_own_plan(story):
    first, second = f"{story.plan}/runs/1", story.run()
    assert second == f"{story.plan}/runs/2"
    files = [story.lab.get(f"{run}/report.json") for run in (first, second)]
    assert [f.status_code for f in files] == [200, 200]
    names = [f.headers["content-disposition"] for f in files]
    assert names[0] != names[1] and all("simulated-report-" in name for name in names)
    assert all(f.json()["simulated"] is True for f in files)


# ---------------------------------------------------------------- the addresses of the first round


def test_an_old_address_leads_to_its_page(story):
    for old, new in OLD:
        here, there = at(story, old), at(story, new)
        out = story.site.anyone.get(here)
        assert out.status_code == 303 and out.headers["location"].startswith("/login?next="), here
        for browser in (story.lab, story.auditor):
            answer = browser.get(here)
            assert (answer.status_code, answer.headers["location"]) == (301, there)
            # A browser that kept the redirect would send a person there for ever.
            assert answer.headers["cache-control"] == "no-store"
            assert browser.get(there).status_code == 200, there


def test_the_old_answer_of_a_plans_button_leads_to_its_settings(story):
    old = f"/settings?m=source-saved&plan={story.id}"
    answer = story.lab.get(old)
    assert (answer.status_code, answer.headers["location"]) == (
        301,
        f"{story.plan}/settings?m=source-saved",
    )
    assert story.auditor.get(old).status_code == 404
    assert story.lab.get("/settings?m=source-saved&plan=none").status_code == 404
    assert story.lab.get(f"/settings?plan={story.id}").status_code == 200  # no answer to tell


def test_an_old_address_leads_to_the_last_version_of_its_proposal(story):
    story.push(1)  # the agreed version again: proposal 2 ends
    story.push(2)  # version 3, in proposal 3
    story.push(3)  # version 2 comes back into it
    for k, n in ((1, 1), (2, 2), (3, 2)):
        answer = story.lab.get(f"{story.plan}/reviews/{k}")
        assert answer.headers["location"] == f"{story.plan}/versions/{n}"


def test_a_form_of_a_page_left_open_does_nothing(story):
    data = {"body": "Written on the old page.", "period": "2026-12"}

    def stored():
        return story.product.store.proposals(story.id), story.product.runs.list()

    before = stored()
    for end in OLD_FORMS:
        here = story.plan + end
        assert story.site.anyone.post(here, data=data).status_code == 303
        for browser in (story.lab, story.auditor):
            answer = browser.post(here, data=data)
            assert answer.status_code == 422, end
            assert "Nothing was done. Open the page again." in answer.text
            foreign = browser.post(here, data=data, headers={"origin": "https://elsewhere.example"})
            assert foreign.status_code == 403
    assert stored() == before


# ---------------------------------------------------------------- where a button goes back to


@pytest.mark.parametrize(
    ("address", "page"),
    [
        *((address, address) for address in ("/", "/plans", "/connect", "/connect/a1b2", "/data")),
        *((a, a) for a in ("/activity", "/how-it-works", "/settings", "/plan-runs")),
        *((f"/plans/x{end}", f"/plans/x{end}") for end in ("", "/versions", "/runs", "/settings")),
        *((f"/plans/x/versions/3{t}",) * 2 for t in ("", "/code", "/discussion")),
        ("/plans/x/commits/" + "a" * 40, "/plans/x/commits/" + "a" * 40),
        *((f"/plans/x/runs/{end}",) * 2 for end in ("new", "4", "4/how-it-ran")),
        *((f"/plans/x/{act}", "/plans/x") for act in ("check", "source", "remove")),
        *(
            (f"/plans/x/versions/3/{act}", "/plans/x/versions/3/code")
            for act in ("lines", "review")
        ),
        ("/plans/x/versions/3/review/comments/c1/delete", "/plans/x/versions/3/code"),
        ("/plans/x/versions/3/review/finish", "/plans/x/versions/3/code"),
        ("/plans/x/versions/3/comments", "/plans/x/versions/3/discussion"),
        ("/plans/x/versions/3/threads/t4/replies", "/plans/x/versions/3/discussion"),
        ("/plans/x/versions/3/signature", "/plans/x/versions/3"),
        ("/plans/x/versions/3/plan.json", "/plans/x/versions/3"),
        ("/plans/x/versions/3/requests/q1/withdraw", "/plans/x/versions/3"),
        ("/plans/x/runs/4/report.json", "/plans/x/runs/4"),
        ("/help/seal", "/"),
        ("/theme", "/"),
        # The first round's: still valid places to go to after signing in.
        ("/plans/x/reviews/2", "/plans/x/reviews/2"),
        ("/plans/x/reviews/2/threads/t4/replies", "/plans/x/reviews/2"),
        ("/plan-runs/20261229T101200Z-aaaaaa/report", "/plan-runs/20261229T101200Z-aaaaaa/report"),
        ("/log-sources", "/log-sources"),
        *((other, None) for other in ("/login", "/plan", "/runs", "/logs", "/a/x", "//x")),
        *(
            (other, None)
            for other in ("/plans/x/y", "/plans/", "/plans/x/versions/0", "/activity/")
        ),
    ],
)
def test_the_page_an_address_belongs_to(address, page):
    assert page_for(address) == page


def test_a_button_goes_back_to_the_page_and_tab_it_was_on(story, asked):
    here = f"http://testserver{story.plan}"
    for came, there in (
        ("/versions", "/versions?m=check-none"),
        ("/settings?dialog=remove&m=source-saved", "/settings?m=check-none"),
        ("/versions/2?base=1&seen=abc", "/versions/2?base=1&m=check-none"),
        ("/versions/2/discussion", "/versions/2/discussion?m=check-none"),
    ):
        story.push(3, "The same files")
        answer = story.lab.post(f"{story.plan}/check", headers={"referer": here + came})
        assert answer.headers["location"] == story.plan + there
    for stranger in (
        "https://elsewhere.example/plans/x/versions",
        "http://testserver/a/demo",
        "http://testserver:9999/plans",
        "",
    ):
        answer = story.lab.post(f"{story.plan}/check", headers={"referer": stranger})
        assert answer.headers["location"] == f"{story.plan}/versions?m=check-none"


def test_an_unknown_address_is_a_page_for_a_browser(story):
    for path in ("/nowhere", "/plans/x/nowhere", f"{story.plan}/versions/2/nowhere"):
        answer = story.lab.get(path, headers=HTML)
        assert answer.status_code == 404 and words.NOT_FOUND[1] in answer.text
