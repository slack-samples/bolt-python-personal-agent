import logging
from unittest.mock import AsyncMock, Mock, call, patch

import ai
import pytest
from slack_bolt.context.async_context import AsyncBoltContext
from slack_sdk.web.async_client import AsyncWebClient

from agent.agent import AgentResult
from listeners.events.message import handle_message
from thread_context import conversation_store

test_logger = logging.getLogger(__name__)

pytestmark = pytest.mark.asyncio


def run_result(*tool_names):
    return AgentResult(
        "Added the steps to [Runbook: Deploys](https://example.com).",
        [],
        list(tool_names),
    )


def make_say_stream():
    return AsyncMock(return_value=Mock(append=AsyncMock(), stop=AsyncMock()))


@pytest.fixture
def run_agent():
    with patch(
        "listeners.events.message.run_agent",
        AsyncMock(return_value=run_result()),
    ) as fake:
        yield fake


class TestMessage:
    def setup_method(self):
        self.fake_client = Mock(AsyncWebClient)
        self.fake_context = Mock(AsyncBoltContext)
        self.fake_context.channel_id = "C123"
        self.fake_context.user_id = "U123"
        self.fake_context.user_token = "xoxp-123"
        self.fake_context.bot_user_id = "UBOT"
        self.fake_say = AsyncMock()
        self.say_stream = make_say_stream()

    async def handle(self, event):
        await handle_message(
            client=self.fake_client,
            context=self.fake_context,
            event=event,
            logger=test_logger,
            say=self.fake_say,
            say_stream=self.say_stream,
        )

    async def test_learns_with_bot_token_only(self, run_agent):
        run_agent.return_value = run_result("create_runbook")

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret, then redeploy",
                "thread_ts": "1700000000.000100",
                "ts": "1700000000.000200",
            }
        )

        learn_input, deps = run_agent.call_args.args
        assert run_agent.call_args.kwargs == {}
        assert learn_input.startswith("Learn from this channel message")
        assert "rotate the signing secret" in learn_input
        assert deps.user_id == "U123"
        assert deps.user_token is None
        assert deps.is_owner is False
        assert deps.is_private_reply is False
        assert deps.is_learning is True
        assert deps.thread_ts == "1700000000.000100"
        assert deps.message_ts == "1700000000.000200"
        kwargs = self.fake_client.chat_postEphemeral.call_args.kwargs
        assert kwargs["channel"] == "C123"
        assert kwargs["user"] == "U123"
        assert kwargs["thread_ts"] == "1700000000.000100"
        assert "Runbook: Deploys" in kwargs["markdown_text"]
        self.say_stream.assert_not_called()
        self.fake_client.agents_sessions_setStatus.assert_not_called()

    async def test_learning_from_the_owner_still_uses_no_owner_powers(
        self, run_agent, monkeypatch
    ):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        await self.handle(
            {"channel_type": "channel", "text": "Fixed it", "ts": "1700000000.000100"}
        )

        _, deps = run_agent.call_args.args
        assert deps.is_owner is False
        assert deps.user_token is None

    async def test_stays_quiet_when_no_runbook_changed(self, run_agent):
        run_agent.return_value = run_result("slack_search_public_and_private")

        await self.handle(
            {
                "channel_type": "group",
                "text": "Lunch at noon?",
                "ts": "1700000000.000100",
            }
        )

        run_agent.assert_called_once()
        self.fake_client.chat_postEphemeral.assert_not_called()

    async def test_learns_from_broadcast_thread_replies(self, run_agent):
        await self.handle(
            {
                "channel_type": "channel",
                "subtype": "thread_broadcast",
                "text": "Fixed: restarting the worker cleared the queue",
                "thread_ts": "1700000000.000100",
                "ts": "1700000000.000200",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0].startswith("Learn from")

    async def test_logs_learning_errors(self, run_agent, caplog):
        run_agent.side_effect = Exception("test exception")

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret",
                "ts": "1700000000.000100",
            }
        )

        assert "test exception" in caplog.text
        self.fake_say.assert_not_called()

    async def test_learns_with_the_bot_token_without_a_user_token(self, run_agent):
        self.fake_context.user_token = None
        run_agent.return_value = run_result("create_runbook")

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret",
                "ts": "1700000000.000100",
            }
        )

        _, deps = run_agent.call_args.args
        assert deps.user_token is None
        self.fake_client.chat_postEphemeral.assert_awaited_once()
        assert self.fake_client.chat_postEphemeral.call_args.kwargs["thread_ts"] is None

    async def test_does_not_learn_from_edits_or_bots(self, run_agent):
        await self.handle(
            {
                "channel_type": "channel",
                "subtype": "message_changed",
                "ts": "1700000000.000100",
            }
        )
        await self.handle(
            {
                "bot_id": "B123",
                "channel_type": "channel",
                "text": "Added the steps to the runbook.",
                "ts": "1700000000.000200",
            }
        )

        run_agent.assert_not_called()

    async def test_does_not_learn_from_dms(self, run_agent):
        await self.handle(
            {"channel_type": "im", "text": "Thanks!", "ts": "1700000000.000100"}
        )

        for agent_call in run_agent.call_args_list:
            assert not str(agent_call.args[0]).startswith("Learn from")

    async def test_dm_uses_requesters_token_privately(self, run_agent):
        await self.handle(
            {"channel_type": "im", "text": "What's new?", "ts": "1700000000.000100"}
        )

        text, deps = run_agent.call_args.args
        assert text == "What's new?"
        assert deps.user_token == "xoxp-123"
        assert deps.is_private_reply is True
        assert deps.is_learning is False

    async def test_dm_streams_the_reply_with_feedback_and_saves_history(
        self, run_agent
    ):
        messages = [ai.user_message("What's new?"), ai.assistant_message("Nothing.")]
        run_agent.return_value = AgentResult("Nothing.", messages, [])

        await self.handle({"channel_type": "im", "text": "What's new?", "ts": "t1"})

        streamer = self.say_stream.return_value
        streamer.append.assert_awaited_once_with(markdown_text="Nothing.")
        assert streamer.stop.call_args.kwargs["blocks"]
        assert self.fake_client.agents_sessions_setStatus.call_args_list == [
            call(channel_id="C123", thread_ts="t1", status="processing"),
        ]
        assert await conversation_store.get_history("C123", "t1", "U123") == messages
        assert await conversation_store.has_any_conversation("C123", "t1") is True

    async def test_dm_error_warns_and_leaves_processing(self, run_agent):
        run_agent.side_effect = Exception("test exception")

        await self.handle({"channel_type": "im", "text": "What's new?", "ts": "t1"})

        self.fake_say.assert_awaited_once_with(
            text=":warning: Something went wrong! (test exception)", thread_ts="t1"
        )
        assert self.fake_client.agents_sessions_setStatus.call_args_list == [
            call(channel_id="C123", thread_ts="t1", status="processing"),
            call(channel_id="C123", thread_ts="t1", status="active"),
        ]

    async def test_teammate_reply_in_engaged_thread_excludes_owner_history(
        self, run_agent, monkeypatch
    ):
        monkeypatch.setenv("OWNER_USER_ID", "U0WNER")
        await conversation_store.set_history(
            "C123", "t1", "U0WNER", [ai.user_message("owner secret")]
        )

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        reply_input, deps = run_agent.call_args.args
        assert reply_input == "Any update?"
        assert run_agent.call_args.kwargs["message_history"] is None
        assert deps.user_id == "U123"
        assert deps.user_token is None
        assert deps.is_owner is False
        assert deps.is_private_reply is False

    async def test_thread_reply_ignored_when_thread_not_engaged(self, run_agent):
        await self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0].startswith("Learn from")

    async def test_thread_engaged_in_another_channel_is_not_engaged_here(
        self, run_agent
    ):
        await conversation_store.set_history("C999", "t1", "U123", [])

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        assert run_agent.call_args.args[0].startswith("Learn from")

    async def test_owner_reply_in_engaged_thread_uses_no_token(
        self, run_agent, monkeypatch
    ):
        monkeypatch.setenv("OWNER_USER_ID", "U123")
        await conversation_store.set_history("C123", "t1", "U123", [])

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        _, deps = run_agent.call_args.args
        assert deps.is_owner is True
        assert deps.user_token is None
        assert deps.is_private_reply is False
        assert deps.is_brief is False

    async def test_owner_dm_brief_me_is_a_normal_dm(self, run_agent, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        await self.handle(
            {"channel_type": "im", "text": "Brief me", "ts": "1700000000.000100"}
        )

        _, deps = run_agent.call_args.args
        assert deps.is_brief is False
        assert deps.is_owner is True
        assert deps.is_private_reply is True

    async def test_stays_quiet_when_mcp_canvas_tools_are_called(self, run_agent):
        run_agent.return_value = run_result(
            "slack_update_canvas", "slack_create_canvas"
        )

        await self.handle(
            {"channel_type": "channel", "text": "Fixed it", "ts": "1700000000.000100"}
        )

        self.fake_client.chat_postEphemeral.assert_not_called()

    async def test_dm_stores_and_resumes_the_requesters_history(self, run_agent):
        messages = [ai.user_message("What's new?"), ai.assistant_message("Nothing.")]
        run_agent.return_value = AgentResult("Nothing yet.", messages, [])

        await self.handle({"channel_type": "im", "text": "What's new?", "ts": "t1"})

        assert run_agent.call_args.kwargs["message_history"] is None
        assert await conversation_store.get_history("C123", "t1", "U123") == messages

        await self.handle(
            {"channel_type": "im", "text": "And now?", "thread_ts": "t1", "ts": "t2"}
        )

        assert run_agent.call_args.kwargs["message_history"] == messages

    async def test_mention_in_engaged_thread_is_left_to_app_mention(self, run_agent):
        await conversation_store.set_history("C123", "t1", "U123", [])

        await self.handle(
            {
                "channel_type": "channel",
                "text": "<@UBOT> any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_not_called()
        self.say_stream.assert_not_called()

    async def test_dm_that_mentions_the_agent_still_gets_a_reply(self, run_agent):
        await self.handle(
            {"channel_type": "im", "text": "<@UBOT> what's new?", "ts": "t1"}
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "<@UBOT> what's new?"

    async def test_tracked_thread_reply_is_not_learned_from(self, run_agent):
        run_agent.return_value = run_result("create_runbook")
        await conversation_store.set_history("C123", "t1", "U123", [])

        await self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "Any update?"
        self.say_stream.return_value.append.assert_awaited_once()
        self.fake_client.chat_postEphemeral.assert_not_called()

    async def test_mention_is_not_learned_from(self, run_agent):
        await self.handle(
            {
                "channel_type": "channel",
                "text": "<@UBOT> is there a runbook for deploys?",
                "ts": "1700000000.000100",
            }
        )

        run_agent.assert_not_called()

    async def test_dm_with_a_file_gets_a_reply(self, run_agent):
        await self.handle(
            {
                "channel_type": "im",
                "subtype": "file_share",
                "text": "Can you check this log?",
                "ts": "t1",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "Can you check this log?"

    async def test_dm_with_only_a_file_gets_a_reply(self, run_agent):
        await self.handle({"channel_type": "im", "subtype": "file_share", "ts": "t1"})

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == ""

    async def test_file_share_in_engaged_thread_gets_a_reply(self, run_agent):
        await conversation_store.set_history("C123", "t1", "U123", [])

        await self.handle(
            {
                "channel_type": "channel",
                "subtype": "file_share",
                "text": "Here's the trace",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "Here's the trace"

    async def test_dm_edits_get_no_reply(self, run_agent):
        await self.handle(
            {"channel_type": "im", "subtype": "message_changed", "ts": "t1"}
        )

        run_agent.assert_not_called()

    async def test_a_failed_history_save_is_logged_without_a_warning_reply(
        self, run_agent, caplog
    ):
        with patch.object(
            conversation_store,
            "set_history",
            AsyncMock(side_effect=RuntimeError("cache down")),
        ):
            await self.handle(
                {"channel_type": "im", "text": "hi", "ts": "1700000000.000100"}
            )

        self.say_stream.return_value.stop.assert_awaited_once()
        self.fake_say.assert_not_called()
        assert "Failed to save the conversation history" in caplog.text
