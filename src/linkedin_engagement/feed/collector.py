"""LinkedIn feed collection — scroll, extract, parse."""

import re
from typing import Optional
from dataclasses import dataclass

from playwright.async_api import Page

from linkedin_engagement.infra.logging import get_logger

logger = get_logger()


@dataclass
class FeedPost:
    """Represents a LinkedIn feed post with extracted signals."""
    id: str
    author: str
    text: str
    reactions: int
    comments: int
    has_media: bool
    is_first_degree: bool
    age_label: str
    score: float | None = None


def normalize_text(text: str) -> str:
    if not text:
        return ""
    return re.sub(r'\s+', ' ', text.strip())


def _strip_ctrl(text: str) -> str:
    """Strip terminal control characters, keep all visible Unicode."""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)


def parse_number(text: str) -> int:
    """Parse a numeric string like '409', '1.2k', '1,234' into an int."""
    if not text:
        return 0
    text = text.strip().replace(',', '').replace(' ', '')
    if text.lower().endswith('k'):
        try:
            return int(float(text[:-1]) * 1000)
        except ValueError:
            return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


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


_REACTION_BTN = 'button[aria-label*="Reaction"]'
_COMMENT_BTN = 'button[aria-label="Comment"]'


async def _extract_post_text(post_el, full_text: str) -> str:
    """Extract the actual post content from the full innerText by removing
    LinkedIn's structural prefix sections.

    The full innerText of a post looks like:
      Feed post\nRecommended for you\n\nAuthor Name • 2nd\nHeadline\n\nREAL TEXT\n\n5d • ...

    We strip everything up to the first double-newline that follows the
    author/headline block, then take the first substantial paragraph.
    """
    result = await post_el.evaluate("""
        (el) => {
            const text = el.innerText || '';
            const sections = text.split(/\\n{2,}/).map(s => s.trim()).filter(s => s.length > 0);

            const filtered = [];
            for (let i = 1; i < sections.length; i++) {
                const ts = sections[i];

                if (ts.length < 4) continue;
                if (/^Feed post/i.test(ts)) continue;
                if (/^(Start a post|Sort by:)/.test(ts)) continue;
                if (/^View my blog/i.test(ts)) continue;

                if (ts.includes('Recommended for you')) continue;
                if (ts.includes('Add to your feed')) continue;
                if (ts.includes('New comment in your group')) continue;
                if (ts.includes('Beginning of dialog')) continue;

                if (/^Follow\\b/i.test(ts)) continue;
                if (/^Message\\b/i.test(ts)) continue;
                if (/^Connect\\b/i.test(ts)) continue;
                if (/^Sign in/i.test(ts)) continue;
                if (/^Join now/i.test(ts)) continue;
                if (/^Promoted/i.test(ts)) continue;

                if (/^\\d+[dwmoy]?\\s*\\u2022?\\s*$/i.test(ts)) continue;
                // Timestamp + status (e.g. "19h • Edited", "5d • 123 reactions")
                if (/^\\d+[dwmoy]?\\s*[\\u2022\\u25CF\\u25E6]/.test(ts) && ts.length < 40) continue;
                if (/^\\d+[dwmoy]?\\s*[\\u2022\\u25CF\\u25E6]/.test(ts) && /(reaction|comment|edited|promoted|repost)/i.test(ts)) continue;
                // Short timestamp-like fragment (e.g. "9h ?" with emoji, "5m")
                if (/^\\d+[dwmoy]/.test(ts) && ts.length < 20) continue;
                // Bullet-separated headline sections (e.g. "Role • Company • Location")
                if (ts.includes('\\u2022') && ts.length < 120) continue;
                if (/\\u2022\\s*\\d+(st|nd|rd)/i.test(ts.slice(0, 150))) continue;

                // Social proof text (reposts, reactions, replies)
                if (/(finds this|likes this|replied to|commented on)/i.test(ts) && ts.length < 60) continue;

                // Normalize common Unicode vertical-bar variants to plain '|'.
                // LinkedIn author headlines frequently use these as separators.
                const normalized = ts.replace(/[│┃║❘∣⎹⏐▕┊┋\u2014\u2013]/g, '|');
                const pipes = (normalized.match(/\\|/g) || []).length;
                if (pipes >= 1 && ts.length < 140) continue;
                if (pipes >= 2 && ts.length < 250) continue;

                if (ts.length < 50 && /^[\\p{Lu}][\\p{L}]+\\s+[\\p{Lu}][\\p{L}]+(\\s+[\\p{Lu}][\\p{L}]+)?$/u.test(ts)) continue;
                // Single-capitalized-word company/brand names (e.g. "JobRunr", "SoftServe")
                if (ts.length < 30 && /^[\\p{Lu}][\\p{L}\\d]+$/u.test(ts.trim())) continue;
                if (/^[\\d][\\d,]*\\s+followers?/i.test(ts)) continue;
                if (/likes this/i.test(ts) && ts.length < 80) continue;
                if (/reposted this/i.test(ts) && ts.length < 60) continue;
                if (/\\(moderated\\)/i.test(ts) && ts.length < 80) continue;
                if (/^(Show translation|\\u2026 more)/i.test(ts)) continue;
                if (/^[\\d,.]+(\\n[\\d,.]+)*$/.test(ts)) continue;

                filtered.push(ts);
            }

            if (filtered.length > 0) {
                return filtered[0];
            }

            // Fallback: return the longest section that contains at least one lowercase letter
            const candidates = sections.filter(s => s.length >= 10 && /[a-z]/.test(s));
            if (candidates.length > 0) {
                candidates.sort((a, b) => b.length - a.length);
                return candidates[0];
            }
            return '';
        }
    """)
    if not result:
        return ""
    return normalize_text(result)


