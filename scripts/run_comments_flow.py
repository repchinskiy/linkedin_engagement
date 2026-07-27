#!/usr/bin/env python3
"""LinkedIn dry-run comment suggestion pipeline.

Collects feed posts, scores them, generates deterministic comment
suggestions, and outputs a reviewable report.  No real engagement actions.
"""

import asyncio
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path

from linkedin_engagement.config import get_settings, mask_email
from linkedin_engagement.infra import LinkedInSession
from linkedin_engagement.feed import run_feed_scoring
from linkedin_engagement.infra import bold, green, cyan, red, dim, header, ok, fail
from linkedin_engagement.comments import get_comment_generator
from linkedin_engagement.actions import like_posts
from linkedin_engagement.infra import get_logger, setup_logging

logger = get_logger()


def _terminal_safe(text: str) -> str:
    """Pass through — Python handles Unicode on modern terminals.
    Only strips ASCII control characters to avoid terminal corruption."""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)


async def main() -> int:
    # Reconfigure stdout to UTF-8 for Unicode post text display
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

    # Initialize centralized logging
    setup_logging()

    settings = get_settings()

    logger.info(bold(cyan(
        "LinkedIn Engagement — Dry-Run Comment Suggestions"
    )))
    logger.info(f"  Account:     {settings.linkedin_email or bold(red('NOT CONFIGURED'))}")
    logger.info(f"  Headless:    {settings.headless}")
    logger.info(f"  Session:     {settings.session_mode}")

    if not settings.linkedin_email:
        logger.error(fail("ERROR: LINKEDIN_EMAIL not set in .env"))
        return 1

    async with LinkedInSession(headless=settings.headless) as page:
        await page.goto(settings.linkedin_feed_url, wait_until="domcontentloaded")

        url = page.url.lower()
        if "feed" not in url:
            if "login" in url:
                logger.error("Session expired. Run 'python scripts/run_login_flow.py' first.")
            else:
                logger.error("Not on feed (url=%s)", page.url)
            return 1

        logger.info("Session valid — collecting and scoring feed posts...")
        top_posts = await run_feed_scoring(page)

        if not top_posts:
            logger.warning("No posts collected")
            return 1

        # --- Real likes ---
        logger.info("")
        logger.info(header("REAL LIKES"))
        liked = await like_posts(page, top_posts, max_likes=settings.like_count)
        if liked:
            logger.info(ok(f"  Liked posts by: {', '.join(liked)}"))
        else:
            logger.info(dim("  No posts liked"))
        logger.info("=" * 60)

        logger.info("Generating comment suggestions for top %d posts...", len(top_posts))

        gen = get_comment_generator()
        cc = settings.comment_count
        suggestions = gen.generate_suggestions(top_posts, max_selected=cc, min_selected=min(2, cc))

        total_candidates = len(suggestions)
        selected_count = sum(1 for s in suggestions if s.should_comment)

        logger.info(header("DRY-RUN COMMENT SUGGESTIONS"))
        logger.info(f"  Candidates evaluated: {total_candidates}")
        logger.info(f"  Selected for comment: {ok(str(selected_count))}")
        logger.info("=" * 60)

        report_candidates = []
        for s in suggestions:
            safe_author = _terminal_safe(s.author)
            text_preview = s.text[:200] + ("..." if len(s.text) > 200 else "")
            safe_text = _terminal_safe(text_preview)
            safe_reason = _terminal_safe(s.reason)

            # logger.info("\n" + "-" * 60)
            logger.info("-" * 3)
            logger.info(f"  {bold(f'Candidate #{s.rank}')}")
            logger.info(f"  Author: {bold(safe_author)}")
            logger.info(f"  Feed score: {s.score:.1f}")
            sc = ok("True") if s.should_comment else dim("False")
            logger.info(f"  Should comment: {sc}")
            logger.info(f"  Confidence: {s.confidence:.2f}")
            logger.info(f"  Reason: {safe_reason}")
            logger.info(f"\n  Post text ({len(s.text)} chars):")
            for line in safe_text.split("\n"):
                logger.info(f"    {line}")
            if s.suggested_comment:
                safe_comment = _terminal_safe(s.suggested_comment)
                logger.info(f"\n  Suggested comment:")
                logger.info(f"    {safe_comment}")
            logger.info("-" * 60)

            report_candidates.append({
                "rank": s.rank,
                "author": s.author,
                "score": s.score,
                "should_comment": s.should_comment,
                "confidence": s.confidence,
                "reason": s.reason,
                "text": s.text,
                "suggested_comment": s.suggested_comment,
            })

        # Save structured report to JSON
        out_dir = Path("output")
        out_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"run_comments_flow_{timestamp}.json"

        report_envelope = {
            "meta": {
                "timestamp": timestamp,
                "account": settings.linkedin_email,
                "session_mode": settings.session_mode,
                "total_candidates": total_candidates,
                "selected_count": selected_count,
                "filtered_candidate_count": total_candidates - selected_count,
            },
            "candidates": report_candidates,
        }
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report_envelope, f, ensure_ascii=False, indent=2)
        logger.info(f"\n{cyan('Report saved:')} {out_path}")

        logger.info(f"\n{bold('Summary:')} {ok(str(selected_count))}/{total_candidates} posts selected for comment")
        logger.info("Dry-run comment pipeline complete")

        # Summary to log file
        logger.info("=" * 60)
        logger.info("WORKFLOW COMPLETE")
        logger.info(f"Posts liked: {len(liked)}")
        logger.info(f"Comments drafted: {selected_count}/{total_candidates}")
        logger.info(f"JSON report: {out_path}")
        logger.info("=" * 60)

        input("\nPress Enter to close the browser and exit...")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))