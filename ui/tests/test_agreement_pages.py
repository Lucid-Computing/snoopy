"""The Agreements list, New agreement and History: what each says to the party that reads it."""

import html
import json
import re

import pytest
from test_pages import client  # noqa: F401  (the fixture: one agreement, "bio")

from server import agreement_rows as rows_of
from server import app as ui

AUDITOR = {"username": "aud", "party": "auditor", "display_name": "Aud"}


def row(id="a", lab="missing", auditor="missing", **more):
    base = {
        "id": id,
        "plan_id": id,
        "title": "A question",
        "digest": "sha256:" + "ab" * 32,
        "error": None,
        "issue": None,
        "hold": None,
        "signed": lab == auditor == "ok",
        "signatures": {"lab": lab, "auditor": auditor},
    }
    return base | more


def text_of(page):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", page)))


# ---------------------------------------------------------------- the groups of the list


@pytest.mark.parametrize(
    "of, lab, auditor",
    [
        (row(), "yours", "yours"),
        (row(lab="ok"), "waiting", "yours"),
        (row(auditor="ok"), "yours", "waiting"),
        (row(lab="ok", auditor="ok"), "signed", "signed"),
        (row(lab="invalid", auditor="ok"), "yours", "waiting"),
        (row(hold="No session ticked"), "blocked", "blocked"),
        (row(lab="ok", auditor="ok", hold="No session ticked"), "signed", "signed"),
        (row(lab="ok", auditor="ok", issue="too large"), "blocked", "blocked"),
        (row(error="invalid_bundle"), "blocked", "blocked"),
    ],
)
def test_each_row_stands_in_the_group_that_says_whose_turn_it_is(of, lab, auditor):
    assert rows_of.group_of(of, "lab") == lab
    assert rows_of.group_of(of, "auditor") == auditor


def test_groups_come_in_reading_order_name_the_other_party_and_leave_out_the_empty_ones():
    some = [row("s", "ok", "ok"), row("w", lab="ok"), row("y"), row("b", hold="x")]
    for party, waiting in (("lab", "w"), ("auditor", None)):
        found = {g["key"]: [r["id"] for r in g["rows"]] for g in rows_of.groups(some, party, True)}
        if waiting:
            assert found == {"yours": ["y"], "waiting": ["w"], "signed": ["s"], "blocked": ["b"]}
        else:
            assert found == {"yours": ["w", "y"], "signed": ["s"], "blocked": ["b"]}
    assert [g["name"] for g in rows_of.groups(some, "lab", True)] == [
        "Needs your signature",
        "Waiting for the auditor",
        "Signed by both",
        "Not ready to sign",
    ]
    assert rows_of.groups([row(auditor="ok")], "auditor", True)[0]["name"] == "Waiting for the lab"
    assert rows_of.groups([], "lab", True) == []


def test_a_group_over_twenty_rows_folds_and_the_others_keep_their_state():
    many = [row(f"y{i}") for i in range(23)] + [row(f"s{i}", "ok", "ok") for i in range(20)]
    yours, signed = rows_of.groups(many, "lab", True)
    assert (len(yours["rows"]), yours["total"], yours["long"]) == (20, 23, True)
    assert (len(signed["rows"]), signed["long"]) == (20, False)
    assert yours["query"] == "all=yours"
    yours, signed = rows_of.groups(many, "lab", True, ["yours", "signed", "nonsense"])
    assert len(yours["rows"]) == 23 and yours["query"] == "all=signed"


