"""Load and validate application settings."""

from collections.abc import Mapping
from dataclasses import dataclass, field
import os
from pathlib import Path

from dotenv import dotenv_values


PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENV = PROJECT_DIR / ".env"


class ConfigError(ValueError):
    """A required application setting is absent or invalid."""


def _required(values: Mapping[str, str | None], name: str) -> str:
    value = values.get(name)
    if value is None or not value.strip():
        raise ConfigError(f"{name} is required")
    return value


def _integer(value: str, name: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise ConfigError(f"{name} must be an integer") from None


@dataclass(frozen=True)
class IndexSettings:
    api_id: int
    api_hash: str = field(repr=False)
    channel_id: int
    data_dir: Path


@dataclass(frozen=True)
class BotSettings(IndexSettings):
    bot_tokens: tuple[str, ...] = field(repr=False)


@dataclass(frozen=True)
class Settings(BotSettings):
    max_streams: int
    web_user: str
    web_password_1: str = field(repr=False)
    web_password_2: str = field(repr=False)


def _values(env_file, environ):
    return {**dotenv_values(env_file, interpolate=False),
            **(os.environ if environ is None else environ)}


def _index_fields(values, env_file):
    api_id = _integer(_required(values, "API_ID"), "API_ID")
    if api_id <= 0:
        raise ConfigError("API_ID must be positive")

    channel_id = _integer(_required(values, "CHANNEL_ID"), "CHANNEL_ID")
    if channel_id == 0:
        raise ConfigError("CHANNEL_ID must be nonzero")

    base = Path(env_file).resolve().parent
    data_dir = (base / (values.get("DATA_DIR") or ".")).resolve()
    return dict(api_id=api_id, api_hash=_required(values, "API_HASH"),
                channel_id=channel_id, data_dir=data_dir)


def load_index_settings(env_file=DEFAULT_ENV, environ=None):
    return IndexSettings(**_index_fields(_values(env_file, environ), env_file))


def _tokens(values):
    tokens = tuple(token.strip() for token in _required(values, "BOT_TOKENS").split(","))
    if not all(tokens):
        raise ConfigError("BOT_TOKENS contains an empty token")
    if len(set(tokens)) != len(tokens):
        raise ConfigError("BOT_TOKENS contains duplicate tokens")

    ids = set()
    for token in tokens:
        raw, separator, secret = token.partition(":")
        if not separator or not secret or not raw.isascii() or not raw.isdecimal() or len(raw) > 19:
            raise ConfigError("BOT_TOKENS must contain bot IDs and token secrets")
        bot_id = int(raw)
        if bot_id <= 0 or bot_id in ids:
            raise ConfigError("BOT_TOKENS must contain distinct positive bot IDs")
        ids.add(bot_id)
    return tokens


def load_bot_settings(env_file=DEFAULT_ENV, environ=None):
    values = _values(env_file, environ)
    return BotSettings(**_index_fields(values, env_file), bot_tokens=_tokens(values))


def load_settings(env_file=DEFAULT_ENV, environ=None):
    values = _values(env_file, environ)
    fields = _index_fields(values, env_file)
    tokens = _tokens(values)
    max_streams = _integer(values.get("MAX_STREAMS", "2") or "", "MAX_STREAMS")
    if max_streams <= 0:
        raise ConfigError("MAX_STREAMS must be positive")

    web_user = _required(values, "WEB_USER")
    if ":" in web_user:
        raise ConfigError("WEB_USER cannot contain a colon")

    return Settings(
        **fields,
        bot_tokens=tokens,
        max_streams=max_streams,
        web_user=web_user,
        web_password_1=_required(values, "WEB_PASSWORD_1"),
        web_password_2=_required(values, "WEB_PASSWORD_2"),
    )
