"""SQLite storage for the single-channel media catalogue."""

from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple

import re

import aiosqlite

DEFAULT_DB_PATH = Path("catalogue.db")


class Movie(NamedTuple):
    id: int
    title: str
    size: int
    mime: str
    document_id: int


@asynccontextmanager
async def _connect(db_path: str | Path):
    async with aiosqlite.connect(db_path) as connection:
        connection.row_factory = aiosqlite.Row
        yield connection


async def init(db_path: str | Path, channel_id: int) -> None:
    async with _connect(db_path) as connection:
        async with connection.execute("PRAGMA journal_mode=WAL") as cursor:
            await cursor.fetchone()
        await connection.execute("BEGIN IMMEDIATE")
        await connection.execute("CREATE TABLE IF NOT EXISTS source (singleton INTEGER PRIMARY KEY CHECK(singleton=1), channel_id INTEGER NOT NULL)")
        await connection.execute("INSERT OR IGNORE INTO source VALUES (1, ?)", (channel_id,))
        async with connection.execute("SELECT channel_id FROM source WHERE singleton=1") as cursor:
            if (await cursor.fetchone())[0] != channel_id:
                raise ValueError("Catalogue belongs to a different channel. Select a separate database.")
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                size INTEGER NOT NULL,
                mime TEXT NOT NULL
            )
        """)
        async with connection.execute("PRAGMA table_info(movies)") as cursor:
            columns = {row["name"] for row in await cursor.fetchall()}
        if "document_id" not in columns:
            await connection.execute("ALTER TABLE movies ADD COLUMN document_id INTEGER")
        await connection.execute("CREATE INDEX IF NOT EXISTS movies_title ON movies(title)")
        await connection.execute("CREATE TABLE IF NOT EXISTS scan_cursor (id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL)")
        await connection.commit()


@asynccontextmanager
async def replace_catalogue(db_path: str | Path, *, incremental=False):
    """Readers keep the previous WAL snapshot until the complete scan commits."""
    async with _connect(db_path) as connection:
        await connection.execute("BEGIN IMMEDIATE")
        if not incremental:
            await connection.execute("DELETE FROM movies")

        async def write_batch(movies: Sequence[Movie]):
            await connection.executemany(
                "INSERT OR REPLACE INTO movies (id,title,size,mime,document_id) VALUES (?,?,?,?,?)", movies
            )

        yield write_batch
        await connection.commit()


async def movie_details(db_path, movie_id):
    async with _connect(db_path) as connection:
        async with connection.execute(
            """SELECT m.id, m.title, m.mime,
                      (SELECT p.id FROM movies p WHERE p.document_id IS NOT NULL
                       AND p.mime='video/mp4' AND p.title='playback-' || m.id || '.mp4'
                       AND p.id > m.id ORDER BY p.id DESC LIMIT 1) AS playback_id
               FROM movies m WHERE m.id=? AND m.document_id IS NOT NULL""",
            (movie_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row is not None else None


async def get_movie(db_path: str | Path, movie_id: int) -> dict[str, int | str] | None:
    async with _connect(db_path) as connection:
        async with connection.execute(
            "SELECT id, title, size, mime, document_id FROM movies WHERE id = ? AND document_id IS NOT NULL", (movie_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row is not None else None


SERIES = re.compile(r"(?:^|[^a-z0-9])s[0-9]{1,3}[ ._-]*e[0-9]{1,4}(?![0-9])", re.I)


async def scan_cursor(db_path):
    async with _connect(db_path) as connection:
        async with connection.execute("SELECT message_id FROM scan_cursor WHERE id=1") as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None


async def save_cursor(db_path, message_id):
    async with _connect(db_path) as connection:
        await connection.execute("INSERT OR REPLACE INTO scan_cursor VALUES (1,?)", (message_id,))
        await connection.commit()


async def catalogue(db_path: str | Path, query: str = "", before: int | None = None,
                    *, kind="", saved=None, limit=200, playback=False) -> list[dict[str, int | str]]:
    async with _connect(db_path) as connection:
        await connection.create_function("casefold", 1, str.casefold)
        await connection.create_function("is_series", 1, lambda title: int(bool(SERIES.search(title))))
        async with connection.execute(
            """SELECT m.id, m.title, m.size, m.mime,
                      (SELECT p.id FROM movies p WHERE p.document_id IS NOT NULL
                       AND p.mime = 'video/mp4' AND p.title = 'playback-' || m.id || '.mp4'
                       AND p.id > m.id ORDER BY p.id DESC LIMIT 1) AS playback_id
               FROM movies m
               WHERE m.document_id IS NOT NULL AND (? IS NULL OR m.id < ?)
               AND (? = '' OR instr(casefold(m.title), ?) > 0)
               AND (? = '' OR (m.mime LIKE 'video/%' AND is_series(m.title) = ?))
               AND (? IS NULL OR m.id IN (SELECT value FROM json_each(?)))
               AND (NOT ? OR m.mime != 'video/mp4' OR m.title NOT GLOB 'playback-*.mp4'
                    OR NOT EXISTS (SELECT 1 FROM movies original
                        WHERE original.id = CAST(substr(m.title, 10) AS INTEGER)
                        AND original.document_id IS NOT NULL AND original.id < m.id
                        AND m.title = 'playback-' || original.id || '.mp4'))
               ORDER BY m.id DESC LIMIT ?""",
            (before, before, query, query.casefold(), kind, int(kind == "Series"),
             saved, saved, playback, limit),
        ) as cursor:
            rows = [dict(row) for row in await cursor.fetchall()]
        for row in rows:
            if not playback or row["playback_id"] is None:
                row.pop("playback_id")
        return rows


async def completed_catalogue(db_path, channel_id):
    if not Path(db_path).is_file():
        return False
    await init(db_path, channel_id)
    return await scan_cursor(db_path) is not None
