import asyncio
from telegram_library.db import completed_catalogue, init, save_cursor

def test_completed_catalogue_requires_checkpoint(tmp_path):
    async def run():
        path = tmp_path / "catalogue.db"
        assert not await completed_catalogue(path, -100123)
        await init(path, -100123)
        assert not await completed_catalogue(path, -100123)
        await save_cursor(path, 0)
        assert await completed_catalogue(path, -100123)
    asyncio.run(run())
