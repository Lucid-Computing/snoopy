"""The sentences of words.py, words_home.py and help_text.py: one for every code a connection
can end with, and none that claims more than the server knows."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from conftest import COMMITTED_TRUST, INES, SAMIR
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_product_contract import texts
from wording import NAMES, PRODUCT, codes, literals, wrong

from server import product
from server.product import words
from server.product.config import load_config
from server.product.models import Person

# ---------------------------------------------------------------- a sentence for every code


CONNECTING = (  # the codes of a connection that ended, from gitrepo.py and sync.py
    "bad_address scheme token_in_address host_not_allowed file_not_allowed not_bare bad_branch"
    " bad_folder unreachable refused no_branch moved too_large timeout git_missing failed no_plan"
    " build box taken restarted busy error internal_error"
).split()


def test_every_repository_that_is_not_connected_has_its_sentence():
    info = {"host": "git.example.org", "branch": "main", "folder": "/", "plan_id": "x"}
    raised = codes("gitrepo sync", "GitError") | codes("sync") | set(CONNECTING)
    for code in raised:
        said = words.not_connected(code, info)
        assert said.text.endswith(" Nothing was connected.")
        assert "stopped with the code" not in said.text, code
    assert words.not_connected("no_branch", info | {"found": "master, dev"}).text == (
        "Branch main does not exist. Found: master, dev. Nothing was connected."
    )
    assert words.not_connected("taken", info).text == (
        "A plan with the id x is already connected. Nothing was connected."
    )


# ---------------------------------------------------------------- the words themselves


def test_the_words_of_the_interface():
    ours = {"words_version.py", "words_run.py", "meaning.py"}  # they have files of their own
    for path in sorted(PRODUCT.rglob("*.py")):
        if path.name not in ours:
            for text in literals(str(path.relative_to(PRODUCT))):
                assert not wrong(text), (path.name, text)


# ---------------------------------------------------------------- what this server is


def every_page(client, pages) -> str:
    del pages[:]
    for path in ("/", "/settings", "/data", "/how-it-works", "/plans", "/plan-runs", "/activity"):
        assert client.get(path).status_code == 200
    shown = [t for d in pages for t in (*texts(d.page), *texts(d.shell), *texts(d.message))]
    return " ".join(shown)


def server(settings, env, tmp_path, person: Person = INES) -> TestClient:
    """The product as a server starts it: its configuration read from the environment."""
    config = load_config({"AIAB_PRODUCT_DIR": str(tmp_path / "state"), **env}, settings)
    user = {"party": person.party, "username": person.username, "display_name": person.name}
    app = FastAPI()
    made = product.create(lambda: settings, lambda request: user, config)
    made.install(app)
    made.store.open()
    return TestClient(app)


def test_logs_that_nobody_called_synthetic(logs, tmp_path, pages):
    text = every_page(server(logs, {}, tmp_path), pages)
    assert "synthetic" not in text.lower()
    assert "test keys" in text
    assert "Northwind Labs" in text


def test_a_demo_with_production_s_trust_file(logs, tmp_path, pages):
    """Its signatures are real ones: no invented name, and no word about test keys."""
    settings = replace(logs, trust_file=COMMITTED_TRUST)
    text = every_page(server(settings, {"AIAB_LOGS_SYNTHETIC": "1"}, tmp_path), pages)
    assert "test key" not in text.lower()
    for invented in NAMES.values():
        assert invented not in text
    assert "The lab" in text and "The auditor" in text
    assert "simulated" in text.lower()


def test_a_demo_says_what_it_is(logs, tmp_path, pages):
    text = every_page(server(logs, {"AIAB_LOGS_SYNTHETIC": "1"}, tmp_path, SAMIR), pages)
    assert "Its keys are test keys. Its data is synthetic." in text
    assert "No box connected. Runs are simulated." in text
    assert words.demo_login(True, True) == (
        "This server is a demo: test keys, synthetic data, simulated runs."
    )
    assert words.demo_login(False, False) == "This server is a demo: simulated runs."


def test_the_trust_file_of_the_tests_is_not_the_committed_one(keys):
    """Else the two tests above would pass for nothing."""
    committed = json.loads(Path(COMMITTED_TRUST).read_text(encoding="utf-8"))
    assert committed["lab_key"] != keys.trust["lab_key"]