def test_the_second_line_says_what_blocks_a_row_and_run_is_offered_only_when_nothing_does():
    def note(of, party="lab", ready=True):
        said = rows_of.note_of(of, party, ready)
        return said["text"], said["mark"]

    assert note(row()) == ("A question", "")
    assert note(row(title="a")) == ("", "")  # a title that repeats the name is not said twice
    assert note(row(error="invalid_bundle")) == ("Does not load", "bad")
    assert note(row(issue="too large")) == ("The box would reject this plan", "bad")
    assert note(row(hold="No session ticked")) == ("No session ticked", "")
    assert note(row(lab="invalid")) == ("The lab signed an older version", "old")
    assert note(row(lab="invalid"), "auditor") == ("A question", "")  # said on the lab's line
    signed = row(lab="ok", auditor="ok")
    assert note(signed, ready=False)[0] == "The keys are not trusted on production yet"

    assert rows_of.run_off(signed, True) == ""
    assert rows_of.run_off(row(lab="ok"), True) == "needs both signatures"
    assert rows_of.run_off(signed, False) == "the keys are not trusted on production yet"
    assert rows_of.run_off(signed | {"editor": {"user": "bob"}}, True) == "being edited"
    assert rows_of.run_off(signed | {"issue": "too large"}, True) == "fix the plan first"


def test_the_list_names_the_turn_of_its_reader(client, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ui.pv, "sign_hold", lambda plan: None)
    (tmp_path / "agreements/bio/signatures/lab.sig").unlink()
    page = client.get("/agreements").text
    assert '<tbody id="group-yours">' in page and "Needs your signature" in page
    assert page.count('class="quick-sign"') == 1
    assert 'id="agreement-bio"' in page and 'action="/a/bio/delete"' in page
    # sign.js wires a link once with its digest: another version must be another element, or a
    # page that refreshes itself would go on signing the old one.
    link = re.search(r'<a class="quick-sign".*?>Sign</a>', page)[0]
    digest = re.search(r'data-digest="sha256:(\w+)"', link)[1]
    assert f'id="sign-bio-{digest[:8]}"' in link
    assert 'aria-label="Sign destructive-commands"' in link  # a list of links all called "Sign"

    monkeypatch.setattr(ui, "user_of", lambda request: AUDITOR)
    page = client.get("/agreements").text
    assert '<tbody id="group-waiting">' in page and "Waiting for the lab" in page
    assert 'class="quick-sign"' not in page  # nobody is offered the other party's signature


def test_a_signed_row_offers_run_only_while_the_keys_are_trusted(client, monkeypatch):  # noqa: F811
    async def keys(_box, ready=True):
        return {"ready": ready}

    monkeypatch.setattr(ui, "_keys", keys)
    monkeypatch.setattr(ui.pv, "sign_hold", lambda plan: None)
    assert (
        'href="/runs?agreement=bio" aria-label="Run destructive-commands"'
        in client.get("/agreements").text
    )
    monkeypatch.setattr(ui, "_keys", lambda box: keys(box, ready=False))
    page = client.get("/agreements").text
    assert 'href="/runs?agreement=bio"' not in page
    assert 'disabled title="the keys are not trusted on production yet">Run' in page


def test_an_empty_list_offers_one_way_to_start(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ui.pv, "list_agreements", lambda settings: [])
    page = client.get("/agreements").text
    assert "No agreements yet" in page and page.count('href="/agreements/new"') == 1


def test_the_copy_behind_message_keeps_its_buttons_and_never_puts_a_form_in_a_paragraph(
    client,  # noqa: F811
    monkeypatch,
):
    """A form inside a <p> is moved out of it by the browser, which broke the message in two."""
    copy = {
        "behind": 1,
        "last_pull": {"error": "local changes"},
        "error": None,
        "head": "abc1234",
        "branch": "dev",
        "changes": ["M a.py"],
        "dirty": 3,
    }
    monkeypatch.setattr(ui.publish, "copy_status", lambda *a: copy)
    page = client.get("/agreements").text
    said = page[page.index("copy-behind") : page.index("<table")]
    assert "This server's copy is 1 commit behind GitHub." in text_of(said)
    assert "Last catch-up failed: local changes." in text_of(said) and "and 2 more" in said
    assert 'action="/copy/pull"' in said and 'action="/copy/reset" data-confirm=' in said
    # The Sign screen says it in the same words, with the same buttons: one partial.
    sign = client.get("/a/bio/sign").text
    assert said[: said.index("</div>\n</div>")] in sign
    for paragraph in re.findall(r"<p\b.*?</p>", page + sign, flags=re.S):
        assert "<form" not in paragraph


