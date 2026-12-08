import os
from pathlib import Path
from typing import Protocol

from vercel import blob as vercel_blob
from vercel.blob import BlobNotFoundError

SOUL_PATH = Path(__file__).resolve().parent.parent / "SOUL.md"
TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "SOUL.template.md"
SOUL_BLOB_PATHNAME = "soul/SOUL.md"

FALLBACK_TEMPLATE = "# Soul\n\n## Identity\n\n## About me\n\n## Goals\n"


class SoulStore(Protocol):
    async def load(self) -> str | None: ...

    async def save(self, markdown: str) -> None: ...


class FileSoulStore:
    """Keeps the soul in `SOUL.md` next to the app, for `slack run` and `python3 app.py`."""

    def __init__(self, path: Path = SOUL_PATH):
        self._path = path

    async def load(self) -> str | None:
        try:
            return self._path.read_text()
        except OSError:
            return None

    async def save(self, markdown: str) -> None:
        self._path.write_text(markdown)


class BlobSoulStore:
    """Keeps the soul in a private Vercel Blob, since Vercel Functions can't write to their own files."""

    def __init__(self, blob=vercel_blob):
        self._blob = blob

    async def load(self) -> str | None:
        try:
            result = await self._blob.get_blob(SOUL_BLOB_PATHNAME, access="private")
        except BlobNotFoundError:
            return None
        return result.body.decode()

    async def save(self, markdown: str) -> None:
        await self._blob.put_blob(
            SOUL_BLOB_PATHNAME,
            markdown.encode(),
            access="private",
            allow_overwrite=True,
        )


def has_blob_store(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return bool(env.get("BLOB_READ_WRITE_TOKEN") or env.get("BLOB_STORE_ID"))


soul_store: SoulStore = BlobSoulStore() if has_blob_store() else FileSoulStore()


def load_template() -> str:
    try:
        return TEMPLATE_PATH.read_text()
    except OSError:
        return FALLBACK_TEMPLATE


async def load_soul(store: SoulStore | None = None) -> str:
    store = soul_store if store is None else store
    soul = await store.load()
    return load_template() if soul is None else soul


async def save_soul(markdown: str, store: SoulStore | None = None) -> None:
    store = soul_store if store is None else store
    await store.save(markdown)


def is_template(text: str) -> bool:
    return text.strip() == load_template().strip()