async def _extract_author(post_el) -> str:
    """Extract author name from button aria-labels (most reliable)."""
    author = await post_el.evaluate("""
        (el) => {
            const buttons = el.querySelectorAll('button');
            // Prefer control menu label: "Open control menu for post by <name>"
            for (const b of buttons) {
                const label = b.getAttribute('aria-label') || '';
                const m = label.match(/post by (.+)$/i);
                if (m) return m[1].trim();
            }
            // Fallback: Follow button: "Follow <name>"
            for (const b of buttons) {
                const label = b.getAttribute('aria-label') || '';
                const m = label.match(/^Follow (.+)$/i);
                if (m) return m[1].trim();
            }
            return '';
        }
    """)
    if author:
        return normalize_text(author)
    return "Unknown"


async def extract_post_data(post_el, index: int) -> Optional[FeedPost]:
    """Extract all relevant data from a post element."""
    try:
        post_id = await post_el.get_attribute("componentkey") or f"post_{index}"
        full_text = await post_el.inner_text()

        # --- Author ---
        author = await _extract_author(post_el)

        # --- Post text ---
        text = await _extract_post_text(post_el, full_text)

        # --- Reactions ---
        reactions = 0
        try:
            react_button = post_el.locator(_REACTION_BTN).first
            if await react_button.count() > 0:
                txt = (await react_button.inner_text()).strip()
                if txt and txt != '\u200b':
                    reactions = parse_number(txt)
        except Exception:
            pass

        # --- Comments ---
        comments = 0
        try:
            comment_button = post_el.locator(_COMMENT_BTN).first
            if await comment_button.count() > 0:
                txt = (await comment_button.inner_text()).strip()
                if txt and txt != '\u200b':
                    comments = parse_number(txt)
        except Exception:
            pass

        # --- Media (images beyond profile avatar) ---
        has_media = await post_el.evaluate("""
            (el) => {
                const imgs = el.querySelectorAll('img');
                let contentImages = 0;
                imgs.forEach(img => {
                    const src = (img.src || '');
                    const alt = (img.alt || '');
                    // Profile avatars usually have "profile" in alt or are 100x100
                    if (alt.includes('profile') || src.includes('profile')) return;
                    if (src.includes('profile-displayphoto')) return;
                    contentImages++;
                });
                return contentImages > 0;
            }
        """)

        # --- Connection degree ---
        is_first_degree = bool(re.search(r'\b1st\b', full_text))

        # --- Age label (e.g. "5d", "1w", "3h") from full text ---
        age_label = ""
        age_match = re.search(r'(\d+[mhdw])\s*[•·]', full_text)
        if age_match:
            age_label = age_match.group(1)
        else:
            # Fallback: just find any "Xd", "Xh", "Xw pattern
            age_match = re.search(r'\b(\d+[dhmw])\b', full_text)
            if age_match:
                age_label = age_match.group(1)

        return FeedPost(
            id=str(post_id),
            author=author,
            text=text,
            reactions=reactions,
            comments=comments,
            has_media=has_media,
            is_first_degree=is_first_degree,
            age_label=age_label,
        )
    except Exception as e:
        logger.debug("Failed to extract post %d: %s", index, e)
        return None


