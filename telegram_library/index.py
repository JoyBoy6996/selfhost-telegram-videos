"""Index file metadata from channel history using a personal Telegram session."""

import argparse
import asyncio
from pathlib import Path
from mimetypes import guess_type

from telethon import TelegramClient

from telegram_library.config import ConfigError, load_index_settings
from telegram_library.db import DEFAULT_DB_PATH, Movie, init, replace_catalogue, save_cursor, scan_cursor

BINARY_MIME = "application/octet-stream"
BATCH_SIZE = 100


async def index_channel(client, channel_id: int, db_path: str | Path, *, progress=None, incremental=False) -> int:
    await init(db_path, channel_id)
    try:
        peer = await client.get_input_entity(channel_id)
    except ValueError:
        async for dialog in client.iter_dialogs():
            if dialog.id == channel_id or (dialog.is_channel and dialog.entity.id == channel_id):
                peer = dialog.input_entity
                break
        else:
            raise ValueError(f"Channel {channel_id} is inaccessible to the indexing session") from None
    movies = []
    indexed = 0
    scanned = 0
    checkpoint = await scan_cursor(db_path) if incremental else None
    options = {"min_id": checkpoint} if checkpoint is not None else {}
    newest = checkpoint or 0
    async with replace_catalogue(db_path, incremental=checkpoint is not None) as write_batch:
        async for message in client.iter_messages(peer, **options):
            newest = max(newest, message.id)
            scanned += 1
            if progress:
                progress(scanned, indexed + len(movies))
            file = message.file
            document = getattr(message, "document", None)
            if not document or not file or not file.size or file.size < 0:
                continue
            mime = file.mime_type or BINARY_MIME
            guessed = guess_type(file.name)[0] if file.name else None
            if guessed and (mime == BINARY_MIME or guessed.startswith("video/")):
                if not mime.startswith("video/"):
                    mime = guessed
            movies.append(Movie(
                message.id, file.name or f"File {message.id}", file.size, mime, document.id,
            ))
            if len(movies) == BATCH_SIZE:
                await write_batch(movies)
                indexed += len(movies)
                movies.clear()
        if movies:
            await write_batch(movies)
            indexed += len(movies)
    await save_cursor(db_path, newest)
    if progress:
        progress(scanned, indexed)
    return indexed


async def main(db_path: Path | None) -> None:
    settings = load_index_settings()
    session_dir = settings.data_dir / "sessions"
    session_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    async with TelegramClient(
        str(session_dir / "user"), settings.api_id, settings.api_hash,
    ) as client:
        count = await index_channel(client, settings.channel_id, db_path or settings.data_dir / DEFAULT_DB_PATH)
    print(f"Indexed {count} files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=None)
    args = parser.parse_args()
    try:
        asyncio.run(main(args.db))
    except ConfigError as exc:
        parser.exit(2, f"Configuration error: {exc}\n")
