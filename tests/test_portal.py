import asyncio
from types import SimpleNamespace

import pytest
from aiohttp.test_utils import TestClient, TestServer
from telethon import errors, types, utils

from telegram_library.onboarding import Wizard
from telegram_library.portal import COOKIE, create_portal
from telegram_library.portal_store import PortalStore


class Telegram:
    channel = types.Channel(12, "Private films", types.ChatPhotoEmpty(), None, access_hash=1234)

    def __init__(self, session, *args, **options):
        self.session = session

    async def connect(self):
        pass

    async def disconnect(self):
        pass

    async def send_code_request(self, phone):
        return SimpleNamespace(phone_code_hash="challenge")

    async def sign_in(self, **values):
        if "code" in values:
            assert values["code"] == "56789"
            raise errors.SessionPasswordNeededError(None)
        assert values["password"] == "telegram-private-password"

    async def is_user_authorized(self):
        return True

    async def iter_dialogs(self):
        yield SimpleNamespace(id=utils.get_peer_id(self.channel), name=self.channel.title,
                              entity=self.channel, is_channel=True)

    async def get_messages(self, peer, **kwargs):
        msg = SimpleNamespace(id=55, file=True)
        return msg if "ids" in kwargs else [msg]

    async def get_input_entity(self, channel):
        assert channel == utils.get_peer_id(self.channel)
        return types.InputPeerChannel(12, 1234)

    async def get_entity(self, peer):
        return self.channel

    async def start(self, *, bot_token):
        assert bot_token == "42:private-token"

    async def get_me(self):
        return SimpleNamespace(id=42, bot=True, username="test_bot")

    async def iter_messages(self, peer):
        yield SimpleNamespace(id=55, document=SimpleNamespace(id=123),
                              file=SimpleNamespace(size=50, mime_type="video/mp4", name="A movie"))


def deploy(tmp_path):
    store = PortalStore(tmp_path / ".env", dict(WEB_USER="owner", WEB_PASSWORD_1="first",
                        WEB_PASSWORD_2="second", SETUP_SECRET="k"*32))
    wizard = Wizard(store, Telegram)
    return wizard, TestClient(TestServer(create_portal(store, wizard)))


headers = {"X-Library-Request":"1"}
creds = dict(username="owner", password1="first", password2="second")


async def signin(client):
    response = await client.post("/login", json=creds, headers=headers)
    assert response.status == 200
    cookie = response.cookies[COOKIE]
    assert cookie["secure"] and cookie["httponly"] and cookie["samesite"] == "Strict"
    client.session.headers["Cookie"] = f"{COOKIE}={cookie.value}"


def test_setup_restart_refresh_and_logout(tmp_path):
    async def run():
        wizard, client = deploy(tmp_path)
        async with client:
            assert (await client.get("/healthz")).status == 200
            assert (await client.get("/", allow_redirects=False)).headers["Location"] == "/login"
            assert (await client.post("/login", json=creds)).status == 403
            for key in creds:
                response = await client.post("/login", headers=headers, json={**creds,key:"wrong"})
                assert response.status == 401 and COOKIE not in response.cookies
            await signin(client)
            async with client.get("/watch/55", allow_redirects=False) as response:
                assert response.status == 302 and response.headers["Location"] == "/setup"
            assert (await client.get("/api/movie/55")).status == 409
            assert (await client.get("/", allow_redirects=False)).headers["Location"] == "/setup"
            async def step(action, fields):
                response = await client.post("/api/setup/"+action, json=fields, headers=headers)
                assert response.status == 200, await response.text()
                return await response.json()
            assert (await step("account", dict(api_id="123", title="My films", api_hash="private-hash",
                                               phone="+15550123456")))["step"] == "code"
            assert (await step("verify", {"code":"56789"}))["step"] == "two_factor"
            assert (await step("verify", {"two_factor":"telegram-private-password"}))["step"] == "channel"
            choices = await step("channels", {})
            assert choices["channels"][0]["name"] == "Private films"
            await step("channel", {"channel":str(choices["channels"][0]["id"])})
            assert (await step("bot", {"token":"42:private-token"}))["bots"] == {"42":"test_bot"}
            await step("finish", {})
            await wizard.job
            assert wizard.view()["step"] == "ready"
            assert wizard.view()["indexed"] == 1
            assert (await (await client.get("/api/movies")).json())[0]["title"] == "A movie"
        data = (tmp_path/"portal.db").read_bytes()
        for secret in (b"private-hash", b"private-token", b"telegram-private-password", b"+15550123456"):
            assert secret not in data
        wizard, client = deploy(tmp_path)
        async with client:
            await wizard.job
            await signin(client)
            assert (await client.get("/", allow_redirects=False)).status == 200
            assert (await client.get("/setup", allow_redirects=False)).headers["Location"] == "/"
            assert (await client.post("/api/setup/refresh", json={}, headers=headers)).status == 200
            await wizard.job
            assert (await client.post("/logout", json={}, headers=headers)).status == 200
            assert (await client.get("/api/movies")).status == 401

    asyncio.run(run())


def test_password_rotation_invalidates_saved_session(tmp_path):
    store = PortalStore(tmp_path / ".env", dict(WEB_USER="u", WEB_PASSWORD_1="a",
                        WEB_PASSWORD_2="b", SETUP_SECRET="x"*32))
    token = store.issue()
    store.db.close()
    changed = PortalStore(tmp_path / ".env", dict(WEB_USER="u", WEB_PASSWORD_1="a",
                          WEB_PASSWORD_2="c", SETUP_SECRET="x"*32))
    assert not changed.valid(token)
    changed.db.close()