async def _detect_scroll_container(page: Page) -> dict:
    """Detect the actual scrollable container in the LinkedIn feed layout.

    Marks the container element with ``data-feed-scroll`` so subsequent
    scroll/diagnostic calls can reference it via a valid CSS selector.

    Returns a dict with keys:
        method: 'window' | 'container'
        selector: CSS selector for the container element
        scroll_height / client_height / scroll_top: metrics
    """
    info = await page.evaluate("""
        () => {
            // Clear any previous marker
            const old = document.querySelector('[data-feed-scroll]');
            if (old) old.removeAttribute('data-feed-scroll');

            const feedPost = document.querySelector('[role="listitem"][componentkey]');

            // ---------- 1. Named LinkedIn containers ----------
            const candidates = [
                { sel: '[role="main"]', name: 'role=main' },
                { sel: '.scaffold-finite-scroll__content', name: 'finite-scroll' },
                { sel: '.feed-shared-update-list-container', name: 'feed-update-list' },
            ];
            for (const c of candidates) {
                const el = document.querySelector(c.sel);
                if (el && el.scrollHeight > el.clientHeight + 30) {
                    el.setAttribute('data-feed-scroll', '1');
                    return {
                        method: 'container',
                        selector: '[data-feed-scroll]',
                        name: c.name,
                        scrollHeight: el.scrollHeight,
                        clientHeight: el.clientHeight,
                        scrollTop: el.scrollTop,
                    };
                }
            }

            // ---------- 2. Auto-detect: walk up from feed post ----------
            if (feedPost) {
                let parent = feedPost.parentElement;
                let depth = 0;
                while (parent && parent !== document.body && depth < 10) {
                    const cs = window.getComputedStyle(parent);
                    if ((cs.overflowY === 'auto' || cs.overflowY === 'scroll') &&
                        parent.scrollHeight > parent.clientHeight + 30) {
                        parent.setAttribute('data-feed-scroll', '1');
                        return {
                            method: 'container',
                            selector: '[data-feed-scroll]',
                            name: parent.tagName + (parent.className ? '.' + parent.className.slice(0, 60) : ''),
                            scrollHeight: parent.scrollHeight,
                            clientHeight: parent.clientHeight,
                            scrollTop: parent.scrollTop,
                        };
                    }
                    parent = parent.parentElement;
                    depth++;
                }
            }

            // ---------- 3. Window scroll ----------
            return {
                method: 'window',
                selector: 'window',
                scrollHeight: document.body.scrollHeight,
                clientHeight: window.innerHeight,
                scrollTop: window.scrollY,
            };
        }
    """)
    return info


