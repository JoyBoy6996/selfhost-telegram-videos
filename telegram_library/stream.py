"""Serve Telegram media as bounded HTTP byte streams."""

import asyncio
from contextlib import asynccontextmanager
import logging
from pathlib import Path
import re
from urllib.parse import quote

from aiohttp import web
from telethon.errors import FloodWaitError

from telegram_library.db import get_movie
from telegram_library.pool import Busy, UpstreamUnavailable

CHUNK_SIZE = 512 * 1024
IO_TIMEOUT = 30
RANGE_PATTERN = re.compile(r"bytes=([0-9]*)-([0-9]*)", re.IGNORECASE)
logger = logging.getLogger(__name__)


def byte_range(value: str | None, size: int) -> tuple[int, int, int]:
    if size <= 0:
        raise ValueError("Media size must be positive")
    if value is None:
        return 0, size - 1, 200

    match = RANGE_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError("Expected a single byte range")
    first, last = match.groups()
    if not first:
        suffix = int(last)
        if suffix <= 0:
            raise ValueError("Suffix length must be positive")
        return max(0, size - suffix), size - 1, 206

    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    if start > end:
        raise ValueError("Byte range is unsatisfiable")
    return start, end, 206


@asynccontextmanager
async def download(bot, media, offset: int):
    iterator = bot.iter_download(
        media, offset=offset, request_size=CHUNK_SIZE, chunk_size=CHUNK_SIZE,
    )
    try:
        yield iterator
    finally:
        await iterator.close()


async def read_upstream(awaitable):
    try:
        async with asyncio.timeout(IO_TIMEOUT):
            return await awaitable
    except (OSError, StopAsyncIteration) as exc:
        raise UpstreamUnavailable("Telegram read failed") from exc


async def stream(request: web.Request, *, db_path: Path, pool, counters) -> web.StreamResponse:
    raw_id = request.match_info["id"].lstrip("0")
    if not raw_id or len(raw_id) > 19 or int(raw_id) > 2**63 - 1:
        raise web.HTTPNotFound()
    movie = await get_movie(db_path, int(raw_id))
    if movie is None:
        raise web.HTTPNotFound()

    size = movie["size"]
    is_head = request.method == "HEAD"
    values = request.headers.getall("Range", ())
    try:
        if not is_head and len(values) > 1:
            raise ValueError("Expected a single Range header")
        value = values[0] if values and not is_head else None
        start, end, status = byte_range(value, size)
    except ValueError:
        raise web.HTTPRequestRangeNotSatisfiable(
            headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
        ) from None

    mime = movie["mime"]
    attachment = request.query.get("download") == "1" or not re.fullmatch(r"video/[a-z0-9.+_-]+", mime)
    remaining = end - start + 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Type": "application/octet-stream" if attachment else mime,
        "X-Content-Type-Options": "nosniff",
        "Content-Length": str(remaining),
        "Cache-Control": "private, no-store",
    }
    if attachment:
        filename = movie["title"].replace("\\", "/").rsplit("/", 1)[-1]
        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    if is_head:
        return web.Response(headers=headers)

    response = web.StreamResponse(status=status, headers=headers)
    try:
        async with pool.lease() as (bot, peer):
            message = await read_upstream(bot.get_messages(peer, ids=movie["id"]))
            if not message or not message.media:
                raise web.HTTPNotFound()
            if (not message.file or message.file.size != size or not message.document
                    or message.document.id != movie["document_id"]):
                raise web.HTTPConflict()

            offset = start // CHUNK_SIZE * CHUNK_SIZE
            skip = start - offset
            async with download(bot, message.media, offset) as iterator:
                while remaining:
                    chunk = await read_upstream(anext(iterator))
                    data = chunk[skip:skip + remaining]
                    if not data:
                        raise UpstreamUnavailable("Telegram returned an incomplete download")
                    skip = 0
                    async with asyncio.timeout(IO_TIMEOUT):
                        if not response.prepared:
                            await response.prepare(request)
                        await response.write(data)
                    remaining -= len(data)
                    counters["bytes_sent"] = counters.get("bytes_sent", 0) + len(data)
        await response.write_eof()
    except Exception as exc:
        expected = (
            Busy, FloodWaitError, web.HTTPException, ConnectionError, TimeoutError,
            StopAsyncIteration,
        )
        if not isinstance(exc, expected):
            logger.exception("Telegram stream failed")
        if response.prepared:
            if request.transport is not None:
                request.transport.close()
            return response
        if isinstance(exc, web.HTTPException):
            raise
        if isinstance(exc, (Busy, FloodWaitError)):
            delay = exc.retry_after if isinstance(exc, Busy) else exc.seconds
            state = ("cooldown" if isinstance(exc, FloodWaitError) or getattr(exc, "cooldown", False)
                     else "busy")
            raise web.HTTPServiceUnavailable(
                headers={"Retry-After": str(delay), "X-Stream-State": state},
            ) from exc
        raise web.HTTPBadGateway() from exc
    finally:
        if response.prepared and remaining:
            counters["incomplete_responses"] += 1
    return response
