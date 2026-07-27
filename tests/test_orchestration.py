"""Minimal smoke test for workflow orchestration logic."""

import pytest
from linkedin_engagement.config import Settings, get_settings
from linkedin_engagement.comments import get_comment_generator
from linkedin_engagement.feed.scoring import compute_score
from linkedin_engagement.feed.collector import FeedPost


def test_settings_default_comment_mode_is_local(monkeypatch):
    monkeypatch.delenv("COMMENT_GENERATION_MODE", raising=False)
    monkeypatch.setenv("LINKEDIN_EMAIL", "")
    settings = Settings(_env_file=None)
    assert settings.comment_generation_mode == "local"


def test_get_comment_generator_local_mode(monkeypatch):
    gen = get_comment_generator("local")
    assert type(gen).__name__ == "RuleBasedCommentGenerator"


def test_local_generator_does_not_need_llm_config(monkeypatch):
    gen = get_comment_generator("local")
    assert type(gen).__name__ == "RuleBasedCommentGenerator"


def test_workflow_pipeline_stubs(sample_post):
    """Smoke test: config → scoring → comment generation with stubs."""
    posts = [sample_post]
    for p in posts:
        p.score = compute_score(p)

    gen = get_comment_generator("local")
    suggestions = gen.generate_suggestions(posts, min_selected=1, max_selected=2)

    assert isinstance(suggestions, list)
    assert len(suggestions) == 1
    assert suggestions[0].rank == 1


def test_compute_score_before_and_after_comment_pipeline(sample_post):
    """Ensure scoring and comment generation compose cleanly."""
    posts = [sample_post]
    posts[0].score = compute_score(posts[0])
    initial_score = posts[0].score

    gen = get_comment_generator("local")
    suggestions = gen.generate_suggestions(posts, min_selected=1, max_selected=2)

    # Score should not be mutated by comment generation
    assert posts[0].score == initial_score


def test_empty_feed_produces_empty_suggestions():
    gen = get_comment_generator("local")
    suggestions = gen.generate_suggestions([])
    assert suggestions == []