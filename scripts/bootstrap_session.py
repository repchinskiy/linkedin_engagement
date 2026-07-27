#!/usr/bin/env python3
"""Bootstrap script: solve LinkedIn challenge manually and persist session.

This script:
- Opens a headful browser with a persistent profile (reuses browser fingerprint)
- Navigates to LinkedIn feed
- If a challenge or login page appears, waits for the user to solve it manually
- After reaching the feed, saves the session state to the persistent profile
- Subsequent runs of scripts/score_feed.py will reuse the same profile

Usage:
    python scripts/bootstrap_session.py
"""

import asyncio
import logging
import sys

from linkedin_engagement.config import get_settings
from linkedin_engagement.infra import LinkedInSession, get_logger, setup_logging

logger = get_logger()


async def main() -> int:
    # Initialize centralized logging
    setup_logging()

    settings = get_settings()

    if not settings.linkedin_email:
        logger.error("ERROR: LINKEDIN_EMAIL not set in .env")
        return 1

    logger.info("=" * 60)
    logger.info("LINKEDIN ENGAGEMENT SESSION BOOTSTRAP STARTED")
    logger.info(f"Account: {settings.linkedin_email}")
    logger.info("=" * 60)

    logger.info("Opening LinkedIn with persistent profile for session bootstrap...")
    logger.info("Account: %s", settings.linkedin_email)

    async with LinkedInSession(headless=False) as page:
        # Navigate to feed
        logger.info("Navigating to LinkedIn feed...")
        await page.goto(settings.linkedin_feed_url, wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        current_url = page.url
        logger.info("Current URL: %s", current_url)

        # If we're on feed, session is good
        if current_url.startswith("https://www.linkedin.com/feed") or current_url.startswith(
            "https://www.linkedin.com/feed/"
        ):
            logger.info("Session is VALID - you are on the feed")
            logger.info("Profile saved. Run 'python scripts/score_feed.py' to score posts.")
            logger.info("=" * 60)
            return 0

        # If on login/challenge, wait for manual solving
        if "login" in current_url or "checkpoint" in current_url or "challenge" in current_url:
            logger.warning("Challenge or login page detected")
            logger.info("Please complete the verification / login manually in the browser...")
            logger.info("Waiting for navigation to feed (up to 5 minutes)...")

            try:
                await page.wait_for_url("**/feed/**", timeout=5 * 60 * 1000)
                logger.info("Challenge solved / login complete - reached feed!")
                logger.info(
                    "Session saved to persistent profile. "
                    "Run 'python scripts/score_feed.py' to score posts."
                )
                logger.info("=" * 60)
                return 0
            except Exception:
                logger.error("Timeout waiting for challenge to be solved")
                logger.info("=" * 60)
                return 1

        logger.warning("Unknown page state: %s", current_url)
        logger.info("=" * 60)
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))