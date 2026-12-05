import asyncio
from types import SimpleNamespace

from telegram_library.db import catalogue, get_movie
from telegram_library.index import BATCH_SIZE, index_channel

CHANNEL_ID = -100123


class FakeClient:
    def __init__(self, messages):
        self.messages = messages

    async def get_input_entity(self, channel_id):
        return channel_id

    async def iter_messages(self, channel_id):
        assert channel_id == CHANNEL_ID
        for message in self.messages:
            yield message


def media(message_id, name=None, size=100, mime="video/mp4"):
    return SimpleNamespace(
        id=message_id, document=SimpleNamespace(id=message_id), file=SimpleNamespace(name=name, size=size, mime_type=mime),
    )


def test_index_filters_messages_and_updates_existing_rows(tmp_path):
    db_path = tmp_path / "catalogue.db"

    async def run():
        client = FakeClient([
            media(3),
            SimpleNamespace(id=4, file=None),
            media(5, mime="video/webm"),
            media(8, name="movie.mkv", mime="application/octet-stream"),
            media(9, name="archive.custom", mime="application/octet-stream"),
            media(6, size=0),
            media(7, size=None),
            media(2, name="original.mp4"),
        ])
        assert await index_channel(client, CHANNEL_ID, db_path) == 5
        assert await get_movie(db_path, 3) == {
            "id": 3, "title": "File 3", "size": 100, "mime": "video/mp4", "document_id": 3,
        }

        assert (await get_movie(db_path, 5))["mime"] == "video/webm"

        assert (await get_movie(db_path, 8))["mime"].startswith("video/")
        assert (await get_movie(db_path, 9))["mime"] == "application/octet-stream"

        client.messages = [media(2, name="updated.mp4", size=200), media(3)]
        assert await index_channel(client, CHANNEL_ID, db_path) == 2
        assert await catalogue(db_path) == [
            {"id": 3, "title": "File 3", "size": 100, "mime": "video/mp4"},
            {"id": 2, "title": "updated.mp4", "size": 200, "mime": "video/mp4"},
        ]
        assert await get_movie(db_path, 5) is None

    asyncio.run(run())


def test_catalogue_lists_latest_200_across_batches(tmp_path):
    db_path = tmp_path / "catalogue.db"
    count = max(200, BATCH_SIZE) + 1

    async def run():
        client = FakeClient([media(message_id) for message_id in range(1, count + 1)])
        assert await index_channel(client, CHANNEL_ID, db_path) == count
        assert [movie["id"] for movie in await catalogue(db_path)] == list(
            range(count, count - 200, -1)
        )
        assert (await get_movie(db_path, 1))["id"] == 1

    asyncio.run(run())


def test_empty_history_creates_catalogue(tmp_path):
    db_path = tmp_path / "catalogue.db"

    async def run():
        assert await index_channel(FakeClient([]), CHANNEL_ID, db_path) == 0
        assert await catalogue(db_path) == []

    asyncio.run(run())


def test_completed_scan_reconciles_but_interrupted_scan_preserves_snapshot(tmp_path):
    import pytest

    class BrokenScan(FakeClient):
        async def iter_messages(self, peer):
            for i in range(BATCH_SIZE):
                yield media(1000 + i)
            raise ConnectionError("interrupted")

    async def run():
        db = tmp_path / "catalogue.db"
        await index_channel(FakeClient([media(1), media(2), media(3)]), CHANNEL_ID, db)
        with pytest.raises(ConnectionError):
            await index_channel(BrokenScan([]), CHANNEL_ID, db)
        assert [row["id"] for row in await catalogue(db)] == [3, 2, 1]
        await index_channel(FakeClient([SimpleNamespace(id=2, file=None), media(3)]), CHANNEL_ID, db)
        assert [row["id"] for row in await catalogue(db)] == [3]

    asyncio.run(run())


def test_legacy_database_requires_reindex_and_rejects_channel_change(tmp_path):
    import sqlite3
    import pytest
    from telegram_library.db import init

    db = tmp_path / "catalogue.db"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE movies (id INTEGER PRIMARY KEY, title TEXT, size INTEGER, mime TEXT)")
        connection.execute("INSERT INTO movies VALUES (1,'legacy',100,'video/mp4')")

    async def run():
        await init(db, CHANNEL_ID)
        assert await catalogue(db) == []
        assert await get_movie(db, 1) is None
        await index_channel(FakeClient([media(1)]), CHANNEL_ID, db)
        with pytest.raises(ValueError, match="different channel"):
            await index_channel(FakeClient([media(1, name="wrong")]), CHANNEL_ID - 1, db)
        assert (await get_movie(db, 1))["title"] == "File 1"

    asyncio.run(run())


def test_index_resolves_fresh_session_dialog_or_reports_missing_channel(tmp_path):
    import pytest

    class FreshClient(FakeClient):
        async def get_input_entity(self, channel_id):
            raise ValueError("unknown peer")

        async def iter_dialogs(self):
            yield SimpleNamespace(id=CHANNEL_ID, is_channel=True, entity=SimpleNamespace(id=123),
                                  input_entity="resolved")

        async def iter_messages(self, peer):
            assert peer == "resolved"
            yield media(3)

    async def run():
        client = FreshClient([])
        assert await index_channel(client, CHANNEL_ID, tmp_path / "known.db") == 1
        with pytest.raises(ValueError, match="inaccessible"):
            await index_channel(client, CHANNEL_ID - 1, tmp_path / "unknown.db")

    asyncio.run(run())


def test_incremental_scan_keeps_old_files_and_uses_last_seen_message(tmp_path):
    class IncrementalClient(FakeClient):
        async def iter_messages(self, channel_id, *, min_id=0):
            assert min_id == (9 if self.incremental else 0)
            for message in self.messages:
                if message.id > min_id:
                    yield message

    async def run():
        db = tmp_path / "catalogue.db"
        client = IncrementalClient([media(4), SimpleNamespace(id=9, file=None)])
        client.incremental = False
        await index_channel(client, CHANNEL_ID, db)
        client.incremental = True
        client.messages = [media(10)]
        await index_channel(client, CHANNEL_ID, db, incremental=True)
        assert [row["id"] for row in await catalogue(db)] == [10, 4]

    asyncio.run(run())
