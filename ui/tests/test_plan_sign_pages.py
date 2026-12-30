"""The plan page and the Sign screen: which act each state offers, what each party's line
says, and what a page may claim about a signature that was just stored."""

import html
import json
import re
import shutil

import pytest
from fastapi.testclient import TestClient
from test_pages import LAB, client  # noqa: F401  (client is a fixture)

from server import app as ui
from server import deploystatus as ds
from server import editing

BIO = "agreements/bio"


@pytest.fixture
def signable(client, monkeypatch):  # noqa: F811
    """The fixture's Log Source names no session, which holds signing back (sign_hold)."""
    monkeypatch.setattr(ui.pv, "sign_hold", lambda plan: None)
    return client


def primaries(page: str) -> list[str]:
    """What the black buttons of a page say, the dialog's own aside."""
    main = page.split("<main", 1)[1].split("</main>", 1)[0]
    found = re.findall(r'<(?:a|button)[^>]*class="btn btn--primary[^>]*>([^<]*)<', main)
    return [text.strip() for text in found]


def seat_line(page: str, party: str) -> str:
    """The class of a party's line on the Sign screen."""
    seat = page.split(f'id="sign-{party}"', 1)[1]
    return re.search(r'class="(seat-line[^"]*)"', seat)[1]


def as_auditor(monkeypatch):
    monkeypatch.setattr(ui, "user_of", lambda request: {**LAB, "username": "b", "party": "auditor"})


def test_the_plan_page_offers_one_next_act_in_each_state(signable, tmp_path, monkeypatch):
    # Signed by both: run it. Editing stays possible, but it is not the next act.
    page = signable.get("/a/bio/plan").text
    assert primaries(page) == ["Run"] and 'href="/runs?agreement=bio"' in page
    assert 'action="/a/bio/plan/edit"' in page
    # Mine is missing: sign.
    (tmp_path / BIO / "signatures/lab.sig").unlink()
    assert primaries(signable.get("/a/bio/plan").text) == ["Sign"]
    # The other party has signed and the lab has not: nothing is left for the auditor to do.
    as_auditor(monkeypatch)
    page = signable.get("/a/bio/plan").text
    assert primaries(page) == [] and 'action="/a/bio/plan/edit"' in page


def test_a_plan_that_cannot_be_signed_offers_edit_and_says_why(client):  # noqa: F811
    page = html.unescape(client.get("/a/bio/plan").text)
    assert primaries(page) == ["Edit this plan"]
    assert "Not ready to sign:" in page and "has no session ticked" in page
    assert "quick-sign" not in page


def test_a_plan_that_does_not_load_says_so_once_under_its_name(client, tmp_path):  # noqa: F811
    (tmp_path / BIO / "plan.json").unlink()
    for path in ("plan", "sign"):
        page = client.get(f"/a/bio/{path}").text
        assert ">bio</h1>" in page, path
        assert page.count("This plan does not load") == 1
        code = re.search(r"<p><code>([^<]+)</code></p>", page)
        assert code and page.count(code[1]) == 1
        assert 'href="/agreements">Back to agreements</a>' in page
        assert "audit-plan-playground" not in page and "/plan/edit" not in page


def test_each_line_of_the_sign_screen_says_whose_turn_it_is(signable, tmp_path, monkeypatch):
    sig = tmp_path / BIO / "signatures/lab.sig"
    page = signable.get("/a/bio/sign").text
    assert seat_line(page, "lab") == seat_line(page, "auditor") == "seat-line"
    assert primaries(page) == ["Run"] and "Signed by both. The agreement can run." in page
    kept = sig.read_text()
    sig.unlink()
    # The auditor waits: the lab's line is empty, and no act for the lab stands on it.
    as_auditor(monkeypatch)
    page = signable.get("/a/bio/sign").text
    assert seat_line(page, "lab") == "seat-line seat-line--blank"
    assert "Waiting for the lab" in page and "Sign as the lab" not in page
    # A signature for another version never stands on a solid line.
    sig.write_text(kept)
    plan_file = tmp_path / BIO / "plan.json"
    plan = json.loads(plan_file.read_text())
    plan["description"] = "changed after signing"
    plan_file.write_text(json.dumps(plan))
    page = signable.get("/a/bio/sign").text
    assert seat_line(page, "lab") == "seat-line seat-line--old"
    assert "Older version" in page and "Signed an older version, sign again" in page
    assert primaries(page) != ["Run"]


def test_a_held_plan_offers_no_sign_on_the_sign_screen(client, tmp_path):  # noqa: F811
    (tmp_path / BIO / "signatures/lab.sig").unlink()
    page = client.get("/a/bio/sign").text
    assert seat_line(page, "lab") == "seat-line seat-line--blank"
    assert "Not ready to sign" in page and 'href="/a/bio/plan">Edit the plan</a>' in page
    assert "Sign as the lab" not in page and 'class="browser-key"' not in page


def test_only_a_stored_signature_is_drawn_as_new(signable, tmp_path):
    """The line of a signature just stored is drawn once. The address alone cannot make a page
    show one: the signature must be there."""
    msg = "?msg=lab%20signature%20verified%20and%20stored."
    for path in ("plan", "sign"):
        assert "is-new" in signable.get(f"/a/bio/{path}{msg}").text
        assert "is-new" not in signable.get(f"/a/bio/{path}").text
        assert (
            "is-new" not in signable.get(f"/a/bio/{path}?msg=Your%20signature%20is%20removed").text
        )
    (tmp_path / BIO / "signatures/lab.sig").unlink()
    for path in ("plan", "sign"):
        assert "is-new" not in signable.get(f"/a/bio/{path}{msg}").text