# ---------------------------------------------------------------- New agreement


def test_new_agreement_asks_before_it_creates_and_says_what_a_copy_takes(client):  # noqa: F811
    page = client.get("/agreements/new").text
    assert 'data-confirm-title="Create this agreement?" data-confirm-label="Create draft"' in page
    assert '<label for="plan_id">Name</label>' in page
    assert '<label for="problem">Description</label>' in page
    assert "A copy takes the plan only: no signatures and no history" in page
    assert re.search(r'name="source" value="template" checked', page)


def test_a_refused_form_puts_each_reason_under_its_own_field(client):  # noqa: F811
    """The reasons stood in one red block above the form, away from what they were about."""
    sent = {"plan_id": "_x", "problem": "is it safe?", "source": "copy", "copy_from": "gone"}
    refused = client.post("/agreements/new", data=sent)
    assert "form-message error" not in refused.text
    under = dict(re.findall(r'id="(\w+)-hint" class="([^"]*)"', refused.text))
    assert "field-hint--error" in under["plan_id"] and "error" not in under["problem"]
    assert 'new-copy-hint">Pick an existing agreement.</p>' in refused.text
    assert refused.text.count('aria-invalid="true"') == 2  # the name and the agreement to copy
    assert re.search(r'value="copy" checked', refused.text)
    assert ">is it safe?</textarea>" in refused.text


# ---------------------------------------------------------------- History


def entry(kind, where, detail, user="alice", party="lab", at="2026-12-28T09:12:00Z"):
    return dict(at=at, party=party, user=user, kind=kind, where=where, detail=detail)


@pytest.mark.parametrize(
    "of, what",
    [
        (entry("plan", "plan", "+a"), "Plan changed"),
        (entry("prompt", "chat: prompts/a.txt", "+a"), "Plan changed from the chat"),
        (entry("signature", "signatures", "removed 2 signature file(s)"), "Signatures removed"),
        (
            entry("signature", "signature: lab", "signed version ab with certified key k"),
            "Signed by the lab",
        ),
        (
            entry("signature", "signature: lab", "signed version ab with the key", user="server"),
            "Signed by the server for the lab",
        ),
        (
            entry("signature", "signature: auditor", "removed the signature"),
            "Signature of the auditor removed",
        ),
        (entry("key", "root key: lab", "submitted k"), "Root key of the lab submitted"),
        (entry("run", "run", "run 20261228T091244Z-a84b17 started (3 records)"), "Run started"),
        (entry("created", "plan", "from the template"), "Agreement created"),
        (entry("other", "somewhere", "x"), "Somewhere"),
    ],
)
def test_an_entry_says_what_happened_and_keeps_the_recorded_words(of, what):
    [found] = rows_of.history([of])[0]["rows"]
    assert found["what"] == what and found["detail"] == of["detail"]
    assert found["who"] == f"{of['user']} ({of['party']})"
    # Only a change with lines to read opens, and only a run has a page of its own.
    assert bool(found["diff"]) == what.startswith("Plan changed")
    assert found["run"] == ("20261228T091244Z-a84b17" if what == "Run started" else None)


def test_a_diff_keeps_every_line_and_counts_what_changed():
    detail = '@@ -1,2 +1,3 @@\n   {\n-  "id": "a",\n+  "id": "b",\n+  "title": "B"'
    [found] = rows_of.history([entry("plan", "plan", detail)])[0]["rows"]
    diff = found["diff"]
    assert "\n".join(line["lead"] + line["text"] for line in diff["lines"]) == detail
    assert [line["kind"] for line in diff["lines"]] == ["", "", "cut", "add", "add"]
    assert diff["counted"] == "2 lines added, 1 removed" and diff["keys"] == ["id", "title"]
    assert not diff["cut"]
    cut = rows_of.history([entry("plan", "plan", ("+line\n" * 900)[: rows_of.RECORDED])])
    diff = cut[0]["rows"][0]["diff"]
    assert diff["cut"] and diff["counted"].startswith("at least ")


