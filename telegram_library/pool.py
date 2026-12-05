"""Telegram bot sessions, stream admission, and shared throttling."""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import logging
import math
from pathlib import Path
import time

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.types import TypeInputPeer

from telegram_library.config import BotSettings, Settings

logger = logging.getLogger(__name__)


class UpstreamUnavailable(ConnectionError):
    """A Telegram network operation failed."""


class BotIdentityError(RuntimeError):
    """A session belongs to an unexpected account; never retry it automatically."""


class Busy(Exception):
    """The pool cannot admit another stream yet."""

    def __init__(self, retry_after: int, *, cooldown=False):
        super().__init__("Bot pool is temporarily unavailable")
        self.retry_after = retry_after
        self.cooldown = cooldown


def bot_sessions(settings: BotSettings, session_dir: Path) -> list[tuple[str, Path]]:
    return [(token, session_dir / f"bot_{int(token.partition(':')[0])}")
            for token in settings.bot_tokens]


async def start_verified_bot(client, token: str) -> None:
    await client.start(bot_token=token)
    account = await client.get_me()
    expected_id = int(token.partition(":")[0])
    if not account or not account.bot or account.id != expected_id:
        raise BotIdentityError(f"Session does not belong to configured bot {expected_id}")


@dataclass
class Worker:
    client: TelegramClient
    token: str = field(repr=False)
    session: Path
    peer: TypeInputPeer | None = None
    retry_at: float = 0
    failures: int = 0
    active: bool = False
    disabled: bool = False


class Pool:
    def __init__(
        self,
        settings: Settings,
        session_dir: Path | None = None,
        *,
        client_factory: Callable[..., TelegramClient] = TelegramClient,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._settings = settings
        self._session_dir = session_dir or settings.data_dir / "sessions"
        self._client_factory = client_factory
        self._clock = clock
        self._clients: list[TelegramClient] = []
        self._workers: list[Worker] = []
        self._ready = False
        self._cooldown_until = 0.0

        self._rejections = 0

    def stats(self):
        return {
            "active_streams": sum(w.active for w in self._workers),
            "workers": len(self._workers),
            "unhealthy_workers": sum(w.peer is None for w in self._workers),
            "busy_rejections": self._rejections,
            "cooldown_seconds": max(0, math.ceil(self._cooldown_until - self._clock())),
        }

    def worker_status(self):
        now = self._clock()
        return [{"worker": i + 1, "connected": w.peer is not None,
                 "active": w.active, "disabled": w.disabled, "failures": w.failures,
                 "retrySeconds": max(0, math.ceil(w.retry_at - now))}
                for i, w in enumerate(self._workers)]

    async def _connect(self, worker):
        await start_verified_bot(worker.client, worker.token)
        try:
            worker.peer = await worker.client.get_input_entity(self._settings.channel_id)
        except ValueError as exc:
            raise RuntimeError(f"Channel peer unavailable in {worker.session.name}") from exc

    def _backoff(self, worker):
        worker.peer = None
        worker.failures = min(worker.failures + 1, 7)
        worker.retry_at = self._clock() + min(60, 2 ** (worker.failures - 1))

    def _busy(self, delay, *, cooldown=False):
        self._rejections += 1
        return Busy(delay, cooldown=cooldown)

    async def start(self) -> None:
        if self._clients or self._ready:
            raise RuntimeError("Bot pool has already started")

        sessions = bot_sessions(self._settings, self._session_dir)
        self._session_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            for token, session in sessions:
                client = self._client_factory(
                    str(session), self._settings.api_id, self._settings.api_hash,
                    receive_updates=False, flood_sleep_threshold=0,
                    request_retries=1,
                )
                self._clients.append(client)
                worker = Worker(client, token, session)
                self._workers.append(worker)
                if self._cooldown_until > self._clock():
                    continue
                try:
                    await self._connect(worker)
                except BotIdentityError:
                    raise
                except (OSError, RuntimeError):
                    self._backoff(worker)
                except FloodWaitError as exc:
                    self._cooldown_until = self._clock() + exc.seconds
        except BaseException:
            await self.close()
            raise
        self._ready = True

    @asynccontextmanager
    async def lease(self):
        remaining = self._cooldown_until - self._clock()
        if remaining > 0:
            raise self._busy(math.ceil(remaining), cooldown=True)
        if not self._ready or sum(worker.active for worker in self._workers) >= self._settings.max_streams:
            raise self._busy(5)
        now = self._clock()
        eligible = [w for w in self._workers if not w.disabled and not w.active and w.retry_at <= now]
        worker = next((w for w in eligible if w.peer is not None), None)
        if worker is None:
            worker = next(iter(eligible), None)
        if worker is None:
            raise self._busy(5)

        # Check and reserve synchronously on the application's event loop.
        self._workers.remove(worker)
        self._workers.append(worker)
        worker.active = True
        try:
            if worker.peer is None:
                try:
                    await self._connect(worker)
                except OSError:
                    self._backoff(worker)
                    raise self._busy(max(1, math.ceil(worker.retry_at - self._clock())))
                except BotIdentityError:
                    worker.disabled = True
                    worker.peer = None
                    await worker.client.disconnect()
                    raise self._busy(5)
                except RuntimeError:
                    self._backoff(worker)
                    raise self._busy(max(1, math.ceil(worker.retry_at - self._clock())))
                if self._cooldown_until > self._clock():
                    raise self._busy(math.ceil(self._cooldown_until - self._clock()), cooldown=True)
            yield worker.client, worker.peer
            worker.failures = 0
        except UpstreamUnavailable:
            self._backoff(worker)
            raise
        except FloodWaitError as exc:
            self._cooldown_until = max(self._cooldown_until, self._clock() + exc.seconds)
            raise
        finally:
            worker.active = False

    def available(self):
        return self._ready and any(w.peer is not None for w in self._workers)

    async def close(self) -> None:
        self._ready = False
        clients, self._clients = self._clients, []
        self._workers.clear()
        results = await asyncio.gather(
            *(client.disconnect() for client in clients), return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                logger.warning("Bot session disconnect failed (%s)", type(result).__name__)
