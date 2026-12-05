import pytest

from telegram_library.config import ConfigError, load_settings


def test_load_settings(tmp_path, credentials):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "".join(f"{name}={value}\n" for name, value in credentials.items()),
        encoding="utf-8",
    )

    settings = load_settings(env_file, {"WEB_USER": "override"})

    assert settings.api_id == 123
    assert settings.channel_id == -100123
    assert settings.bot_tokens == ("1:test-token", "2:second-test-token")
    assert settings.max_streams == 2
    assert settings.web_user == "override"
    assert settings.web_password_1 == credentials["WEB_PASSWORD_1"]
    for name in ("API_HASH", "BOT_TOKENS", "WEB_PASSWORD_1"):
        assert credentials[name] not in repr(settings)
    assert "1:test-token" not in repr(settings)


@pytest.mark.parametrize("name", [
    "API_ID", "API_HASH", "CHANNEL_ID", "BOT_TOKENS", "WEB_USER", "WEB_PASSWORD_1", "WEB_PASSWORD_2",
])
def test_required_settings(tmp_path, credentials, name):
    del credentials[name]
    with pytest.raises(ConfigError, match=f"^{name} is required"):
        load_settings(tmp_path / ".env", credentials)


@pytest.mark.parametrize(("name", "value"), [
    ("API_ID", "-1"),
    ("API_ID", "invalid"),
    ("CHANNEL_ID", "0"),
    ("BOT_TOKENS", "1:token, 1:token"),
    ("BOT_TOKENS", "1:token,"),
    ("MAX_STREAMS", "0"),
    ("MAX_STREAMS", "-1"),
    ("MAX_STREAMS", "invalid"),
    ("WEB_USER", "viewer:other"),
])
def test_invalid_settings(tmp_path, credentials, name, value):
    credentials[name] = value
    with pytest.raises(ConfigError, match=f"^{name} "):
        load_settings(tmp_path / ".env", credentials)
