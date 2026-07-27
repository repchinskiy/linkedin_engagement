"""Shared fixtures for LinkedIn Engagement tests."""

import pytest
from linkedin_engagement.feed.collector import FeedPost


@pytest.fixture
def sample_post() -> FeedPost:
    return FeedPost(
        id="post-1",
        author="Jane Doe",
        text="Here's a structured guide on how to approach testing in Python. It covers fundamentals and best practices.",
        reactions=45,
        comments=12,
        has_media=False,
        is_first_degree=True,
        age_label="2h",
        score=0.0,
    )


@pytest.fixture
def short_post() -> FeedPost:
    return FeedPost(
        id="post-2",
        author="Bob Smith",
        text="Nice post!",
        reactions=5,
        comments=0,
        has_media=False,
        is_first_degree=False,
        age_label="48h",
        score=0.0,
    )


@pytest.fixture
def empty_post() -> FeedPost:
    return FeedPost(
        id="post-3",
        author="Alice Lee",
        text="",
        reactions=0,
        comments=0,
        has_media=False,
        is_first_degree=False,
        age_label="",
        score=0.0,
    )


@pytest.fixture
def promo_post() -> FeedPost:
    return FeedPost(
        id="post-4",
        author="Spam Bot",
        text="Sign up now for limited spots! Register today!",
        reactions=1,
        comments=0,
        has_media=False,
        is_first_degree=False,
        age_label="1d",
        score=0.0,
    )


@pytest.fixture
def scored_posts() -> list[FeedPost]:
    return [
        FeedPost(
            id="p1",
            author="Author A",
            text="A detailed tutorial on API design patterns and best practices for microservices.",
            reactions=100,
            comments=30,
            has_media=True,
            is_first_degree=True,
            age_label="1h",
            score=0.0,
        ),
        FeedPost(
            id="p2",
            author="Author B",
            text="What do you think about the new trending approach to backend testing?",
            reactions=50,
            comments=10,
            has_media=False,
            is_first_degree=True,
            age_label="5h",
            score=0.0,
        ),
        FeedPost(
            id="p3",
            author="Author C",
            text="Great insights on scaling distributed systems.",
            reactions=200,
            comments=5,
            has_media=False,
            is_first_degree=False,
            age_label="3d",
            score=0.0,
        ),
        FeedPost(
            id="p4",
            author="Author D",
            text="Job posting: senior backend role at a fintech startup. Apply now.",
            reactions=2,
            comments=0,
            has_media=False,
            is_first_degree=False,
            age_label="6h",
            score=0.0,
        ),
        FeedPost(
            id="p5",
            author="Author E",
            text="Just a quick thought on why clean code matters more than you think.",
            reactions=15,
            comments=2,
            has_media=False,
            is_first_degree=True,
            age_label="12h",
            score=0.0,
        ),
    ]