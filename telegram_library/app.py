"""Private media library entry point."""
from pathlib import Path

from aiohttp import web

from telegram_library.db import catalogue
from telegram_library.grouping import group_rows, select_groups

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
    kind = request.query.get("kind", "")
    if kind not in {"", "Movie", "Series"}:
        raise web.HTTPBadRequest(text="Invalid catalogue filter")
    saved = request.query.get("saved")
    if saved is not None:
        import json
        values = saved.split(",") if saved else []
        if any(not value.isascii() or not value.isdecimal() or len(value) > 18 for value in values):
            raise web.HTTPBadRequest(text="Invalid saved IDs")
        saved = json.dumps([int(value) for value in values])
    cinema = request.query.get("view") == "cinema"
    if request.query.get("grouped") == "1":
        rows = await catalogue(request.app[DATABASE_PATH_KEY], limit=-1, playback=True)
        groups = group_rows(rows)
        import json
        sort = request.query.get("sort", "newest")
        quality = request.query.get("quality", "")
        language = request.query.get("language", "")
        year = request.query.get("year", "")
        try:
            offset = int(request.query.get("offset", "0"))
            if not 0 <= offset <= 1000000 or sort not in {"newest", "oldest", "az", "za"}:
                raise ValueError
            if quality not in {"", "480p", "720p", "1080p", "2160p", "4k"} or language not in {"", "telugu", "hindi", "tamil", "english", "malayalam", "kannada"}:
                raise ValueError
            if year and (len(year) != 4 or not year.isascii() or not year.isdecimal()):
                raise ValueError
        except ValueError:
            raise web.HTTPBadRequest(text="Invalid library filter") from None
        entries = select_groups(groups, request.query.get("q", "")[:256], before, kind,
                                set(json.loads(saved)) if saved is not None else None,
                                sort=sort, quality=quality, language=language, year=year, offset=offset)
        return web.json_response(entries, headers=PRIVATE_HEADERS)
    entries = await catalogue(request.app[DATABASE_PATH_KEY], request.query.get("q", ""), before,
                              kind=kind, saved=saved, limit=48 if cinema else 200, playback=cinema)
    return web.json_response(entries, headers=PRIVATE_HEADERS)


def create_app():
    from telegram_library.portal import create_portal
    from telegram_library.portal_store import PortalStore
    store = PortalStore()
    if not store.env_mode:
        store.db.close()
        raise ValueError('Run python -m telegram_library.env_setup and configure deployment environment variables first')
    return create_portal(store)
