import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from slack_sdk.web.async_client import AsyncWebClient

from agent.agent import AgentResult
from listeners.commands import ack_command
from listeners.commands.brief import BRIEF_PROMPT, handle_brief
from listeners.install_url import connect_message

test_logger = logging.getLogger(__name__)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def run_agent():
    with patch(
        "listeners.commands.brief.run_agent",
        AsyncMock(return_value=AgentResult("Here's what needs attention", [], [])),
    ) as fake:
        yield fake


async def brief(user_token=None, user_id="U123"):
    respond = AsyncMock()
    await handle_brief(
        command={"user_id": user_id, "channel_id": "C123"},
        client=Mock(AsyncWebClient),
        context=Mock(user_token=user_token),
        respond=respond,
        logger=test_logger,
    )
    return respond


async def test_brief_command_is_acked():
    ack = AsyncMock()

    await ack_command(ack)

    ack.assert_awaited_once_with()


async def test_brief_refused_for_non_owner(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U456")

    respond = await brief(user_token="xoxp-1")

    run_agent.assert_not_called()
    respond.assert_awaited_once_with(text="`/brief` is only for <@U456>.")


async def test_brief_refused_without_an_owner(run_agent, monkeypatch):
    monkeypatch.delenv("OWNER_USER_ID", raising=False)

    respond = await brief(user_token="xoxp-1")

    run_agent.assert_not_called()
    respond.assert_awaited_once_with(text="`/brief` is only for this agent's owner.")


async def test_brief_asks_owner_to_connect(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U123")
    monkeypatch.setenv("SLACK_CLIENT_ID", "123.456")
    monkeypatch.setenv("SLACK_REDIRECT_URI", "https://example.com")

    respond = await brief()

    run_agent.assert_not_called()
    respond.assert_awaited_once()
    assert "/slack/install" in respond.call_args.kwargs["text"]


async def test_brief_runs_privately_for_connected_owner(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U123")

    respond = await brief(user_token="xoxp-1")

    run_agent.assert_awaited_once()
    text, deps = run_agent.call_args.args
    assert text == BRIEF_PROMPT
    assert deps.is_private_reply is True
    assert deps.user_token == "xoxp-1"
    assert deps.is_owner is True
    assert deps.is_brief is True
    assert deps.channel_id == "C123"
    assert deps.message_ts == ""
    assert respond.await_count == 2
    respond.assert_any_await("Putting your brief together…")
    respond.assert_awaited_with(text="Here's what needs attention")


async def test_brief_warns_when_the_run_fails(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U123")
    run_agent.side_effect = Exception("Agent error")

    respond = await brief(user_token="xoxp-1")

    assert respond.await_count == 2
    respond.assert_any_await("Putting your brief together…")
    respond.assert_awaited_with(text=":warning: Something went wrong! (Agent error)")


async def test_brief_points_to_readme_without_oauth(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U123")
    monkeypatch.delenv("SLACK_CLIENT_ID", raising=False)

    respond = await brief()

    run_agent.assert_not_called()
    assert respond.call_args.kwargs["text"] == connect_message()
    assert "README.md#slack-mcp-server" in respond.call_args.kwargs["text"]
