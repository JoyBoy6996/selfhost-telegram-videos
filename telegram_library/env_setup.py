"""Generate deployment secrets locally; never print session strings."""
import asyncio
import getpass
import json
import os
from pathlib import Path
import secrets
import tempfile
from types import SimpleNamespace

from dotenv import dotenv_values, set_key
from telegram_library.config import DEFAULT_ENV, _tokens
from telegram_library.onboarding import Wizard

async def configure():
    os.umask(0o077)
    old = dotenv_values(DEFAULT_ENV, interpolate=False)
    def ask(key, label, secret=False, default=""):
        previous = old.get(key) or default
        value = (getpass.getpass if secret else input)(label + (" [Enter to retain]" if previous else "") + ": ")
        return value or previous
    values = {}
    for key, label, secret, default in [
        ("WEB_USER", "Website username", False, ""),
        ("WEB_PASSWORD_1", "Website password 1", True, ""),
        ("WEB_PASSWORD_2", "Website password 2", True, ""),
        ("TITLE", "Library title", False, "Telegram Streaming"),
        ("API_ID", "Telegram API ID", False, ""),
        ("API_HASH", "Telegram API hash", True, ""),
        ("CHANNEL_ID", "Channel marked ID or @username", False, ""),
        ("BOT_TOKENS", "Bot tokens (comma separated)", True, ""),
        ("TMDB_ACCESS_TOKEN", "TMDB access token (optional)", True, ""),
        ("OMDB_API_KEY", "OMDb API key (optional)", True, ""),
    ]:
        values[key] = ask(key, label, secret, default)
    if not all(values[k] for k in ("WEB_USER","WEB_PASSWORD_1","WEB_PASSWORD_2","TITLE","API_ID","API_HASH","CHANNEL_ID","BOT_TOKENS")):
        raise ValueError("Required configuration missing")
    tokens = _tokens(values)
    with tempfile.TemporaryDirectory() as directory:
        store = SimpleNamespace(directory=Path(directory), load=lambda: {"step":"account","bots":{}}, save=lambda state: None)
        wizard = Wizard(store)
        wizard.state.update(api_id=int(values["API_ID"]), api_hash=values["API_HASH"], title=values["TITLE"])
        if wizard.state["api_id"] <= 0:
            raise ValueError("API_ID must be positive")
        async with wizard.connected({}) as client:
            await client.start(phone=lambda: input("Telegram phone: "), code_callback=lambda: getpass.getpass("Telegram code: "), password=lambda: getpass.getpass("Telegram 2FA password: "))
            wizard.state["user"] = {"session":client.session.save()}
        await wizard.channel({"channel":values["CHANNEL_ID"]})
        for token in tokens:
            await wizard.bot({"token":token})
        state = wizard.state
        values.update(CHANNEL_ID=str(state["channel_id"]), SESSION_STRING=state["user"]["session"],
                      CHANNEL_ACCESS_HASH=str(state["user"]["access_hash"]),
                      BOT_SESSIONS=json.dumps(state["bots"], separators=(",",":")),
                      SETUP_SECRET=old.get("SETUP_SECRET") or secrets.token_urlsafe(48))
    fd, path = tempfile.mkstemp(dir=DEFAULT_ENV.parent, prefix=".env.")
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as out:
            for key,value in old.items():
                if value is not None and key not in values:
                    values[key]=value
        for key,value in values.items():
            set_key(path,key,value,quote_mode="always")
        os.replace(path,DEFAULT_ENV)
    finally:
        if os.path.exists(path):
            os.unlink(path)
    print("Configuration verified and saved to .env. Import it privately into your deployment environment.")

if __name__ == "__main__":
    try:
        asyncio.run(configure())
    except (Exception, KeyboardInterrupt) as exc:
        raise SystemExit("Setup failed (" + type(exc).__name__ + "). Existing .env was not replaced.") from None
