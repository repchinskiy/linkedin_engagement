"""Tests for feed scoring and ranking logic."""

from linkedin_engagement.feed.scoring import (
    compute_age_penalty,
    compute_score,
    parse_age_hours,
)
from linkedin_engagement.feed.collector import FeedPost


# ---------------------------------------------------------------------------
# compute_age_penalty
# ---------------------------------------------------------------------------


def test_compute_age_penalty_none():
    assert compute_age_penalty(None) == 0


def test_compute_age_penalty_under_24h():
    assert compute_age_penalty(1) == 0
    assert compute_age_penalty(23) == 0


def test_compute_age_penalty_24_to_72h():
    assert compute_age_penalty(24) == 2
    assert compute_age_penalty(48) == 2
    assert compute_age_penalty(71) == 2


def test_compute_age_penalty_over_72h():
    assert compute_age_penalty(72) == 5
    assert compute_age_penalty(168) == 5


# ---------------------------------------------------------------------------
# parse_age_hours
# ---------------------------------------------------------------------------


def test_parse_age_hours_minutes_rounds_up():
    assert parse_age_hours("90m") == 1


def test_parse_age_hours_hours():
    assert parse_age_hours("6h") == 6


def test_parse_age_hours_days():
    assert parse_age_hours("4d") == 96


def test_parse_age_hours_weeks():
    assert parse_age_hours("1w") == 168


def test_parse_age_hours_empty():
    assert parse_age_hours("") is None


def test_parse_age_hours_unrecognized():
    assert parse_age_hours("just now") is None


# ---------------------------------------------------------------------------
# compute_score
# ---------------------------------------------------------------------------


def test_compute_score_empty_post():
    post = FeedPost(
        id="", author="", text="", reactions=0, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    assert compute_score(post) == 0


def test_compute_score_reactions_and_comments():
    post = FeedPost(
        id="p1", author="A", text="Some content here.", reactions=10, comments=3,
        has_media=False, is_first_degree=False, age_label="1h",
    )
    # 3*3 + 1*10 = 19
    assert compute_score(post) == 19


def test_compute_score_long_text_bonus():
    post = FeedPost(
        id="p1", author="A", text="x" * 201, reactions=0, comments=0,
        has_media=False, is_first_degree=False, age_label="1h",
    )
    assert compute_score(post) == 2


def test_compute_score_media_bonus():
    post = FeedPost(
        id="p1", author="A", text="Check this out.", reactions=0, comments=0,
        has_media=True, is_first_degree=False, age_label="1h",
    )
    assert compute_score(post) == 1


def test_compute_score_first_degree_bonus():
    post = FeedPost(
        id="p1", author="A", text="Check this out.", reactions=0, comments=0,
        has_media=False, is_first_degree=True, age_label="1h",
    )
    assert compute_score(post) == 3


def test_compute_score_age_penalty():
    post = FeedPost(
        id="p1", author="A", text="x" * 201, reactions=0, comments=0,
        has_media=False, is_first_degree=False, age_label="3d",
    )
    # +2 (long text) - 5 (72h+) = -3
    assert compute_score(post) == -3


def test_compute_score_combined():
    post = FeedPost(
        id="p1", author="A",
        text="A detailed post about testing strategies and best practices in Python backend development.",
        reactions=50, comments=10,
        has_media=True, is_first_degree=True, age_label="2h",
    )
    # 3*10 + 1*50 + 0 (text < 200) + 1 (media) + 3 (1st degree) - 0 (under 24h) = 84
    assert compute_score(post) == 84


def test_compute_score_sorting():
    posts = [
        FeedPost(id="a", author="A", text="Short.", reactions=1, comments=0,
                 has_media=False, is_first_degree=False, age_label="1h"),
        FeedPost(id="b", author="B", text="A much longer post with more substance here.", reactions=5, comments=2,
                 has_media=False, is_first_degree=True, age_label="1h"),
    ]
    for p in posts:
        p.score = compute_score(p)
    ranked = sorted(posts, key=lambda p: p.score or 0, reverse=True)
    assert ranked[0].id == "b"
    assert ranked[1].id == "a"