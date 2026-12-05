"""Private media library entry point."""
import logging
import os
from pathlib import Path

from aiohttp import web

from db import catalogue

DATABASE_PATH_KEY = web.AppKey("database_path", Path)
PLAYER_PAGE = Path(__file__).resolve().with_name("static") / "index.html"
PRIVATE_HEADERS = {"Cache-Control": "private, no-store"}


async def home(request: web.Request) -> web.FileResponse:
    return web.FileResponse(PLAYER_PAGE, headers=PRIVATE_HEADERS)


async def movies(request: web.Request) -> web.Response:
    before = request.query.get("before")
    if before is not None:
        try:
            before = int(before)
            if not 0 < before < 2**63:
                raise ValueError
        except ValueError:
            raise web.HTTPBadRequest(text="Invalid catalogue cursor") from None
    entries = await catalogue(request.app[DATABASE_PATH_KEY], request.query.get("q", ""), before)
    return web.json_response(entries, headers=PRIVATE_HEADERS)


def create_app():
    from portal import create_portal
    from portal_store import PortalStore
    return create_portal(PortalStore())


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    try:
        application = create_app()
    except ValueError as exc:
        raise SystemExit(f"Portal startup failed: {exc}") from None
    web.run_app(application, host="0.0.0.0" if os.getenv("RENDER") or os.getenv("PORT") else "127.0.0.1",
                port=int(os.getenv("PORT", "8080")), handler_cancellation=True)
