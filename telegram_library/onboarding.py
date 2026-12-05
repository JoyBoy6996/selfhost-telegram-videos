"""Telegram onboarding and single-instance background catalogue jobs."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
import time

from telethon import TelegramClient, errors, types, utils
from telethon.sessions import StringSession

from telegram_library.config import BotSettings, _tokens
from telegram_library.db import init, completed_catalogue
from telegram_library.index import index_channel
from telegram_library.pool import Pool, start_verified_bot
from telegram_library.provision import channel_peer

class SavedSession(StringSession):
    """Persist the account-specific channel peer alongside the encrypted auth key."""
    def __init__(self, record):
        super().__init__(record.get("session"))
        self.record = record

    def get_input_entity(self, key):
        if self.record.get("channel_id") == key and "access_hash" in self.record:
            return types.InputPeerChannel(utils.resolve_id(key)[0], self.record["access_hash"])
        return super().get_input_entity(key)


class Wizard:
    def __init__(self, store, client_type=TelegramClient):
        self.store = store
        self.state = store.load()
        self.client_type = client_type
        self.db = store.directory / "catalogue.db"
        self.pool = None
        self.job = None
        self.challenge = None
        self.lock = asyncio.Lock()
        self.error = ""
        self.scanned = self.indexed = 0
        self.retry_at = 0
        self.last_code = 0
        self.failures = 0

    def client(self, record, **options):
        return self.client_type(SavedSession(record), self.state["api_id"], self.state["api_hash"],
                                flood_sleep_threshold=0, request_retries=1, **options)

    @asynccontextmanager
    async def connected(self, record, **options):
        client = self.client(record, **options)
        try:
            await client.connect()
            yield client
        finally:
            await client.disconnect()

    def save(self, step=None):
        if step:
            self.state["step"] = step
        self.store.save(self.state)

    def view(self):
        return dict(step=self.challenge["step"] if self.challenge else self.state["step"],
                    title=self.state.get("title", ""), bots={k:v["name"] for k,v in self.state["bots"].items()},
                    running=self.job is not None and not self.job.done(), scanned=self.scanned,
                    indexed=self.indexed, error=self.error, online=self.pool is not None)

    async def account(self, form):
        now = time.monotonic()
        if self.last_code and now - self.last_code < 60:
            raise ValueError("Wait a minute before requesting another code.")
        api_id = int(form["api_id"])
        title, api_hash, phone = (form[k].strip() for k in ("title", "api_hash", "phone"))
        if api_id <= 0 or not title or not api_hash or not phone:
            raise ValueError("Enter the title, API ID, API hash and phone number.")
        self.state.update(api_id=api_id, api_hash=api_hash, title=title)
        async with self.connected({}) as client:
            sent = await client.send_code_request(phone)
            self.challenge = dict(phone=phone, hash=sent.phone_code_hash, session=client.session.save(),
                                  step="code", expires=now+600)
        self.last_code = now

    async def verify(self, form):
        pending = self.challenge
        if not pending or pending["expires"] <= time.monotonic():
            self.challenge = None
            raise ValueError("The code challenge expired. Request a new code.")
        async with self.connected(pending) as client:
            try:
                if pending["step"] == "code":
                    await client.sign_in(phone=pending["phone"], code=form["code"],
                                         phone_code_hash=pending["hash"])
                else:
                    await client.sign_in(password=form["two_factor"])
            except errors.SessionPasswordNeededError:
                pending.update(step="two_factor", session=client.session.save())
                return
            except errors.PhoneCodeExpiredError:
                self.challenge = None
                raise ValueError("The code expired. Request a new one.") from None
            self.state["user"] = {"session": client.session.save()}
            self.challenge = None
            self.save("channel")

    async def channels(self):
        async with self.connected(self.state["user"]) as client:
            return [dict(id=d.id, name=d.name) async for d in client.iter_dialogs() if d.is_channel]

    async def channel(self, form):
        target = form["channel"].strip()
        async with self.connected(self.state["user"]) as client:
            if target.startswith("@"):
                entity = await client.get_entity(target)
            else:
                matches = [d.entity async for d in client.iter_dialogs()
                           if d.is_channel and (str(d.id) == target or d.name == target)]
                if len(matches) != 1:
                    raise ValueError("Choose a unique channel from the list or enter its marked ID.")
                entity = matches[0]
            if not isinstance(entity, types.Channel):
                raise ValueError("Choose a channel you can access.")
            channel_id = utils.get_peer_id(entity)
            history = await client.get_messages(entity, limit=1)
            await init(self.db, channel_id)
            self.state.update(channel_id=channel_id, username=entity.username,
                              sample=history[0].id if history else None)
            self.state["user"].update(channel_id=channel_id, access_hash=entity.access_hash)
            self.save("bots")

    async def bot(self, form):
        token, = _tokens({"BOT_TOKENS": form["token"].strip()})
        identifier = str(int(token.partition(":")[0]))
        record = {"token": token}
        channel_id = self.state["channel_id"]
        async with self.connected(record) as client:
            await start_verified_bot(client, token)
            peer = (await client.get_input_entity(self.state["username"]) if self.state.get("username")
                    else await channel_peer(client, channel_id, f"bot_{identifier}"))
            if utils.get_peer_id(peer) != channel_id:
                raise ValueError("The bot resolved a different channel.")
            account = await client.get_me()
            record.update(session=client.session.save(), channel_id=channel_id,
                          access_hash=peer.access_hash, name=account.username or identifier)
        async with self.connected(record, receive_updates=False) as client:
            await start_verified_bot(client, token)
            peer = await client.get_input_entity(channel_id)
            await client.get_entity(peer)
            if self.state["sample"] and not await client.get_messages(peer, ids=self.state["sample"]):
                raise ValueError("The bot cannot read the selected channel message.")
        self.state["bots"][identifier] = record
        self.save()

    async def activate(self):
        if self.pool is not None:
            return
        state = self.state
        settings = RuntimeSettings(state["api_id"], state["api_hash"], state["channel_id"],
                               self.store.directory, tuple(b["token"] for b in state["bots"].values()), self.store.limit)
        def factory(path, api_id, api_hash, **options):
            record = state["bots"][path.rsplit("bot_", 1)[1]]
            return self.client(record, receive_updates=False)
        pool = Pool(settings, client_factory=factory)
        await pool.start()
        self.pool = pool

    async def manage_bots(self):
        if self.job and not self.job.done():
            raise ValueError("Wait for the current job to finish.")
        if self.pool and self.pool.stats()["active_streams"]:
            raise ValueError("Wait for active streams to finish.")
        self.save("bots")
        if self.pool:
            await self.pool.close()
            self.pool = None

    def launch(self, index=True, *, incremental=False):
        if self.job and not self.job.done():
            return
        if index:
            self.state["refresh_pending"] = True
            self.save()
        self.error = ""
        self.job = asyncio.create_task(self.run(index, incremental=incremental))

    async def run(self, index, *, incremental=False):
        try:
            await self.activate()
        except Exception as exc:
            self.error = f"Bot startup failed ({type(exc).__name__}). Verify or replace the affected token."
            self.save("indexing" if getattr(self.store, "env_mode", False) else "bots")
            return
        if not index:
            return
        if getattr(self.store, "env_mode", False):
            try:
                await init(self.db, self.state["channel_id"])
            except Exception as exc:
                self.error = f"Catalogue initialization failed ({type(exc).__name__}). Check DATA_DIR and channel configuration."
                return
        if getattr(self.store, "env_mode", False) and self.state["step"] == "indexing":
            if await completed_catalogue(self.db, self.state["channel_id"]):
                self.save("ready")
                incremental = True
        self.scanned = self.indexed = 0
        def progress(scanned, indexed):
            self.scanned, self.indexed = scanned, indexed
        try:
            async with self.connected(self.state["user"]) as client:
                if not await client.is_user_authorized():
                    raise errors.AuthKeyUnregisteredError(None)
                await index_channel(client, self.state["channel_id"], self.db, progress=progress, incremental=incremental)
            if not incremental:
                self.state["last_full_scan"] = time.time()
            self.state.pop("refresh_pending", None)
            self.save("ready")
            self.failures = 0
        except errors.FloodWaitError as exc:
            self.retry_at = max(self.retry_at, time.monotonic() + exc.seconds)
            self.error = f"Telegram paused indexing for {exc.seconds} seconds."
        except (errors.AuthKeyUnregisteredError, errors.SessionRevokedError):
            await self.pool.close()
            self.pool = None
            self.error = "Telegram authorization expired. Reconnect the account."
            self.save("indexing" if getattr(self.store, "env_mode", False) else "account")
        except Exception as exc:
            self.error = f"Indexing stopped ({type(exc).__name__}). Retry the scan."

    async def auto_index(self):
        while True:
            await asyncio.sleep(30)
            if self.lock.locked() or (self.job and not self.job.done()) or time.monotonic() < self.retry_at:
                continue
            step = self.state["step"]
            if step == "indexing" and getattr(self.store, "env_mode", False):
                self.failures += 1
                self.retry_at = time.monotonic() + min(300, 15 * 2 ** min(self.failures, 5))
                self.launch()
            elif step == "ready":
                now = time.monotonic()
                if now < getattr(self, "_next_sync", 0):
                    continue
                self._next_sync = now + 300
                recent_full = time.time() - self.state.get("last_full_scan", 0) < 86400
                self.launch(incremental=recent_full)

    async def close(self):
        if self.job:
            self.job.cancel()
            await asyncio.gather(self.job, return_exceptions=True)
        if self.pool:
            await self.pool.close()
            self.pool = None


@dataclass(frozen=True)
class RuntimeSettings(BotSettings):
    max_streams: int
