import pytest


@pytest.fixture
def credentials():
    return {
        "API_ID": "123",
        "API_HASH": "test-api-hash",
        "CHANNEL_ID": "-100123",
        "BOT_TOKENS": "1:test-token, 2:second-test-token",
        "WEB_USER": "viewer",
        "WEB_PASSWORD_2": "second",
        "WEB_PASSWORD_1": "test-web-password",
    }
