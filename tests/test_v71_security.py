import asyncio
from aiohttp.test_utils import TestClient, TestServer
from telegram_library.portal_store import PortalStore
from telegram_library.portal import create_portal

def test_session_digest_revocation(tmp_path, credentials):
    env = dict(credentials, SETUP_SECRET="s"*40, WEB_PASSWORD_1="first", WEB_PASSWORD_2="second", WEB_USER="viewer")
    store = PortalStore(tmp_path / ".env", env)
    try:
        token = store.issue()
        digest = store.digest(token)
        assert store.valid(token)
        assert store.valid_digest(digest)
        assert not store.valid("invalid")
        store.logout(token)
        assert not store.valid_digest(digest)
        token = store.issue()
        with store.db:
            store.db.execute("UPDATE sessions SET expires=0")
        assert not store.valid_digest(store.digest(token))
    finally:
        store.db.close()

def test_security_headers_and_cross_site_rejection(tmp_path, credentials):
    env = dict(credentials, SETUP_SECRET="s"*40, WEB_PASSWORD_1="first", WEB_PASSWORD_2="second", WEB_USER="viewer")
    async def run():
        store = PortalStore(tmp_path / ".env", env)
        async with TestClient(TestServer(create_portal(store))) as client:
            async with client.get("/healthz") as response:
                assert response.status == 200
                assert response.headers["X-Frame-Options"] == "DENY"
                assert response.headers["Referrer-Policy"] == "no-referrer"
            async with client.get("/api/admin/status") as response:
                assert response.status == 401
            async with client.post("/login", json={}, headers={"X-Library-Request":"1", "Sec-Fetch-Site":"cross-site"}) as response:
                assert response.status == 403
    asyncio.run(run())
