import asyncio
import json
from unittest.mock import AsyncMock, Mock

import ai
import pytest
from vercel.cache.cache_in_memory import AsyncInMemoryCache

from thread_context.stops import StopStore
from thread_context.store import ConversationStore

pytestmark = pytest.mark.asyncio


def mock_cache():
    cache = Mock(AsyncInMemoryCache)
    cache.set = AsyncMock()
    cache.get = AsyncMock()
    return cache


class TestConversationStore:
    async def test_stores_and_retrieves_history(self):
        cache = AsyncInMemoryCache()
        store = ConversationStore(cache=cache)
        messages = [ai.user_message("hello"), ai.assistant_message("hi")]

        await store.set_history("C1", "T1", "U1", messages)
        stored = await cache.get("C1:T1:U1")

        assert json.loads(json.dumps(stored)) == stored
        assert await store.get_history("C1", "T1", "U1") == messages

    async def test_round_trips_tool_calls(self):
        store = ConversationStore(cache=AsyncInMemoryCache())
        call = ai.testing.tool_call("add_emoji_reaction", emoji_name="tada")
        messages = [
            ai.user_message("hello"),
            ai.assistant_message("", call),
            ai.tool_message(
                tool_call_id=call.tool_call_id,
                tool_name=call.tool_name,
                result="Reacted with :tada:",
            ),
            ai.assistant_message("Done."),
        ]

        await store.set_history("C1", "T1", "U1", messages)

        assert await store.get_history("C1", "T1", "U1") == messages

    async def test_returns_none_for_missing_key(self):
        store = ConversationStore(cache=AsyncInMemoryCache())

        assert await store.get_history("C1", "T1", "U1") is None

    async def test_keeps_threads_independent(self):
        store = ConversationStore(cache=AsyncInMemoryCache())
        await store.set_history("C1", "T1", "U1", [ai.user_message("a")])

        assert await store.get_history("C1", "T2", "U1") is None

    async def test_history_is_separate_per_user(self):
        store = ConversationStore(cache=AsyncInMemoryCache())
        first = [ai.user_message("a")]
        second = [ai.user_message("b")]
        await store.set_history("C1", "T1", "U1", first)

        assert await store.get_history("C1", "T1", "U2") is None

        await store.set_history("C1", "T1", "U2", second)

        assert await store.get_history("C1", "T1", "U1") == first
        assert await store.get_history("C1", "T1", "U2") == second

    async def test_has_any_conversation_true_for_any_user(self):
        store = ConversationStore(cache=AsyncInMemoryCache())

        assert await store.has_any_conversation("C1", "T1") is False

        await store.set_history("C1", "T1", "U1", [ai.user_message("hello")])

        assert await store.has_any_conversation("C1", "T1") is True
        assert await store.has_any_conversation("C1", "T2") is False
        assert await store.has_any_conversation("C2", "T1") is False

    async def test_has_any_conversation_ignores_a_marker_that_is_not_true(self):
        cache = AsyncInMemoryCache()
        await cache.set("thread:C1:T1", "yes")
        store = ConversationStore(cache=cache)

        assert await store.has_any_conversation("C1", "T1") is False

    async def test_expired_history_is_gone(self):
        store = ConversationStore(cache=AsyncInMemoryCache(), ttl_seconds=0)

        await store.set_history("C1", "T1", "U1", [ai.user_message("hello")])
        await asyncio.sleep(0.01)

        assert await store.get_history("C1", "T1", "U1") is None
        assert await store.has_any_conversation("C1", "T1") is False

    async def test_passes_ttl_to_history_and_thread_marker(self):
        cache = mock_cache()
        store = ConversationStore(cache=cache)

        await store.set_history("C1", "T1", "U1", [])

        assert cache.set.await_args_list == [
            (("C1:T1:U1", [], {"ttl": 86400}),),
            (("thread:C1:T1", True, {"ttl": 86400}),),
        ]

    async def test_passes_a_custom_ttl(self):
        cache = mock_cache()
        store = ConversationStore(cache=cache, ttl_seconds=60)

        await store.set_history("C1", "T1", "U1", [])

        cache.set.assert_any_await("thread:C1:T1", True, {"ttl": 60})
        cache.set.assert_any_await("C1:T1:U1", [], {"ttl": 60})


class TestStopStore:
    async def test_stops_runs_from_before_the_stop(self):
        store = StopStore(cache=AsyncInMemoryCache())

        await store.stop("C1", "1.0", "3.0")

        assert await store.is_stopped("C1", "1.0", "2.0") is True
        assert await store.is_stopped("C1", "1.0", "3.0") is False
        assert await store.is_stopped("C1", "1.0", "4.0") is False
        assert await store.is_stopped("C1", "9.0", "2.0") is False

    async def test_not_stopped_without_a_marker(self):
        store = StopStore(cache=AsyncInMemoryCache())

        assert await store.is_stopped("C1", "1.0", "2.0") is False

    async def test_passes_ttl(self):
        cache = mock_cache()
        store = StopStore(cache=cache)

        await store.stop("C1", "1.0", "3.0")

        cache.set.assert_awaited_once_with("C1:1.0", "3.0", {"ttl": 3600})

    async def test_cache_failure_counts_as_not_stopped(self, caplog):
        cache = mock_cache()
        cache.get.side_effect = RuntimeError("cache down")
        store = StopStore(cache=cache)

        assert await store.is_stopped("C1", "1.0", "2.0") is False
        assert "Failed to read the stop marker" in caplog.text

    @pytest.mark.parametrize("value", ["not a timestamp", 3.0, True])
    async def test_marker_that_is_not_a_timestamp_counts_as_not_stopped(self, value):
        cache = AsyncInMemoryCache()
        await cache.set("C1:1.0", value)
        store = StopStore(cache=cache)

        assert await store.is_stopped("C1", "1.0", "2.0") is False
