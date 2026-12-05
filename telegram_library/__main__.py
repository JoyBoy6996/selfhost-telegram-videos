"""Run the web service with python -m telegram_library."""
import logging
import os

from aiohttp import web

from telegram_library.app import create_app

os.umask(0o077)
logging.basicConfig(level=logging.INFO)
try:
    application = create_app()
except ValueError as exc:
    raise SystemExit(f"Portal startup failed: {exc}") from None
web.run_app(application, host="0.0.0.0" if os.getenv("RENDER") or os.getenv("PORT") else "127.0.0.1",
            port=int(os.getenv("PORT", "8080")), handler_cancellation=True, access_log=None)
