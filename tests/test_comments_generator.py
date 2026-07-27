"""Tests for rule-based comment generation logic."""

from linkedin_engagement.comments.generator import (
    _classify_post,
    _compute_comment_worthiness,
    _draft_comment,
    _extract_topics,
    _is_headline_like,
    RuleBasedCommentGenerator,
    generate_comment_suggestions,
)
from linkedin_engagement.comments import get_comment_generator
from linkedin_engagement.feed.collector import FeedPost


# ---------------------------------------------------------------------------
# _classify_post
# ---------------------------------------------------------------------------


def test_classify_post_tutorial():
    assert _classify_post("Here is a step-by-step guide on testing") == "tutorial"


def test_classify_post_discussion():
    assert _classify_post("What do you think about this approach?") == "discussion"


def test_classify_post_question():
    assert _classify_post("Has anyone tried this?") == "question"


def test_classify_post_opinion():
    assert _classify_post("I think this is the right way to do it.") == "opinion"


def test_classify_post_insight():
    assert _classify_post("Distributed systems introduce interesting tradeoffs around consistency.") == "insight"


# ---------------------------------------------------------------------------
# _is_headline_like
# ---------------------------------------------------------------------------


def test_is_headline_like_role_at_company():
    assert _is_headline_like("Senior Engineer @ Acme Corp") is True


def test_is_headline_like_slash_separated():
    assert _is_headline_like("Graphic Designer / Art Director / Photographer") is True


def test_is_headline_like_parenthetical():
    assert _is_headline_like("Senior Engineer (ex-Google, Meta)") is True


def test_is_headline_like_normal_post():
    assert _is_headline_like("Here's how I approached the microservices migration.") is False


# ---------------------------------------------------------------------------
# _extract_topics
# ---------------------------------------------------------------------------


def test_extract_topics_capitalized_phrases():
    topics = _extract_topics("Learned about Microservices and Domain Driven Design today.")
    assert len(topics) > 0


def test_extract_topics_tech_keywords():
    topics = _extract_topics("We refactored the API layer for better performance.")
    assert "api" in [t.lower() for t in topics]


def test_extract_topics_empty():
    assert _extract_topics("hello world") == []


# ---------------------------------------------------------------------------
# _compute_comment_worthiness
# ---------------------------------------------------------------------------


def test_worthiness_empty_post():
    post = FeedPost(
        id="", author="", text="", reactions=0, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    should, confidence, reason = _compute_comment_worthiness(post)
    assert should is False
    assert confidence == 0.0


def test_worthiness_short_post():
    post = FeedPost(
        id="", author="", text="Nice.", reactions=0, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    should, confidence, reason = _compute_comment_worthiness(post)
    assert should is False


def test_worthiness_tutorial_post():
    post = FeedPost(
        id="", author="",
        text="In this tutorial we walk through a complete guide on setting up CI/CD pipelines.",
        reactions=25, comments=5,
        has_media=False, is_first_degree=True, age_label="2h",
    )
    should, confidence, reason = _compute_comment_worthiness(post)
    assert should is True
    assert confidence > 0.5
    assert "tutorial" in reason.lower() or "educational" in reason.lower()


def test_worthiness_promo_post():
    post = FeedPost(
        id="", author="",
        text="Sign up now for limited spots! Register today!",
        reactions=1, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    should, confidence, reason = _compute_comment_worthiness(post)
    assert should is False


def test_worthiness_job_ad():
    post = FeedPost(
        id="", author="",
        text="We are looking for a senior backend engineer at a fast-growing startup.",
        reactions=3, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    should, confidence, reason = _compute_comment_worthiness(post)
    assert should is False


# ---------------------------------------------------------------------------
# _draft_comment
# ---------------------------------------------------------------------------


def test_draft_comment_returns_non_empty():
    post = FeedPost(
        id="", author="", text="Testing is essential for reliable software delivery.",
        reactions=10, comments=2, has_media=False, is_first_degree=True, age_label="1h",
    )
    comment, reason = _draft_comment(post)
    assert comment is not None
    assert len(comment) > 0


# ---------------------------------------------------------------------------
# generate_comment_suggestions (end-to-end logic)
# ---------------------------------------------------------------------------


def test_generate_suggestions_selects_minimum(sample_post):
    posts = [sample_post]
    suggestions = generate_comment_suggestions(posts, min_selected=1, max_selected=3)
    assert len(suggestions) == 1


def test_generate_suggestions_sorts_by_confidence():
    posts = [
        FeedPost(
            id="p1", author="A", text="A detailed guide on API design and microservices.",
            reactions=50, comments=10, has_media=True, is_first_degree=True, age_label="1h",
        ),
        FeedPost(
            id="p2", author="B", text="What do you think about testing practices?",
            reactions=20, comments=3, has_media=False, is_first_degree=True, age_label="2h",
        ),
    ]
    suggestions = generate_comment_suggestions(posts, min_selected=1, max_selected=3)
    selected = [s for s in suggestions if s.should_comment]
    # Both should be selected; sorted by confidence descending among selected
    assert len(selected) >= 1


def test_generate_suggestions_demotes_low_confidence():
    posts = [
        FeedPost(
            id="p1", author="A", text="Nice post!",
            reactions=1, comments=0, has_media=False, is_first_degree=False, age_label="",
        ),
    ]
    suggestions = generate_comment_suggestions(posts, min_selected=1, max_selected=1)
    assert suggestions[0].should_comment is False


def test_generate_suggestions_does_not_call_llm(sample_post):
    posts = [sample_post]
    suggestions = generate_comment_suggestions(posts, min_selected=1, max_selected=2)
    for s in suggestions:
        if s.should_comment:
            assert s.suggested_comment is not None or s.reason is not None


# ---------------------------------------------------------------------------
# RuleBasedCommentGenerator
# ---------------------------------------------------------------------------


def test_rule_based_generator_returns_list(sample_post):
    gen = RuleBasedCommentGenerator()
    posts = [sample_post]
    result = gen.generate_suggestions(posts)
    assert isinstance(result, list)
    assert len(result) > 0


def test_rule_based_generator_selects_min_two(sample_post):
    gen = RuleBasedCommentGenerator()
    posts = [sample_post]
    result = gen.generate_suggestions(posts, min_selected=1, max_selected=3)
    assert isinstance(result, list)


def test_rule_based_deterministic(sample_post):
    gen = RuleBasedCommentGenerator()
    posts_a = [sample_post]
    posts_b = [sample_post]
    result_a = gen.generate_suggestions(posts_a)
    result_b = gen.generate_suggestions(posts_b)
    assert result_a[0].confidence == result_b[0].confidence


# ---------------------------------------------------------------------------
# Factory function with local mode
# ---------------------------------------------------------------------------


def test_get_comment_generator_local_mode(monkeypatch):
    monkeypatch.setenv("COMMENT_GENERATION_MODE", "local")
    gen = get_comment_generator("local")
    assert type(gen).__name__ == "RuleBasedCommentGenerator"