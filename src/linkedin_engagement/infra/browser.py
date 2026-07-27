"""Shared browser context utilities for session reuse.

Two session modes are supported:

1. **persistent** (default) — uses `launch_persistent_context()` with a real
   Chrome user-data-dir.  Cookies, localStorage, cache, and browser fingerprint
   survive across runs, avoiding repeated LinkedIn security challenges.

2. **storage_state** (fallback) — uses `browser.new_context(storage_state=...)`
   with a JSON session file per account.  Works but every fresh browser launch
   may trigger a LinkedIn captcha/challenge.

Callers should use the unified `LinkedInSession` context manager or the
`create_linkedin_context()` factory; they abstract away the mode differences.

.auth directory contains persistent session state and MUST NOT be deleted
by automation or feed/debug scripts.
"""

import logging
from pathlib import Path

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright
from playwright_stealth import Stealth

from linkedin_engagement.config.settings import get_settings, load_storage_state, mask_email

logger = logging.getLogger(__name__)

# Realistic browser configuration to reduce anti-bot detection
_REAL_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
_BROWSER_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--no-first-run",
    "--no-zygote",
]
_VIEWPORT = {"width": 1920, "height": 1080}


async def _apply_stealth(context: BrowserContext) -> None:
    stealth = Stealth(
        navigator_languages_override=("en-US", "en"),
        navigator_platform_override="Win32",
    )
    await stealth.apply_stealth_async(context)
    logger.debug("Stealth evasions applied to context")


# ---------------------------------------------------------------------------
# Mode-specific context creation
# ---------------------------------------------------------------------------

async def _create_persistent_context(
    headless: bool,
    user_data_dir: str,
) -> BrowserContext:
    """Create a persistent browser context using a real Chrome profile.

    The profile keeps cookies, localStorage, cache, and browser fingerprint
    across runs — this is critical for LinkedIn because it challenges every
    fresh browser instance even with valid cookies.
    """
    profile_dir = Path(user_data_dir).resolve()
    profile_dir.mkdir(parents=True, exist_ok=True)

    pw = await async_playwright().start()
    context = await pw.chromium.launch_persistent_context(
        user_data_dir=str(profile_dir),
        headless=headless,
        args=_BROWSER_ARGS,
        user_agent=_REAL_UA,
        viewport=_VIEWPORT,
    )
    context._pw = pw  # stored for cleanup
    await _apply_stealth(context)

    logger.info("Created persistent context at %s", profile_dir)
    return context


async def _create_storage_state_context(
    headless: bool,
    email: str,
) -> tuple[Playwright, Browser, BrowserContext]:
    """Create an ephemeral context with storage_state loaded from saved session."""
    storage_state = load_storage_state(email)

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(
        headless=headless,
        args=_BROWSER_ARGS,
    )

    context_kwargs = {
        "user_agent": _REAL_UA,
        "viewport": _VIEWPORT,
    }
    if storage_state:
        context_kwargs["storage_state"] = storage_state

    context = await browser.new_context(**context_kwargs)
    await _apply_stealth(context)

    if storage_state:
        logger.info(
            "Created storage_state context with saved session for %s",
            email,
        )
    else:
        logger.warning(
            "No storage_state file found for %s, created fresh context",
            email,
        )

    return pw, browser, context


# ---------------------------------------------------------------------------
# Unified wrapper
# ---------------------------------------------------------------------------

class LinkedInContext:
    """Unified wrapper that normalises lifecycle across session modes.

    Usage:
        ctx = await create_linkedin_context(headless=False)
        page = await ctx.new_page()
        ...
        await ctx.close()
    """

    def __init__(
        self,
        context: BrowserContext,
        *,
        _pw=None,
        _browser=None,
        is_persistent: bool = False,
    ):
        self.context = context
        self._pw = _pw
        self._browser = _browser
        self.is_persistent = is_persistent

    async def new_page(self):
        return await self.context.new_page()

    async def close(self):
        if self.is_persistent:
            pw = getattr(self.context, "_pw", None)
            await self.context.close()
            if pw:
                await pw.stop()
        else:
            await self.context.close()
            if self._browser:
                await self._browser.close()
            if self._pw:
                await self._pw.stop()


# ---------------------------------------------------------------------------
# Public factory
# ---------------------------------------------------------------------------

async def create_linkedin_context(
    headless: bool | None = None,
    session_mode: str | None = None,
) -> LinkedInContext:
    """Create a browser context for LinkedIn work.

    Args:
        headless: Whether to run headless.  Defaults to settings.headless.
        session_mode: ``"persistent"`` or ``"storage_state"``.
                      Defaults to settings.session_mode.

    Returns:
        A :class:`LinkedInContext` wrapper.  Caller must close it via
        ``await ctx.close()`` when done.
    """
    settings = get_settings()
    headless = settings.headless if headless is None else headless
    mode = session_mode or settings.session_mode

    if mode == "persistent":
        email = settings.linkedin_email
        user_data_dir = str(settings.persistent_profile_dir_for_email(email))
        masked = mask_email(email) if email else "unknown"
        logger.info(
            "Using persistent profile for %s: %s",
            masked,
            user_data_dir,
        )
        context = await _create_persistent_context(
            headless=headless,
            user_data_dir=user_data_dir,
        )
        return LinkedInContext(context, is_persistent=True)

    elif mode == "storage_state":
        pw, browser, context = await _create_storage_state_context(
            headless=headless,
            email=settings.linkedin_email,
        )
        return LinkedInContext(context, _pw=pw, _browser=browser)

    else:
        raise ValueError(f"Unknown session_mode: {mode!r}")


# ---------------------------------------------------------------------------
# Convenience context manager
# ---------------------------------------------------------------------------

class LinkedInSession:
    """Async context manager wrapping :func:`create_linkedin_context`.

    Usage:
        async with LinkedInSession(headless=False) as page:
            await page.goto("https://www.linkedin.com/feed/")
            # do stuff
    """

    def __init__(self, headless: bool | None = None, session_mode: str | None = None):
        self.headless = headless
        self.session_mode = session_mode
        self._ctx: LinkedInContext | None = None
        self._page = None

    async def __aenter__(self):
        self._ctx = await create_linkedin_context(
            headless=self.headless,
            session_mode=self.session_mode,
        )
        self._page = await self._ctx.new_page()
        return self._page

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._ctx:
            await self._ctx.close()


# ---------------------------------------------------------------------------
# Legacy aliases — kept for backward compatibility
# ---------------------------------------------------------------------------

async def create_context_with_saved_session(
    headless: bool = True,
) -> tuple[Browser, BrowserContext]:
    """Legacy helper — creates storage_state context.

    Prefer :func:`create_linkedin_context` or :class:`LinkedInSession`
    for new code.
    """
    lctx = await create_linkedin_context(
        headless=headless, session_mode="storage_state"
    )
    return lctx._browser, lctx.context


class SessionContext:
    """Legacy context manager for storage_state mode.

    Prefer :class:`LinkedInSession` for new code.
    """

    def __init__(self, headless: bool = True):
        self.headless = headless
        self._lctx: LinkedInContext | None = None
        self._page = None

    async def __aenter__(self):
        self._lctx = await create_linkedin_context(
            headless=self.headless, session_mode="storage_state"
        )
        self._page = await self._lctx.new_page()
        return self._page

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._lctx:
            await self._lctx.close()
