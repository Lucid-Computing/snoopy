"""The product's own settings, read once after ``load_settings()`` has loaded ``ui/.env``.
A setting that cannot mean what was written stops the start with a ValueError. No message
prints a secret."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from aiab.audit.protocol import AuditError, decode

from server.config import STATIC_DIR, UI_ROOT, Settings

COMMITTED_TRUST = STATIC_DIR / "aiab" / "baked" / "trust.json"
MIN_WEBHOOK_SECRET = 16  # characters
MIN_POLL_SECONDS = 15
MAX_STAGE_SECONDS = 60
DEMO_NAMES = {"lab": "Northwind Labs", "auditor": "Halden Assurance"}  # invented
PLAIN_NAMES = {"lab": "The lab", "auditor": "The auditor"}


@dataclass(frozen=True)
class Config:
    data_dir: Path
    run_mode: Literal["demo", "box"]
    names: dict[str, str]  # {"lab": ..., "auditor": ...}
    synthetic_logs: bool  # AIAB_LOGS_SYNTHETIC
    poll_seconds: int
    file_roots: tuple[Path, ...]  # resolved
    token: str | None = field(default=None, repr=False)
    token_host: str = "github.com"
    token_user: str = "x-access-token"
    hosts: tuple[str, ...] = ()
    private_hosts: tuple[str, ...] = ()
    webhook_secret: str | None = field(default=None, repr=False)
    repo_max_mb: int = 50
    stage_seconds: float = 0  # how long a simulated run shows each of its five stages
    now: Callable[[], datetime] = lambda: datetime.now(UTC)  # tests pass a fixed clock
    sleep: Callable[[float], None] = time.sleep  # tests pass one that does not wait


def test_keys(settings: Settings, trust: Mapping[str, Any] | None = None) -> bool:
    """Whether signatures here are made with test keys: the trust file in use names another
    lab or auditor root than the committed one, which is built into the box. Worked out at
    each use, since the file can change while the server runs. ``trust`` is the content in
    use when the caller has it. A server that follows production's trust file has real keys,
    also when its own copy of the repository is behind.

    False says "not known to be test keys": also when a trust file cannot be read, so that
    no page calls a key a test key without having compared it."""
    if settings.trust_follows_production:
        return False
    try:
        used = trust if trust is not None else decode(settings.trust_file.read_bytes())
        committed = decode(COMMITTED_TRUST.read_bytes())
        return any(used[key] != committed[key] for key in ("lab_key", "auditor_key"))
    except (OSError, AuditError, ValueError, KeyError, TypeError):
        return False


test_keys.__test__ = False  # a question about keys, not a pytest test


def _list(value: str) -> tuple[str, ...]:
    return tuple(part.strip().lower() for part in value.split(",") if part.strip())


def _run_mode(value: str) -> Literal["demo", "box"]:
    if value == "demo" or value == "box":
        return value
    raise ValueError(f"AIAB_RUN_MODE is {value!r}: write demo or box")


def _poll_seconds(value: str) -> int:
    try:
        seconds = int(value)
    except ValueError:
        seconds = -1
    if seconds < 0:
        raise ValueError(
            f"AIAB_GIT_POLL_SECONDS is {value!r}: write a number of seconds, 0 or more"
        )
    return max(seconds, MIN_POLL_SECONDS) if seconds else 0


def _stage_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError:
        seconds = -1
    if not 0 <= seconds <= MAX_STAGE_SECONDS:  # also "nan"
        raise ValueError(
            f"AIAB_DEMO_STAGE_SECONDS is {value!r}: write a number of seconds from 0 to"
            f" {MAX_STAGE_SECONDS}"
        )
    return seconds


def load_config(env: Mapping[str, str], settings: Settings) -> Config:
    """Lists of hosts are separated by commas, folders by ``:``. The invented names stand in
    only with test keys: next to a signature a real box accepts there is no invented name."""

    def read(name: str) -> str:
        return env.get(name, "").strip()

    run_mode = _run_mode(read("AIAB_RUN_MODE") or "demo")
    given = {"lab": read("AIAB_LAB_NAME"), "auditor": read("AIAB_AUDITOR_NAME")}
    if run_mode == "box" and not all(given.values()):
        raise ValueError("AIAB_RUN_MODE=box needs AIAB_LAB_NAME and AIAB_AUDITOR_NAME")
    stand_in = DEMO_NAMES if test_keys(settings) else PLAIN_NAMES

    synthetic = read("AIAB_LOGS_SYNTHETIC").lower() in {"1", "true", "yes"}
    fetching = [source.id for source in settings.log_sources if source.fetches]
    if synthetic and fetching:
        raise ValueError(
            f"AIAB_LOGS_SYNTHETIC is set, but this server downloads the logs of"
            f" {', '.join(fetching)}: those are real"
        )
    secret = read("AIAB_WEBHOOK_SECRET") or None
    if secret and len(secret) < MIN_WEBHOOK_SECRET:
        raise ValueError(f"AIAB_WEBHOOK_SECRET needs at least {MIN_WEBHOOK_SECRET} characters")

    return Config(
        data_dir=Path(read("AIAB_PRODUCT_DIR") or UI_ROOT / "product-data").resolve(),
        run_mode=run_mode,
        names={party: given[party] or stand_in[party] for party in ("lab", "auditor")},
        synthetic_logs=synthetic,
        poll_seconds=_poll_seconds(read("AIAB_GIT_POLL_SECONDS") or "60"),
        file_roots=tuple(
            Path(root.strip()).resolve()
            for root in read("AIAB_GIT_FILE_ROOTS").split(":")
            if root.strip()
        ),
        token=read("AIAB_GIT_TOKEN") or None,
        token_host=read("AIAB_GIT_TOKEN_HOST").lower() or "github.com",
        token_user=read("AIAB_GIT_TOKEN_USER") or "x-access-token",
        hosts=_list(read("AIAB_GIT_HOSTS")),
        private_hosts=_list(read("AIAB_GIT_PRIVATE_HOSTS")),
        webhook_secret=secret,
        stage_seconds=_stage_seconds(read("AIAB_DEMO_STAGE_SECONDS") or "0"),
    )
