"""OpenAI-compatible LLM comment generator.

Drafts short, natural LinkedIn comments via ``chat/completions``.
Falls back to local rule-based drafting on any API error.
"""

import logging

from openai import OpenAI

from linkedin_engagement.comments.generator import (
    CommentGenerator,
    CommentSuggestion,
    _classify_post,
    _compute_comment_worthiness,
    _draft_comment,
    _extract_topics,
)
from linkedin_engagement.feed import FeedPost

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """
You write short LinkedIn comment drafts that sound like a real person.

Rules:
- Write 1-2 short sentences.
- Keep it natural, specific, and human.
- Avoid empty reactions like "Nice post", "Great share", or "Interesting".
- Do not use hashtags.
- Do not use generic AI-sounding praise.
- Do not repeat the post text.
- Do not invent facts not present in the post.
- Do not use quotation marks around the answer.
- Output only the comment text.
"""

_USER_PROMPT = """
Draft a short LinkedIn comment for this post:

{post_text}
"""


class OpenAICompatibleLlmCommentGenerator:
    """Comment generator backed by an OpenAI-compatible chat API.

    Uses local heuristics for post worthiness and the LLM only for
    drafting the comment text.  Falls back to :func:`_draft_comment`
    if the API call fails.
    """

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self._client = OpenAI(base_url=base_url.rstrip("/") + "/", api_key=api_key)
        self._model = model

    def _llm_draft(self, post: FeedPost) -> str | None:
        """Call the LLM to draft one comment.  Returns ``None`` on failure."""
        try:
            resp = self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": _USER_PROMPT.format(post_text=post.text)},
                ],
                temperature=0.7,
                max_tokens=120,
            )
            content = resp.choices[0].message.content
            if content:
                return content.strip().strip('"').strip("'")
            logger.warning("LLM returned empty response for post by '%s'", post.author)
            return None
        except Exception as exc:
            logger.warning(
                "LLM request failed for '%s' (%s) — falling back to local draft",
                post.author,
                exc,
            )
            return None

    def generate_suggestions(
        self,
        posts: list[FeedPost],
        min_selected: int = 2,
        max_selected: int = 3,
        third_confidence_threshold: float = 0.8,
    ) -> list[CommentSuggestion]:
        # Step 1: Create all suggestions with local heuristics only (no LLM calls yet)
        suggestions: list[CommentSuggestion] = []

        for rank, post in enumerate(posts, 1):
            should_comment, confidence, reason = _compute_comment_worthiness(post)
            suggested_comment: str | None = None

            if should_comment:
                topics = _extract_topics(post.text)
                category = _classify_post(post.text)
                topic = topics[0] if topics else "this"

                # Use local draft for now; will replace with LLM draft for selected posts only
                suggested_comment, reason_detail = _draft_comment(post)
                reason_detail += " [local]"
                reason = f"{reason_detail}. {reason}"

            suggestions.append(CommentSuggestion(
                rank=rank,
                author=post.author,
                text=post.text,
                score=post.score or 0.0,
                should_comment=should_comment,
                confidence=confidence,
                suggested_comment=suggested_comment,
                reason=reason,
            ))

        # Step 2: Rank and select the eligible suggestions
        eligible = [
            i for i, s in enumerate(suggestions) if s.should_comment
        ]
        eligible.sort(key=lambda i: suggestions[i].confidence, reverse=True)

        keep = set(eligible[:min_selected])
        if len(eligible) > min_selected and len(keep) < max_selected:
            third = eligible[min_selected]
            if suggestions[third].confidence >= third_confidence_threshold:
                keep.add(third)

        # Step 3: For selected posts, try LLM draft and replace local draft if successful
        for idx in keep:
            s = suggestions[idx]
            llm_draft = self._llm_draft(posts[idx])
            if llm_draft:
                topics = _extract_topics(posts[idx].text)
                category = _classify_post(posts[idx].text)
                topic = topics[0] if topics else "this"
                reason_detail = f"LLM draft — {category} post, topic: {topic}"
                suggestions[idx] = CommentSuggestion(
                    rank=s.rank,
                    author=s.author,
                    text=s.text,
                    score=s.score,
                    should_comment=True,
                    confidence=s.confidence,
                    suggested_comment=llm_draft,
                    reason=f"{reason_detail}. {s.reason.split('. ', 1)[-1] if '. ' in s.reason else s.reason}",
                )

        # Step 4: Update non-selected suggestions to reflect their demotion
        for idx in eligible:
            if idx not in keep:
                s = suggestions[idx]
                suggestions[idx] = CommentSuggestion(
                    rank=s.rank,
                    author=s.author,
                    text=s.text,
                    score=s.score,
                    should_comment=False,
                    confidence=s.confidence,
                    suggested_comment=None,
                    reason=f"{s.reason}; Not in top {len(keep)} selected for commenting",
                )

        return suggestions