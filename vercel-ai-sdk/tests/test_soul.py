from types import SimpleNamespace

import pytest
from vercel.blob import BlobError, BlobNotFoundError

import agent.soul
from agent.soul import (
    FALLBACK_TEMPLATE,
    SOUL_BLOB_PATHNAME,
    TEMPLATE_PATH,
    BlobSoulStore,
    FileSoulStore,
    has_blob_store,
    is_template,
    load_soul,
    load_template,
    save_soul,
)
from agent.soul import soul_store as pick_soul_store
from agent.tools.update_soul import update_soul
from tests.helpers import invoke, make_deps

pytestmark = pytest.mark.asyncio


class FakeBlob:
    def __init__(self):
        self.blobs = {}
        self.puts = []

    async def get_blob(self, pathname, *, access):
        if pathname not in self.blobs:
            raise BlobNotFoundError()
        return SimpleNamespace(body=self.blobs[pathname])

    async def put_blob(self, pathname, body, *, access, allow_overwrite=False):
        self.puts.append(
            {"pathname": pathname, "access": access, "overwrite": allow_overwrite}
        )
        self.blobs[pathname] = body


class FailingStore:
    def __init__(self, error):
        self.error = error

    async def load(self):
        return None

    async def save(self, markdown):
        raise self.error


async def test_load_soul_falls_back_to_template_when_missing(tmp_path):
    result = await load_soul(FileSoulStore(tmp_path / "missing.md"))
    assert "## Goals" in result
    assert is_template(result)


async def test_load_soul_falls_back_when_unreadable(tmp_path):
    directory_path = tmp_path / "SOUL.md"
    directory_path.mkdir()
    result = await load_soul(FileSoulStore(directory_path))
    assert "## Goals" in result
    assert is_template(result)


async def test_save_then_load_round_trips(tmp_path):
    store = FileSoulStore(tmp_path / "SOUL.md")
    content = "# Soul\n## Goals\nShip it"
    await save_soul(content, store)
    result = await load_soul(store)
    assert result == content
    assert not is_template(result)


async def test_load_and_save_default_to_the_module_store(soul_path):
    await save_soul("# Soul\n## Goals\nDefault")
    assert soul_path.read_text() == "# Soul\n## Goals\nDefault"
    assert await load_soul() == "# Soul\n## Goals\nDefault"


async def test_load_soul_falls_back_inline_when_template_unreadable(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(agent.soul, "TEMPLATE_PATH", tmp_path / "missing.md")
    result = await load_soul(FileSoulStore(tmp_path / "SOUL.md"))
    assert result == FALLBACK_TEMPLATE
    assert is_template(result)
    assert "## Goals" in result


async def test_unedited_template_copy_is_template(tmp_path):
    path = tmp_path / "SOUL.md"
    path.write_text(f"\n{TEMPLATE_PATH.read_text()}\n\n")
    assert is_template(await load_soul(FileSoulStore(path)))


async def test_edited_template_copy_is_not_template(tmp_path):
    path = tmp_path / "SOUL.md"
    path.write_text(f"{TEMPLATE_PATH.read_text()}\nI'm Ada, I run deploys.\n")
    assert not is_template(await load_soul(FileSoulStore(path)))


async def test_blob_store_round_trips_a_private_blob():
    blob = FakeBlob()
    store = BlobSoulStore(blob)
    content = "# Soul\n## Goals\nShip it"

    await save_soul(content, store)

    assert blob.blobs[SOUL_BLOB_PATHNAME] == content.encode()
    assert blob.puts == [
        {"pathname": SOUL_BLOB_PATHNAME, "access": "private", "overwrite": True}
    ]
    assert await store.load() == content
    assert await load_soul(store) == content


async def test_blob_store_falls_back_to_the_template_when_not_found():
    store = BlobSoulStore(FakeBlob())

    assert await store.load() is None
    assert await load_soul(store) == load_template()


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, False),
        ({"BLOB_READ_WRITE_TOKEN": ""}, False),
        ({"BLOB_READ_WRITE_TOKEN": "vercel_blob_rw_1"}, True),
        ({"BLOB_STORE_ID": "store_1"}, True),
    ],
)
async def test_has_blob_store(env, expected):
    assert has_blob_store(env) is expected


async def test_has_blob_store_reads_the_environment(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.delenv("BLOB_STORE_ID", raising=False)
    assert has_blob_store() is False
    monkeypatch.setenv("BLOB_STORE_ID", "store_1")
    assert has_blob_store() is True


async def test_update_soul_refused_for_non_owner(soul_path):
    deps = make_deps(is_owner=False, is_private_reply=True)
    result = await invoke(update_soul, deps, markdown="# Soul\n## Goals\nTest")
    assert result == "Only the owner can change the soul, in a direct message."
    assert not soul_path.exists()


async def test_update_soul_refused_in_channel(soul_path):
    deps = make_deps(channel_id="C123", is_owner=True, is_private_reply=False)
    result = await invoke(update_soul, deps, markdown="# Soul\n## Goals\nTest")
    assert result == "Only the owner can change the soul, in a direct message."
    assert not soul_path.exists()


async def test_update_soul_rejects_empty_markdown(soul_path):
    deps = make_deps(is_owner=True, is_private_reply=True)
    result = await invoke(update_soul, deps, markdown="  ")
    assert result == "The soul can't be empty."
    assert not soul_path.exists()


async def test_update_soul_writes_for_owner_in_dm(soul_path):
    deps = make_deps(is_owner=True, is_private_reply=True)
    content = "# Soul\n## Goals\nShip it"
    result = await invoke(update_soul, deps, markdown=content)
    assert result == "Saved your soul."
    assert soul_path.read_text() == content


async def test_update_soul_writes_to_the_blob_store(monkeypatch):
    blob = FakeBlob()
    monkeypatch.setattr(agent.soul, "soul_store", lambda: BlobSoulStore(blob))
    deps = make_deps(is_owner=True, is_private_reply=True)

    result = await invoke(update_soul, deps, markdown="# Soul\n## Goals\nBlob")

    assert result == "Saved your soul."
    assert blob.blobs[SOUL_BLOB_PATHNAME] == b"# Soul\n## Goals\nBlob"


@pytest.mark.parametrize(
    "error",
    [PermissionError("read-only file system"), BlobError("store unavailable")],
)
async def test_update_soul_reports_a_failed_save(monkeypatch, error):
    monkeypatch.setattr(agent.soul, "soul_store", lambda: FailingStore(error))
    deps = make_deps(is_owner=True, is_private_reply=True)

    result = await invoke(update_soul, deps, markdown="# Soul\n## Goals\nShip it")

    assert result == f"Could not save your soul: {error}"
    assert result != "Saved your soul."


def test_picks_the_blob_store_from_the_environment_at_call_time(monkeypatch):
    monkeypatch.delenv("BLOB_READ_WRITE_TOKEN", raising=False)
    monkeypatch.delenv("BLOB_STORE_ID", raising=False)
    assert isinstance(pick_soul_store(), FileSoulStore)

    monkeypatch.setenv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_test")

    assert isinstance(pick_soul_store(), BlobSoulStore)
