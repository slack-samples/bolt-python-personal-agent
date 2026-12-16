import logging
from unittest.mock import AsyncMock, Mock, call, patch

import ai
import pytest
from slack_bolt.context.async_context import AsyncBoltContext
from slack_sdk.web.async_client import AsyncWebClient

from agent.agent import AgentResult
from listeners.events.app_mentioned import GREETING, handle_app_mentioned
from thread_context import conversation_store

test_logger = logging.getLogger(__name__)

pytestmark = pytest.mark.asyncio


def make_say_stream():
    return AsyncMock(return_value=Mock(append=AsyncMock(), stop=AsyncMock()))


def mention_context(user_id="U123", user_token=None):
    context = Mock(AsyncBoltContext)
    context.channel_id = "C123"
    context.user_id = user_id
    context.user_token = user_token
    context.bot_user_id = "B123"
    return context


@pytest.fixture
def run_agent():
    with patch(
        "listeners.events.app_mentioned.run_agent",
        AsyncMock(return_value=AgentResult("Here's the runbook.", [], [])),
    ) as fake:
        yield fake


async def mention(context, event, client=None, say=None, say_stream=None):
    await handle_app_mentioned(
        client=client or Mock(AsyncWebClient),
        context=context,
        event=event,
        logger=test_logger,
        say=say or AsyncMock(),
        say_stream=say_stream or make_say_stream(),
    )


async def test_mention_runs_the_agent_without_a_user_token(run_agent):
    say_stream = make_say_stream()

    await mention(
        mention_context(),
        {"text": "<@B123> is there a runbook for deploys?", "ts": "1700000000.000100"},
        say_stream=say_stream,
    )

    agent_input, deps = run_agent.call_args.args
    assert agent_input == "is there a runbook for deploys?"
    assert run_agent.call_args.kwargs["message_history"] is None
    assert deps.user_token is None
    assert deps.is_private_reply is False
    assert deps.thread_ts == "1700000000.000100"
    streamer = say_stream.return_value
    streamer.append.assert_awaited_once_with(markdown_text="Here's the runbook.")
    assert streamer.stop.call_args.kwargs["blocks"]


async def test_owner_mention_in_channel_uses_no_token(run_agent, monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U123")

    await mention(
        mention_context(user_token="xoxp-123"),
        {"text": "<@B123> summarize", "ts": "1700000000.000100"},
    )

    _, deps = run_agent.call_args.args
    assert deps.is_owner is True
    assert deps.user_token is None
    assert deps.is_private_reply is False


async def test_mention_resumes_only_the_requesters_history(run_agent):
    owner_history = [ai.user_message("owner secret"), ai.assistant_message("ok")]
    await conversation_store.set_history("C123", "t1", "U0WNER", owner_history)
    guest_messages = [ai.user_message("any update?"), ai.assistant_message("Not yet.")]
    run_agent.return_value = AgentResult("Not yet.", guest_messages, [])
    event = {"text": "<@B123> any update?", "thread_ts": "t1", "ts": "t2"}

    await mention(mention_context("U0GUEST"), event)

    assert run_agent.call_args.kwargs["message_history"] is None
    assert (
        await conversation_store.get_history("C123", "t1", "U0GUEST") == guest_messages
    )
    assert await conversation_store.get_history("C123", "t1", "U0WNER") == owner_history

    await mention(
        mention_context("U0GUEST"), {**event, "text": "<@B123> and now?", "ts": "t3"}
    )

    assert run_agent.call_args.kwargs["message_history"] == guest_messages
    assert run_agent.call_args.args[0] == "and now?"


async def test_mention_engages_the_thread(run_agent):
    await mention(mention_context(), {"text": "<@B123> hi", "ts": "t1"})

    assert await conversation_store.has_any_conversation("C123", "t1") is True


async def test_mention_from_a_bot_is_ignored(run_agent):
    say = AsyncMock()
    say_stream = make_say_stream()

    await mention(
        Mock(AsyncBoltContext),
        {
            "bot_id": "B456",
            "text": "<@B123> can you check this?",
            "ts": "1700000000.000100",
        },
        say=say,
        say_stream=say_stream,
    )

    run_agent.assert_not_called()
    say.assert_not_called()
    say_stream.assert_not_called()


async def test_empty_mention_gets_a_greeting(run_agent):
    say = AsyncMock()

    await mention(mention_context(), {"text": "<@B123>", "ts": "t1"}, say=say)

    run_agent.assert_not_called()
    say.assert_awaited_once()
    assert say.call_args.kwargs["thread_ts"] == "t1"
    assert "How can I help" in say.call_args.kwargs["text"]


async def test_empty_mention_saves_the_greeting_and_engages_the_thread(run_agent):
    await mention(mention_context(), {"text": "<@B123>", "ts": "t1"})

    assert await conversation_store.has_any_conversation("C123", "t1") is True
    history = await conversation_store.get_history("C123", "t1", "U123")
    assert [(message.role, message.text) for message in history] == [
        ("user", "<@B123>"),
        ("assistant", GREETING),
    ]


async def test_mention_strips_only_the_bot_mention(run_agent):
    await mention(
        mention_context(),
        {"text": "<@B123> ask <@U456> about X", "ts": "1700000000.000100"},
    )

    agent_input, _ = run_agent.call_args.args
    assert agent_input == "ask <@U456> about X"


async def test_mention_sets_processing_while_running(run_agent):
    client = Mock(AsyncWebClient)

    await mention(
        mention_context(), {"text": "<@B123> hi", "thread_ts": "t1", "ts": "t2"}, client
    )

    assert client.agents_sessions_setStatus.call_args_list == [
        call(channel_id="C123", thread_ts="t1", status="processing"),
    ]


async def test_mention_error_warns_and_leaves_processing(run_agent):
    run_agent.side_effect = Exception("test exception")
    client = Mock(AsyncWebClient)
    say = AsyncMock()

    await mention(mention_context(), {"text": "<@B123> hello", "ts": "t1"}, client, say)

    say.assert_awaited_once_with(
        text=":warning: Something went wrong! (test exception)", thread_ts="t1"
    )
    assert client.agents_sessions_setStatus.call_args_list == [
        call(channel_id="C123", thread_ts="t1", status="processing"),
        call(channel_id="C123", thread_ts="t1", status="active"),
    ]


async def test_a_failed_history_save_is_logged_without_a_warning_reply(
    run_agent, caplog
):
    say = AsyncMock()
    say_stream = make_say_stream()

    with patch.object(
        conversation_store,
        "set_history",
        AsyncMock(side_effect=RuntimeError("cache down")),
    ):
        await mention(
            mention_context(),
            {"text": "<@B123> hi", "ts": "1700000000.000100"},
            say=say,
            say_stream=say_stream,
        )

    say_stream.return_value.stop.assert_awaited_once()
    say.assert_not_called()
    assert "Failed to save the conversation history" in caplog.text
