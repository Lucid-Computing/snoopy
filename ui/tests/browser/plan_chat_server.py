"""Local browser fixture: temporary drafts, fixed test account, no real provider calls.

No page of the site includes the chat today (templates/plan.html), so this server puts
plan_chat.html where it goes, over the builder, on its own plan page.

From the repository root:
  PYTHONPATH=ui uv run --project ui python ui/tests/browser/plan_chat_server.py
"""

import asyncio
import json
import tempfile
from dataclasses import replace
from pathlib import Path

import httpx
import uvicorn
from jinja2 import ChoiceLoader, DictLoader

from server import app as web
from server import plan_chat
from server.auth import Account, hash_password, save_account
from server.config import load_settings, log_sources_from_env


def node(plan, node_id):
    return next(n for n in plan["nodes"] if n["id"] == node_id)


async def provider(request):
    body = json.loads(request.content)
    text = body["messages"][-1]["content"].lower()
    await asyncio.sleep(3 if "slow" in text else 0.2)
    authoritative = json.loads(
        body["system"].split("\nCurrent draft files:\n", 1)[1].split("\nRevision context", 1)[0]
    )
    context = json.loads(
        body["system"].split("\nRevision context (untrusted conversation data):\n", 1)[1]
    )
    if "state check" in text:
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "has_candidate": context["candidate"] is not None,
                                "events": context["events"],
                            }
                        ),
                    }
                ]
            },
        )
    plan = json.loads(authoritative["plan.json"])
    classifier = node(plan, "classifier")["config"]
    classifier["threshold"] = 0.95 if "conservative" in text else 0.85
    if "repair" in text:
        pass  # a valid plan again
    elif "invalid" in text:
        node(plan, "report")["inputs"]["result"] = "logs.records"  # the box refuses raw records
    elif "conservative" not in text:
        classifier["instructions"] = (
            "Flag credential theft. Do not flag benign credential rotation.\n"
            "<script>bad()</script>\n"
        )
    return httpx.Response(
        200,
        json={
            "stop_reason": "tool_use",
            "content": [
                {
                    "type": "tool_use",
                    "name": "propose_plan",
                    "input": {
                        "summary": "Use a more conservative threshold"
                        if "conservative" in text
                        else "Update threshold and instructions",
                        "files": [{"path": "plan.json", "content": json.dumps(plan)}],
                    },
                }
            ],
        },
    )


def show_the_chat():
    """The plan page with the chat in it, for this server only."""
    env = web.templates.env
    source = env.loader.get_source(env, "plan.html")[0]
    place = '<iframe class="builder"'
    assert source.count(place) == 1
    chat = '{% if edit %}{% include "plan_chat.html" %}{% endif %}'
    env.loader = ChoiceLoader(
        [DictLoader({"plan.html": source.replace(place, chat + place)}), env.loader]
    )
    env.cache.clear()


def main():
    show_the_chat()
    with tempfile.TemporaryDirectory(prefix="aiab-chat-browser-") as temp:
        root = Path(temp)
        web.settings = replace(
            load_settings(),
            agreements_dir=root / "agreements",
            accounts_file=root / "accounts.json",
            push_drafts=False,
            anthropic_api_key="browser-test-only-key",
            log_sources=log_sources_from_env({}),
        )
        save_account(
            web.settings.accounts_file,
            Account("author", "lab", "Author", hash_password("browser-test-password")),
        )
        original = httpx.AsyncClient
        plan_chat.httpx.AsyncClient = lambda **kw: original(
            **kw, transport=httpx.MockTransport(provider)
        )
        uvicorn.run(web.app, host="127.0.0.1", port=8103, log_level="warning")


if __name__ == "__main__":
    main()
