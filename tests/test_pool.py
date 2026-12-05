from types import SimpleNamespace
import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from telethon.errors import FloodWaitError

from ready_app import POOL_KEY, create_app
from telegram_library.config import load_settings
from telegram_library.pool import Busy, Pool
from telegram_library.provision import channel_peer


class FakeClient:
    def __init__(self, session, api_id, api_hash, **options):
        self.session = Path(session).name
        self.options = options
        self.token = None
        self.disconnected = 0
        self.fail_resolution = False

    async def start(self, *, bot_token):
        self.token = bot_token

    async def get_me(self):
        return SimpleNamespace(bot=True, id=int(self.token.split(":")[0]))

    async def get_input_entity(self, channel_id):
        if self.fail_resolution:
            raise ValueError("missing peer")
        return self.session, channel_id

    async def disconnect(self):
        self.disconnected += 1


@pytest.fixture
def settings(tmp_path, credentials):
    return load_settings(tmp_path / ".env", credentials)


def test_application_defaults_to_real_pool(tmp_path, settings):
    app = create_app(settings=settings, db_path=tmp_path / "catalogue.db")
    assert isinstance(app[POOL_KEY], Pool)


def test_two_distinct_leases_and_immediate_rejection(tmp_path, settings):
    pool = Pool(settings, tmp_path, client_factory=FakeClient)

    async def run():
        await pool.start()
        try:
            async with pool.lease() as (first, first_peer):
                async with pool.lease() as (second, second_peer):
                    assert first.token == settings.bot_tokens[0]
                    assert second.token == settings.bot_tokens[1]
                    assert first_peer == ("bot_1", settings.channel_id)
                    assert second_peer == ("bot_2", settings.channel_id)
                    assert first.options == {
                        "receive_updates": False, "flood_sleep_threshold": 0, "request_retries": 1,
                    }
                    with pytest.raises(Busy) as error:
                        async with pool.lease():
                            pytest.fail("Third lease was admitted")
                    assert error.value.retry_after == 5
        finally:
            await pool.close()

    asyncio.run(run())


def test_slot_is_released_after_failure_and_cancellation(tmp_path, settings):
    pool = Pool(replace(settings, max_streams=1), tmp_path, client_factory=FakeClient)

    async def run():
        await pool.start()
        try:
            with pytest.raises(RuntimeError, match="stream failed"):
                async with pool.lease():
                    raise RuntimeError("stream failed")

            acquired = asyncio.Event()

            async def stream():
                async with pool.lease():
                    acquired.set()
                    await asyncio.Future()

            task = asyncio.create_task(stream())
            await acquired.wait()
            with pytest.raises(Busy):
                async with pool.lease():
                    pytest.fail("Configured stream cap was exceeded")
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            async with pool.lease():
                pass
        finally:
            await pool.close()

    asyncio.run(run())


def test_partial_start_keeps_healthy_worker_and_closes_clients(tmp_path, settings):
    clients = []

    def factory(*args, **kwargs):
        client = FakeClient(*args, **kwargs)
        client.fail_resolution = bool(clients)
        clients.append(client)
        return client

    pool = Pool(settings, tmp_path, client_factory=factory)

    async def run():
        await pool.start()
        assert pool.available()
        assert pool.stats()["unhealthy_workers"] == 1
        async with pool.lease() as (client, peer):
            assert client is clients[0]
            assert peer == ("bot_1", settings.channel_id)
        await pool.close()
        assert [client.disconnected for client in clients] == [1, 1]
        with pytest.raises(Busy):
            async with pool.lease():
                pytest.fail("Closed pool admitted a lease")

    asyncio.run(run())


def test_cooldown_blocks_all_bots_until_longest_wait_expires(tmp_path, settings):
    now = 100.0
    pool = Pool(settings, tmp_path, client_factory=FakeClient, clock=lambda: now)

    async def run():
        nonlocal now
        await pool.start()
        try:
            with pytest.raises(FloodWaitError):
                async with pool.lease():
                    with pytest.raises(FloodWaitError):
                        async with pool.lease():
                            raise FloodWaitError(request=None, capture=20)
                    with pytest.raises(Busy) as error:
                        async with pool.lease():
                            pytest.fail("Idle bot bypassed cooldown")
                    assert error.value.retry_after == 20
                    now = 105.5
                    raise FloodWaitError(request=None, capture=2)

            with pytest.raises(Busy) as error:
                async with pool.lease():
                    pytest.fail("Shorter wait replaced active cooldown")
            assert error.value.retry_after == 15
            now = 120.0
            async with pool.lease():
                pass
        finally:
            await pool.close()

    asyncio.run(run())