async def _scroll_feed(page: Page, scroll_info: dict, scroll_num: int):
    """Perform one scroll attempt, with before/after diagnostics.

    Returns a dict with scroll and element-count metrics.
    """
    method = scroll_info.get('method', 'window')
    selector = scroll_info.get('selector')

    # Log state BEFORE scroll
    before = await page.evaluate("""
        () => ({
            scrollY: window.scrollY,
            bodyScrollHeight: document.body.scrollHeight,
            feedCount: document.querySelectorAll('[role="listitem"][componentkey]').length,
            containerScrollTop: (() => {
                const el = document.querySelector('[data-feed-scroll]');
                return el ? el.scrollTop : null;
            })(),
        })
    """)

    # --- Scroll attempt ---
    if method == 'container' and selector:
        await page.evaluate(f"""
            (() => {{
                const el = document.querySelector('{selector}');
                if (el) el.scrollBy({{top: 800, behavior: 'smooth'}});
            }})()
        """)
    else:
        await page.evaluate('window.scrollBy({top: 800, behavior: "smooth"})')

    await page.wait_for_timeout(1500)

    # Log state AFTER scroll
    after = await page.evaluate("""
        () => ({
            scrollY: window.scrollY,
            bodyScrollHeight: document.body.scrollHeight,
            feedCount: document.querySelectorAll('[role="listitem"][componentkey]').length,
            containerScrollTop: (() => {
                const el = document.querySelector('[data-feed-scroll]');
                return el ? el.scrollTop : null;
            })(),
        })
    """)

    scroll_pos_changed = False
    if method == 'container' and after.get('containerScrollTop') is not None:
        before_ct = before.get('containerScrollTop') or 0
        after_ct = after.get('containerScrollTop') or 0
        scroll_pos_changed = abs(after_ct - before_ct) > 5
    else:
        scroll_pos_changed = abs((after.get('scrollY') or 0) - (before.get('scrollY') or 0)) > 5

    new_elements = (after.get('feedCount') or 0) > (before.get('feedCount') or 0)

    diag_parts = [
        f"[scroll] Attempt #{scroll_num}: method={method}",
    ]
    if method == 'container' and after.get('containerScrollTop') is not None:
        diag_parts.append(f"container.scrollTop {before.get('containerScrollTop', 0)} -> {after.get('containerScrollTop', 0)}")
    else:
        diag_parts.append(f"window.scrollY {before.get('scrollY', 0)} -> {after.get('scrollY', 0)}")
    diag_parts.append(f"feed elements {before.get('feedCount', 0)} -> {after.get('feedCount', 0)}")

    logger.debug('; '.join(diag_parts))

    return {
        'scrolled': scroll_pos_changed,
        'new_elements': new_elements,
        'before_feed_count': before.get('feedCount', 0),
        'after_feed_count': after.get('feedCount', 0),
    }


