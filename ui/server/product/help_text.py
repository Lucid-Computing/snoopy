"""How it works, whole: the documentation of the product as help topics, in the order of the
page. The page shows them all, the side panel one at a time, from the same text.

A page explains nothing itself: it carries a small information icon that opens a topic. To add
one, put a line in ``MORE``::

    _topic("run-output", "Output of a run", "A short paragraph.", points=("A list item.",))

and link it from a template with ``{{ ui.info(views.HelpLink("Output of a run", "run-output")) }}``
or ``{% from "_topic.html" import info with context %}{{ info("run-output", "Output of a run") }}``.
The key is the address: ``/help/<key>`` in the panel, ``/how-it-works#<key>`` on the page."""

from __future__ import annotations

from collections.abc import Sequence

from markupsafe import Markup

from server.product.meaning import within
from server.product.views import HelpTopic, RunStageText, Term
from server.product.words import DIGEST_COMMAND, Names

LEAD = "Private data goes into a sealed box. Only a small, agreed answer comes out."
CAPTIONS = (
    "Data goes in, encrypted.",
    "The box runs the agreed plan.",
    "Only the agreed values come out.",
)
OLD_IDS = (("the-box", "box"), ("plan-digest", "check-seal"))  # anchors of the first round
CHECK = "check-seal"


def _said(*texts: str) -> tuple[Markup, ...]:
    """Texts written here, so <code> in them is ours."""
    return tuple(Markup(text) for text in texts)


def _term(key: str, word: str, text: str) -> Term:
    return Term(key, word, Markup(text))


def _topic(key: str, title: str, *paragraphs: str, points: Sequence[str] = ()) -> HelpTopic:
    """A topic of plain text: a title, a few short paragraphs, an optional list. Only <code>
    is markup in them."""
    return HelpTopic(key, title, None, _said(*paragraphs), points=_said(*points))


def _role(text: str, name: str) -> Markup:
    """Who has this role, when the server was given a name for it."""
    if within(name) != name:  # "The lab" stands in for a name
        return Markup(text)
    return Markup("{} Here, {}.").format(Markup(text), name)


STEPS = (
    _term("connect", "Connect.", "The lab connects a repository. Snoopy only reads it."),
    _term("propose", "Propose.", "Each change to the plan is a new version."),
    _term("review", "Review.", "The auditor reads the version and comments on it."),
    _term("sign", "Sign.", "Both organisations sign. The version is then agreed."),
    _term("run", "Run.", "The agreed version runs over one month of data. Both read the result."),
)
CHECK_TEXT = _said(
    "The plan digest is the box's fingerprint of <code>plan.json</code>.",
    "It is not what <code>shasum</code> prints. The box hashes the file's name and length with"
    " its bytes.",
    "Download <code>plan.json</code> from the version. Then run this in <code>static/</code> of a"
    " Snoopy checkout:",
)
TERMS = (
    _term(
        "plan-digest-word",
        "Plan digest",
        "The box's fingerprint of <code>plan.json</code>. Same digest, same plan. It is not the"
        " output of <code>shasum</code>.",
    ),
    _term("agreed", "Agreed", "Signed by both organisations."),
    _term(
        "bits",
        "At most N bits per run",
        "The most one run can reveal. A boolean is 1 bit, an integer 33, a number 64.",
    ),
    _term(
        "built",
        "Built",
        "Snoopy writes <code>plan.json</code> from <code>plan.yaml</code> and its files. The same"
        " files give the same bytes.",
    ),
    _term(
        "cut-off",
        "Confidence cut-off",
        "The model gives each session a label and a confidence from 0 to 1. Below the cut-off, the"
        " session is unsure.",
    ),
    _term(
        "unsure",
        "Unsure",
        "A session below the cut-off. It gets no label. The code calls it abstain.",
    ),
    _term(
        "attested",
        "Attested",
        "The box's hardware reported the software it runs, and that matched the expected release.",
    ),
    _term(
        "encrypted",
        "Encrypted for the box",
        "Sealed with a key the attested box holds, before anything is sent.",
    ),
    _term(
        "fingerprint",
        "Fingerprint of the records",
        "A digest of the records the box received. The box's report names it.",
    ),
    _term("simulated", "Simulated", "Done without a box. Nothing is encrypted, sent or measured."),
)
TEST_KEYS = _term("test-keys", "Test keys", "Made by this server. A real box refuses them.")


def demo(test_keys: bool, synthetic: bool) -> tuple[Markup, ...]:
    """Only the sentences that are true on this server, which has no box."""
    keys = [
        *(["Its keys are test keys."] if test_keys else []),
        *(["Its data is synthetic."] if synthetic else []),
    ]
    return _said(
        "This server has no box. Its runs are simulated.",
        "The signature check and the counts are real. The values are sample values.",
        *([" ".join(keys)] if keys else []),
    )


