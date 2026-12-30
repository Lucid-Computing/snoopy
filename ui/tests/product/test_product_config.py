"""The product's own settings: defaults, limits, and what stops the start."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from server.config import UI_ROOT, LogSource
from server.product import config as product_config
from server.product import load_config

SECRET = "a-secret-of-the-tests"


def test_the_defaults_are_a_demo_that_polls_each_minute_and_allows_no_file_address(settings):
    made = load_config({}, settings)
    assert made.data_dir == UI_ROOT / "product-data"
    assert (made.run_mode, made.poll_seconds, made.repo_max_mb) == ("demo", 60, 50)
    assert (made.file_roots, made.hosts, made.private_hosts) == ((), (), ())
    assert (made.token, made.webhook_secret, made.synthetic_logs) == (None, None, False)
    assert (made.token_host, made.token_user) == ("github.com", "x-access-token")
    assert made.now().tzinfo is not None


def test_reading_the_configuration_makes_no_folder(settings, tmp_path):
    made = load_config({"AIAB_PRODUCT_DIR": str(tmp_path / "state")}, settings)
    assert made.data_dir == (tmp_path / "state").resolve()
    assert not made.data_dir.exists()


def test_every_variable_reaches_its_field(settings, tmp_path):
    made = load_config(
        {
            "AIAB_LAB_NAME": " A lab ",
            "AIAB_AUDITOR_NAME": "An auditor",
            "AIAB_LOGS_SYNTHETIC": "1",
            "AIAB_GIT_POLL_SECONDS": "300",
            "AIAB_GIT_FILE_ROOTS": f"{tmp_path}/one:{tmp_path}/two/../three:",
            "AIAB_GIT_TOKEN": "token-of-the-tests",
            "AIAB_GIT_TOKEN_HOST": "Git.Example.org",
            "AIAB_GIT_TOKEN_USER": "oauth2",
            "AIAB_GIT_HOSTS": "git.example.org, Other.example.org",
            "AIAB_GIT_PRIVATE_HOSTS": "git.example.org",
            "AIAB_WEBHOOK_SECRET": SECRET,
        },
        settings,
    )
    assert made.names == {"lab": "A lab", "auditor": "An auditor"}
    assert made.synthetic_logs and made.poll_seconds == 300
    assert made.file_roots == ((tmp_path / "one").resolve(), (tmp_path / "three").resolve())
    assert (made.token_host, made.token_user) == ("git.example.org", "oauth2")
    assert made.hosts == ("git.example.org", "other.example.org")
    assert made.private_hosts == ("git.example.org",)
    assert "token-of-the-tests" not in repr(made) and SECRET not in repr(made)
    assert made.token == "token-of-the-tests" and made.webhook_secret == SECRET


@pytest.mark.parametrize("given, used", [("0", 0), ("1", 15), ("14", 15), ("15", 15), ("90", 90)])
def test_polling_is_off_at_zero_and_never_faster_than_every_15_seconds(settings, given, used):
    assert load_config({"AIAB_GIT_POLL_SECONDS": given}, settings).poll_seconds == used


def test_a_simulated_run_ends_at_once_unless_told_to_show_its_stages(settings):
    assert load_config({}, settings).stage_seconds == 0
    for given, used in (("", 0), ("0", 0), ("4", 4), (" 1.5 ", 1.5), ("60", 60)):
        assert load_config({"AIAB_DEMO_STAGE_SECONDS": given}, settings).stage_seconds == used


@pytest.mark.parametrize("given", ["-1", "-0.5", "60.1", "3600", "inf", "nan", "slow", "4s"])
def test_a_time_a_stage_cannot_have_is_refused_with_its_limits(settings, given):
    with pytest.raises(ValueError) as stopped:
        load_config({"AIAB_DEMO_STAGE_SECONDS": given}, settings)
    assert str(stopped.value) == (
        f"AIAB_DEMO_STAGE_SECONDS is {given!r}: write a number of seconds from 0 to 60"
    )


@pytest.mark.parametrize(
    "env, names",
    [
        ({"AIAB_RUN_MODE": "live"}, "AIAB_RUN_MODE"),
        ({"AIAB_GIT_POLL_SECONDS": "-1"}, "AIAB_GIT_POLL_SECONDS"),
        ({"AIAB_GIT_POLL_SECONDS": "often"}, "AIAB_GIT_POLL_SECONDS"),
        ({"AIAB_WEBHOOK_SECRET": "short-secret-15"}, "AIAB_WEBHOOK_SECRET"),
        ({"AIAB_RUN_MODE": "box"}, "AIAB_LAB_NAME"),
        ({"AIAB_RUN_MODE": "box", "AIAB_LAB_NAME": "A lab"}, "AIAB_AUDITOR_NAME"),
    ],
)
def test_a_setting_that_cannot_be_used_stops_the_start_and_is_named(settings, env, names):
    with pytest.raises(ValueError, match=names) as stopped:
        load_config(env, settings)
    assert "short-secret-15" not in str(stopped.value)


def test_box_mode_starts_with_both_names(settings):
    env = {"AIAB_RUN_MODE": "box", "AIAB_LAB_NAME": "A lab", "AIAB_AUDITOR_NAME": "An auditor"}
    assert load_config(env, settings).run_mode == "box"


def test_logs_that_the_server_downloads_are_never_declared_synthetic(settings):
    source = LogSource(
        id="prod",
        label="Prod Agent Logs",
        url="https://logs.example.org",
        header="x-log-key",
        key="a-reader-key",
        key_env="AIAB_LOG_KEY",
        folder="prod",
    )
    fetching = replace(settings, log_sources=(source,))
    with pytest.raises(ValueError, match="prod") as stopped:
        load_config({"AIAB_LOGS_SYNTHETIC": "1"}, fetching)
    assert "a-reader-key" not in str(stopped.value)
    assert not load_config({}, fetching).synthetic_logs


def test_the_invented_names_stand_only_beside_test_keys(settings):
    invented = {"lab": "Northwind Labs", "auditor": "Halden Assurance"}
    plain = {"lab": "The lab", "auditor": "The auditor"}
    assert load_config({}, settings).names == invented
    real = replace(settings, trust_file=product_config.COMMITTED_TRUST)
    assert load_config({}, real).names == plain
    assert load_config({}, replace(settings, trust_follows_production=True)).names == plain
    assert load_config({}, replace(settings, trust_file=Path("/nowhere/trust.json"))).names == plain
    given = load_config({"AIAB_LAB_NAME": "A lab"}, real).names
    assert given == {"lab": "A lab", "auditor": "The auditor"}


def test_test_keys_are_told_by_the_roots_at_each_call(settings, keys):
    assert product_config.test_keys(settings)
    assert product_config.test_keys(settings, keys.trust)
    committed = json.loads(product_config.COMMITTED_TRUST.read_text())
    assert not product_config.test_keys(settings, committed)
    assert product_config.test_keys(settings, committed | {"lab_key": keys.trust["lab_key"]})
    # Another logger alone does not make the parties' keys test keys.
    other_logger = committed | {"logger_key": keys.trust["logger_key"]}
    assert not product_config.test_keys(settings, other_logger)
    keys.trust_file.write_text(json.dumps(committed))
    assert not product_config.test_keys(settings)
