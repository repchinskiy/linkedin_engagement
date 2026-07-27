"""LinkedIn feed scoring and ranking."""

import re
from typing import Optional

from linkedin_engagement.feed.collector import FeedPost
from linkedin_engagement.infra.logging import get_logger

logger = get_logger()


def compute_age_penalty(age_hours: Optional[int]) -> int:
    if age_hours is None:
        return 0
    if age_hours < 24:
        return 0
    elif age_hours < 72:
        return 2
    else:
        return 5


def compute_score(post: FeedPost) -> float:
    score = 3 * post.comments + 1 * post.reactions
    if len(post.text) > 200:
        score += 2
    if post.has_media:
        score += 1
    if post.is_first_degree:
        score += 3
    age_hours = parse_age_hours(post.age_label)
    score -= compute_age_penalty(age_hours)
    return score


def parse_age_hours(age_label: str) -> Optional[int]:
    if not age_label:
        return None
    age_label = age_label.lower().strip()
    match = re.match(r'(\d+)([mhdw])', age_label)
    if not match:
        return None
    value = int(match.group(1))
    unit = match.group(2)
    if unit == 'm':
        return max(1, value // 60)
    elif unit == 'h':
        return value
    elif unit == 'd':
        return value * 24
    elif unit == 'w':
        return value * 24 * 7
    return None


async def run_feed_scoring(page) -> list:
    """Main entry point: collect posts, score them, return top valid posts."""
    from linkedin_engagement.feed.collector import collect_feed_posts

    logger.info("[feed] Starting feed collection (target: ~20 valid posts)...")
    posts = await collect_feed_posts(page)

    if not posts:
        logger.warning("No posts collected from feed")
        return []

    # Exclude posts with empty extracted text — they are not real posts
    total_collected = len(posts)
    posts = [p for p in posts if p.text.strip()]
    empty_text_count = total_collected - len(posts)

    if not posts:
        logger.warning("All %d collected posts had empty text — nothing to score", total_collected)
        return []

    logger.info("[feed] Parsing complete: %d collected, %d valid (%d excluded for empty text)",
                total_collected, len(posts), empty_text_count)

    logger.info("[feed] Ranking %d candidates by score...", len(posts))
    for post in posts:
        post.score = compute_score(post)
        logger.debug("Post %s: score=%.1f, author=%s, reactions=%d, comments=%d, media=%s, 1st=%s, age=%s",
                     post.id, post.score, post.author[:30], post.reactions, post.comments,
                     post.has_media, post.is_first_degree, post.age_label)

    posts.sort(key=lambda p: p.score or 0, reverse=True)

    total_valid = len(posts)
    top_k = min(10, total_valid)

    logger.info("[feed] Selecting top 10 out of %d valid candidates...", total_valid)

    logger.info("-" * 50)
    logger.info("TOP %d POSTS BY HEURISTIC SCORE", top_k)
    logger.info("(from %d valid posts, %d excluded for empty text)", total_valid, empty_text_count)
    logger.info("-" * 50)

    for i in range(top_k):
        post = posts[i]
        text_preview = post.text[:200] + ("..." if len(post.text) > 200 else "")
        logger.info("Candidate #%d", i + 1)
        logger.info("author: %s", post.author)
        logger.info("score: %.1f", post.score)
        logger.info("text: %s", text_preview)
        logger.info("would_like: True")
        logger.info("---")

    if top_k < 10:
        logger.warning(
            "Only %d valid candidates (from %d collected, %d empty) — see [feed] output above for stop reason",
            top_k, total_collected, empty_text_count,
        )

    return posts[:10]