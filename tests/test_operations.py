import asyncio
import base64
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer
from telethon.errors import FloodWaitError

from telegram_library.app import PLAYER_PAGE
from ready_app import create_app, login
from telegram_library.config import ConfigError, load_bot_settings, load_index_settings, load_settings
from telegram_library.pool import Busy, Pool, UpstreamUnavailable
from telegram_library import provision


def test_command_configuration_and_stable_paths(tmp_path, credentials, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("DATA_DIR=state\n")
    index_env = {k: credentials[k] for k in ("API_ID", "API_HASH", "CHANNEL_ID")}
    expected = tmp_path / "state"
    assert load_index_settings(env_file, index_env).data_dir == expected
    monkeypatch.chdir(tmp_path.parent)
    bot_env = {**index_env, "BOT_TOKENS": "1:secret"}
    assert load_bot_settings(env_file, bot_env).data_dir == expected
    assert load_settings(env_file, credentials).data_dir == expected
    for invalid in ("broken", "a:token", "0:token", "1:first,01:second"):
        with pytest.raises(ConfigError, match="BOT_TOKENS"):
            load_bot_settings(env_file, {**index_env, "BOT_TOKENS": invalid})


def test_provision_reopens_persisted_peer_then_server_uses_it(tmp_path, credentials, monkeypatch):
    settings = load_settings(tmp_path / ".env", {**credentials, "BOT_TOKENS": "1:token"})
    store = {}
    clients = []

    class Client:
        def __init__(self, filename, *args, receive_updates=True, **kwargs):
            self.filename = filename
            self.updates = receive_updates
            self.closed = False
            clients.append(self)

        async def start(self, **kwargs):
            pass

        async def get_me(self):
            return SimpleNamespace(id=1, bot=True)

        async def get_input_entity(self, channel_id):
            if self.updates:
                return "peer"
            return store[self.filename]

        async def get_messages(self, peer, ids):
            assert peer == "peer" and ids == 7
            assert clients[0].closed
            return SimpleNamespace(file=True)

        async def disconnect(self):
            if self.updates:
                store[self.filename] = "peer"
            self.closed = True

    monkeypatch.setattr(provision, "load_bot_settings", lambda: settings)
    monkeypatch.setattr(provision, "TelegramClient", Client)

    async def run():
        await provision.main(7)
        monkeypatch.chdir(tmp_path.parent)
        pool = Pool(settings, client_factory=Client)
        await pool.start()
        async with pool.lease() as (_, peer):
            assert peer == "peer"
        await pool.close()
        assert [client.updates for client in clients] == [True, False, False]
        assert {Path(c.filename) for c in clients} == {tmp_path / "sessions" / "bot_1"}
        assert all(c.closed for c in clients)

    asyncio.run(run())


def test_worker_recovery_rotation_and_metrics(tmp_path, credentials):
    settings = load_settings(tmp_path / ".env", credentials)
    now = 0
    attempts = {}

    class Client:
        def __init__(self, path, *args, **kwargs):
            self.id = int(Path(path).name.split("_")[1])

        async def start(self, **kwargs):
            attempts[self.id] = attempts.get(self.id, 0) + 1
            if self.id == 1 and attempts[self.id] == 1:
                raise ConnectionError()

        async def get_me(self):
            return SimpleNamespace(id=self.id, bot=True)

        async def get_input_entity(self, channel_id):
            return self.id

        async def disconnect(self):
            pass

    async def run():
        nonlocal now
        pool = Pool(settings, client_factory=Client, clock=lambda: now)
        app = create_app(settings=settings, pool=pool, db_path=tmp_path / "catalogue.db")
        async with TestClient(TestServer(app)) as client:
            assert (await client.get("/api/metrics")).status == 401
            await login(client, credentials)
            async def metrics():
                async with client.get("/api/metrics") as r:
                    return await r.json()

            async with pool.lease() as (_, peer):
                assert peer == 2
                assert (await metrics())["active_streams"] == 1
                assert (await metrics())["unhealthy_workers"] == 1
                with pytest.raises(Busy):
                    async with pool.lease():
                        pytest.fail()
            now = 1
            async with pool.lease() as (_, peer):
                assert peer == 1
            with pytest.raises(UpstreamUnavailable):
                async with pool.lease() as (_, peer):
                    assert peer == 2
                    raise UpstreamUnavailable()
            with pytest.raises(FloodWaitError):
                async with pool.lease() as (_, peer):
                    assert peer == 1
                    raise FloodWaitError(None, capture=12)
            assert (await metrics())["cooldown_seconds"] == 12
            assert (await metrics())["busy_rejections"] == 1
            now = 13
            async with pool.lease() as (_, peer):
                assert peer == 2
            assert (await metrics())["unhealthy_workers"] == 0
            assert (await metrics())["active_streams"] == 0

    asyncio.run(run())


def test_player_html_contract():
    class Controls(HTMLParser):
        def handle_starttag(self, tag, attrs):
            elements.append((tag, dict(attrs)))

    elements = []
    Controls().feed(PLAYER_PAGE.read_text())
    controls = {attrs["id"]: (tag, attrs) for tag, attrs in elements if "id" in attrs}
    assert "player" not in controls
    assert controls["detail"][1]["aria-labelledby"] == "detailTitle"
    assert controls["detailImdb"][0] == "a"
    elements.clear()
    Controls().feed(PLAYER_PAGE.with_name("watch.html").read_text())
    assert any(tag == "video" and {"controls", "playsinline"} <= attrs.keys()
               and "autoplay" not in attrs for tag, attrs in elements)
    assert controls["search"][1]["aria-label"] == "Search catalogue"
    assert controls["cards"][1]["class"] == "cards"
    assert controls["download"][0] == "a"
    assert controls["status"][1]["role"] == "status"
    assert all(controls[key][0] == "button" for key in ("heroPlay", "manageBots", "logout"))
