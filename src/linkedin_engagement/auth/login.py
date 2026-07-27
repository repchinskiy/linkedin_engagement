"""LinkedIn authentication and session management.

Provides automated login with credential-based authentication,
session persistence per account, and optional manual fallback.
"""

import json
import logging
from pathlib import Path
from typing import Optional

from playwright.async_api import BrowserContext, Page

from linkedin_engagement.config.settings import Settings, get_settings, mask_email
from linkedin_engagement.infra.browser import create_linkedin_context

logger = logging.getLogger(__name__)


class LinkedInAuth:
    """Manages LinkedIn authentication and session persistence."""

    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        self.auth_dir = self.settings.auth_storage_path
        self.auth_dir.mkdir(parents=True, exist_ok=True)

    def _session_file_for_email(self, email: str) -> Path:
        """Generate session file path from email (hashed for privacy).

        Uses the same hashing logic as Settings.session_file_for_email
        for consistency.
        """
        return self.settings.session_file_for_email(email)

    def load_session(self, email: str) -> Optional[dict]:
        """Load saved session state for the given email."""
        session_file = self._session_file_for_email(email)
        if session_file.exists():
            logger.info("Found existing session for %s at %s", mask_email(email), session_file)
            with open(session_file, "r") as f:
                return json.load(f)
        logger.info("No saved session found for %s", mask_email(email))
        return None

    async def save_session(self, context: BrowserContext, email: str) -> None:
        """Save browser storage state to session file."""
        session_file = self._session_file_for_email(email)
        state = await context.storage_state()
        with open(session_file, "w") as f:
            json.dump(state, f)
        logger.info("Session saved for %s to %s", mask_email(email), session_file)

    async def _check_logged_in(self, page: Page) -> bool:
        """Check if the current session is valid by navigating to the feed.

        A session is valid only if, after navigating to the protected feed
        URL and waiting for all network activity to settle:
          - the page URL contains ``/feed/`` and does NOT contain
            ``login``, ``checkpoint``, or ``challenge``;
          - a logged-in-only UI indicator is present on the page.
        """
        try:
            logger.info("Checking existing session by opening protected feed page...")

            await page.goto(
                self.settings.linkedin_feed_url,
                timeout=self.settings.navigation_timeout_ms,
                wait_until="domcontentloaded",
            )

            # Brief bounded wait for LinkedIn JS redirects to settle.
            await page.wait_for_timeout(2000)

            url = page.url.lower()

            # Negative checks: redirected away from feed.
            if "login" in url or "checkpoint" in url or "challenge" in url:
                logger.info(
                    "Existing session invalid: redirected to login/challenge (%s)",
                    page.url,
                )
                return False

            if "/feed/" not in url:
                logger.info(
                    "Existing session invalid: unexpected destination (%s)",
                    page.url,
                )
                return False

            # Positive logged-in indicator: the global nav bar with a link
            # back to the feed is only rendered after authentication.
            has_nav = await page.evaluate("""
                () => {
                    const header = document.querySelector('header');
                    if (!header) return false;
                    return header.querySelector('a[href*="/feed/"]') !== null;
                }
            """)
            if not has_nav:
                logger.info(
                    "Existing session invalid: no authenticated navigation bar detected",
                )
                return False

            logger.info("Existing session validated via feed access")
            return True

        except Exception as e:
            logger.debug("Login check failed: %s", e)
            return False

    async def _attempt_automated_login(self, page: Page) -> bool:
        """Attempt automated login using credentials from settings."""
        email = self.settings.linkedin_email
        password = self.settings.linkedin_password

        if not email or not password:
            logger.info("No credentials configured for automated login")
            return False

        logger.info("Attempting automated login for %s", mask_email(email))
        try:
            await page.goto(
                self.settings.linkedin_login_url,
                timeout=self.settings.navigation_timeout_ms,
                wait_until="domcontentloaded",
            )

            # Wait for login form to be present (handles slow page loads / redirects)
            await page.wait_for_selector('input[type="email"]', state="attached", timeout=self.settings.navigation_timeout_ms)

            # Resolve visible email input
            email_input = await self._resolve_visible_email_input(page)
            if not email_input:
                return False

            # Resolve visible password input
            password_input = await self._resolve_visible_password_input(page)
            if not password_input:
                return False

            # Wait for login buttons to be present (they may load after inputs)
            await page.wait_for_selector('button[type="button"]', state="attached", timeout=self.settings.navigation_timeout_ms)

            # Resolve visible primary login button
            login_button = await self._resolve_visible_login_button(page)
            if not login_button:
                return False

            # Fill email
            await email_input.click()
            await email_input.fill(email)
            await email_input.press("Tab")  # move focus to password

            # Sanity check: verify email was entered
            email_value = await email_input.input_value()
            if not email_value:
                logger.warning("Email input appears empty after fill")
                return False

            # Fill password
            await password_input.click()
            await password_input.fill(password)

            # Sanity check: verify password was entered (non-empty)
            pwd_value = await password_input.input_value()
            if not pwd_value:
                logger.warning("Password input appears empty after fill")
                return False

            # Click login button
            await login_button.click()

            # Wait for navigation to feed (same pattern as manual login)
            try:
                await page.wait_for_url(
                    "**/feed/**",
                    timeout=self.settings.login_wait_timeout_ms,
                )
                logger.info("Automated login successful - feed reached for %s", mask_email(email))
                return True
            except Exception:
                # Check for 2FA/challenge
                if "checkpoint" in page.url or "challenge" in page.url:
                    logger.warning("Login challenge detected (2FA/captcha) - automated login cannot proceed")
                    return False

                # Fallback: check if we're logged in via feed access
                if await self._check_logged_in(page):
                    logger.info("Automated login successful - feed accessible for %s", mask_email(email))
                    return True

                logger.warning("Automated login did not reach feed, current URL: %s", page.url)
                return False

        except Exception as e:
            logger.warning("Automated login failed: %s", e)
            return False

    async def _resolve_single_visible(self, locator, label: str) -> Optional[object]:
        """Resolve exactly one visible element from a locator.

        Returns the element if exactly one visible match, else None.
        Logs diagnostics with total/visible counts on failure.
        """
        total = await locator.count()
        visible_indices = []
        for i in range(total):
            if await locator.nth(i).is_visible():
                visible_indices.append(i)

        if len(visible_indices) == 1:
            return locator.nth(visible_indices[0])

        if visible_indices:
            logger.warning("%s: %d total, %d visible (indices: %s)",
                           label, total, len(visible_indices), visible_indices)
        else:
            logger.warning("%s: %d total, 0 visible", label, total)
        return None

    async def _resolve_visible_email_input(self, page: Page):
        """Resolve the visible email/username input on the login page.

        Based on diagnostics:
        - 2 inputs match type=email
        - 1 visible with autocomplete containing "username"
        - 1 hidden with autocomplete containing "username"
        """
        # Primary: visible input with type=email and autocomplete containing username
        primary = page.locator('input[type="email"][autocomplete*="username"]')
        result = await self._resolve_single_visible(primary, "email input (primary)")
        if result:
            logger.debug("Resolved visible email input via primary selector")
            return result

        # Fallback: any visible input[type="email"]
        fallback = page.locator('input[type="email"]')
        result = await self._resolve_single_visible(fallback, "email input (fallback)")
        if result:
            logger.debug("Resolved visible email input via fallback")
            return result

        return None

    async def _resolve_visible_password_input(self, page: Page):
        """Resolve the visible password input on the login page.

        Based on diagnostics:
        - 2 inputs match type=password
        - 1 visible with autocomplete="current-password"
        - 1 hidden with autocomplete="current-password"
        """
        # Primary: visible input with type=password and autocomplete=current-password
        primary = page.locator('input[type="password"][autocomplete="current-password"]')
        result = await self._resolve_single_visible(primary, "password input (primary)")
        if result:
            logger.debug("Resolved visible password input via primary selector")
            return result

        # Fallback: any visible input[type="password"]
        fallback = page.locator('input[type="password"]')
        result = await self._resolve_single_visible(fallback, "password input (fallback)")
        if result:
            logger.debug("Resolved visible password input via fallback")
            return result

        return None

    async def _resolve_visible_login_button(self, page: Page):
        """Resolve the visible primary login button using text-based heuristic.

        Current runtime DOM (confirmed):
        - 8 button[type="button"] elements total
        - 1 visible button with exact text "Увійти" (localized "Sign in"/"Login")
        - Multiple visible Microsoft/Apple/show-password buttons (exclude these)
        """
        locator = page.locator('button[type="button"]')
        total = await locator.count()

        # Known login action texts (localized) - exact match only
        login_texts = {"sign in", "login", "log in", "увійти", "войти", "anmelden", "se connecter", "iniciar sesión", "accedi", "entrar"}

        # Known social/exclude texts - buttons containing these are NOT the primary login
        exclude_texts = {"microsoft", "apple", "google", "show password", "show", "hide", "forgot", "new to", "join now", "sign up"}

        visible_candidates = []

        for i in range(total):
            el = locator.nth(i)
            if await el.is_visible():
                text = (await el.inner_text()).strip().lower()
                if text:
                    # Exact match for login action text
                    is_login = text in login_texts
                    # Exclude social/secondary buttons
                    is_exclude = any(et in text for et in exclude_texts)
                    if is_login and not is_exclude:
                        visible_candidates.append((i, text))

        if len(visible_candidates) == 1:
            idx, text = visible_candidates[0]
            logger.debug("Resolved visible login button: '%s'", text)
            return locator.nth(idx)

        # Diagnostic on failure
        details = []
        for i in range(total):
            el = locator.nth(i)
            if await el.is_visible():
                text = (await el.inner_text()).strip()
                if text:
                    details.append(f"  [{i}] visible: '{text}'")
                else:
                    details.append(f"  [{i}] visible: (empty text)")

        logger.warning("Could not uniquely resolve visible login button. Candidates: %d\n%s",
                       len(visible_candidates), "\n".join(details))
        return None

    async def _wait_for_manual_login(self, page: Page) -> bool:
        """Wait for user to complete manual login in browser."""
        logger.info("Waiting for manual login (up to %ds)...", self.settings.login_wait_timeout_ms // 1000)
        try:
            await page.wait_for_url(self.settings.linkedin_feed_url + "*", timeout=self.settings.login_wait_timeout_ms)
            logger.info("Manual login detected - redirected to feed")
            return True
        except Exception:
            logger.warning("Manual login timeout or navigation failed")
            return False

    async def run_login_flow(self) -> bool:
        """Execute the complete login flow for the configured account.

        Flow:
        1. Check for existing valid session
        2. Attempt automated login with credentials
        3. Fall back to manual login if enabled
        4. Save session on success

        The underlying browser context is created through the centralized
        :func:`create_linkedin_context` factory, which respects the configured
        ``session_mode`` (persistent or storage_state).
        """
        email = self.settings.linkedin_email
        if not email:
            logger.error("LINKEDIN_EMAIL not configured in environment")
            return False

        logger.info("Starting login flow for %s", mask_email(email))

        ctx = await create_linkedin_context(
            headless=self.settings.headless,
            session_mode=self.settings.session_mode,
        )
        try:
            page = await ctx.new_page()

            # Check if existing session works by navigating to the feed.
            # In persistent mode the profile carries the session; in storage_state
            # mode the factory already loaded the saved JSON state.
            if await self._check_logged_in(page):
                logger.info("Session validated for %s — proceeding", mask_email(email))
                await self.save_session(ctx.context, email)
                return True

            logger.info("Session invalid — starting login flow for %s", mask_email(email))

            # Try automated login
            if await self._attempt_automated_login(page):
                await self.save_session(ctx.context, email)
                return True

            # Fall back to manual login
            if self.settings.allow_manual_login_fallback:
                logger.info("Falling back to manual login (ALLOW_MANUAL_LOGIN_FALLBACK=true)")
                await page.goto(
                    self.settings.linkedin_login_url,
                    timeout=self.settings.navigation_timeout_ms,
                    wait_until="domcontentloaded",
                )
                if await self._wait_for_manual_login(page):
                    await self.save_session(ctx.context, email)
                    return True
                return False

            logger.error("Login failed and manual fallback disabled")
            return False
        finally:
            await ctx.close()


async def run_login_flow() -> bool:
    """Convenience function for backward compatibility."""
    auth = LinkedInAuth()
    return await auth.run_login_flow()


def setup_logging(level: int = logging.INFO) -> None:
    """Configure application logging."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


async def save_current_session(context: BrowserContext, email: str) -> None:
    """Save current browser context storage state to session file.

    Standalone helper for manual login bootstrap (e.g., from bootstrap_session.py).
    Does not run any login flow - only saves the current context's storage state.

    Args:
        context: The Playwright browser context to save
        email: Email address to use for session file naming
    """
    auth = LinkedInAuth()
    session_file = auth._session_file_for_email(email)
    session_file.parent.mkdir(parents=True, exist_ok=True)
    state = await context.storage_state()
    with open(session_file, "w") as f:
        json.dump(state, f)
    logger.info("Session saved for %s to %s", mask_email(email), session_file)