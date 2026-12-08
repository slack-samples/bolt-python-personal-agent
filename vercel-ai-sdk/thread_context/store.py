import ai
from vercel.cache.types import AsyncCache
from vercel.functions import AsyncRuntimeCache


class ConversationStore:
    """Conversation history keyed by channel, thread, and requester, in the Vercel Runtime Cache.

    The cache can't be listed, so each write also sets a marker for the thread that `has_thread` reads.
    """

    def __init__(self, cache: AsyncCache | None = None, ttl_seconds: int = 86400):
        if cache is None:
            cache = AsyncRuntimeCache(namespace="thread-context")
        self._cache = cache
        self._ttl_seconds = ttl_seconds

    async def get_history(
        self, channel_id: str, thread_ts: str, user_id: str
    ) -> list[ai.messages.Message] | None:
        stored = await self._cache.get(f"{channel_id}:{thread_ts}:{user_id}")
        if stored is None:
            return None
        return [ai.messages.Message.model_validate(message) for message in stored]

    async def set_history(
        self,
        channel_id: str,
        thread_ts: str,
        user_id: str,
        messages: list[ai.messages.Message],
    ) -> None:
        await self._cache.set(
            f"{channel_id}:{thread_ts}:{user_id}",
            [message.model_dump(mode="json") for message in messages],
            {"ttl": self._ttl_seconds},
        )
        await self._cache.set(
            f"thread:{channel_id}:{thread_ts}", True, {"ttl": self._ttl_seconds}
        )

    async def has_thread(self, channel_id: str, thread_ts: str) -> bool:
        """Whether anyone has an unexpired conversation in the thread."""
        return await self._cache.get(f"thread:{channel_id}:{thread_ts}") is True
