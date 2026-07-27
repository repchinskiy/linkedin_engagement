#!/usr/bin/env python3
"""Debug script for testing LLM comment generation in isolation.

Loads .env, instantiates the configured comment generator, and runs one
test draft on a built-in sample post.  No browser or LinkedIn needed.

Usage:
    python scripts/debug_llm_comments.py
"""

import logging
import sys
from pathlib import Path

# Ensure the project src is on sys.path for direct execution
_src = str(Path(__file__).resolve().parents[1] / "src")
if _src not in sys.path:
    sys.path.insert(0, _src)

from linkedin_engagement.infra import bold, cyan, dim, green, header, ok, yellow
from linkedin_engagement.comments import get_comment_generator
from linkedin_engagement.config import get_settings
from linkedin_engagement.feed import FeedPost
from linkedin_engagement.infra import get_logger, setup_logging  # noqa: E402

logger = get_logger()

_SAMPLE_POST = FeedPost(
    id="debug_sample_001",
    author="Alex Chen",
    text=(
        "I've been using Rust for systems programming for about a year now, "
        "and the biggest surprise is how much the compiler actually helps you "
        "design better APIs. The borrow checker forces you to think about "
        "ownership from day one, which makes your data flow explicit. "
        "Curious what tools/languages others have found that changed how "
        "they think about code architecture?"
    ),
    reactions=142,
    comments=23,
    has_media=False,
    is_first_degree=True,
    age_label="3h",
    score=45.0,
)


def main() -> int:
    # Initialize centralized logging
    setup_logging()

    settings = get_settings()

    logger.info(header("LLM COMMENT GENERATOR DEBUG"))
    logger.info(f"  Mode:          {bold(settings.comment_generation_mode)}")
    logger.info(f"  LLM base URL:  {settings.llm_base_url or dim('(not set)')}")
    logger.info(f"  LLM model:     {settings.llm_model or dim('(not set)')}")
    logger.info(f"  LLM API key:   {'***set***' if settings.llm_api_key else dim('(not set)')}")
    logger.info("")

    logger.info(f"  Sample post by {bold(_SAMPLE_POST.author)}:")
    logger.info(f"    {_SAMPLE_POST.text[:200]}...")
    logger.info("")

    gen = get_comment_generator()

    gen_type = type(gen).__name__
    is_llm = "LLM" in gen_type or "Llm" in gen_type
    logger.info(f"  Generator:     {green(gen_type) if is_llm else yellow(gen_type)}")

    suggestions = gen.generate_suggestions([_SAMPLE_POST])

    sug = suggestions[0]
    logger.info(f"  Should comment: {ok('True') if sug.should_comment else dim('False')}")
    logger.info(f"  Confidence:     {sug.confidence}")
    logger.info(f"  Reason:         {sug.reason}")

    if sug.should_comment and sug.suggested_comment:
        logger.info("")
        logger.info(f"  {bold('Drafted comment:')}")
        logger.info(f"    {green(sug.suggested_comment)}")
    else:
        logger.info(f"  {yellow('No comment drafted (post filtered out or generation failed)')}")

    logger.info("")
    logger.info("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())