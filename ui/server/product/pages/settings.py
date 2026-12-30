"""Settings, and Sign in."""

from __future__ import annotations

import base64
import binascii
from urllib.parse import quote

from server.auth import load_accounts
from server.product import meaning, views, words
from server.product.config import test_keys
from server.product.models import Party, Person
from server.product.pages import context
from server.product.pages.context import Context


def settings(ctx: Context, person: Person, dialog: str = "") -> views.SettingsPage:
    tests = test_keys(ctx.settings, ctx.trust)
    keys = [views.HelpLink("Signing key", "signing")]
    if tests:
        keys.append(views.HelpLink("Test keys", "words", "test-keys"))
    plans: tuple[views.Obj, ...] = ()
    if person.party == "lab":
        found = sorted(context.all_plans(ctx, person)[0], key=lambda one: one.short.casefold())
        plans = tuple(context.settings_obj(plan) for plan in found)
    return views.SettingsPage(
        frame=context.frame(["Settings"]),
        orgs=(
            _org(ctx, person.party, person),
            _org(ctx, words.OTHER[person.party], None),
        ),
        members_note=words.ACCOUNTS,
        key_help=tuple(keys),
        party=person.party,
        member=person.name,
        trusted=str(ctx.trust.get(f"{person.party}_key", "")),
        test_keys=tests,
        forget=views.ConfirmDialog(
            id="forget",
            title="Forget this key?",
            text=words.FORGET,
            confirm=views.Action(
                "dialog", "Forget key", "?dialog=forget", look="danger", dialog="forget"
            ),
            open=dialog == "forget",
        ),
        plans=plans,
        username=person.username,
    )


def _root(ctx: Context, party: Party) -> str | None:
    """The first 8 characters of the root's public key in hexadecimal."""
    try:
        return base64.b64decode(ctx.trust[f"{party}_key"], validate=True)[:4].hex()
    except (KeyError, TypeError, ValueError, binascii.Error):
        return None


def _org(ctx: Context, party: Party, reader: Person | None) -> views.SettingsOrg:
    """``reader``: for the reader's own organisation. A member who signed in with single sign-on
    has no account here, so the reader is added when missing. The root key to compare is that of
    the other organisation: one's own is known from elsewhere."""
    try:
        accounts = list(load_accounts(ctx.settings.accounts_file).values())
    except (OSError, ValueError, TypeError, KeyError):
        accounts = []
    members = [a.display_name or a.username for a in accounts if a.party == party]
    if reader is not None and reader.name not in members:
        members.append(reader.name)
    root = _root(ctx, party) if reader is None else None
    return views.SettingsOrg(
        org=context.org(ctx, party),
        yours=reader is not None,
        members=tuple(context.shown(name) for name in members),
        initials=tuple(context.initials(name) for name in members),
        root=root,
        root_note=(
            words.root_note(meaning.within(ctx.config.names[party])) if root is not None else None
        ),
        root_help=views.HelpLink("Root key", "signing") if root is not None else None,
    )


def login(
    ctx: Context, *, next: str, local: bool, err: str | None, username: str = ""
) -> views.LoginPage:
    """``local``: the password form where single sign-on is the usual way in."""
    settings, demo = ctx.settings, ctx.config.run_mode == "demo"
    provider = settings.oidc_provider_name if settings.oidc_enabled else None
    there = f"?next={quote(next, safe='/')}"
    swap = None
    if provider is not None:
        swap = (
            views.Link(f"Sign in with {provider}", f"/login{there}")
            if local
            else views.Link("Sign in with a password", f"/login/local{there}")
        )
    return views.LoginPage(
        frame=context.frame(["Sign in"]),
        next=next,
        error=err,
        username=username,
        password_form=local or provider is None,
        provider=provider,
        start_href=f"/login/start{there}",
        swap=swap,
        demo=(
            words.demo_login(test_keys(settings, ctx.trust), ctx.config.synthetic_logs)
            if demo
            else None
        ),
    )
