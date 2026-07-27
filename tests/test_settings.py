from pathlib import Path

import pytest

from reel_pipeline.schemas import SetupPayload
from reel_pipeline.settings import (
    load_settings,
    masked_settings,
    runtime_paths,
    save_cookies,
    save_settings,
    validate_cookie_text,
)


def test_settings_preserve_existing_secret():
    paths = runtime_paths()
    save_settings(SetupPayload(gemini_api_key="secret"), paths)
    save_settings(SetupPayload(gemini_api_key=None, default_provider="openai"), paths)
    assert load_settings(paths)["gemini_api_key"] == "secret"
    assert masked_settings(paths)["gemini_api_key"] is True
    assert masked_settings(paths)["default_provider"] == "openai"


def test_cookie_validation_and_storage():
    text = "# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t0\tsessionid\tvalue\n"
    assert validate_cookie_text(text) == []
    assert save_cookies(text) == []
    assert runtime_paths().cookies_path.read_text(encoding="utf-8") == text


def test_cookie_validation_rejects_wrong_domain():
    with pytest.raises(ValueError, match="Instagram"):
        validate_cookie_text("# Netscape HTTP Cookie File\n.example.com\tTRUE\t/\tTRUE\t0\tfoo\tbar\n")


def test_cookie_validation_warns_for_expired_session():
    text = "# Netscape HTTP Cookie File\n.instagram.com\tTRUE\t/\tTRUE\t1\tsessionid\tvalue\n"
    assert validate_cookie_text(text) == ["The Instagram sessionid cookie appears to be expired."]
