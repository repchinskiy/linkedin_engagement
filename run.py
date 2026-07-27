#!/usr/bin/env python3
"""Single entry point: auth → feed → likes → comment suggestions.

Runs the full LinkedIn engagement workflow in one browser session:
  1. Authenticate (restore saved session or run login flow)
  2. Collect and score feed posts
  3. Like top posts (configurable via LIKE_COUNT)
  4. Generate comment suggestions (local or LLM)
  5. Print a structured report

Usage:
    python scripts/full_workflow.py
"""

import asyncio
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from linkedin_engagement.auth.login import LinkedInAuth
from linkedin_engagement.config import get_settings
from linkedin_engagement.infra import bold, cyan, dim, green, header, ok, fail, red, yellow, get_logger, setup_logging, LinkedInSession
from linkedin_engagement.comments import get_comment_generator
from linkedin_engagement.feed import run_feed_scoring
from linkedin_engagement.actions import like_posts

logger = get_logger()


def _terminal_safe(text: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)


async def _ensure_authenticated(page, settings, auth: LinkedInAuth) -> bool:
    """Check session and run login flow if needed, reusing the open page."""
    if await auth._check_logged_in(page):
        logger.info("Session valid — skipping login")
        return True

    logger.info("Session invalid — attempting login...")

    # Try automated login with credentials
    if await auth._attempt_automated_login(page):
        await auth.save_session(page.context, settings.linkedin_email)
        return True

    # Fall back to manual login
    if not settings.allow_manual_login_fallback:
        logger.error("Login failed and manual fallback disabled")
        return False

    logger.info("Automated login failed — falling back to manual login")
    logger.warning("Manual login required. Complete login in the browser, then press Enter...")

    await page.goto(
        settings.linkedin_login_url,
        timeout=settings.navigation_timeout_ms,
        wait_until="domcontentloaded",
    )

    try:
        await page.wait_for_url(
            settings.linkedin_feed_url + "*",
            timeout=settings.login_wait_timeout_ms,
        )
        logger.info("Manual login detected")
        await auth.save_session(page.context, settings.linkedin_email)
        return True
    except Exception:
        logger.error("Manual login timed out")
        return False


async def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    # Initialize centralized logging
    setup_logging()

    settings = get_settings()

    logger.info("=" * 60)
    logger.info("LINKEDIN ENGAGEMENT — FULL WORKFLOW")
    logger.info(f"Account:     {settings.linkedin_email or 'NOT CONFIGURED'}")
    logger.info(f"Headless:    {settings.headless}")
    logger.info(f"Session:     {settings.session_mode}")
    logger.info(f"Like count:  {settings.like_count}")
    logger.info(f"Comments:    {settings.comment_generation_mode} (count: {settings.comment_count})")
    logger.info("=" * 60)

    if not settings.linkedin_email:
        logger.error("ERROR: LINKEDIN_EMAIL not set in .env")
        return 1

    auth = LinkedInAuth(settings)

    async with LinkedInSession(headless=settings.headless) as page:
        # --- Step 1: Auth ---
        logger.info("=" * 60)
        logger.info("STEP 1 — AUTHENTICATION")
        logger.info("=" * 60)
        logged_in = await _ensure_authenticated(page, settings, auth)
        if not logged_in:
            logger.error("Authentication failed — aborting")
            return 1
        logger.info("Authenticated successfully")
        logger.info("=" * 60)

        # --- Step 2: Feed scoring ---
        logger.info("STEP 2 — FEED SCORING")
        logger.info("=" * 60)
        top_posts = await run_feed_scoring(page)
        if not top_posts:
            logger.warning("No posts collected — aborting")
            return 1
        logger.info("=" * 60)

        # --- Step 3: Likes ---
        logger.info("STEP 3 — LIKES")
        logger.info("=" * 60)
        liked = await like_posts(page, top_posts, max_likes=settings.like_count)
        if liked:
            logger.info(f"Liked posts by: {', '.join(liked)}")
        else:
            logger.info("No posts liked")
        logger.info("=" * 60)

        # --- Step 4: Comment suggestions ---
        logger.info("STEP 4 — COMMENT SUGGESTIONS")
        logger.info("=" * 60)
        gen = get_comment_generator()
        gen_type = type(gen).__name__
        logger.info(f"Generator: {gen_type}")

        cc = settings.comment_count
        suggestions = gen.generate_suggestions(top_posts, max_selected=cc, min_selected=min(2, cc))
        total = len(suggestions)
        selected = sum(1 for s in suggestions if s.should_comment)
        logger.info(f"Candidates: {total}")
        logger.info(f"Selected:   {selected}")
        logger.info("=" * 60)

        report_candidates = []
        for s in suggestions:
            safe_author = _terminal_safe(s.author)
            text_preview = s.text[:200] + ("..." if len(s.text) > 200 else "")
            safe_text = _terminal_safe(text_preview)
            safe_reason = _terminal_safe(s.reason)
            logger.info("-" * 3)
            logger.info(f"Candidate #{s.rank}")
            logger.info(f"Author: {safe_author}")
            logger.info(f"Feed score: {s.score:.1f}")
            sc = "True" if s.should_comment else "False"
            logger.info(f"Should comment: {sc}")
            logger.info(f"Confidence: {s.confidence:.2f}")
            logger.info(f"Reason: {safe_reason}")
            logger.info(f"Post text: {safe_text}")
            if s.suggested_comment:
                logger.info(f"Suggested comment: {_terminal_safe(s.suggested_comment)}")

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
        logger.info("-" * 3)
        # --- Step 5: Save report ---
        out_dir = Path("output")
        out_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"full_workflow_{timestamp}.json"

        report = {
            "meta": {
                "timestamp": timestamp,
                "account": settings.linkedin_email,
                "session_mode": settings.session_mode,
                "comment_generation_mode": settings.comment_generation_mode,
                "liked_authors": liked,
                "total_candidates": total,
                "selected_count": selected,
            },
            "candidates": report_candidates,
        }
        
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        logger.info(f"Report saved: {out_path}")

        # --- Summary ---
        logger.info("=" * 60)
        logger.info("WORKFLOW COMPLETE")
        logger.info(f"Posts liked: {len(liked)}")
        logger.info(f"Comments drafted: {selected}/{total}")
        logger.info(f"Generator: {gen_type}")
        logger.info("=" * 60)

        input(f"\n{dim('Press Enter to close browser and exit...')}")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))