def test_confirmations_name_the_act(signable):
    page = html.unescape(signable.get("/a/bio/plan").text)
    assert 'data-confirm-title="Remove your signature?"' in page
    assert 'data-confirm-label="Remove my signature"' in page
    assert 'data-confirm="Editing removes both signatures."' in page
    assert 'data-confirm-label="Edit this plan"' in page
    sign = html.unescape(signable.get("/a/bio/sign").text)
    assert 'data-confirm-title="Replace the lab\'s root key?"' in sign
    assert 'data-confirm-tone="danger"' in sign
    assert "Every signing key the old root certified, other lab members' included" in sign


def test_edit_mode_keeps_a_place_for_each_message_over_the_builder(signable, tmp_path):
    (tmp_path / BIO / "signatures/lab.sig").unlink()
    page = signable.get("/a/bio/plan?edit=1").text
    above = page.split('class="plan-builder"', 1)[0]
    for name in ("plan-hold", "plan-caution", "plan-ready", "plan-save-note"):
        assert f'id="{name}"' in above
    editing.clear("bio")


def test_edit_mode_of_a_plan_i_signed_says_so(signable):
    """Its builder is read only, so no check stands before a signature: the section says why."""
    page = signable.get("/a/bio/plan?edit=1").text
    before = page.split("<h2>Before signing</h2>", 1)[1].split("</section>", 1)[0]
    assert "The lab signed this version." in before
    assert 'id="plan-ready" hidden>' in before and "plan-before--edit" not in page
    editing.clear("bio")


def test_a_field_that_cannot_be_worked_out_shows_no_empty_example():
    leaves = {
        "fields": [
            {"name": "flagged", "type": "boolean", "problem": "unknown label", "shown": ""},
            {"name": "items", "type": "integer", "meaning": "number of items", "shown": "12"},
        ],
        "notes": [],
        "json": "{}",
    }
    template = ui.templates.env.get_template("_released.html")
    html_text = template.render(leaves=leaves, unfolded=True)
    assert '<td class="q num hide-s">none</td>' in html_text
    assert '<td class="mono num hide-s">12</td>' in html_text


def test_the_plan_a_run_sent_is_read_only(client, tmp_path, monkeypatch):  # noqa: F811
    folder = tmp_path / "runs/run-1/plan"
    shutil.copytree(tmp_path / BIO, folder)
    state = {"id": "run-1", "agreement": "bio", "plan": {"signed": True}, "steps": []}
    monkeypatch.setattr(ui.runs, "load_run", lambda settings, run_id: state)
    page = client.get("/runs/run-1/plan").text
    assert "sent to the box" in page and "when both signatures verified" in page
    assert 'class="head-back" href="/runs/run-1"' in page and 'href="/a/bio/plan"' in page
    assert "The badge above checks the signatures again against the keys trusted now." in page
    assert "/sign" not in page.split("<main", 1)[1].split("</main>", 1)[0]
    assert "/plan/edit" not in page and "audit-plan-playground" not in page


@pytest.mark.parametrize(
    ("pr", "release", "running"),
    [
        ("open", None, True),  # the check, then the merge
        ("closed", None, False),  # merged: it waits for the next release
        (None, "in_progress", True),
        (None, "completed", False),
        (None, None, False),
    ],
)
def test_a_key_turns_a_spinner_only_while_something_runs(pr, release, running):
    info = {
        "submitted": "new" if pr else None,
        "production": "old",
        "pr": {"state": pr} if pr else None,
        "release": {"status": release} if release else None,
    }
    assert ds._key_running(info) is running


def test_a_key_on_its_way_shows_no_spinner_while_it_waits(client, monkeypatch):  # noqa: F811
    real = ds.keys

    async def keys(*args, **kwargs):
        out = await real(*args, **kwargs)
        out["parties"]["auditor"].update(busy=True, running=running, label="x", tone="")
        return out

    monkeypatch.setattr(ds, "keys", keys)
    for running in (False, True):
        page = client.get("/a/bio/sign").text
        assert "a new key is on its way to the box" in page
        main = page.split("<main", 1)[1].split("</main>", 1)[0]
        assert ('class="spinner"' in main) is running


def test_a_problem_with_a_root_key_marks_its_first_words_and_says_the_rest(client, monkeypatch):  # noqa: F811
    real = ds.keys

    async def keys(*args, **kwargs):
        out = await real(*args, **kwargs)
        label = "submission abcdefgh · pull request #7 was closed"
        out["parties"]["auditor"].update(busy=False, running=False, label=label, tone="bad")
        return out

    monkeypatch.setattr(ds, "keys", keys)
    seat = client.get("/a/bio/sign").text.split('id="sign-auditor"', 1)[1]
    assert (
        '<span class="mark mark--bad">Submission abcdefgh,</span> pull request #7 was closed'
        in seat
    )


def test_the_tabs_name_the_page_and_count_the_history(client):  # noqa: F811
    page = client.get("/a/bio/sign").text
    assert re.search(r'<a[^>]*href="/a/bio/sign"[^>]*aria-current="page"[^>]*>\s*Sign', page)
    assert 'href="/a/bio/history"' in page and isinstance(client, TestClient)