def test_a_change_with_no_line_recorded_offers_nothing_to_open(client, tmp_path):  # noqa: F811
    """A save that only changed the spacing is recorded with an empty diff."""
    path = tmp_path / "agreements/bio/history.jsonl"
    path.write_text(json.dumps(entry("plan", "plan", "")) + "\n")
    page = client.get("/a/bio/history").text
    assert "Plan changed" in page and "alice (lab), no lines recorded" in page
    assert "<details>" not in page and 'class="icon chev"' not in page


def test_history_is_cut_by_month_with_each_months_whole_count():
    log = [entry("plan", "plan", "+a")] * 3 + [
        entry("plan", "plan", "+a", at="2026-11-02T08:00:00Z")
    ] * 2
    months = rows_of.history(log, 4)
    assert [(m["name"], m["total"], len(m["rows"])) for m in months] == [
        ("December 2026", 3, 3),
        ("November 2026", 2, 1),
    ]


@pytest.fixture
def long_history(client, tmp_path):  # noqa: F811
    log = [entry("created", "plan", "from the template")]
    log += [entry("plan", "plan", f'-  "id": "{i}"\n+  "id": "x{i}"') for i in range(20)]
    log += [
        entry("run", "run", "run 20261228T091244Z-a84b17 started (3 records)", "bob", "auditor")
    ]
    path = tmp_path / "agreements/bio/history.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in log))
    return client


def test_history_shows_the_latest_twenty_then_all(long_history):
    page = long_history.get("/a/bio/history").text
    assert page.count("<details>") == 19 and 'href="/runs/20261228T091244Z-a84b17"' in page
    assert "Latest 20 of 22" in page and "Show all 22" in page
    # Runs would all be called "Run started" to a screen reader.
    assert (
        'aria-label="Run started, bob (auditor), run 20261228T091244Z-a84b17 started'
        ' (3 records), 28 Dec 2026, 09:12 UTC"'
    ) in page
    assert "Agreement created" not in page
    whole = long_history.get("/a/bio/history?changes=all").text
    assert whole.count("<details>") == 20 and "Agreement created" in whole
    assert "Show the latest 20" in whole


def test_the_runs_filter_lists_runs_only_and_a_wrong_filter_is_no_filter(long_history):
    """ "Runs" also returned the creation of the agreement."""
    page = long_history.get("/a/bio/history?kind=runs").text
    assert "Run started" in page and "Agreement created" not in page and "1 of 22" in page
    plan = long_history.get("/a/bio/history?kind=plan&changes=all").text
    assert "Agreement created" in plan and "Run started" not in plan
    assert "Run started" in long_history.get("/a/bio/history?kind=nonsense&who=nobody").text
    assert "No entry matches" in long_history.get("/a/bio/history?who=lab&kind=runs").text


def test_a_short_history_has_no_filters_and_an_empty_one_says_so(client, tmp_path):  # noqa: F811
    path = tmp_path / "agreements/bio/history.jsonl"
    path.write_text(json.dumps(entry("created", "plan", "from the template")) + "\n")
    assert 'name="kind"' not in client.get("/a/bio/history").text
    path.unlink()
    assert "No changes recorded yet" in client.get("/a/bio/history").text


def test_a_change_is_shown_as_text(client, tmp_path):  # noqa: F811
    path = tmp_path / "agreements/bio/history.jsonl"
    path.write_text(json.dumps(entry("plan", "plan", "+<script>alert(1)</script>")) + "\n")
    page = client.get("/a/bio/history").text
    assert "<script>alert(1)" not in page and "&lt;script&gt;alert(1)" in page
