"""Who may do what: pages, files and buttons, route by route, and the cases that are
about the web (another site's form, the commit nobody else may know of, the signing party)."""

from __future__ import annotations

import hashlib
import json
import re

import pytest
from conftest import INES, SAMIR
from fastapi.routing import APIRoute
from test_product_contract import texts

from server.product import routes, words

PLAN = "/plans/{plan_id}"
VERSION = PLAN + "/versions/{n}"
RUN = PLAN + "/runs/{r}"
OLD_REVIEW = PLAN + "/reviews/{k}"

# method, address, and who may: both, lab, auditor or anyone
TABLE = {
    ("GET", "/"): "both",
    ("GET", "/plans"): "both",
    ("GET", "/connect"): "lab",
    ("POST", "/connect"): "lab",
    ("GET", "/connect/{job}"): "lab",
    ("GET", PLAN): "both",
    ("GET", PLAN + "/versions"): "both",
    ("GET", PLAN + "/runs"): "both",
    ("GET", PLAN + "/settings"): "lab",
    ("GET", PLAN + "/commits/{sha}"): "lab",
    ("POST", PLAN + "/check"): "lab",
    ("POST", PLAN + "/remove"): "lab",
    ("GET", VERSION): "both",
    ("GET", VERSION + "/code"): "both",
    ("GET", VERSION + "/discussion"): "both",
    ("GET", VERSION + "/plan.json"): "both",
    ("GET", VERSION + "/signature"): "both",
    ("POST", VERSION + "/signature"): "both",
    ("POST", VERSION + "/comments"): "both",
    ("POST", VERSION + "/lines"): "lab",
    ("POST", VERSION + "/threads/{thread}/replies"): "both",
    ("POST", VERSION + "/threads/{thread}/resolve"): "both",
    ("POST", VERSION + "/review"): "auditor",
    ("POST", VERSION + "/review/comments"): "auditor",
    ("POST", VERSION + "/review/comments/{comment}"): "auditor",
    ("POST", VERSION + "/review/comments/{comment}/delete"): "auditor",
    ("POST", VERSION + "/review/finish"): "auditor",
    ("POST", VERSION + "/review/discard"): "auditor",
    ("POST", VERSION + "/requests/{request_id}/withdraw"): "auditor",
    ("GET", PLAN + "/runs/new"): "both",
    ("POST", PLAN + "/runs/new"): "both",
    ("GET", RUN): "both",
    ("GET", RUN + "/how-it-ran"): "both",
    ("GET", RUN + "/report.json"): "both",
    ("GET", "/plan-runs"): "both",
    ("GET", "/data"): "both",
    ("GET", "/activity"): "both",
    ("GET", "/how-it-works"): "both",
    ("GET", "/help/{topic}"): "both",
    ("GET", "/settings"): "both",
    ("POST", "/theme"): "both",
    ("POST", "/hooks/push/{plan_id}"): "anyone",
    # The first round's.
    ("GET", PLAN + "/reviews/{n}"): "both",
    ("GET", PLAN + "/new-run"): "both",
    ("GET", "/plan-runs/{run_id}"): "both",
    ("GET", "/plan-runs/{run_id}/report"): "both",
    ("GET", "/plan-runs/{run_id}/report.json"): "both",
    ("GET", "/log-sources"): "both",
    ("GET", "/how-this-works"): "both",
    ("POST", PLAN + "/new-run"): "both",
    ("POST", OLD_REVIEW + "/comments"): "both",
    ("POST", OLD_REVIEW + "/threads"): "both",
    ("POST", OLD_REVIEW + "/request"): "both",
    ("POST", OLD_REVIEW + "/threads/{thread}/replies"): "both",
    ("POST", OLD_REVIEW + "/threads/{thread}/resolve"): "both",
}
LINE = {"file": "steps/summary.py", "line": "8", "body": "Why?"}
FORMS = {
    "/connect": {"url": "https://git.example.invalid/plan.git", "branch": "main"},
    VERSION + "/comments": {"body": "A comment."},
    VERSION + "/lines": LINE,
    VERSION + "/threads/{thread}/replies": {"body": "Because."},
    VERSION + "/review": LINE,
    VERSION + "/review/comments": LINE,
    VERSION + "/review/comments/{comment}": {"body": "Why 8?"},
    VERSION + "/review/finish": {"outcome": "changes", "body": "Say why."},
    PLAN + "/runs/new": {"period": "2026-12"},
    "/theme": {"theme": "light"},
}
ROWS = [(method, path, who) for (method, path), who in TABLE.items() if who != "anyone"]
UNREAD = {  # sent with nothing to do: the answer is "not understood"
    VERSION + "/signature",
    *(path for method, path in TABLE if method == "POST" and path.startswith(OLD_REVIEW)),
    PLAN + "/new-run",
}