def test_provision_uses_cached_peer(tmp_path, settings):
    client = FakeClient(tmp_path / "bot_1", settings.api_id, settings.api_hash)
    assert asyncio.run(channel_peer(client, settings.channel_id, "bot_1")) == (
        "bot_1", settings.channel_id,
    )


def test_provision_waits_for_matching_channel_update(tmp_path, settings):
    class UpdateClient(FakeClient):
        def add_event_handler(self, handler, event):
            self.handler = handler
            self.listening.set()

        def remove_event_handler(self, handler):
            assert self.handler is handler
            self.handler = None

    class Post:
        def __init__(self, chat_id):
            self.chat_id = chat_id

        async def get_input_chat(self):
            return "resolved-peer"

    client = UpdateClient(tmp_path / "bot_1", settings.api_id, settings.api_hash)
    client.fail_resolution = True

    async def run():
        client.listening = asyncio.Event()
        task = asyncio.create_task(channel_peer(client, settings.channel_id, "bot_1"))
        await client.listening.wait()
        await client.handler(Post(-999))
        assert not task.done()
        await client.handler(Post(settings.channel_id))
        assert await task == "resolved-peer"
        assert client.handler is None

    asyncio.run(run())


@pytest.mark.parametrize("account", [SimpleNamespace(bot=False, id=1), SimpleNamespace(bot=True, id=15)])
def test_pool_rejects_wrong_session_before_peer_resolution(tmp_path, settings, account):
    class WrongClient(FakeClient):
        async def get_me(self):
            return account

        async def get_input_entity(self, channel_id):
            pytest.fail("unverified client attempted channel access")

    client = WrongClient(tmp_path / "bot_1", 123, "hash")
    pool = Pool(settings, tmp_path, client_factory=lambda *args, **kwargs: client)
    with pytest.raises(RuntimeError, match="configured bot"):
        asyncio.run(pool.start())
    assert client.disconnected == 1


def test_telethon_retries_migration_with_pool_options(settings, tmp_path):
    from unittest.mock import AsyncMock
    from telethon import TelegramClient, functions
    from telethon.errors import UserMigrateError

    async def run():
        def factory(session, api_id, api_hash, **options):
            client = TelegramClient(None, api_id, api_hash, **options)
            client._switch_dc = AsyncMock()
            sender = SimpleNamespace(send=AsyncMock(side_effect=[UserMigrateError(None, capture=2), True]))

            async def start(*, bot_token):
                assert await client._call(sender, functions.help.GetConfigRequest())
                client._switch_dc.assert_awaited_once_with(2)
                assert sender.send.await_count == 2

            client.start = start
            client.get_me = AsyncMock(return_value=SimpleNamespace(bot=True, id=1))
            client.get_input_entity = AsyncMock(return_value="peer")
            return client

        pool = Pool(replace(settings, bot_tokens=(settings.bot_tokens[0],)), tmp_path, client_factory=factory)
        await pool.start()
        await pool.close()

    asyncio.run(run())


def test_transient_worker_recovers_after_backoff(tmp_path, settings):
    now = 100.0
    clients = []
    def factory(*args, **kwargs):
        client = FakeClient(*args, **kwargs)
        client.fail_resolution = True
        clients.append(client)
        return client
    pool = Pool(settings, tmp_path, client_factory=factory, clock=lambda: now)
    async def run():
        nonlocal now
        await pool.start()
        try:
            assert not pool.available()
            with pytest.raises(Busy):
                async with pool.lease():
                    pytest.fail("Backoff bypassed")
            now += 2
            clients[0].fail_resolution = False
            async with pool.lease() as (client, peer):
                assert client is clients[0]
            assert pool.available()
        finally:
            await pool.close()
    asyncio.run(run())
