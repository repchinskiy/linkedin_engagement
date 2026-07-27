#!/usr/bin/env python3
"""LinkedIn feed scoring script - dry run for top 10 posts.

This script assumes a valid session already exists (created by scripts/run_login_flow.py).
It only performs feed scoring - no login logic.
"""

import asyncio
import sys

from linkedin_engagement.config import get_settings
from linkedin_engagement.infra import LinkedInSession
from linkedin_engagement.feed import run_feed_scoring
from linkedin_engagement.infra import get_logger, setup_logging

logger = get_logger()


async def main() -> int:
    # Initialize centralized logging
    setup_logging()

    settings = get_settings()

    logger.info("=" * 60)
    logger.info("LinkedIn Engagement - Feed Scoring (Dry Run)")
    logger.info("=" * 60)
    logger.info(f"Account: {settings.linkedin_email or 'NOT CONFIGURED'}")
    logger.info(f"Headless: {settings.headless}")
    logger.info("=" * 60)

    if not settings.linkedin_email:
        logger.error("ERROR: LINKEDIN_EMAIL not set in .env")
        return 1

    async with LinkedInSession(headless=settings.headless) as page:
        # Verify we're on the feed (session should be valid)
        await page.goto(settings.linkedin_feed_url, wait_until="domcontentloaded")

        # Check if we're actually on the feed
        current_url = page.url
        if "feed" not in current_url:
            if "challenge" in current_url or "checkpoint" in current_url:
                logger.error(
                    "LinkedIn security challenge page detected at %s. "
                    "Run 'python scripts/bootstrap_session.py' and solve the challenge manually, "
                    "then retry this script.",
                    current_url,
                )
            elif "login" in current_url:
                logger.error(
                    "Redirected to login page at %s. "
                    "Session expired. Run 'python scripts/run_login_flow.py' first.",
                    current_url,
                )
            else:
                logger.error("Unexpected page at %s - not on feed.", current_url)
            return 1

        logger.info("Session valid - running feed scoring...")
        top_posts = await run_feed_scoring(page)

        if not top_posts:
            logger.warning("No posts found or scored")
            return 1

        logger.info("Feed scoring complete. Top %d posts selected.", len(top_posts))

        logger.info("=" * 60)
        logger.info("WORKFLOW COMPLETE")
        logger.info(f"Posts scored: {len(top_posts)}")
        logger.info("=" * 60)

        input("\nPress Enter to close the browser and exit...")
        return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))