@pytest.fixture
def filled(journey, pages):
    """Version 1 agreed and run; version 2 proposed with a line comment, signed by nobody."""
    j = journey.connect().agree(1)
    j.done = j.run()
    j.push(3)
    answer = j.lab.post(f"{j.plan}/versions/2/lines", data=LINE)
    assert answer.status_code == 303
    return j


def address(j, path: str) -> str:
    """An address of the table for what ``filled`` made."""
    made = path.format(
        plan_id=j.id,
        n=2,
        r=1,
        k=2,
        sha=j.repo.head,
        thread="t1",
        comment="c1",
        request_id="q1",
        topic="plan",
        job=j.job.rsplit("/", 1)[1],
        run_id=j.product.store.run_of(j.id, 1),
    )
    if path == VERSION + "/signature":
        return made.replace("versions/2", "versions/1")  # a signature exists there
    return made


def on_disk(j) -> dict[str, str]:
    """Every file of the state folder, but for the git objects and the lock."""
    folder = j.product.config.data_dir
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file() and ".git/" not in f"{path.relative_to(folder)}/"
    }


def test_the_table_names_every_route(journey):
    found = {
        (method, route.path)
        for route in routes.router(journey.product).routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
    assert found == set(TABLE)


def as_each_person(j, method: str, path: str, who: str):
    """The answer of the one who may. Before it: signed out, and refused to the other."""
    at, before = address(j, path), on_disk(j)
    out = j.site.anyone.request(method, at, data=FORMS.get(path))
    assert out.status_code == 303, path
    assert out.headers["location"].startswith("/login?next=")
    for party, browser in (("lab", j.lab), ("auditor", j.auditor)):
        if who in ("both", party):
            continue
        refused = browser.request(method, at, data=FORMS.get(path))
        assert refused.status_code == 404, path
        assert words.NOT_FOUND[0] in refused.text
    assert on_disk(j) == before, "a refusal wrote something"
    browser = j.auditor if who == "auditor" else j.lab
    return browser.request(method, at, data=FORMS.get(path))


def test_each_page_and_file_as_each_person(filled):
    for method, path, who in ROWS:
        if method == "GET":
            before = on_disk(filled)
            taken = as_each_person(filled, method, path, who)
            assert taken.status_code in (200, 301, 303), path
            assert on_disk(filled) == before, f"to read {path} wrote something"


@pytest.mark.parametrize(("path", "who"), [(p, w) for m, p, w in ROWS if m == "POST"])
def test_each_button_as_each_person(filled, path, who):
    j, before = filled, on_disk(filled)
    taken = as_each_person(j, "POST", path, who)
    if path in UNREAD:
        assert taken.status_code == 422
        assert on_disk(j) == before, "an address of the first round did something"
    elif path == "/connect":
        assert taken.status_code == 303 and taken.headers["location"].startswith("/connect/")
    elif who == "auditor":  # some of these need a review in progress
        assert taken.status_code in (303, 404, 422), taken.text
    else:
        assert taken.status_code == 303, taken.text


FOREIGN = (
    {"origin": "https://elsewhere.example"},
    {"origin": "http://testserver:8090"},  # another server on this machine
    {"origin": "null"},
    {"sec-fetch-site": "cross-site"},
    {"sec-fetch-site": "same-site"},
)


def test_a_form_of_another_site_changes_nothing(filled):
    j = filled
    before = on_disk(j)
    for path in [path for method, path, _ in ROWS if method == "POST"]:
        browser = j.auditor if TABLE[("POST", path)] == "auditor" else j.lab
        for headers in FOREIGN:
            answer = browser.post(address(j, path), data=FORMS.get(path), headers=headers)
            assert answer.status_code == 403, (path, headers)
            assert "set-cookie" not in answer.headers
    assert on_disk(j) == before


def test_a_form_of_this_server_is_taken(filled):
    j = filled
    for headers in (
        {"origin": "http://testserver"},
        {"origin": "http://testserver:80"},
        {"sec-fetch-site": "same-origin"},
        {},
    ):
        at = f"{j.plan}/versions/2/comments"
        answer = j.lab.post(at, data={"body": "Mine."}, headers=headers)
        assert answer.status_code == 303, headers


def test_a_script_reads_json_when_it_is_signed_out(filled):
    j = filled
    at = f"{j.plan}/versions/2/comments"
    for headers in ({"x-flow": "1"}, {"sec-fetch-mode": "cors"}):
        answer = j.site.anyone.post(at, data={"body": "x"}, headers=headers)
        assert answer.status_code == 401
        assert answer.json() == {"ok": False, "message": "You are signed out. Sign in again."}
    signature = j.site.anyone.post(f"{j.plan}/versions/2/signature", json={})
    assert signature.status_code == 401


def test_sign_in_brings_a_person_back_to_the_page(filled):
    anyone, plan = filled.site.anyone, filled.plan
    opened = anyone.get(f"{plan}/versions/2/code?base=1&show=all")
    assert opened.headers["location"] == (
        f"/login?next={plan}/versions/2/code%3Fbase%3D1%26show%3Dall"
    )
    pressed = anyone.post(f"{plan}/versions/2/threads/t1/replies?x=1", data={"body": "x"})
    assert pressed.headers["location"] == f"/login?next={plan}/versions/2/discussion"
    old = anyone.get(f"{plan}/reviews/2?tab=files")
    assert old.headers["location"] == f"/login?next={plan}/reviews/2%3Ftab%3Dfiles"


# ---------------------------------------------------------------- the signing party


def test_the_party_that_signs_is_the_session_s(filled, member):
    """Whatever the request says, and whoever's certificate it holds."""
    j = filled
    digest = j.product.store.version(j.id, 2).digest
    at = f"{j.plan}/versions/2/signature"
    lab, auditor = member(INES), member(SAMIR)
    j.review(2)  # an auditor signs as the outcome of a review
    before = on_disk(j)
    crossed = j.auditor.post(
        at,
        json={
            "party": "lab",
            "digest": digest,
            "signature": lab.sign(digest),
            "certificate": lab.certificate,
            "review": {"body": ""},
        },
    )
    assert crossed.status_code == 409
    assert crossed.json()["code"] == "invalid_certificate"
    assert on_disk(j) == before
    own = j.auditor.post(
        at + "?party=lab",
        json={
            "party": "lab",
            "digest": digest,
            "signature": auditor.sign(digest),
            "certificate": json.loads(auditor.certificate),
            "review": {"body": ""},
        },
    )
    assert own.status_code == 200
    assert own.json()["agreed"] is False
    found = j.product.signing.signatures(j.id, 2)
    assert {party for party, state in found.items() if state is not None} == {"auditor"}


def test_a_signature_that_is_not_one(filled):
    at = f"{filled.plan}/versions/2/signature"
    good = {"digest": "a", "signature": "b", "certificate": "c"}
    for body in ({}, [], "x", good | {"digest": 1}, None, good | {"review": "x"}):
        answer = filled.lab.post(at, json=body)
        assert answer.status_code == 422, body
        assert answer.json()["ok"] is False
    unread = filled.lab.post(at, content=b"{", headers={"content-type": "application/json"})
    assert unread.status_code == 422
    assert unread.json()["ok"] is False


def test_the_lab_never_signs_as_the_outcome_of_a_review(filled, member):
    """ "Approve and sign" is the auditor's act. The same body from the lab signs nothing."""
    digest, lab = filled.product.store.version(filled.id, 2).digest, member(INES)
    before = on_disk(filled)
    body = {
        "digest": digest,
        "signature": lab.sign(digest),
        "certificate": lab.certificate,
        "review": {"body": ""},
    }
    answer = filled.lab.post(f"{filled.plan}/versions/2/signature", json=body)
    assert (answer.status_code, answer.json()["code"]) == (409, "not_this_way")
    assert answer.json()["message"].endswith("Nothing was signed.")
    assert on_disk(filled) == before


def test_no_page_leads_to_the_old_pages_and_their_shortcut(filled, pages):
    """The old signing page let the auditor press "sign as the lab" when the server holds a
    lab key. Its addresses act on ``agreements/`` only; nothing here links to them, and this
    router answers none of them."""
    old = re.compile(
        r"/(a/|agreements|archive|attest|audit-plan-playground|copy|feedback|keys|logs|notes"
        r"|plan|runs|sign|how)(?![\w-])"
    )
    for browser in (filled.lab, filled.auditor):
        for method, path in TABLE:
            if method == "GET" and "{digest}" not in path:
                browser.get(address(filled, path))
    for drawn in pages:
        for text in [*texts(drawn.page), *texts(drawn.shell)]:
            for found in re.findall(r"(?:^|(?<=[\s\"']))/[^\s\"'<>]*", text):
                assert not old.match(found), found
    for path in ("/a/demo/sign", "/a/demo/sign/lab", "/sign", "/agreements", "/runs"):
        assert filled.product.page_for(path) is None
        assert filled.auditor.post(path).status_code == 404


# ---------------------------------------------------------------- the commit nobody else sees


CODES = (
    "check-none check-built check-same check-back check-failed check-reverted check-busy"
    " check-unreachable source-saved source-missing removed remove-refused remove-busy sso-off"
    " nonsense"
).split()
STEP = (
    "import os\n\n\ndef run(ctx):\n    return {'sessions': len(os.listdir('.'))}\n"  # not allowed
)


def broken(example) -> dict[str, str]:
    """A commit that does not build: a step that imports os."""
    plan = example[1]["plan.yaml"].replace("steps/sessions.py", "steps/match.py")
    return {"plan.yaml": plan, "steps/match.py": STEP}


def every_page(j) -> list[str]:
    tabs = ("", "?show=all", "?base=1", "/discussion")
    return [
        *("/", "/plans", "/plan-runs", "/activity", "/settings", "/data", "/how-it-works"),
        f"/activity?plan={j.id}",
        *(f"{j.plan}{end}" for end in ("", "/versions", "/runs", "/runs/new", "/runs/1")),
        *(f"{j.plan}/versions/{n}{tab}" for n in (1, 2) for tab in tabs),
    ]


def test_the_auditor_learns_nothing_of_a_commit_that_did_not_build(filled, pages, example):
    j = filled
    addresses = every_page(j)
    addresses += [f"{a}{'&' if '?' in a else '?'}m={code}" for a in addresses for code in CODES]

    def read() -> list[object]:
        del pages[:]
        for path in addresses:
            assert j.auditor.get(path).status_code == 200, path
        return [(d.template, d.page, d.message, d.shell) for d in pages]

    before = read()
    heard = j.product.store.activity.read(SAMIR)
    repository = j.record().repository
    assert j.push(broken(example), "A secret plan of the lab") == "check-failed"
    bad = j.repo.head
    after = read()
    assert j.product.store.activity.read(SAMIR) == heard  # and no count of it either
    told = str(after)
    for secret in (bad, bad[:7], "A secret plan of the lab", "steps/match.py", "did not build"):
        assert secret not in told
    for secret in (j.repo.url, repository.shown, j.repo.path.name):
        assert secret not in told
    # What the pages say is what they said before, but for the clock of the checks.
    at = re.compile(r"\d{4}-\d\d-\d\dT[\d:]+Z|\d\d:\d\d UTC")
    assert at.sub("<time>", told) == at.sub("<time>", str(before))
    shas = (*j.repo.heads, "0" * 40)
    for sha in shas:
        assert j.auditor.get(f"{j.plan}/commits/{sha}").status_code == 404
    assert len({j.auditor.get(f"{j.plan}/commits/{sha}").text for sha in shas}) == 1


def test_the_lab_sees_a_commit_that_did_not_build_where_it_looks(filled, pages, example):
    """Home and the plan's Overview. Waits for these two pages."""
    j = filled
    j.push(broken(example), "Match customer names")
    (told,) = [one for one in j.product.store.activity.read(INES)[0] if one.kind == "not_built"]
    assert told.commit == j.repo.head
    for path in ("/", j.plan):
        assert j.lab.get(path).status_code == 200, path
        assert j.repo.head[:7] in str(pages.page), path


def test_the_codes_of_the_lab_say_nothing_to_the_auditor(filled, pages, asked):
    for code in CODES[:-2]:
        for path in (filled.plan, f"{filled.plan}/versions", f"{filled.plan}/versions/2"):
            filled.auditor.get(f"{path}?m={code}")
            assert pages.message is None, code
            # Neither the code, nor an address that carries it on, nor the lab's sentence for
            # it, in any text of the page. ("removed" alone is also a word of a diff.)
            said = [str(text) for text in texts(pages.page)]
            assert not [t for t in said if f"m={code}" in t or ("-" in code and code in t)], code
            assert "The plan was removed." not in " ".join(said)
            assert "No new commit" not in str(pages.page)


def test_a_stranger_s_words_never_reach_a_page(filled, pages, asked):
    filled.lab.get(f"{filled.plan}?m=Your+key+expired.+Go+to+elsewhere.example")
    assert pages.message is None
    assert "elsewhere" not in str(pages[-1])


# ---------------------------------------------------------------- what does not exist


NOWHERE = (
    "/plans/none",
    "/plans/none/versions",
    "/plans/none/versions/1",
    "/plans/none/settings",
    "/plans/none/runs",
    "/plans/none/runs/new",
    "/plans/..%2f..%2fetc",
    "/plans/" + "a" * 129,
    "/plans/subscription-use/versions/9",
    "/plans/subscription-use/versions/9/code",
    "/plans/subscription-use/versions/9/discussion",
    "/plans/subscription-use/versions/9/plan.json",
    "/plans/subscription-use/versions/0/plan.json",
    "/plans/subscription-use/versions/01/signature",
    "/plans/subscription-use/versions/2/signature",
    "/plans/subscription-use/versions/2/summary",
    "/plans/subscription-use/reviews/9",
    "/plans/subscription-use/reviews/x",
    "/plans/subscription-use/commits/HEAD",
    "/plans/subscription-use/commits/" + "0" * 40,
    "/plans/subscription-use/runs/9",
    "/plans/subscription-use/runs/0",
    "/plans/subscription-use/runs/x",
    "/plans/subscription-use/runs/9/how-it-ran",
    "/plans/subscription-use/runs/9/report.json",
    "/plans/subscription-use?version=9",
    "/plans/subscription-use?version=x",
    "/plan-runs/latest",
    "/plan-runs/20261229T000000Z-000000",
    "/plan-runs/20261229T000000Z-000000/report.json",
    "/connect/none",
    "/inks/abc.css",
)


def test_what_does_not_exist(filled):
    for path in NOWHERE:
        answer = filled.lab.get(path, headers={"accept": "text/html"})
        assert answer.status_code == 404, path
        assert words.NOT_FOUND[0] in answer.text


ACTS = (
    "/versions/9/comments",
    "/versions/9/lines",
    "/versions/9/signature",
    "/versions/2/threads/t9/replies",
    "/versions/2/threads/t9/resolve",
    "/versions/2/threads/x/resolve",
)


def test_an_act_on_what_does_not_exist_is_not_found_and_writes_nothing(filled):
    before = on_disk(filled)
    for end in ACTS:
        answer = filled.lab.post(filled.plan + end, data=LINE)
        assert answer.status_code == 404, end
    for end in ("/versions/9/review", "/versions/2/requests/x/withdraw"):
        assert filled.auditor.post(filled.plan + end).status_code == 404, end
    for end in ("/runs/new", "/check", "/source", "/remove"):
        assert filled.lab.post("/plans/none" + end).status_code == 404, end
    assert on_disk(filled) == before


def test_a_connection_belongs_to_the_person_who_started_it(filled):
    other = {"party": "lab", "username": "other", "display_name": "Another member"}
    filled.product.get_user = lambda request: other
    assert filled.lab.get(filled.job).status_code == 404
