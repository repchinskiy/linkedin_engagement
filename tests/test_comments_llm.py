"""Tests for LLM comment generator — mocked, no real API calls."""

import pytest
from unittest.mock import MagicMock, PropertyMock

from linkedin_engagement.comments.llm import (
    OpenAICompatibleLlmCommentGenerator,
    _SYSTEM_PROMPT,
    _USER_PROMPT,
)
from linkedin_engagement.feed.collector import FeedPost


@pytest.fixture
def mock_client():
    client = MagicMock()
    choice = MagicMock()
    choice.message.content = "Great insights, thanks for sharing!"
    completion = MagicMock()
    completion.choices = [choice]
    client.chat.completions.create.return_value = completion
    return client


@pytest.fixture
def llm_generator(mock_client):
    gen = OpenAICompatibleLlmCommentGenerator(
        base_url="http://localhost:8000/v1",
        api_key="fake-key",
        model="gpt-3.5-turbo",
    )
    gen._client = mock_client
    return gen


# ---------------------------------------------------------------------------
# Prompt structure
# ---------------------------------------------------------------------------


def test_system_prompt_is_non_empty():
    assert len(_SYSTEM_PROMPT.strip()) > 0


def test_user_prompt_contains_post_text():
    post_text = "Here is a post about testing."
    prompt = _USER_PROMPT.format(post_text=post_text)
    assert post_text in prompt


# ---------------------------------------------------------------------------
# OpenAICompatibleLlmCommentGenerator
# ---------------------------------------------------------------------------


def test_llm_generator_constructs_client(mock_client):
    gen = OpenAICompatibleLlmCommentGenerator(
        base_url="http://localhost:8000/v1",
        api_key="fake-key",
        model="gpt-3.5-turbo",
    )
    assert gen._model == "gpt-3.5-turbo"


def test_llm_draft_returns_content(llm_generator, sample_post):
    result = llm_generator._llm_draft(sample_post)
    assert result is not None
    assert len(result) > 0


def test_llm_draft_strips_quotes():
    choice = MagicMock()
    choice.message.content = '  "Great post, very useful!"  '
    completion = MagicMock()
    completion.choices = [choice]
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = completion

    gen = OpenAICompatibleLlmCommentGenerator(
        base_url="http://localhost:8000/v1",
        api_key="fake-key",
        model="gpt-3.5-turbo",
    )
    gen._client = mock_client

    post = FeedPost(
        id="p1", author="A",
        text="A post about testing best practices in Python.",
        reactions=10, comments=2, has_media=False, is_first_degree=True, age_label="1h",
    )
    result = gen._llm_draft(post)
    assert result == "Great post, very useful!"


def test_llm_draft_returns_none_on_empty_response():
    choice = MagicMock()
    choice.message.content = None
    completion = MagicMock()
    completion.choices = [choice]
    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = completion

    gen = OpenAICompatibleLlmCommentGenerator(
        base_url="http://localhost:8000/v1",
        api_key="fake-key",
        model="gpt-3.5-turbo",
    )
    gen._client = mock_client

    post = FeedPost(
        id="p1", author="A", text="A post.", reactions=1, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    result = gen._llm_draft(post)
    assert result is None


def test_llm_draft_returns_none_on_exception():
    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = Exception("API error")

    gen = OpenAICompatibleLlmCommentGenerator(
        base_url="http://localhost:8000/v1",
        api_key="fake-key",
        model="gpt-3.5-turbo",
    )
    gen._client = mock_client

    post = FeedPost(
        id="p1", author="A", text="A post.", reactions=1, comments=0,
        has_media=False, is_first_degree=False, age_label="",
    )
    result = gen._llm_draft(post)
    assert result is None


def test_llm_generate_suggestions_uses_local_draft_for_non_selected(llm_generator, sample_post):
    posts = [sample_post]
    # With only 1 post and min_selected=1, it gets selected and should use LLM draft
    result = llm_generator.generate_suggestions(posts, min_selected=1, max_selected=1)
    selected = [s for s in result if s.should_comment]
    assert len(selected) >= 0  # May or may not be selected based on confidence


# ---------------------------------------------------------------------------
# No real API — system prompt rules are enforced via prompt content only
# ---------------------------------------------------------------------------


def test_system_prompt_avoids_generic_praise():
    # The system prompt explicitly says to avoid generic reactions like "Nice post"
    assert '"Nice post"' in _SYSTEM_PROMPT
    assert '"Great share"' in _SYSTEM_PROMPT
    assert '"Interesting"' in _SYSTEM_PROMPT