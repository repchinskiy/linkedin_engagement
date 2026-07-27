"""Tests for feed collector pure-logic functions."""

from linkedin_engagement.feed.collector import FeedPost, normalize_text, parse_number, parse_age_hours


# ---------------------------------------------------------------------------
# normalize_text
# ---------------------------------------------------------------------------


def test_normalize_text_collapses_whitespace():
    assert normalize_text("hello   world") == "hello world"


def test_normalize_text_strips_edges():
    assert normalize_text("  trim me  ") == "trim me"


def test_normalize_text_empty_string():
    assert normalize_text("") == ""


def test_normalize_text_none_returns_empty():
    assert normalize_text(None) == ""


# ---------------------------------------------------------------------------
# parse_number
# ---------------------------------------------------------------------------


def test_parse_number_plain_int():
    assert parse_number("409") == 409


def test_parse_number_with_comma():
    assert parse_number("1,234") == 1234


def test_parse_number_k_suffix():
    assert parse_number("1.2k") == 1200


def test_parse_number_empty_returns_zero():
    assert parse_number("") == 0


def test_parse_number_invalid_returns_zero():
    assert parse_number("n/a") == 0


# ---------------------------------------------------------------------------
# parse_age_hours
# ---------------------------------------------------------------------------


def test_parse_age_hours_minutes():
    assert parse_age_hours("30m") == 1


def test_parse_age_hours_one_hour():
    assert parse_age_hours("1h") == 1


def test_parse_age_hours_multiple_hours():
    assert parse_age_hours("5h") == 5


def test_parse_age_hours_days():
    assert parse_age_hours("3d") == 72


def test_parse_age_hours_weeks():
    assert parse_age_hours("2w") == 336


def test_parse_age_hours_empty_string():
    assert parse_age_hours("") is None


def test_parse_age_hours_none():
    assert parse_age_hours(None) is None


def test_parse_age_hours_unrecognized_format():
    assert parse_age_hours("just now") is None


# ---------------------------------------------------------------------------
# FeedPost dataclass
# ---------------------------------------------------------------------------


def test_feed_post_defaults():
    post = FeedPost(id="x", author="A", text="t", reactions=0, comments=0,
                    has_media=False, is_first_degree=False, age_label="")
    assert post.score is None


def test_feed_post_allows_score_override():
    post = FeedPost(id="x", author="A", text="t", reactions=1, comments=1,
                    has_media=False, is_first_degree=False, age_label="", score=42.0)
    assert post.score == 42.0