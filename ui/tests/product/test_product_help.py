"""How it works and its topics: the documentation, one text for the page and the side panel, and
only what is true on this server. A page of a plan or of a run explains nothing itself: it
links a topic, and other lanes add theirs to ``help_text.MORE``."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest
from aiab.audit.protocol import decode
from conftest import COMMITTED_TRUST, INES, SAMIR
from test_product_contract import texts
from wording import NAMES, wrong

from server.product import help_text
from server.product.pages import help as module

FIXED = "journey plan seal signing box run data limits".split()
ORDER = [*FIXED, *(topic.key for topic in help_text.MORE), "demo", "words"]


def context_of(j, **config):
    ctx = j.product.context()
    return replace(ctx, config=replace(ctx.config, **config))


def by_key(ctx) -> dict:
    return {topic.key: topic for topic in module.how(ctx, INES).topics}


def test_the_topics_in_the_order_of_the_page(journey):
    page = module.how(journey.product.context(), INES)
    assert [topic.key for topic in page.topics] == ORDER
    assert page.lead == (
        "Private data goes into a sealed box. Only a small, agreed answer comes out."
    )
    assert len(page.captions) == 3
    topics = {topic.key: topic for topic in page.topics}
    assert [step.word for step in topics["journey"].steps] == [
        "Connect.",
        "Propose.",
        "Review.",
        "Sign.",
        "Run.",
    ]
    assert len(topics["run"].stages) == 5 and topics["seal"].check and topics["seal"].command
    assert topics["seal"].title == "Versions and digests"
    assert len(topics["limits"].points) == 3 and topics["limits"].paragraphs == ()
    assert "seal-word" not in [term.key for term in topics["words"].terms]
    ids = [*ORDER, help_text.CHECK, *(term.key for term in topics["words"].terms)]
    old = [name for name, _ in page.old_ids]
    assert len({*ids, *old}) == len(ids) + len(old), "every id of the page is there once"
    assert {to for _, to in page.old_ids} <= set(ids)


def test_a_topic_in_the_panel_is_the_section_of_the_page(journey):
    ctx = journey.product.context()
    for key, section in by_key(ctx).items():
        shown = module.topic(ctx, SAMIR, key)
        if key == "box":  # opened from the line about the box: it says what the box is here
            assert shown.lead == "No box connected. Runs are simulated."
            shown = replace(shown, lead=None)
        assert shown == section
    assert module.topic(ctx, INES, "seal").check == module.topic(ctx, INES, "check-seal").paragraphs


def test_a_word_is_opened_in_its_topic(journey):
    ctx = journey.product.context()
    for term in by_key(ctx)["words"].terms:
        shown = module.topic(ctx, INES, term.key)
        assert (shown.key, shown.open) == ("words", term.key)
    for unknown in ("", "nowhere", "../settings", "Seal"):
        assert module.topic(ctx, INES, unknown) is None
    assert journey.lab.get("/help/nowhere").status_code == 404


def test_every_help_link_of_the_pages_has_its_topic(journey, pages):
    """A page names a topic and maybe an entry: both exist."""
    from server.product import views

    j = journey.connect()
    for path in ("/", "/plans", "/connect", "/settings", f"{j.plan}/settings", "/how-it-works"):
        j.lab.get(path)
        j.auditor.get(path)
    ctx, found = j.product.context(), set()

    def look(value) -> None:
        if isinstance(value, views.HelpLink):
            found.add(value.topic)
            assert module.topic(ctx, INES, value.topic) is not None, value
            entry = getattr(value, "entry", "")
            assert not entry or module.topic(ctx, INES, entry) is not None, value
        elif isinstance(value, tuple | list):
            for one in value:
                look(one)
        elif hasattr(value, "__dataclass_fields__"):
            for name in value.__dataclass_fields__:
                look(getattr(value, name))

    for drawn in pages:
        look(drawn.page)
        look(drawn.shell)
    assert "signing" in found


@pytest.mark.parametrize("test_keys", [True, False])
@pytest.mark.parametrize("synthetic", [True, False])
def test_this_demo_says_only_what_is_true(test_keys, synthetic):
    said = " ".join(map(str, help_text.demo(test_keys, synthetic)))
    assert "This server has no box. Its runs are simulated." in said
    assert ("test keys" in said) == test_keys and ("synthetic" in said) == synthetic


def test_a_server_with_a_box_has_no_word_about_a_demo(journey):
    ctx = context_of(journey, run_mode="box")
    page = module.how(ctx, INES)
    assert "demo" not in [topic.key for topic in page.topics]
    assert module.topic(ctx, INES, "demo") is None
    # "Simulated" stays among the words: runs made before the box still carry it
    assert "simulated" in [term.key for term in page.topics[-1].terms]
    assert module.topic(ctx, INES, "box").lead == "Box connected. Not attested yet."


def test_with_real_keys_nothing_is_said_of_test_keys(journey):
    ctx = journey.product.context()
    assert "test-keys" in [term.key for term in by_key(ctx)["words"].terms]
    settings = replace(ctx.settings, trust_file=COMMITTED_TRUST)
    real = replace(ctx, settings=settings, trust=decode(COMMITTED_TRUST.read_bytes()))
    assert "test key" not in " ".join(texts(module.how(real, INES))).lower()


def test_who_is_who_only_when_the_server_was_told(journey):
    first = by_key(journey.product.context())["journey"].paragraphs
    assert str(first[0]).endswith(f"Here, {NAMES['lab']}.")
    assert str(first[1]).endswith(f"Here, {NAMES['auditor']}.")
    names = {"lab": "The lab", "auditor": "The auditor"}
    assert "Here," not in " ".join(by_key(context_of(journey, names=names))["journey"].paragraphs)
    hostile = {"lab": "<b>L</b>", "auditor": "A & B"}
    said = by_key(context_of(journey, names=hostile))["journey"].paragraphs
    assert "&lt;b&gt;L&lt;/b&gt;" in said[0] and "A &amp; B" in said[1]


def test_the_texts_are_short_and_claim_no_more_than_the_mechanism(journey):
    for topic in module.how(context_of(journey, synthetic_logs=True), INES).topics:
        for text in texts(topic):
            assert not wrong(text), text
        written = [
            *topic.paragraphs,
            *topic.points,
            *topic.check,
            *(term.text for term in topic.terms),
        ]
        for text in written:
            plain = re.sub(r"</?code>", "", str(text))
            assert "<" not in plain, plain  # only <code> is markup here
            for sentence in re.split(r"(?<=[.:]) ", plain):
                assert len(sentence.split()) <= 26, sentence


def test_a_topic_added_by_another_page_is_drawn_like_any_other(journey, monkeypatch):
    """One line in ``MORE`` is all it takes: the page lists it and the panel answers for it."""
    added = help_text._topic(
        "run-output",
        "Output of a run",
        "What a run released, as the box wrote it.",
        "A field is named in <code>plan.yaml</code>.",
        points=("One row a value.", "Sample values are marked once."),
    )
    monkeypatch.setattr(help_text, "MORE", (*help_text.MORE, added))
    ctx = journey.product.context()
    keys = [topic.key for topic in module.how(ctx, INES).topics]
    assert keys.index("limits") < keys.index("run-output") < keys.index("demo")
    shown = module.topic(ctx, SAMIR, "run-output")
    assert shown == added and shown.title == "Output of a run"
    assert [str(p) for p in shown.points] == ["One row a value.", "Sample values are marked once."]
    assert "<code>plan.yaml</code>" in shown.paragraphs[1]
    answer = journey.lab.get("/help/run-output")
    assert answer.status_code == 200 and "Output of a run" in answer.text
    assert "One row a value." in answer.text
    assert 'id="run-output"' in journey.lab.get("/how-it-works").text
