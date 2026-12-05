"""Cookie-authenticated Render application and first-run setup routes."""
import asyncio
import secrets
import hashlib
import shutil
from collections import Counter, deque, OrderedDict
from pathlib import Path
import time

from aiohttp import web
from telethon import errors

from telegram_library.app import DATABASE_PATH_KEY, PRIVATE_HEADERS, home, movies
from telegram_library.db import movie_details
from telegram_library.metadata import Metadata
from telegram_library.onboarding import Wizard
from telegram_library.stream import stream

STATIC = Path(__file__).resolve().parent / "static"
COOKIE = "__Host-library"


def create_portal(store, wizard=None, *, metadata=None):
    wizard = wizard or Wizard(store)
    metadata = metadata or Metadata(store.omdb_key, store.imdb_overrides)
    metadata.enable_cache(store.directory)
    env_mode = getattr(store, 'env_mode', False)
    if metadata and hasattr(store, 'tmdb_token'):
        metadata.tmdb_token = store.tmdb_token
    attempts = deque()
    clients = OrderedDict()
    counters = Counter(incomplete_responses=0)
    external = {}
    from telegram_library.monitor import Monitor
    monitor = Monitor()
    started = time.monotonic()
    catalogue_snapshot = None
    store.db.execute('CREATE TABLE IF NOT EXISTS playback_progress (media_id INTEGER PRIMARY KEY, position REAL NOT NULL, duration REAL NOT NULL, updated REAL NOT NULL)')
    store.db.commit()

    def result(value, status=200):
        return web.json_response(value, status=status, headers=PRIVATE_HEADERS)

    async def security_headers(request, response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'")
        response.headers.setdefault("Cache-Control", "private, no-store")

    @web.middleware
    async def guard(request, handler):
        if request.method == "POST":
            if request.headers.get("Sec-Fetch-Site") == "cross-site":
                return result({"error": "Invalid request."}, 403)
            # Cross-origin forms cannot set this header; the service grants no CORS access.
            if request.headers.get("X-Library-Request") != "1" or request.content_type != "application/json":
                return result({"error": "Invalid request."}, 403)
        public = {"/healthz", "/readyz", "/login", "/cinema/experience.css", "/cinema/style.css", "/cinema/library.css", "/cinema/spatial.css", "/cinema/spatial.js", "/cinema/motion.js", "/cinema/art/orbit.svg"}
        if request.path.startswith('/external/') and request.method in {'GET', 'HEAD'}:
            return await handler(request)
        if request.path not in public and not store.valid(request.cookies.get(COOKIE)):
            if request.path in {"/", "/setup"} or request.path.startswith("/watch/"):
                raise web.HTTPFound("/login")
            return result({"error": "Sign in again."}, 401)
        return await handler(request)

    app = web.Application(middlewares=[guard], client_max_size=16384)
    app.on_response_prepare.append(security_headers)
    app[DATABASE_PATH_KEY] = wizard.db

    async def login(request):
        if request.method in {"GET", "HEAD"}:
            if store.valid(request.cookies.get(COOKIE)):
                raise web.HTTPFound("/")
            return web.FileResponse(STATIC / "login.html", headers=PRIVATE_HEADERS)
        now = time.monotonic()
        while attempts and attempts[0] <= now - 60:
            attempts.popleft()
        # Do not trust arbitrary forwarded headers. Render's proxy may share a peer.
        peer = request.remote or "unknown"
        bucket = clients.setdefault(peer, deque())
        clients.move_to_end(peer)
        while len(clients) > 2048:
            clients.popitem(last=False)
        while bucket and bucket[0] <= now - 60:
            bucket.popleft()
        if len(attempts) >= 120 or len(bucket) >= 15:
            response = result({"error": "Too many attempts. Try again in a minute."}, 429)
            response.headers["Retry-After"] = "60"
            return response
        attempts.append(now)
        bucket.append(now)
        try:
            form = await request.json()
        except ValueError:
            form = {}
        if not isinstance(form, dict) or not store.matches(form):
            return result({"error": "Invalid credentials."}, 401)
        response = result({"next": "/"})
        if store.valid(request.cookies.get(COOKIE)):
            store.logout(request.cookies[COOKIE])
            external.clear()
        response.set_cookie(COOKIE, store.issue(), secure=True, httponly=True, samesite="Strict", path="/", max_age=86400)
        return response

    async def logout(request):
        store.logout(request.cookies[COOKIE])
        external.clear()
        response = result({"next": "/login"})
        response.set_cookie(COOKIE, "", max_age=0, secure=True, httponly=True, samesite="Strict", path="/")
        return response

    async def root(request):
        if wizard.state["step"] != "ready":
            raise web.HTTPFound("/setup")
        return await home(request)

    async def setup(request):
        if wizard.state["step"] == "ready":
            raise web.HTTPFound("/")
        return web.FileResponse(STATIC / ("startup.html" if env_mode else "setup.html"), headers=PRIVATE_HEADERS)

    async def status(request):
        return result({**wizard.view(), "environmentManaged": env_mode})

    async def action(request):
        name = request.match_info["name"]
        if env_mode and name != "refresh":
            return result({"error":"Configuration is managed locally through environment variables."}, 403)
        if wizard.lock.locked():
            return result({"error": "A setup request is already running."}, 409)
        async with wizard.lock:
            step = wizard.view()["step"]
            permitted = {"account": {"account"}, "code": {"verify", "resend"}, "two_factor": {"verify", "resend"},
                         "channel": {"channels", "channel"}, "bots": {"bot", "remove", "finish"},
                         "indexing": {"refresh"}, "ready": {"refresh", "manage_bots"}}
            if not (env_mode and name == "refresh") and name not in permitted.get(step, set()):
                return result({"error": "Reload to continue from the current setup step."}, 409)
            if time.monotonic() < wizard.retry_at:
                return result({"error": "Telegram requested a wait. Try again later."}, 429)
            try:
                form = await request.json()
                if not isinstance(form, dict) or any(not isinstance(v, str) for v in form.values()):
                    raise ValueError
                if name == "resend":
                    if time.monotonic() - wizard.last_code < 60:
                        return result({"error": "Wait a minute before requesting a new code."}, 429)
                    wizard.challenge = None
                elif name == "channels":
                    return result({"channels": await wizard.channels()})
                elif name == "manage_bots":
                    await wizard.manage_bots()
                elif name == "remove":
                    wizard.state["bots"].pop(form["id"], None)
                    wizard.save()
                elif name in {"finish", "refresh"}:
                    if not wizard.state["bots"]:
                        return result({"error": "Add a verified bot first."}, 400)
                    if name == "finish":
                        wizard.save("indexing")
                    wizard.launch()
                else:
                    await getattr(wizard, name)(form)
                    wizard.error = ""
            except errors.FloodWaitError as exc:
                wizard.retry_at = time.monotonic() + exc.seconds
                return result({"error": f"Telegram requested a wait of {exc.seconds} seconds."}, 429)
            except (errors.RPCError, ValueError, KeyError, RuntimeError, OSError) as exc:
                # Third-party exceptions may contain submitted values.
                if isinstance(exc, errors.AuthKeyUnregisteredError) and name in {"channel", "channels"}:
                    wizard.save("account")
                return result({"error": f"Could not complete this step ({type(exc).__name__}). Check the details and retry."}, 400)
            return result(wizard.view())

    async def title_details(request):
        watch = request.path.startswith("/watch/")
        if wizard.state["step"] != "ready":
            if watch:
                raise web.HTTPFound("/setup")
            raise web.HTTPConflict(text="Complete setup first.")
        raw_id = request.match_info["id"]
        if len(raw_id) > 19 or not 0 < int(raw_id) < 2**63:
            raise web.HTTPNotFound()
        row = await movie_details(wizard.db, int(raw_id))
        if row is None:
            raise web.HTTPNotFound()
        if watch:
            return web.FileResponse(STATIC / "watch.html", headers=PRIVATE_HEADERS)
        row["metadata"] = (await metadata.resolve(row)) if request.query.get("metadata") != "0" else {}
        return result(row)

    async def progress(request):
        import math
        raw = request.match_info["id"]
        if len(raw) > 19 or not 0 < int(raw) < 2**63:
            raise web.HTTPNotFound()
        mid = int(raw)
        if wizard.state["step"] != "ready" or not await movie_details(wizard.db, mid):
            raise web.HTTPNotFound()
        if request.method == "GET":
            row = store.db.execute("SELECT position,duration FROM playback_progress WHERE media_id=?", (mid,)).fetchone()
            return result({"position": row[0], "duration": row[1]} if row else {})
        try:
            form = await request.json()
            position, duration = float(form["position"]), float(form["duration"])
            if not (math.isfinite(position) and math.isfinite(duration) and 0 <= position <= duration <= 604800 and duration > 0):
                raise ValueError()
        except (ValueError, TypeError, KeyError, OverflowError):
            return result({"error":"Invalid playback progress"}, 400)
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO playback_progress VALUES (?,?,?,?)", (mid, position, duration, time.time()))
        return result({"saved": True})

    async def history(request):
        rows = store.db.execute("SELECT media_id,position,duration,updated FROM playback_progress WHERE position >= 5 ORDER BY updated DESC LIMIT 100").fetchall()
        entries = []
        if wizard.state["step"] == "ready":
            for mid, position, duration, updated in rows:
                row = await movie_details(wizard.db, mid)
                if row:
                    entries.append({**row, "position": position, "duration": duration, "updated": updated})
        return result(entries)

    async def clear_history(request):
        with store.db:
            store.db.execute("DELETE FROM playback_progress")
        return result({"cleared": True})

    async def variants(request):
        from telegram_library.db import catalogue
        from telegram_library.grouping import group_rows
        raw = request.match_info["id"]
        if len(raw) > 19 or not 0 < int(raw) < 2**63 or wizard.state["step"] != "ready":
            raise web.HTTPNotFound()
        mid = int(raw)
        for group in group_rows(await catalogue(wizard.db, limit=-1, playback=True)):
            current = next((f for f in group["files"] if f["id"] == mid), None)
            if current:
                return result([f for f in group["files"] if (f["season"], f["episode"], f["part"]) == (current["season"], current["episode"], current["part"]) and (f["mime"].startswith("video/") or f.get("playback_id"))])
        return result([])

    async def metadata_status(request):
        return result(await metadata.diagnostics())

    async def metadata_override(request):
        if wizard.state["step"] != "ready":
            raise web.HTTPConflict()
        raw_id = request.match_info["id"]
        if len(raw_id) > 19 or not 0 < int(raw_id) < 2**63:
            raise web.HTTPNotFound()
        row = await movie_details(wizard.db, int(raw_id))
        if row is None:
            raise web.HTTPNotFound()
        from telegram_library.metadata import IMDB
        form = await request.json()
        value = form.get("imdb", "") if isinstance(form, dict) else ""
        if not isinstance(value, str) or not IMDB.fullmatch(value):
            return result({"error": "Enter a valid IMDb title ID."}, 400)
        if len(metadata.manual) >= 512 and raw_id not in metadata.manual:
            return result({"error": "Manual match limit reached."}, 409)
        metadata.manual[raw_id] = value.lower()
        return result({"metadata": await metadata.resolve(row)})

    async def library(request):
        if wizard.state["step"] != "ready":
            raise web.HTTPConflict(text="Complete setup first.")
        if request.path == "/api/movies":
            return await movies(request)
        if not wizard.pool:
            raise web.HTTPServiceUnavailable(headers={"Retry-After": "3"})
        if request.path == "/api/metrics":
            return result({**wizard.pool.stats(), **counters})
        return await stream(request, pool=wizard.pool, db_path=wizard.db, counters=counters)

    async def external_link(request):
        raw = request.match_info["id"]
        if len(raw) > 19 or not 0 < int(raw) < 2**63 or wizard.state["step"] != "ready":
            raise web.HTTPNotFound()
        if not await movie_details(wizard.db, int(raw)):
            raise web.HTTPNotFound()
        now = time.monotonic()
        for key, value in list(external.items()):
            if value[1] <= now:
                external.pop(key, None)
        if len(external) >= 32:
            return result({"error": "Too many active external links. Try again later."}, 429)
        token = secrets.token_urlsafe(32)
        external[hashlib.sha256(token.encode()).digest()] = (int(raw), now + 14400, store.digest(request.cookies[COOKIE]))
        return result({"path": "/external/" + raw + "/" + token, "expiresIn": 14400})

    async def external_stream(request):
        token = request.match_info["token"]
        raw = request.match_info["id"]
        if len(raw) > 19 or len(token) != 43:
            raise web.HTTPNotFound()
        record = external.get(hashlib.sha256(token.encode()).digest())
        if not record or record[0] != int(raw) or record[1] <= time.monotonic():
            raise web.HTTPNotFound()
        if not store.valid_digest(record[2]):
            external.pop(hashlib.sha256(token.encode()).digest(), None)
            raise web.HTTPNotFound()
        return await library(request)

    async def revoke_external(request):
        external.clear()
        return result({"revoked": True})

    async def compatibility(request):
        raw = request.match_info["id"]
        if len(raw) > 19 or not 0 < int(raw) < 2**63 or wizard.state["step"] != "ready":
            raise web.HTTPNotFound()
        row = await movie_details(wizard.db, int(raw))
        if not row:
            raise web.HTTPNotFound()
        return result({"prepared": row.get("playback_id"), "mode": "prepared" if row.get("playback_id") else "original"})

    async def admin_page(request):
        return web.FileResponse(STATIC / "admin.html", headers=PRIVATE_HEADERS)

    async def admin_status(request):
        from telegram_library.db import catalogue
        from telegram_library.grouping import group_rows
        disk = shutil.disk_usage(store.directory)
        nonlocal catalogue_snapshot
        now = time.monotonic()
        if catalogue_snapshot is None or now - catalogue_snapshot[0] >= 60 or catalogue_snapshot[1] != wizard.state["step"]:
            rows = await catalogue(wizard.db, limit=-1, playback=True) if wizard.state["step"] == "ready" else []
            groups = group_rows(rows)
            catalogue_snapshot = (now, wizard.state["step"], len(rows), sum(g["kind"] == "Movie" for g in groups), sum(g["kind"] == "Series" for g in groups))
        _, _, files, movie_count, series_count = catalogue_snapshot
        stats = wizard.pool.stats() if wizard.pool else {}
        return result({"uptime": int(time.monotonic() - started),
                       "step": wizard.state["step"], "indexing": bool(wizard.job and not wizard.job.done()),
                       "scanned": wizard.scanned, "indexed": wizard.indexed,
                       "files": files, "movies": movie_count, "series": series_count,
                       "resources": monitor.sample(counters),
                       "storageFree": disk.free, "storageTotal": disk.total,
                       "externalLinks": sum(v[1] > time.monotonic() for v in external.values()),
                       "metrics": {**stats, **counters},
                       "workers": wizard.pool.worker_status() if wizard.pool else []})

    async def revoke_sessions(request):
        with store.db:
            store.db.execute("DELETE FROM sessions")
        external.clear()
        response = result({"next": "/login"})
        response.del_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="Strict")
        return response

    async def health(request):
        return web.Response(text="ok")

    async def readiness(request):
        ready = wizard.state["step"] == "ready" and wizard.pool is not None and wizard.pool.available()
        return web.Response(text="ready" if ready else "not ready", status=200 if ready else 503,
                            headers=PRIVATE_HEADERS)

    async def lifecycle(application):
        if wizard.state["step"] in {"indexing", "ready"}:
            wizard.launch(index=wizard.state["step"] == "indexing" or wizard.state.get("refresh_pending", False))
        periodic = asyncio.create_task(wizard.auto_index())
        try:
            yield
        finally:
            periodic.cancel()
            await asyncio.gather(periodic, return_exceptions=True)
            await metadata.close()
            await wizard.close()
            store.db.close()

    app.cleanup_ctx.append(lifecycle)
    app.router.add_get("/healthz", health)
    app.router.add_get("/admin", admin_page)
    app.router.add_get("/api/admin/status", admin_status)
    app.router.add_post("/api/admin/revoke-sessions", revoke_sessions)
    app.router.add_post(r"/api/external/{id:[0-9]+}", external_link)
    app.router.add_post("/api/external/revoke", revoke_external)
    app.router.add_get(r"/external/{id:[0-9]+}/{token:[A-Za-z0-9_-]+}", external_stream)
    app.router.add_get(r"/api/compatibility/{id:[0-9]+}", compatibility)
    app.router.add_get("/readyz", readiness)
    app.router.add_get("/login", login)
    app.router.add_post("/login", login)
    app.router.add_post("/logout", logout)
    app.router.add_get("/", root)
    app.router.add_get("/setup", setup)
    app.router.add_get("/api/status", status)
    app.router.add_get("/api/metadata/status", metadata_status)
    app.router.add_get("/api/history", history)
    app.router.add_post("/api/history/clear", clear_history)
    app.router.add_get(r"/api/progress/{id:[0-9]+}", progress)
    app.router.add_post(r"/api/progress/{id:[0-9]+}", progress)
    app.router.add_get(r"/api/variants/{id:[0-9]+}", variants)
    app.router.add_post(r"/api/metadata/{id:[0-9]+}", metadata_override)
    app.router.add_get(r"/watch/{id:[0-9]+}", title_details)
    app.router.add_get(r"/api/movie/{id:[0-9]+}", title_details)
    app.router.add_static("/cinema/", STATIC / "cinema")
    app.router.add_post("/api/setup/{name}", action)
    for path in ("/api/movies", "/api/metrics", r"/stream/{id:\d+}"):
        app.router.add_get(path, library)
    return app
