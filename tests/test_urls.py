import pytest

from reel_pipeline.urls import ReelURLValidationError, parse_reel_url


@pytest.mark.parametrize(
    ("value", "shortcode", "canonical_path"),
    [
        ("https://www.instagram.com/reel/Abc_123/?igsh=tracking", "Abc_123", "reel"),
        ("https://instagram.com/reels/Abc-123/", "Abc-123", "reel"),
        ("Shared from Instagram https://www.instagram.com/reel/Abc123/ enjoy", "Abc123", "reel"),
        ("https://www.instagram.com/p/DbS69UMR7PE", "DbS69UMR7PE", "p"),
        (
            "https://www.instagram.com/reel/Abc123/ and https://instagram.com/reels/Abc123/",
            "Abc123",
            "reel",
        ),
    ],
)
def test_valid_reel_urls(value, shortcode, canonical_path):
    reel = parse_reel_url(value)
    assert reel.shortcode == shortcode
    assert reel.canonical == f"https://www.instagram.com/{canonical_path}/{shortcode}/"
    assert reel.source_id == f"instagram-{shortcode}"


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com/reel/Abc123/",
        "https://www.instagram.com/stories/user/123/",
        "https://www.instagram.com/reel/a/",
        "not a url",
        "https://www.instagram.com/reel/Abc123/ https://www.instagram.com/reel/Def456/",
    ],
)
def test_invalid_reel_urls(value):
    with pytest.raises(ReelURLValidationError):
        parse_reel_url(value)
