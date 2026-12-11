import logging
from unittest.mock import AsyncMock, Mock, call, patch

import pytest
from slack_bolt.context.async_context import AsyncBoltContext
from slack_sdk.web.async_client import AsyncWebClient

from agent.agent import AgentResult
from listeners.events.agent_session_stopped import handle_agent_session_stopped
from listeners.events.app_mentioned import handle_app_mentioned
from listeners.events.message import handle_message
from thread_context import conversation_store, stop_store

test_logger = logging.getLogger(__name__)

pytestmark = pytest.mark.asyncio


class TestAgentSessionStopped:
    def setup_method(self):
        self.fake_client = Mock(AsyncWebClient)
        self.context = Mock(AsyncBoltContext)
        self.context.channel_id = "C123"
        self.context.user_id = "U123"
        self.context.user_token = None
        self.context.bot_user_id = "UBOT"
        self.say = AsyncMock()
        self.say_stream = AsyncMock(
            return_value=Mock(append=AsyncMock(), stop=AsyncMock())
        )

    async def stop(self, thread_ts="1.0", event_ts="3.0"):
        await handle_agent_session_stopped(
            client=self.fake_client,
            event={
                "channel": "C123",
                "thread_ts": thread_ts,
                "event_ts": event_ts,
                "streaming_message_ts": [],
            },
        )

    async def stop_mid_run(self, *_args, **_kwargs):
        await self.stop()
        raise RuntimeError("The run was stopped")

    async def test_stops_runs_from_before_the_stop_confirms_and_leaves_processing(
        self,
    ):
        await self.stop()

        assert await stop_store.is_stopped("C123", "1.0", "2.0")
        assert not await stop_store.is_stopped("C123", "1.0", "4.0")
        self.fake_client.chat_postMessage.assert_awaited_once_with(
            channel="C123", thread_ts="1.0", text="Stopped."
        )
        self.fake_client.agents_sessions_setStatus.assert_awaited_once_with(
            channel_id="C123", thread_ts="1.0", status="active"
        )

    async def test_confirms_and_leaves_processing_when_the_stop_cannot_be_saved(
        self,
    ):
        with (
            patch.object(
                stop_store, "stop", AsyncMock(side_effect=RuntimeError("cache down"))
            ),
            pytest.raises(RuntimeError, match="cache down"),
        ):
            await self.stop()

        self.fake_client.agents_sessions_setStatus.assert_awaited_once_with(
            channel_id="C123", thread_ts="1.0", status="active"
        )
        self.fake_client.chat_postMessage.assert_awaited_once_with(
            channel="C123", thread_ts="1.0", text="Stopped."
        )

    async def test_confirms_when_the_status_cannot_be_reset(self):
        self.fake_client.agents_sessions_setStatus.side_effect = RuntimeError("nope")

        with pytest.raises(RuntimeError, match="nope"):
            await self.stop()

        self.fake_client.chat_postMessage.assert_awaited_once_with(
            channel="C123", thread_ts="1.0", text="Stopped."
        )

    async def test_a_stopped_mention_posts_nothing_more(self):
        with patch(
            "listeners.events.app_mentioned.run_agent",
            AsyncMock(side_effect=self.stop_mid_run),
        ) as fake_run_agent:
            await handle_app_mentioned(
                client=self.fake_client,
                context=self.context,
                event={"channel": "C123", "text": "<@UBOT> hello", "ts": "1.0"},
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        self.say.assert_not_called()
        self.say_stream.assert_not_called()
        self.fake_client.chat_postMessage.assert_awaited_once()
        assert await fake_run_agent.call_args.kwargs["is_stopped"]()
        assert self.fake_client.agents_sessions_setStatus.call_args_list == [
            call(channel_id="C123", thread_ts="1.0", status="processing"),
            call(channel_id="C123", thread_ts="1.0", status="active"),
        ]

    async def test_a_stopped_dm_reply_posts_nothing_more(self):
        with patch(
            "listeners.events.message.run_agent",
            AsyncMock(side_effect=self.stop_mid_run),
        ) as fake_run_agent:
            await handle_message(
                client=self.fake_client,
                context=self.context,
                event={
                    "channel": "C123",
                    "channel_type": "im",
                    "text": "hello",
                    "ts": "1.0",
                },
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        self.say.assert_not_called()
        self.say_stream.assert_not_called()
        self.fake_client.chat_postMessage.assert_awaited_once()
        assert await fake_run_agent.call_args.kwargs["is_stopped"]()
        assert self.fake_client.agents_sessions_setStatus.call_args_list == [
            call(channel_id="C123", thread_ts="1.0", status="processing"),
            call(channel_id="C123", thread_ts="1.0", status="active"),
        ]

    async def test_a_run_finishing_after_the_stop_posts_and_saves_nothing(self):
        async def finish_after_stop(*_args, **_kwargs):
            await self.stop()
            return AgentResult("Late reply", [], [])

        with patch(
            "listeners.events.message.run_agent",
            AsyncMock(side_effect=finish_after_stop),
        ):
            await handle_message(
                client=self.fake_client,
                context=self.context,
                event={"channel_type": "im", "text": "hello", "ts": "1.0"},
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        self.say_stream.assert_not_called()
        assert await conversation_store.get_history("C123", "1.0", "U123") is None

    async def test_a_mention_finishing_after_the_stop_posts_and_saves_nothing(self):
        async def finish_after_stop(*_args, **_kwargs):
            await self.stop()
            return AgentResult("Late reply", [], [])

        with (
            patch(
                "listeners.events.app_mentioned.run_agent",
                AsyncMock(side_effect=finish_after_stop),
            ),
            patch.object(
                conversation_store,
                "set_history",
                AsyncMock(wraps=conversation_store.set_history),
            ) as set_history,
        ):
            await handle_app_mentioned(
                client=self.fake_client,
                context=self.context,
                event={"channel": "C123", "text": "<@UBOT> hello", "ts": "1.0"},
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        self.say.assert_not_called()
        self.say_stream.assert_not_called()
        set_history.assert_not_called()
        assert await conversation_store.get_history("C123", "1.0", "U123") is None

    async def test_a_message_after_the_stop_starts_fresh(self):
        await self.stop(event_ts="3.0")

        with patch(
            "listeners.events.message.run_agent",
            AsyncMock(return_value=AgentResult("Fresh reply", [], [])),
        ) as fake_run_agent:
            await handle_message(
                client=self.fake_client,
                context=self.context,
                event={
                    "channel_type": "im",
                    "text": "again",
                    "thread_ts": "1.0",
                    "ts": "4.0",
                },
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        assert not await fake_run_agent.call_args.kwargs["is_stopped"]()
        self.say_stream.return_value.append.assert_awaited_once_with(
            markdown_text="Fresh reply"
        )

    async def test_an_unreadable_stop_marker_lets_the_error_post(self):
        with (
            patch.object(
                stop_store._cache, "get", AsyncMock(side_effect=RuntimeError("down"))
            ),
            patch(
                "listeners.events.message.run_agent",
                AsyncMock(side_effect=Exception("boom")),
            ),
        ):
            await handle_message(
                client=self.fake_client,
                context=self.context,
                event={"channel_type": "im", "text": "hello", "ts": "1.0"},
                logger=test_logger,
                say=self.say,
                say_stream=self.say_stream,
            )

        self.say.assert_awaited_once_with(
            text=":warning: Something went wrong! (boom)", thread_ts="1.0"
        )