async def collect_feed_posts(
    page: Page,
    target_valid_soft: int = 20,
    target_valid_min: int = 10,
    max_scrolls: int = 15,
    max_raw: int = 50,
) -> list[FeedPost]:
    """Collect posts from the feed by scrolling.

    Continues scrolling until at least ``target_valid_soft`` posts with
    non-empty extracted text are collected, or a stopping condition is met.
    If the feed is sparse and can't reach ``target_valid_min``, it's logged
    explicitly.

    Args:
        page: Playwright page on the LinkedIn feed.
        target_valid_soft: Preferred number of valid posts to collect.
        target_valid_min: Minimum viable count — below this logs a sparse feed.
        max_scrolls: Maximum scroll iterations as a safety bound.
        max_raw: Absolute upper bound on raw (unique) posts collected.

    Returns:
        A list of :class:`FeedPost` objects (may include posts with empty
        text — caller should filter).
    """
    posts: list[FeedPost] = []
    seen_ids: set[str] = set()
    consecutive_empty = 0
    consecutive_no_scroll = 0

    logger.info("[feed] Opening LinkedIn feed...")
    await page.wait_for_selector('[role="listitem"][componentkey]', timeout=30000)
    await page.wait_for_timeout(2000)  # Let React finish rendering

    # Detect scroll container once
    logger.info("[scroll] Detecting scroll container...")
    scroll_info = await _detect_scroll_container(page)
    logger.info("[scroll] Container: method=%s, selector=%s, scrollHeight=%s, clientHeight=%s",
                scroll_info.get('method'), scroll_info.get('selector'),
                scroll_info.get('scrollHeight'), scroll_info.get('clientHeight'))

    # If method is 'unknown', try keyboard-based scrolling as alternate approach
    needs_keyboard_fallback = scroll_info.get('method') == 'unknown'

    for scroll_num in range(max_scrolls):
        post_locators = page.locator('[role="listitem"][componentkey]')
        count = await post_locators.count()

        # Collect any NEW posts from current DOM
        new_in_this_scroll = 0
        for i in range(count):
            if len(posts) >= max_raw:
                break

            post_el = post_locators.nth(i)
            post_id = await post_el.get_attribute("componentkey") or f"el_{i}"

            if post_id in seen_ids:
                continue
            seen_ids.add(post_id)

            post = await extract_post_data(post_el, i)
            if post:
                posts.append(post)
                new_in_this_scroll += 1

        # Count valid posts (non-empty extracted text — same text used in scoring)
        valid_count = sum(1 for p in posts if p.text.strip())

        logger.info("[feed] Scroll %d/%d: %d elements, %d unique, %d with extracted text",
                  scroll_num + 1, max_scrolls, count, len(posts), valid_count)

        # --- Stopping conditions ---

        if valid_count >= target_valid_soft:
            logger.info("[feed] Reached %d posts with extracted text — stopping", target_valid_soft)
            break

        if len(posts) >= max_raw:
            logger.info("[feed] Reached raw limit of %d unique posts — stopping", max_raw)
            break

        if new_in_this_scroll == 0:
            consecutive_empty += 1
            if consecutive_empty >= 3 and (consecutive_no_scroll >= 3 or scroll_num >= 6):
                logger.info("[feed] No new posts after %d consecutive scrolls — stopping", consecutive_empty)
                break
        else:
            consecutive_empty = 0

        # --- Scroll ---

        diag = await _scroll_feed(page, scroll_info, scroll_num + 1)

        if not diag['scrolled']:
            consecutive_no_scroll += 1
        else:
            consecutive_no_scroll = 0

        # If scroll didn't move and we haven't seen new content, try keyboard fallback once
        if consecutive_no_scroll >= 2 and needs_keyboard_fallback:
            logger.warning("[scroll] Window/container scroll not moving — trying keyboard PageDown...")
            await page.keyboard.press("PageDown")
            await page.wait_for_timeout(1500)
            # Re-check
            after_count = await page.locator('[role="listitem"][componentkey]').count()
            logger.info("[scroll] After PageDown: %d elements", after_count)
            needs_keyboard_fallback = False  # only try once

        # Also try hovering over feed and using mouse wheel as another fallback
        if consecutive_no_scroll >= 3:
            logger.info("[scroll] Trying mouse wheel on feed area...")
            feed_post = page.locator('[role="listitem"][componentkey]').first
            if await feed_post.count() > 0:
                await feed_post.hover()
                await page.mouse.wheel(0, 1200)
                await page.wait_for_timeout(1500)
                after_count = await page.locator('[role="listitem"][componentkey]').count()
                logger.info("[scroll] After mouse wheel: %d elements", after_count)

    valid_count = sum(1 for p in posts if p.text.strip())
    empty_count = len(posts) - valid_count
    logger.info("[feed] Collection complete: %d total, %d with text (%d empty/filtered)",
                len(posts), valid_count, empty_count)
    if valid_count < target_valid_min:
        logger.warning(
            "Sparse feed: only %d valid posts after %d scroll attempts (min target is %d) — "
            "feed likely exhausted",
            valid_count, max_scrolls, target_valid_min,
        )
    return posts