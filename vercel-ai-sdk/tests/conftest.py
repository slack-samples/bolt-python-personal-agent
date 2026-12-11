import pytest
from vercel.cache.cache_in_memory import AsyncInMemoryCache

import agent.soul
from agent.soul import FileSoulStore
from thread_context import conversation_store, stop_store


@pytest.fixture(autouse=True)
def isolated_caches(monkeypatch):
    monkeypatch.setattr(conversation_store, "_cache", AsyncInMemoryCache())
    monkeypatch.setattr(stop_store, "_cache", AsyncInMemoryCache())


@pytest.fixture(autouse=True)
def soul_path(tmp_path, monkeypatch):
    path = tmp_path / "SOUL.md"
    monkeypatch.setattr(agent.soul, "soul_store", lambda: FileSoulStore(path))
    return path
