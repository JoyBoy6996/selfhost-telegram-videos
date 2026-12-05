"""SQLite storage for the single-channel media catalogue."""

from collections.abc import Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import NamedTuple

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
        await connection.commit()


@asynccontextmanager
async def replace_catalogue(db_path: str | Path):
    """Readers keep the previous WAL snapshot until the complete scan commits."""
    async with _connect(db_path) as connection:
        await connection.execute("BEGIN IMMEDIATE")
        await connection.execute("DELETE FROM movies")

        async def write_batch(movies: Sequence[Movie]):
            await connection.executemany(
                "INSERT INTO movies (id,title,size,mime,document_id) VALUES (?,?,?,?,?)", movies
            )

        yield write_batch
        await connection.commit()


async def get_movie(db_path: str | Path, movie_id: int) -> dict[str, int | str] | None:
    async with _connect(db_path) as connection:
        async with connection.execute(
            "SELECT id, title, size, mime, document_id FROM movies WHERE id = ? AND document_id IS NOT NULL", (movie_id,)
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row is not None else None


async def catalogue(db_path: str | Path, query: str = "", before: int | None = None) -> list[dict[str, int | str]]:
    async with _connect(db_path) as connection:
        await connection.create_function("casefold", 1, str.casefold)
        async with connection.execute(
            """SELECT id, title, size, mime FROM movies
               WHERE document_id IS NOT NULL AND (? IS NULL OR id < ?)
               AND (? = '' OR instr(casefold(title), ?) > 0)
               ORDER BY id DESC LIMIT 200""", (before, before, query, query.casefold())
        ) as cursor:
            return [dict(row) for row in await cursor.fetchall()]
