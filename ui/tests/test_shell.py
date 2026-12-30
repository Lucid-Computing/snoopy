"""The frame every page shares: its stylesheets, the header, Login, the Feedback list and the
macros of _icons.html."""

import re
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from server import app as ui
from server import feedback
from server.config import REPO_ROOT, load_settings

LAB = {"username": "alice", "party": "lab", "display_name": "alice"}
ASSETS = REPO_ROOT / "ui/assets"


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = replace(load_settings(), feedback_dir=tmp_path / "feedback", feedback_email_to=None)
    monkeypatch.setattr(ui, "settings", settings)
    monkeypatch.setattr(ui, "user_of", lambda request: LAB)
    return TestClient(ui.app, follow_redirects=False)


def test_the_tokens_load_first_and_all_stylesheets_share_one_version(client):
    link = r'<link rel="stylesheet" href="/assets/([\w-]+\.css)\?v=(\d+)"'
    sheets = re.findall(link, client.get("/how").text)
    names = [name for name, _ in sheets]
    assert names[:3] == ["tokens.css", "swiss.css", "aiab.css"]
    assert names[3:] == [f"area-{area}.css" for area in ("agreements", "plan-sign", "logs", "runs")]
    assert len({version for _, version in sheets}) == 1
    assert all((ASSETS / name).is_file() for name in names)


def test_no_stylesheet_resets_the_radius_and_the_old_rules_stay_in_their_layer():
    for path in ASSETS.glob("*.css"):
        assert not re.search(r"border-radius:[^;}]*!important", path.read_text()), path.name
    old = re.sub(r"/\*.*?\*/", "", (ASSETS / "swiss.css").read_text(), flags=re.S).strip()
    assert old.startswith("@layer legacy {") and old.count("{") == old.count("}")


@pytest.mark.parametrize(
    ("template", "context", "active"),
    [
        ("plan.html", {}, "agreements"),
        ("history.html", {}, "agreements"),
        ("new_agreement.html", {}, "agreements"),
        ("plan.html", {"snapshot": {"id": "r"}}, "runs"),
        ("run.html", {}, "runs"),
        ("logs.html", {}, "logs"),
    ],
)
def test_the_header_names_the_section_of_every_page(monkeypatch, template, context, active):
    seen = {}
    monkeypatch.setattr(ui, "user_of", lambda request: None)
    monkeypatch.setattr(ui.templates, "TemplateResponse", lambda r, t, c: seen.update(c))

    class Request:
        query_params: dict = {}

    ui.render(Request(), template, **context)
    assert seen["active"] == active


def test_a_refused_login_says_so_above_the_button_and_puts_the_cursor_in_the_password(client):
    html = client.post("/login", data={"username": "nobody", "password": "wrong"}).text
    form = html[html.index('class="login-form"') : html.index("</form>", html.index("login-form"))]
    assert form.index("Unknown account or wrong password.") < form.index("<button")
    assert html.count("Unknown account or wrong password.") == 1
    assert re.search(r'<input id="password"[^>]* autofocus>', form)
    assert not re.search(r'<input id="username"[^>]* autofocus>', form)
    assert 'class="nav-links"' not in html


def test_the_feedback_list_groups_open_and_resolved_and_escapes_what_people_typed(client):
    assert "No feedback yet" in client.get("/feedback").text
    note = {"page": "/how", "text": "<b>bold</b> idea"}
    first = client.post("/notes", json=note).json()["note"]["id"]
    done = {"page": "/how", "text": "Done already"}
    second = client.post("/notes", json=done).json()["note"]["id"]
    client.post(f"/notes/{second}/resolve", json={"resolved": True})
    client.post("/feedback", data={"text": "From the form", "page": "/runs", "name": "Al"})
    html = client.get("/feedback").text
    open_part, resolved = html[html.index(">Open<") :].split(">Resolved<")
    assert "&lt;b&gt;bold&lt;/b&gt; idea" in open_part and "<b>bold</b>" not in html
    assert f'href="/how#note={first}"' in open_part and "From the form" in open_part
    assert "Al (alice, lab)" in open_part
    assert "Done already" in resolved and f'href="/how#note={second}"' in resolved
    assert feedback.notes(ui.settings)


def test_every_icon_is_drawn_and_the_line_says_its_state_in_words():
    macros = ui.templates.env.get_template("_icons.html").module
    source = (REPO_ROOT / "ui/server/templates/_icons.html").read_text()
    names = re.findall(r'^  "([\w-]+)": \'<', source, flags=re.M)
    assert {"right", "down", "back", "search", "copy", "check", "more"} <= set(names)
    for name in names:
        assert re.search(r'aria-hidden="true"><(path|circle|rect)', macros.icon(name)), name
    line = macros.sigline
    assert 'class="sigline" role="group"' in line("lab", "ok")
    assert 'aria-label="Signed by the lab"' in line("lab", "ok") and ">Signed<" in line("lab", "ok")
    assert 'aria-label="Waiting for the auditor"' in line("auditor", "missing")
    assert "sigline--blank" in line("auditor", "missing")
    assert 'aria-label="The lab signed an older version"' in line("lab", "outdated")
    assert "sigline--old" in line("lab", "outdated")
    assert "sigline--unknown" in line("lab", None) and "Signed" not in re.sub(
        r'"[^"]*"', "", line("lab", None)
    )


def test_a_failed_or_missing_check_is_never_drawn_as_a_solid_line():
    """`is-new` draws a line in ink, which says that somebody vouched for it: only on a line that
    is solid without it."""
    css = re.sub(r"/\*.*?\*/", "", (ASSETS / "aiab.css").read_text(), flags=re.S)
    drawn = [s.strip() for s in re.findall(r"([^{};]*\.seat-line\.is-new[^{};]*)\{", css)]
    lines = [selector for selector in drawn if not selector.endswith("> span")]
    assert lines
    for selector in lines:
        assert ":not(.seat-line--blank, .seat-line--old, .seat-line--yours)" in selector


def test_an_answer_to_a_confirm_question_is_for_one_submit():
    base = (REPO_ROOT / "ui/server/templates/base.html").read_text()
    asked = base.index("form.dataset.confirm && !form.dataset.confirmed")
    assert asked < base.index("delete form.dataset.confirmed") < base.index("form.dataset.busy &&")