# Topics moved out of the pages of a plan and of a run. Each is reached from an information
# icon beside the title of the thing it explains. Add yours here, one ``_topic(...)`` a line.
MORE: tuple[HelpTopic, ...] = (
    _topic(
        "plan-tab",
        "Reading a plan",
        "The Plan tab shows the plan at one version. The selector in the header changes the"
        " version. The agreed one is shown first.",
        "Snoopy reads the plan's code and does not run it. The box runs a Python step in a"
        " sandbox with no network and no files.",
        points=(
            "Data in: the source a run reads, and what the plan fixes of it.",
            "Steps: what the box does, in order. A Python step shows its code. Any other step"
            " shows its lines of <code>plan.yaml</code>.",
            "Values out: the only values that leave the box, each with its type and its size in"
            " bits.",
            "Files: the plan's files as the lab committed them, and <code>plan.json</code>, the"
            " file a signature covers.",
        ),
    ),
    _topic(
        "review",
        "Reading a review",
        "A review is about one version. Changes lists what the version changes against an"
        " earlier one, then shows the changed files.",
        "A first version has nothing to compare with: its files are shown as added.",
        points=(
            "The list is Snoopy's reading of <code>plan.json</code>. It says what the plan can"
            " release, not whether it measures the right thing.",
            "Snoopy does not summarise Python. Read the changed lines.",
            "A line number opens a comment on that line. The auditor's comments stay pending"
            " until the review is finished.",
            "A signature covers <code>plan.json</code> only: not the data, and not the box"
            " release that runs the plan.",
        ),
    ),
    _topic(
        "run-output",
        "Output of a run",
        "A run releases the values the plan names in its last step, and nothing else.",
        "A value is printed exactly as it was released, never rounded. A boolean reads Yes or No."
        " What a value means is written in the plan, by the lab.",
        points=(
            "Simulated run: the values are sample values. The plan did not run and nothing was"
            " measured.",
            "Real run: the box signed a report with these values and this server verified the"
            " signature. That shows which plan, which software and which records gave them. It"
            " does not show that the values are right.",
            "A real result depends on the box's maker and its host. Snoopy cannot show that the"
            " hardware can be relied on.",
        ),
    ),
)


def topics(
    names: Names,
    stages: Sequence[RunStageText],
    *,
    simulated: bool,
    test_keys: bool,
    synthetic: bool,
) -> tuple[HelpTopic, ...]:
    """In the order of the page: the fixed topics, then ``MORE``, then "demo" (only on a server
    without a box) and the words."""
    made = [
        HelpTopic(
            "journey",
            "In five steps",
            None,
            (
                _role("Lab: the organisation whose data is audited.", names["lab"]),
                _role(
                    "Auditor: the organisation that reviews the plan and reads the result.",
                    names["auditor"],
                ),
            ),
            steps=STEPS,
        ),
        HelpTopic(
            "plan",
            "The plan",
            None,
            _said(
                "A plan is a small folder in the lab's repository: <code>plan.yaml</code> and its"
                " Python files.",
                "Nobody edits a plan in Snoopy. The lab pushes to change it.",
            ),
        ),
        HelpTopic(
            "seal",
            "Versions and digests",
            None,
            _said(
                "Snoopy builds the plan into one file, <code>plan.json</code>. Each change to it"
                " is a new version.",
                "A version is named by its number and the start of its plan digest:"
                " <code>v2 f795ebca</code>. Same digest, same plan.",
                "A digest says which bytes. It does not say they are good.",
            ),
            check=CHECK_TEXT,
            command=DIGEST_COMMAND,
        ),
        HelpTopic(
            "signing",
            "Review and signing",
            None,
            _said(
                "The auditor reviews a version: comment, request changes, or approve and sign.",
                "The lab signs too. A version signed by both is agreed.",
                "A signature cannot be withdrawn. A newer agreed version replaces it.",
            ),
        ),
        HelpTopic(
            "box",
            "The box",
            None,
            _said(
                "The box is a confidential VM. Its host cannot read its memory.",
                "Before any data is sent, Snoopy checks which software the box runs. That is"
                ' "attested".',
                "The data is encrypted for the box. Only the values the plan names come out.",
            ),
            captions=CAPTIONS,
        ),
        HelpTopic(
            "run",
            "A run and its result",
            None,
            _said(
                "A run reads one period of one data source, in five stages.",
                "Its page shows the released values and the state of each stage.",
            ),
            stages=tuple(stages),
        ),
        HelpTopic(
            "data",
            "Data and periods",
            None,
            _said(
                "Data is the usage logs a plan runs over. Snoopy shows counts only.",
                "A period is one calendar month, in UTC.",
                "The data source and the period are chosen when a run starts.",
            ),
        ),
        _topic(
            "limits",
            "What a result does not show",
            points=(
                "Whether the lab's logger recorded every session.",
                "Whether each label the model gave is right.",
                "Anything about one person or one session.",
            ),
        ),
        *MORE,
    ]
    if simulated:
        made.append(HelpTopic("demo", "This demo", None, demo(test_keys, synthetic)))
    terms = (*TERMS, TEST_KEYS) if test_keys else TERMS
    made.append(HelpTopic("words", "Words", None, (), terms=terms))
    return tuple(made)


CHECK_SEAL = HelpTopic(CHECK, "Check a digest yourself", None, CHECK_TEXT, command=DIGEST_COMMAND)
