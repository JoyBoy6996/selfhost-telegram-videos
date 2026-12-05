"""Deployment credentials, encrypted setup state, and revocable browser sessions."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time

from Crypto.Cipher import AES
from telegram_library.config import DEFAULT_ENV, _required, _values
from telegram_library.metadata import IMDB


class PortalStore:
    def __init__(self, env_file=DEFAULT_ENV, environ=None):
        env = _values(env_file, environ)
        self.env_mode = bool(env.get("SESSION_STRING"))
        self.env_state = None
        if self.env_mode:
            from telegram_library.config import _tokens
            from telethon.sessions import StringSession
            api_id = int(_required(env, "API_ID"))
            channel = int(_required(env, "CHANNEL_ID"))
            session = _required(env, "SESSION_STRING")
            if api_id <= 0 or channel >= 0 or not StringSession(session).auth_key:
                raise ValueError("Invalid Telegram environment configuration")
            bots = json.loads(_required(env, "BOT_SESSIONS"))
            tokens = _tokens(env)
            if not isinstance(bots, dict) or set(bots) != {str(int(t.split(":")[0])) for t in tokens}:
                raise ValueError("BOT_SESSIONS must match BOT_TOKENS; rerun local setup")
            for token in tokens:
                record = bots[str(int(token.split(":")[0]))]
                if record.get("token") != token or record.get("channel_id") != channel or not StringSession(record["session"]).auth_key or not isinstance(record.get("access_hash"), int):
                    raise ValueError("Invalid bot configuration; rerun local setup")
            self.env_state = dict(step="indexing", title=_required(env,"TITLE"), api_id=api_id,
                                  api_hash=_required(env,"API_HASH"), channel_id=channel,
                                  user=dict(session=session, channel_id=channel, access_hash=int(_required(env,"CHANNEL_ACCESS_HASH"))),
                                  bots=bots)
        self.tmdb_token = (env.get("TMDB_ACCESS_TOKEN") or "").strip()
        self.omdb_key = (env.get("OMDB_API_KEY") or "").strip()
        overrides = json.loads(env.get("IMDB_OVERRIDES") or "{}")
        if not isinstance(overrides, dict) or any(
            not key.isascii() or not key.isdecimal() or not isinstance(value, str)
            or not IMDB.fullmatch(value) for key, value in overrides.items()
        ):
            raise ValueError("IMDB_OVERRIDES must map Telegram message IDs to IMDb title IDs")
        self.imdb_overrides = overrides
        self.credentials = tuple(_required(env, key).encode() for key in
                                 ("WEB_USER", "WEB_PASSWORD_1", "WEB_PASSWORD_2"))
        # Render can generate a long random secret directly in its dashboard.
        secret = _required(env, "SETUP_SECRET")
        if len(secret.encode()) < 32:
            raise ValueError("SETUP_SECRET must contain at least 32 bytes")
        self.key = hashlib.sha256(secret.encode()).digest()
        self.version = hmac.new(self.key, json.dumps([s.decode() for s in self.credentials]).encode(),
                                hashlib.sha256).hexdigest()
        self.directory = (Path(env_file).resolve().parent / (env.get("DATA_DIR") or ".")).resolve()
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db = sqlite3.connect(self.directory / "portal.db")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS setup (id INTEGER PRIMARY KEY, data BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL, version TEXT);
            CREATE TABLE IF NOT EXISTS playback_progress (media_id INTEGER PRIMARY KEY, position REAL NOT NULL, duration REAL NOT NULL, updated REAL NOT NULL);
        """)
        self.limit = int(env.get("MAX_STREAMS") or 2)
        if self.limit <= 0:
            raise ValueError("MAX_STREAMS must be positive")

    def matches(self, form):
        results = [hmac.compare_digest(expected, (form[name] if isinstance(form.get(name), str) else "").encode())
                   for expected, name in zip(self.credentials, ("username", "password1", "password2"))]
        return all(results)

    def load(self):
        if self.env_mode:
            return self.env_state
        row = self.db.execute("SELECT data FROM setup WHERE id=1").fetchone()
        if row is None:
            return {"step": "account", "bots": {}}
        data = row[0]
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=data[:16])
        return json.loads(cipher.decrypt_and_verify(data[32:], data[16:32]))

    def save(self, state):
        if self.env_mode:
            return
        cipher = AES.new(self.key, AES.MODE_GCM, nonce=os.urandom(16))
        encrypted, tag = cipher.encrypt_and_digest(json.dumps(state).encode())
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO setup VALUES (1,?)",
                            (cipher.nonce + tag + encrypted,))

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def issue(self):
        token = secrets.token_urlsafe(32)
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE expires <= ? OR version != ?", (time.time(), self.version))
            self.db.execute("INSERT INTO sessions VALUES (?,?,?)",
                            (self.digest(token), time.time() + 86400, self.version))
        return token

    def valid(self, token):
        return bool(token and len(token) == 43 and self.valid_digest(self.digest(token)))

    def valid_digest(self, digest):
        return bool(self.db.execute(
            "SELECT 1 FROM sessions WHERE token=? AND expires>? AND version=?",
            (digest, time.time(), self.version)).fetchone())

    def logout(self, token):
        with self.db:
            self.db.execute("DELETE FROM sessions WHERE token=?", (self.digest(token),))
