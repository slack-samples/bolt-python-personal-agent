import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from agents import RunResult
from slack_bolt import BoltContext
from slack_sdk import WebClient

from agent.agent import ERROR_REPLY
from listeners.events.message import handle_message
from thread_context.store import ConversationStore

test_logger = logging.getLogger(__name__)


@pytest.fixture(autouse=True)
def fresh_store():
    store = ConversationStore()
    with patch("listeners.events.message.conversation_store", store):
        yield store


def run_result(*tool_names):
    result = Mock(RunResult)
    result.final_output = "Added the steps to [Runbook: Deploys](https://example.com)."
    result.new_items = [Mock(raw_item=Mock(spec=["name"])) for _ in tool_names]
    for item, name in zip(result.new_items, tool_names):
        item.raw_item.name = name
    return result


class TestMessage:
    def setup_method(self):
        self.fake_client = Mock(WebClient)
        self.fake_context = Mock(BoltContext)
        self.fake_context.channel_id = "C123"
        self.fake_context.user_id = "U123"
        self.fake_context.user_token = "xoxp-123"
        self.fake_context.bot_user_id = "UBOT"
        self.fake_say = Mock()

    def handle(self, event):
        handle_message(
            client=self.fake_client,
            context=self.fake_context,
            event=event,
            logger=test_logger,
            say=self.fake_say,
            say_stream=Mock(),
        )

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_learns_with_bot_token_only(self, run_agent):
        run_agent.return_value = run_result("create_runbook")

        self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret, then redeploy",
                "thread_ts": "1700000000.000100",
                "ts": "1700000000.000200",
            }
        )

        learn_input, deps = run_agent.call_args.args
        assert learn_input.startswith("Learn from this channel message")
        assert "rotate the signing secret" in learn_input
        assert deps.user_id == "U123"
        assert deps.user_token is None
        assert deps.is_owner is False
        assert deps.is_private_reply is False
        assert deps.is_learning is True
        kwargs = self.fake_client.chat_postEphemeral.call_args.kwargs
        assert kwargs["user"] == "U123"
        assert kwargs["thread_ts"] == "1700000000.000100"
        assert "Runbook: Deploys" in kwargs["markdown_text"]

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_stays_quiet_when_no_runbook_changed(self, run_agent):
        run_agent.return_value = run_result("slack_search_public_and_private")

        self.handle(
            {
                "channel_type": "group",
                "text": "Lunch at noon?",
                "ts": "1700000000.000100",
            }
        )

        run_agent.assert_called_once()
        self.fake_client.chat_postEphemeral.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_learns_from_broadcast_thread_replies(self, run_agent):
        run_agent.return_value = run_result()

        self.handle(
            {
                "channel_type": "channel",
                "subtype": "thread_broadcast",
                "text": "Fixed: restarting the worker cleared the queue",
                "thread_ts": "1700000000.000100",
                "ts": "1700000000.000200",
            }
        )

        run_agent.assert_called_once()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_logs_learning_errors(self, run_agent, caplog):
        run_agent.side_effect = Exception("test exception")

        self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret",
                "ts": "1700000000.000100",
            }
        )

        assert "test exception" in caplog.text

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_learns_with_the_bot_token_without_a_user_token(self, run_agent):
        self.fake_context.user_token = None
        run_agent.return_value = run_result("create_runbook")

        self.handle(
            {
                "channel_type": "channel",
                "text": "Fixed it: rotate the signing secret",
                "ts": "1700000000.000100",
            }
        )

        _, deps = run_agent.call_args.args
        assert deps.user_token is None
        self.fake_client.chat_postEphemeral.assert_called_once()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_does_not_learn_from_edits_or_bots(self, run_agent):
        self.handle(
            {
                "channel_type": "channel",
                "subtype": "message_changed",
                "ts": "1700000000.000100",
            }
        )
        self.handle(
            {
                "bot_id": "B123",
                "channel_type": "channel",
                "text": "Added the steps to the runbook.",
                "ts": "1700000000.000200",
            }
        )

        run_agent.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_does_not_learn_from_dms(self, run_agent):
        run_agent.return_value = run_result()

        self.handle(
            {"channel_type": "im", "text": "Thanks!", "ts": "1700000000.000100"}
        )

        for call in run_agent.call_args_list:
            assert not str(call.args[0]).startswith("Learn from")

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_uses_requesters_token_privately(self, run_agent):
        run_agent.return_value = run_result()

        self.handle(
            {"channel_type": "im", "text": "What's new?", "ts": "1700000000.000100"}
        )

        _, deps = run_agent.call_args.args
        assert deps.user_token == "xoxp-123"
        assert deps.is_private_reply is True

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_error_warns_and_leaves_processing(self, run_agent):
        run_agent.side_effect = Exception("test exception")

        self.handle({"channel_type": "im", "text": "What's new?", "ts": "t1"})

        self.fake_say.assert_called_once_with(text=ERROR_REPLY, thread_ts="t1")
        statuses = self.fake_client.agents_sessions_setStatus.call_args_list
        assert [status.kwargs for status in statuses] == [
            {"channel_id": "C123", "thread_ts": "t1", "status": "processing"},
            {"channel_id": "C123", "thread_ts": "t1", "status": "active"},
        ]

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_teammate_reply_in_engaged_thread_excludes_owner_history(
        self, run_agent, monkeypatch, fresh_store
    ):
        monkeypatch.setenv("OWNER_USER_ID", "U0WNER")
        fresh_store.set_history(
            "C123", "t1", "U0WNER", [{"role": "user", "content": "owner secret"}]
        )
        run_agent.return_value = run_result()

        self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        reply_input, deps = run_agent.call_args_list[0].args
        assert reply_input == "Any update?"
        assert deps.user_id == "U123"
        assert deps.user_token is None
        assert deps.is_owner is False
        assert deps.is_private_reply is False

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_thread_reply_ignored_when_thread_not_engaged(self, run_agent):
        run_agent.return_value = run_result()

        self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0].startswith("Learn from")

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_owner_reply_in_engaged_thread_uses_no_token(
        self, run_agent, monkeypatch, fresh_store
    ):
        monkeypatch.setenv("OWNER_USER_ID", "U123")
        fresh_store.set_history("C123", "t1", "U123", [])
        run_agent.return_value = run_result()

        self.handle(
            {
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            }
        )

        run_agent.assert_called_once()
        _, deps = run_agent.call_args_list[0].args
        assert deps.is_owner is True
        assert deps.user_token is None
        assert deps.is_private_reply is False
        assert deps.is_brief is False

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_owner_dm_brief_me_is_a_normal_dm(self, run_agent, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "U123")
        run_agent.return_value = run_result()

        self.handle(
            {"channel_type": "im", "text": "Brief me", "ts": "1700000000.000100"}
        )

        _, deps = run_agent.call_args.args
        assert deps.is_brief is False
        assert deps.is_owner is True
        assert deps.is_private_reply is True

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_stays_quiet_when_mcp_canvas_tools_are_called(self, run_agent):
        run_agent.return_value = run_result(
            "slack_update_canvas", "slack_create_canvas"
        )

        self.handle(
            {"channel_type": "channel", "text": "Fixed it", "ts": "1700000000.000100"}
        )

        self.fake_client.chat_postEphemeral.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_stores_and_resumes_the_requesters_history(self, run_agent, fresh_store):
        messages = [{"role": "user", "content": "What's new?"}]
        run_agent.return_value = run_result()
        run_agent.return_value.to_input_list.return_value = messages

        self.handle({"channel_type": "im", "text": "What's new?", "ts": "t1"})

        assert fresh_store.get_history("C123", "t1", "U123") == messages

        self.handle(
            {"channel_type": "im", "text": "And now?", "thread_ts": "t1", "ts": "t2"}
        )

        assert run_agent.call_args.args[0] == [
            *messages,
            {"role": "user", "content": "And now?"},
        ]

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_mention_in_engaged_thread_is_left_to_app_mention(
        self, run_agent, fresh_store
    ):
        fresh_store.set_history("C123", "t1", "U123", [])
        run_agent.return_value = run_result()
        say_stream = Mock()

        handle_message(
            client=self.fake_client,
            context=self.fake_context,
            event={
                "channel_type": "channel",
                "text": "<@UBOT> any update?",
                "thread_ts": "t1",
                "ts": "t2",
            },
            logger=test_logger,
            say=self.fake_say,
            say_stream=say_stream,
        )

        run_agent.assert_not_called()
        say_stream.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_that_mentions_the_agent_still_gets_a_reply(self, run_agent):
        run_agent.return_value = run_result()

        self.handle({"channel_type": "im", "text": "<@UBOT> what's new?", "ts": "t1"})

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "<@UBOT> what's new?"

    def handle_in_engaged_thread(self, fresh_store, say_stream):
        fresh_store.set_history("C123", "t1", "U123", [])
        handle_message(
            client=self.fake_client,
            context=self.fake_context,
            event={
                "channel_type": "channel",
                "text": "Any update?",
                "thread_ts": "t1",
                "ts": "t2",
            },
            logger=test_logger,
            say=self.fake_say,
            say_stream=say_stream,
        )

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_tracked_thread_reply_is_not_learned_from(self, run_agent, fresh_store):
        run_agent.return_value = run_result("create_runbook")
        say_stream = Mock()

        self.handle_in_engaged_thread(fresh_store, say_stream)

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "Any update?"
        say_stream.return_value.append.assert_called_once()
        self.fake_client.chat_postEphemeral.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_mention_is_not_learned_from(self, run_agent):
        self.handle(
            {
                "channel_type": "channel",
                "text": "<@UBOT> is there a runbook for deploys?",
                "ts": "1700000000.000100",
            }
        )

        run_agent.assert_not_called()

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_with_a_file_gets_a_reply(self, run_agent):
        run_agent.return_value = run_result()

        self.handle(
            {
                "channel_type": "im",
                "subtype": "file_share",
                "text": "Can you check this log?",
                "ts": "t1",
            }
        )

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == "Can you check this log?"

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_with_only_a_file_gets_a_reply(self, run_agent):
        run_agent.return_value = run_result()

        self.handle({"channel_type": "im", "subtype": "file_share", "ts": "t1"})

        run_agent.assert_called_once()
        assert run_agent.call_args.args[0] == ""

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_file_share_in_engaged_thread_gets_a_reply(self, run_agent, fresh_store):
        fresh_store.set_history("C123", "t1", "U123", [])
        run_agent.return_value = run_result()

        self.handle(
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

    @patch("listeners.events.message.run_agent", new_callable=AsyncMock)
    def test_dm_edits_get_no_reply(self, run_agent):
        self.handle({"channel_type": "im", "subtype": "message_changed", "ts": "t1"})

        run_agent.assert_not_called()
