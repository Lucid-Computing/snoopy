"""The product inside the whole server, ``server.app``: the front page, the sign-in page, the
addresses of buttons, and the old pages beside it. The state folder is a temporary one, and
the server's own is never opened."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest
from conftest import INES, SAMIR
from fastapi.testclient import TestClient
from pages_html import parse

from server import app as web
from server import product as product_app
from server.auth import Account, hash_password, save_account
from server.product import words


@pytest.fixture
def server(logs, config, monkeypatch, tmp_path):
    """The real application with accounts of its own. No lifespan runs."""
    for person in (INES, SAMIR):
        hashed = hash_password("only-for-tests")
        account = Account(person.username, person.party, person.name, hashed)
        save_account(logs.accounts_file, account)
    monkeypatch.setattr(web, "settings", logs)
    made = product_app.create(lambda: web.settings, lambda request: web.user_of(request), config)
    # The routes hold the server's own product: it is given the parts of this one.
    for name, part in vars(made).items():
        monkeypatch.setattr(web.product, name, part)

    def browser(name: str | None = None) -> TestClient:
        client = TestClient(web.app, follow_redirects=False)
        if name:
            form = {"username": name, "password": "only-for-tests", "next": "/"}
            answer = client.post("/login", data=form)
            assert (answer.status_code, answer.headers["location"]) == (303, "/")
        return client

    return SimpleNamespace(browser=browser, product=web.product)


def heading(answer) -> str:
    assert answer.status_code == 200
    return parse(answer.text).one("h1").text


def name_of(browser: TestClient) -> str:
    """Who the server takes this browser for, by its own answer: a page of the old pages has
    the name in its menu whether the product's pages are built or not."""
    return next(p.name for p in (INES, SAMIR) if p.name in browser.get("/agreements").text)


def test_the_front_page_is_home(server):
    """Waits for Home."""
    assert server.browser().get("/").headers["location"] == "/login?next=/"
    assert heading(server.browser("ines").get("/")) == "Connect your plan repository"
    assert heading(server.browser("samir").get("/")) == "Nothing to review yet"


def test_the_sign_in_page_is_the_product_s(server):
    """Waits for the sign-in page."""
    page = server.browser().get("/login?next=/plans")
    assert heading(page) == "Sign in to Snoopy"
    assert parse(page.text).one("input", name="next").attrs["value"] == "/plans"
    form = {"username": "ines", "password": "wrong", "next": "/plans"}
    refused = server.browser().post("/login", data=form)
    assert (refused.status_code, heading(refused)) == (200, "Sign in to Snoopy")
    assert "Unknown account or wrong password." in refused.text
    assert parse(refused.text).one("input", name="next").attrs["value"] == "/plans"


def test_the_sign_in_page_is_asked_what_to_say(server, asked, pages):
    server.browser().get("/login?next=/plans")
    first = {"next": "/plans", "local": False, "err": None, "username": ""}
    assert asked[-1].given == first
    form = {"username": "ines", "password": "wrong", "next": "/plans"}
    assert server.browser().post("/login", data=form).status_code == 200
    given = asked[-1].given
    assert (given["next"], given["err"]) == ("/plans", "Unknown account or wrong password.")
    assert pages[-1].shell is None


@pytest.mark.parametrize(
    "headers",
    [
        {"origin": "https://elsewhere.example"},
        {"origin": "http://testserver:9999"},  # another server on this machine
        {"origin": "null"},
        {"sec-fetch-site": "cross-site"},
    ],
)
def test_a_form_of_another_site_signs_nobody_in_or_out(server, headers):
    form = {"username": "samir", "password": "only-for-tests", "next": "/"}
    ines = server.browser("ines")
    for path in ("/login", "/logout"):
        answer = ines.post(path, data=form, headers=headers)
        assert (answer.status_code, "set-cookie" in answer.headers) == (403, False), path
        assert "This request did not come from a page of this server." in answer.text
    assert ines.get("/").status_code == 200  # still signed in, as the same person
    assert name_of(ines) == "Ines Moreau"
    own = {"origin": "http://testserver"}
    assert ines.post("/logout", headers=own).status_code == 303
    assert ines.get("/").status_code == 303
    assert ines.post("/login", data=form, headers=own).headers["location"] == "/"
    assert name_of(ines) == "Samir Haddad"


def test_single_sign_on_that_is_not_configured_says_so(server, monkeypatch):
    monkeypatch.setattr(web, "oidc", None)
    for path in ("/login/start", "/login/callback"):
        answer = server.browser().get(path)
        assert (answer.status_code, answer.headers["location"]) == (303, "/login?m=sso-off")


def test_the_sign_in_page_says_it_too(server):
    """Waits for the sign-in page."""
    said = parse(server.browser().get("/login?m=sso-off").text).one(id="message")
    assert said.text == "Single sign-on is not configured on this server."


def test_a_button_s_address_opens_its_page(server):
    lab = server.browser("ines")
    for button, page in (
        ("/plans/a/check", "/plans/a"),
        ("/plans/a/versions/2/review/finish", "/plans/a/versions/2/code"),
        ("/plans/a/versions/2/comments", "/plans/a/versions/2/discussion"),
        ("/plans/a/reviews/2/request", "/plans/a/reviews/2"),  # and from there to version n
        ("/a/bio/sign/key", "/a/bio/sign"),  # an old page's, as before
    ):
        answer = lab.get(button)
        assert answer.status_code == 303, button
        assert answer.headers["location"] == page
    assert lab.head("/plans").status_code == 405  # not sent to itself for ever


def test_the_old_pages_are_where_they_were(server):
    lab = server.browser("ines")
    assert lab.get("/agreements").status_code == 200
    assert lab.get("/how").status_code == 200
    for path in ("/plans", "/plan-runs", "/data", "/settings", "/how-it-works", "/activity"):
        assert lab.get(path).status_code == 200, path
    for old, new in (("/log-sources", "/data"), ("/how-this-works", "/how-it-works")):
        assert lab.get(old).headers["location"] == new


def test_an_unknown_address_is_a_page_for_a_browser_only(server):
    lab = server.browser("ines")
    drawn = lab.get("/nothing-here", headers={"accept": "text/html"})
    assert drawn.status_code == 404 and words.NOT_FOUND[0] in drawn.text
    assert lab.get("/nothing-here").json() == {"detail": "Not Found"}


def test_a_plan_is_connected_on_the_whole_server(server, repo, example):
    lab, made = server.browser("ines"), repo(example[1], example.subjects[1])
    sent = {"url": made.url, "branch": "main", "folder": "/"}
    answer = lab.post("/connect", data=sent)
    assert answer.status_code == 303
    server.product.sync.wait(answer.headers["location"].rsplit("/", 1)[1])
    assert server.product.store.plan(example.plan_id).created_by.name == INES.name
    for browser in (lab, server.browser("samir")):
        assert browser.get(f"/plans/{example.plan_id}").status_code == 200
    settings = replace(web.settings, log_sources=())  # looked up at each request, not kept
    web.settings = settings
    assert server.product.get_settings() is settings


def test_the_pages_name_a_plan_that_was_connected(server, repo, example):
    """Waits for Plans and Home."""
    lab, made = server.browser("ines"), repo(example[1], example.subjects[1])
    answer = lab.post("/connect", data={"url": made.url, "branch": "main", "folder": "/"})
    server.product.sync.wait(answer.headers["location"].rsplit("/", 1)[1])
    listed = lab.get("/plans")
    assert listed.status_code == 200 and example.plan_id in listed.text
    assert "Northwind Labs proposes version 1" in server.browser("samir").get("/").text
