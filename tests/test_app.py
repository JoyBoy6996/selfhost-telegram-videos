import asyncio

from aiohttp import web
import pytest

from telegram_library.app import DATABASE_PATH_KEY
from ready_app import POOL_KEY, SETTINGS_KEY, create_app
from telegram_library.config import load_settings
from telegram_library.db import catalogue


class FakePool:
    def __init__(self, fail_start=False):
        self.events = []
        self.fail_start = fail_start

    async def start(self):
        self.events.append("start")
        if self.fail_start:
            raise RuntimeError("pool startup failed")

    async def close(self):
        self.events.append("close")


@pytest.mark.parametrize("fail_start", [False, True])
def test_application_lifecycle(tmp_path, credentials, fail_start):
    settings = load_settings(tmp_path / ".env", credentials)
    pool = FakePool(fail_start)
    db_path = tmp_path / "catalogue.db"
    app = create_app(settings=settings, pool=pool, db_path=db_path)

    assert app[SETTINGS_KEY] is settings
    assert app[POOL_KEY] is pool
    assert app[DATABASE_PATH_KEY] == db_path
    assert pool.events == []

    async def run():
        runner = web.AppRunner(app)
        try:
            if fail_start:
                with pytest.raises(RuntimeError, match="pool startup failed"):
                    await runner.setup()
            else:
                await runner.setup()
                assert pool.events == ["start"]
                assert await catalogue(db_path) == []
        finally:
            await runner.cleanup()

    asyncio.run(run())
    assert pool.events == ["start", "close"]
