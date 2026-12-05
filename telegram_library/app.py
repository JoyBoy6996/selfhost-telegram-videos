"""Private media library entry point."""
from pathlib import Path

from aiohttp import web

from telegram_library.db import catalogue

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
    from telegram_library.portal import create_portal
    from telegram_library.portal_store import PortalStore
    return create_portal(PortalStore())
