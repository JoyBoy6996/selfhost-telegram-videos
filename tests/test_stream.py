import asyncio
import base64
from contextlib import asynccontextmanager
from types import SimpleNamespace

from aiohttp import ClientPayloadError
from aiohttp.test_utils import TestClient, TestServer
import pytest
from telethon.errors import FloodWaitError

from ready_app import create_app, login
from telegram_library.config import load_settings
from telegram_library.db import Movie, replace_catalogue
from telegram_library.index import index_channel
from telegram_library.pool import Busy, Pool
from telegram_library.stream import CHUNK_SIZE

MEDIA = (bytes(range(251)) * (CHUNK_SIZE * 3 // 251 + 1))[:CHUNK_SIZE * 3]
MOVIE_ID = 42


class FakeDownload:
    def __init__(self, data, offset, chunk_size):
        self.data = data
        self.offset = offset
        self.chunk_size = chunk_size
        self.reads = 0
        self.closed = False

    async def __anext__(self):
        if self.offset >= len(self.data):
            raise StopAsyncIteration
        chunk = self.data[self.offset:self.offset + self.chunk_size]
        self.offset += len(chunk)
        self.reads += 1
        return chunk

    async def close(self):
        self.closed = True


class FakeBot:
    def __init__(self, payload=MEDIA):
        self.payload = payload
        self.lookups = 0
        self.downloads = []

    async def get_messages(self, peer, *, ids):
        assert (peer, ids) == ("test-peer", MOVIE_ID)
        self.lookups += 1
        return SimpleNamespace(media="media", document=SimpleNamespace(id=99), file=SimpleNamespace(size=len(MEDIA)))

    def iter_download(self, media, *, offset, request_size, chunk_size):
        assert media == "media"
        assert request_size == chunk_size == CHUNK_SIZE
        assert offset % CHUNK_SIZE == 0
        iterator = FakeDownload(self.payload, offset, chunk_size)
        self.downloads.append((offset, iterator))
        return iterator


class FakePool:
    def __init__(self, bot):
        self.bot = bot
        self.acquisitions = 0
        self.active = 0

    def stats(self):
        return {"active_streams": self.active}

    async def start(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def lease(self):
        self.acquisitions += 1
        self.active += 1
        try:
            yield self.bot, "test-peer"
        finally:
            self.active -= 1


@asynccontextmanager
async def stream_client(tmp_path, credentials, bot, *, authenticated=True, pool=None):
    settings = load_settings(tmp_path / ".env", credentials)
    if pool is None:
        pool = FakePool(bot)
    db_path = tmp_path / "catalogue.db"
    app = create_app(settings=settings, db_path=db_path, pool=pool)
    async with TestClient(TestServer(app)) as client:
        if authenticated:
            await login(client, credentials)
        async with replace_catalogue(db_path) as write:
            await write([Movie(MOVIE_ID, "Test", len(MEDIA), "video/mp4", 99)])
        yield client, pool


def authorization(credentials, scheme="Basic"):
    user_password = f'{credentials["WEB_USER"]}:{credentials["WEB_PASSWORD_1"]}'
    return f"{scheme} {base64.b64encode(user_password.encode('utf-8')).decode('ascii')}"


@pytest.mark.parametrize(("range_value", "start", "stop", "status"), [
    (None, 0, len(MEDIA), 200),
    ("bytes=1000-1999", 1000, 2000, 206),
    ("bytes=0-0", 0, 1, 206),
    ("bytes=-13", len(MEDIA) - 13, len(MEDIA), 206),
    (f"bytes={len(MEDIA) - 17}-", len(MEDIA) - 17, len(MEDIA), 206),
    (f"bytes={len(MEDIA) - 1}-999999999", len(MEDIA) - 1, len(MEDIA), 206),
    (f"bytes={CHUNK_SIZE - 3}-{CHUNK_SIZE + 5}", CHUNK_SIZE - 3, CHUNK_SIZE + 6, 206),
    (f"bytes={CHUNK_SIZE + 4}-{CHUNK_SIZE + 13}", CHUNK_SIZE + 4, CHUNK_SIZE + 14, 206),
    ("bytes=-999999999", 0, len(MEDIA), 206),
])
def test_stream_returns_exact_bytes(tmp_path, credentials, range_value, start, stop, status):
    async def run():
        bot = FakeBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            headers = {"Range": range_value} if range_value is not None else {}
            async with client.get(f"/stream/{MOVIE_ID}", headers=headers) as response:
                assert response.status == status
                assert response.headers["Accept-Ranges"] == "bytes"
                assert response.headers["Content-Length"] == str(stop - start)
                assert response.headers["Content-Type"] == "video/mp4"
                expected = f"bytes {start}-{stop - 1}/{len(MEDIA)}" if status == 206 else None
                assert response.headers.get("Content-Range") == expected
                assert await response.read() == MEDIA[start:stop]

            offset, iterator = bot.downloads[0]
            assert offset == start // CHUNK_SIZE * CHUNK_SIZE
            assert iterator.reads == (stop - offset + CHUNK_SIZE - 1) // CHUNK_SIZE
            assert iterator.closed
            assert pool.acquisitions == 1
            assert pool.active == 0

    asyncio.run(run())


@pytest.mark.parametrize("headers", [
    {"Range": f"bytes={len(MEDIA)}-"},
    {"Range": "bytes=10-2"},
    {"Range": "bytes=-0"},
    {"Range": "bytes=-"},
    {"Range": "frames=1-2"},
    {"Range": "bytes=0-0,2-2"},
    [("Range", "bytes=0-0"), ("Range", "bytes=2-2")],
])
def test_invalid_range_never_acquires_bot(tmp_path, credentials, headers):
    async def run():
        bot = FakeBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get(f"/stream/{MOVIE_ID}", headers=headers) as response:
                assert response.status == 416
                assert response.headers["Content-Range"] == f"bytes */{len(MEDIA)}"
            assert pool.acquisitions == bot.lookups == 0
            assert bot.downloads == []

    asyncio.run(run())


def test_head_only_reads_catalogue_metadata(tmp_path, credentials):
    async def run():
        bot = FakeBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            for headers in ({}, {"Range": "bytes=0-0"}):
                async with client.head(f"/stream/{MOVIE_ID}", headers=headers) as response:
                    assert response.status == 200
                    assert response.headers["Content-Length"] == str(len(MEDIA))
                    assert "Content-Range" not in response.headers
                    assert await response.read() == b""
            assert pool.acquisitions == bot.lookups == 0
            assert bot.downloads == []

    asyncio.run(run())


@pytest.mark.parametrize(("payload", "status"), [(b"", 502), (MEDIA[:CHUNK_SIZE], 200)])
def test_short_upstream_closes_download_and_releases_lease(tmp_path, credentials, payload, status):
    async def run():
        bot = FakeBot(payload)
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get(f"/stream/{MOVIE_ID}") as response:
                assert response.status == status
                if status == 200:
                    with pytest.raises(ClientPayloadError):
                        await response.read()
                else:
                    await response.read()
            async with client.get("/api/metrics") as metrics:
                assert (await metrics.json())["incomplete_responses"] == int(status == 200)
            assert bot.downloads[0][1].closed
            assert pool.active == 0

    asyncio.run(run())


def test_authentication_challenges_before_route_or_bot_access(tmp_path, credentials):
    async def run():
        bot = FakeBot()
        async with stream_client(
            tmp_path, credentials, bot, authenticated=False,
        ) as (client, pool):
            async with client.get("/", allow_redirects=False) as response:
                assert response.status == 302 and response.headers["Location"] == "/login"
            for path in ("/api/movies", f"/stream/{MOVIE_ID}"):
                async with client.get(path, headers={"Authorization": authorization(credentials)}) as response:
                    assert response.status == 401
            assert pool.acquisitions == bot.lookups == 0
            await login(client, credentials)
            async with client.head(f"/stream/{MOVIE_ID}") as response:
                assert response.status == 200

    asyncio.run(run())


@pytest.mark.parametrize(("message", "status"), [
    (None, 404),
    (SimpleNamespace(media=None), 404),
    (SimpleNamespace(media="media", document=SimpleNamespace(id=100), file=SimpleNamespace(size=len(MEDIA))), 409),
    (SimpleNamespace(media="media", file=None), 409),
    (SimpleNamespace(media="media", file=SimpleNamespace(size=len(MEDIA) - 1)), 409),
])
def test_stream_checks_current_telegram_metadata(tmp_path, credentials, message, status):
    class MetadataBot(FakeBot):
        async def get_messages(self, peer, *, ids):
            return message

    async def run():
        bot = MetadataBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get(f"/stream/{MOVIE_ID}") as response:
                assert response.status == status
            assert bot.downloads == []
            assert pool.active == 0

    asyncio.run(run())


def test_unknown_catalogue_id_does_not_acquire_bot(tmp_path, credentials):
    async def run():
        bot = FakeBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get("/stream/987654321") as response:
                assert response.status == 404
            assert pool.acquisitions == bot.lookups == 0

    asyncio.run(run())


def test_saturation_returns_retry_after(tmp_path, credentials):
    class SaturatedPool(FakePool):
        @asynccontextmanager
        async def lease(self):
            raise Busy(5)
            yield

    async def run():
        bot = FakeBot()
        async with stream_client(
            tmp_path, credentials, bot, pool=SaturatedPool(bot),
        ) as (client, _):
            async with client.get(f"/stream/{MOVIE_ID}") as response:
                assert response.status == 503
                assert response.headers["Retry-After"] == "5"
            assert bot.lookups == 0

    asyncio.run(run())


@pytest.mark.parametrize("after_headers", [False, True])
def test_flood_wait_blocks_new_http_requests(tmp_path, credentials, after_headers):
    class FloodingDownload(FakeDownload):
        async def __anext__(self):
            if self.reads:
                raise FloodWaitError(request=None, capture=12)
            return await super().__anext__()

    class FloodingBot(FakeBot):
        async def start(self, *, bot_token):
            self.bot_id = int(bot_token.split(":")[0])

        async def get_me(self):
            return SimpleNamespace(bot=True, id=self.bot_id)

        async def disconnect(self):
            pass

        async def get_input_entity(self, channel_id):
            return "test-peer"

        async def get_messages(self, peer, *, ids):
            if not after_headers:
                self.lookups += 1
                raise FloodWaitError(request=None, capture=12)
            return await super().get_messages(peer, ids=ids)

        def iter_download(self, media, *, offset, request_size, chunk_size):
            iterator = FloodingDownload(self.payload, offset, chunk_size)
            self.downloads.append((offset, iterator))
            return iterator

    async def run():
        bot = FloodingBot()
        settings = load_settings(tmp_path / ".env", credentials)
        pool = Pool(
            settings, tmp_path / "sessions",
            client_factory=lambda *args, **kwargs: bot, clock=lambda: 100.0,
        )
        async with stream_client(tmp_path, credentials, bot, pool=pool) as (client, _):
            path = f"/stream/{MOVIE_ID}"
            async with client.get(path) as response:
                if after_headers:
                    assert response.status == 200
                    with pytest.raises(ClientPayloadError):
                        await response.read()
                    assert bot.downloads[0][1].closed
                else:
                    assert response.status == 503
                    assert response.headers["Retry-After"] == "12"
            async with client.get(path) as response:
                assert response.status == 503
                assert response.headers["Retry-After"] == "12"
            assert bot.lookups == 1

    asyncio.run(run())


def test_disconnect_cancels_upstream_and_releases_lease(tmp_path, credentials):
    class BlockingDownload(FakeDownload):
        async def __anext__(self):
            if self.reads:
                reading.set()
                await asyncio.Future()
            return await super().__anext__()

        async def close(self):
            await super().close()
            closed.set()

    class BlockingBot(FakeBot):
        def iter_download(self, media, *, offset, request_size, chunk_size):
            iterator = BlockingDownload(self.payload, offset, chunk_size)
            self.downloads.append((offset, iterator))
            return iterator

    async def run():
        bot = BlockingBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get(f"/stream/{MOVIE_ID}") as response:
                assert response.status == 200
                assert await response.content.readexactly(CHUNK_SIZE) == MEDIA[:CHUNK_SIZE]
                await asyncio.wait_for(reading.wait(), 2)
                assert pool.active == 1
                response.close()
                await asyncio.wait_for(closed.wait(), 2)
            assert bot.downloads[0][1].closed
            assert pool.active == 0

    reading = asyncio.Event()
    closed = asyncio.Event()
    asyncio.run(run())


def test_timeout_before_headers_returns_bad_gateway(tmp_path, credentials, monkeypatch):
    class SlowBot(FakeBot):
        async def get_messages(self, peer, *, ids):
            await asyncio.Future()

    monkeypatch.setattr("telegram_library.stream.IO_TIMEOUT", 0)

    async def run():
        bot = SlowBot()
        async with stream_client(tmp_path, credentials, bot) as (client, pool):
            async with client.get(f"/stream/{MOVIE_ID}") as response:
                assert response.status == 502
            assert pool.active == 0
            assert bot.downloads == []

    asyncio.run(run())


def test_indexed_movie_flows_from_player_catalogue_to_range(tmp_path, credentials):
    settings = load_settings(tmp_path / ".env", credentials)
    db_path = tmp_path / "catalogue.db"
    filename = "Test & sample.mp4"

    class FakeHistory:
        async def get_input_entity(self, channel_id):
            return channel_id

        async def iter_messages(self, channel_id):
            assert channel_id == settings.channel_id
            yield SimpleNamespace(
                id=MOVIE_ID, document=SimpleNamespace(id=99),
                file=SimpleNamespace(name=filename, mime_type="video/mp4", size=len(MEDIA)),
            )

    async def run():
        assert await index_channel(FakeHistory(), settings.channel_id, db_path) == 1
        bot = FakeBot()
        pool = FakePool(bot)
        app = create_app(settings=settings, db_path=db_path, pool=pool)
        async with TestClient(TestServer(app)) as client:
            await login(client, credentials)
            async with client.get("/") as response:
                assert response.status == 200
                assert response.content_type == "text/html"
                assert response.headers["Cache-Control"] == "private, no-store"
                html = await response.text()
                assert '<dialog id="detail"' in html
                assert 'href="/cinema/style.css"' in html
                assert 'src="/cinema/app.js"' in html

            async with client.get("/cinema/app.js") as response:
                assert response.status == 200
                script = await response.text()
                assert "api('/api/movies?' + params)" in script
                assert "'/stream/'" in script
                assert "'?download=1'" in script

            for path in ("/cinema/style.css", "/cinema/motion.js", "/cinema/art/orbit.svg"):
                async with client.get(path) as response:
                    assert response.status == 200
                    assert await response.read()

            async with client.get("/api/movies") as response:
                assert response.status == 200
                assert response.headers["Cache-Control"] == "private, no-store"
                entries = await response.json()
            assert entries == [
                {"id": MOVIE_ID, "title": filename, "size": len(MEDIA), "mime": "video/mp4"},
            ]
            assert pool.acquisitions == 0

            start = CHUNK_SIZE - 12
            end = CHUNK_SIZE + 12
            async with client.get(
                f"/stream/{entries[0]['id']}", headers={"Range": f"bytes={start}-{end}"},
            ) as response:
                assert response.status == 206
                assert response.headers["Content-Range"] == f"bytes {start}-{end}/{len(MEDIA)}"
                assert await response.read() == MEDIA[start:end + 1]
            assert pool.active == 0
            assert bot.downloads[0][1].closed

    asyncio.run(run())


def test_search_and_pagination_reach_oldest_title(tmp_path, credentials):
    async def run():
        async with stream_client(tmp_path, credentials, FakeBot()) as (client, _):
            async with replace_catalogue(tmp_path / "catalogue.db") as write:
                await write([Movie(i, "Straße" if i == 1 else "Other", 10, "video/mp4", i)
                             for i in range(1, 202)])
            first = await (await client.get("/api/movies")).json()
            assert len(first) == 200
            last = await (await client.get("/api/movies", params={"before": first[-1]["id"]})).json()
            search = await (await client.get("/api/movies", params={"q": "STRASSE"})).json()
            assert [movie["id"] for movie in last] == [1]
            assert search == last
            assert (await client.get("/api/movies?before=invalid")).status == 400

    asyncio.run(run())


@pytest.mark.parametrize(("mime", "suffix", "attachment"), [
    ("video/webm", "", False),
    ("video/x-matroska", "?download=1", True),
    ("text/html", "", True),
    ("application/octet-stream", "", True),
])
def test_non_mp4_ranges_and_safe_download_headers(tmp_path, credentials, mime, suffix, attachment):
    async def run():
        async with stream_client(tmp_path, credentials, FakeBot()) as (client, _):
            db_path = tmp_path / "catalogue.db"
            async with replace_catalogue(db_path) as write:
                await write([Movie(MOVIE_ID, "résumé.custom", len(MEDIA), mime, 99)])
            async with client.get(f"/stream/{MOVIE_ID}{suffix}", headers={"Range": "bytes=1-3"}) as response:
                assert response.status == 206
                assert await response.read() == MEDIA[1:4]
                assert response.content_type == ("application/octet-stream" if attachment else mime)
                assert response.headers.get("Content-Disposition") == (
                    "attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.custom" if attachment else None
                )
                assert response.headers["X-Content-Type-Options"] == "nosniff"
    asyncio.run(run())


def test_cinematic_pages_filter_full_catalogue_and_link_playback_copy(tmp_path, credentials):
    async def run():
        async with stream_client(tmp_path, credentials, FakeBot()) as (client, _):
            async with replace_catalogue(tmp_path / "catalogue.db") as write:
                await write([
                    Movie(1, "Only Series S01E02.mkv", 10, "video/x-matroska", 1),
                    Movie(51, "playback-1.mp4", 12, "video/mp4", 51),
                    *(Movie(i, f"Movie {i}", 10, "video/mp4", i) for i in range(2, 51)),
                ])
            async def page(**params):
                async with client.get("/api/movies", params={"view": "cinema", **params}) as response:
                    assert response.status == 200
                    return await response.json()

            first = await page()
            assert len(first) == 48 and first[0]["id"] == 50
            assert [row["id"] for row in await page(before=first[-1]["id"])] == [2, 1]
            filtered = await page(kind="Series", q="only")
            assert filtered == [{"id": 1, "title": "Only Series S01E02.mkv", "size": 10,
                                 "mime": "video/x-matroska", "playback_id": 51}]
            assert await page(saved="1") == filtered
            assert await page(saved="") == []
    asyncio.run(run())


def test_watch_route_reload_and_prepared_copy_identity(tmp_path, credentials):
    async def run():
        async with stream_client(tmp_path, credentials, FakeBot(), authenticated=False) as (client, _):
            path = f"/watch/{MOVIE_ID}"
            api_path = f"/api/movie/{MOVIE_ID}"
            async with client.get(path, allow_redirects=False) as response:
                assert response.status == 302
                assert response.headers["Location"] == "/login"
            assert (await client.get(api_path)).status == 401
            assert (await client.get("/cinema/style.css")).status == 200
            await login(client, credentials)
            async with replace_catalogue(tmp_path / "catalogue.db") as write:
                await write([
                    Movie(MOVIE_ID, "Original.mkv", len(MEDIA), "video/x-matroska", 99),
                    Movie(MOVIE_ID + 1, f"playback-{MOVIE_ID}.mp4", 100, "video/mp4", 100),
                ])
            for _ in range(2):
                async with client.get(path) as response:
                    assert response.status == 200
                    assert "/cinema/watch.js" in await response.text()
            async with client.get(api_path) as response:
                assert await response.json() == {
                    "id": MOVIE_ID, "title": "Original.mkv", "mime": "video/x-matroska",
                    "playback_id": MOVIE_ID + 1, "metadata": {},
                }
            async with client.get(f"/stream/{MOVIE_ID}?download=1",
                                  headers={"Range": "bytes=1-3"}) as response:
                assert response.status == 206
                assert "Original.mkv" in response.headers["Content-Disposition"]
                assert await response.read() == MEDIA[1:4]
            assert (await client.get("/watch/999999")).status == 404
            assert (await client.get("/api/movie/999999")).status == 404
    asyncio.run(run())
