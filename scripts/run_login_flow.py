"""LinkedIn login script - authenticate and save session.

This script runs the LinkedIn login flow. It will:
1. Load existing session for the configured email (from .env)
2. If session valid, refresh and exit
3. If credentials configured, attempt automated login
4. If automated login fails and fallback enabled, allow manual login in browser
5. Save session on success

Requires .env file with LINKEDIN_EMAIL and LINKEDIN_PASSWORD for automated login.
"""

import asyncio
import sys
from linkedin_engagement.auth import LinkedInAuth
from linkedin_engagement.config import get_settings
from linkedin_engagement.infra import get_logger, setup_logging

logger = get_logger()


async def main() -> int:
    setup_logging()
    settings = get_settings()

    logger.info("=" * 60)
    logger.info("LinkedIn Engagement - Login Flow")
    logger.info("=" * 60)
    logger.info(f"Account: {settings.linkedin_email or 'NOT CONFIGURED'}")
    logger.info(f"Headless: {settings.headless}")
    logger.info(f"Manual fallback: {settings.allow_manual_login_fallback}")
    logger.info(f"Session dir: {settings.auth_storage_path}")
    logger.info("=" * 60)

    if not settings.linkedin_email:
        logger.error("ERROR: LINKEDIN_EMAIL not set in .env")
        logger.error("Copy .env.example to .env and configure your credentials")
        return 1

    auth = LinkedInAuth(settings)
    success = await auth.run_login_flow()

    logger.info("=" * 60)
    if success:
        logger.info("SUCCESS: Logged in and session saved")
        session_file = settings.session_file_for_email(settings.linkedin_email)
        logger.info(f"Session: {session_file}")
        return 0
    else:
        logger.error("FAILED: Login unsuccessful")
        if settings.allow_manual_login_fallback:
            logger.info("Tip: Run again to retry manual login, or set ALLOW_MANUAL_LOGIN_FALLBACK=false to disable")
        return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))