"""Start a preconfigured library through the production HTTP routes in tests."""
from aiohttp import web

from telegram_library.db import init
from telegram_library.onboarding import Wizard
from telegram_library.pool import Pool
from telegram_library.portal import COOKIE, create_portal
from telegram_library.portal_store import PortalStore

POOL_KEY = web.AppKey("test_pool", object)
SETTINGS_KEY = web.AppKey("test_settings", object)


def create_app(*, settings, db_path, pool=None):
    pool = pool or Pool(settings)
    store = PortalStore(settings.data_dir / ".env", {
        "WEB_USER": settings.web_user, "WEB_PASSWORD_1": settings.web_password_1,
        "WEB_PASSWORD_2": settings.web_password_2, "SETUP_SECRET": "s"*32,
    })
    wizard = Wizard(store)
    wizard.state.update(step="ready", title="Test library")
    wizard.pool = pool
    wizard.db = db_path
    app = create_portal(store, wizard)
    app[POOL_KEY] = pool
    app[SETTINGS_KEY] = settings

    async def resources(application):
        await init(db_path, settings.channel_id)
        try:
            await pool.start()
            yield
        finally:
            if wizard.pool:
                await pool.close()
                wizard.pool = None

    app.cleanup_ctx.insert(0, resources)
    return app


async def login(client, credentials):
    async with client.post("/login", json={
        "username": credentials["WEB_USER"], "password1": credentials["WEB_PASSWORD_1"],
        "password2": credentials["WEB_PASSWORD_2"],
    }, headers={"X-Library-Request":"1"}) as response:
        assert response.status == 200
        client.session.headers["Cookie"] = f"{COOKIE}={response.cookies[COOKIE].value}"
