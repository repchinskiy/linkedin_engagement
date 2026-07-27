"""LinkedIn real like mechanism.

LIKES ARE REAL — every call to :func:`like_posts` performs actual like
actions on real LinkedIn posts.  Use with caution.
"""

import logging

from playwright.async_api import Page

from linkedin_engagement.feed import FeedPost

logger = logging.getLogger(__name__)


async def like_posts(page: Page, posts: list[FeedPost], max_likes: int = 1) -> list[str]:
    """Like the top N scored posts on the LinkedIn feed.

    Matches each scored post to its DOM element by ``componentkey``,
    then finds and clicks the like button via JavaScript (native DOM click)
    for reliability.

    Args:
        page: Playwright page on the LinkedIn feed.
        posts: Scored feed posts.
        max_likes: Maximum posts to like (default 1).

    Returns:
        List of liked author names.
    """
    to_like = min(max_likes, len(posts))
    if to_like == 0:
        logger.info("No posts to like (LIKE_COUNT=0 or empty feed)")
        return []

    logger.info("Liking up to %d post(s)...", to_like)

    liked_authors: list[str] = []

    for i in range(to_like):
        post = posts[i]
        author = post.author or f"unknown_{i}"

        # Build selector for the post element
        is_generated_id = post.id.startswith("post_") if post.id else True
        if is_generated_id:
            post_el = page.locator('[role="listitem"][componentkey]').nth(i)
        else:
            post_el = page.locator(f'[role="listitem"][componentkey="{post.id}"]').first

        if await post_el.count() == 0:
            logger.warning("Post element for '%s' not found — skipping", author)
            continue

        # Scroll the post into view before interacting
        try:
            await post_el.scroll_into_view_if_needed()
            await page.wait_for_timeout(500)
        except Exception as exc:
            logger.debug("Scroll to post for '%s' failed (non-critical): %s", author, exc)

        # Use JavaScript to locate and click the like button
        try:
            result = await post_el.evaluate("""
                (el) => {
                    const buttons = el.querySelectorAll('button');
                    for (const btn of buttons) {
                        const label = (btn.getAttribute('aria-label') || '').toLowerCase();

                        // LinkedIn reaction button: "Reaction button state: no reaction"
                        // After like: "Reaction button state: like" or "React Like"
                        if (!label.includes('reaction button') && !label.includes('react like')) continue;
                        if (label.includes('no reaction')) {
                            // Not liked yet — click it natively
                            btn.click();
                            return { clicked: true, label: label };
                        }
                        // Already liked (state contains "like" but not "no reaction")
                        if (label.includes('like') || label.includes('liked')) {
                            return { clicked: false, already_liked: true, label: label };
                        }
                    }

                    // Diagnostic: list all button aria-labels in the post
                    const labels = [];
                    for (const btn of buttons) {
                        const lbl = btn.getAttribute('aria-label') || '(no label)';
                        labels.push(lbl);
                    }
                    return { clicked: false, labels: labels };
                }
            """)

            if result.get("clicked"):
                logger.info(
                    ">>> LIKED post by '%s' (btn aria-label='%s')",
                    author, result["label"],
                )
                liked_authors.append(author)
                await page.wait_for_timeout(1500)
            elif result.get("already_liked"):
                logger.info(
                    "Post by '%s' already liked (btn aria-label='%s') — skipping",
                    author, result.get("label", ""),
                )
            else:
                labels = result.get("labels", [])
                logger.warning(
                    "Like button not found for '%s'. Available button labels: %s",
                    author, labels,
                )
        except Exception as exc:
            logger.error("Failed to like post by '%s': %s", author, exc)

    logger.info("Liked %d/%d posts", len(liked_authors), to_like)
    return liked_authors
