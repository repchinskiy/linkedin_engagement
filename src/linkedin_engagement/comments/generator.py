"""Comment suggestion pipeline with pluggable generators.

Provides a :class:`CommentGenerator` protocol, a local rule-based
implementation, and a factory (:func:`get_comment_generator`) that
selects the implementation based on ``COMMENT_GENERATION_MODE``.

Use the factory in application code; it returns the configured strategy
and falls back to rule-based on error.
"""

import logging
import re
from dataclasses import dataclass
from typing import Optional, Protocol

from linkedin_engagement.feed import FeedPost

logger = logging.getLogger(__name__)


@dataclass
class CommentSuggestion:
    """A dry-run comment suggestion for a scored feed post."""
    rank: int
    author: str
    text: str
    score: float
    should_comment: bool
    confidence: float
    suggested_comment: str | None
    reason: str


# ---------------------------------------------------------------------------
# Protocol — any comment generator must implement this
# ---------------------------------------------------------------------------


class CommentGenerator(Protocol):
    """Pluggable comment generation strategy.

    Implementations must be safe to call without browser context
    (pure Python / API calls only).
    """

    def generate_suggestions(
        self,
        posts: list[FeedPost],
        min_selected: int = 2,
        max_selected: int = 3,
        third_confidence_threshold: float = 0.8,
    ) -> list[CommentSuggestion]:
        """Score posts and produce comment suggestions.

        Args:
            posts: Scored feed posts (sorted by descending score).
            min_selected: Minimum number of posts to select for comment.
            max_selected: Hard cap on selected count.
            third_confidence_threshold: Min confidence for the third seat.

        Returns:
            A :class:`CommentSuggestion` per input post, in the same order.
        """
        ...


# ---------------------------------------------------------------------------
# Heuristic helpers
# ---------------------------------------------------------------------------

_DISCUSSION_TRIGGERS = {
    "what do you think", "thoughts", "opinion", "agree", "disagree",
    "experience", "anyone else", "am i the only one", "would you",
    "how do you", "have you", "is it just me", "curious",
    "what's your take", "feedback", "suggestion",
}

_TECH_KEYWORDS = {
    "java", "python", "javascript", "typescript", "rust", "go", "kotlin",
    "jvm", "api", "microservice", "docker", "kubernetes", "cloud",
    "aws", "gcp", "azure", "devops", "cicd", "database", "sql",
    "architecture", "design pattern", "algorithm", "performance",
    "optimization", "testing", "refactoring", "clean code", "tdd",
    "spring", "react", "angular", "node", "backend", "frontend",
    "full stack", "system design", "scalability", "monitoring",
    "observability", "logging", "caching", "load balancing",
}


def _extract_topics(text: str) -> list[str]:
    """Extract likely topic phrases from post text."""
    seen: set[str] = set()
    topics: list[str] = []

    # Find capitalized multi-word phrases (tech terms, proper nouns)
    for m in re.finditer(r'\b([A-Z][a-zA-Z+#.]+(?:\s+[A-Z][a-zA-Z+#.]+)+)', text):
        phrase = m.group(1)
        if len(phrase) > 3 and phrase not in seen:
            seen.add(phrase)
            topics.append(phrase)

    # Also match known tech keywords when not already captured
    lower = text.lower()
    for kw in _TECH_KEYWORDS:
        # Use word-boundary matching to avoid substring false positives
        # (e.g. "api" inside "airspace").
        pattern = r'\b' + re.escape(kw) + r'\b'
        for m in re.finditer(pattern, text, re.IGNORECASE):
            match = m.group(0)
            if match not in seen:
                seen.add(match)
                topics.append(match)
            break

    return topics[:4]


def _classify_post(text: str) -> str:
    """Classify the post into a broad engagement category."""
    lower = text.lower()
    if any(w in lower for w in ("tip", "trick", "how to", "guide", "tutorial", "cheat sheet")):
        return "tutorial"
    if any(w in lower for w in _DISCUSSION_TRIGGERS):
        return "discussion"
    if "?" in text:
        return "question"
    if text.endswith((".", "!", "?")):
        # Check if it reads like a statement or opinion
        if any(w in lower for w in ("i think", "in my experience", "believe", "found that")):
            return "opinion"
    return "insight"


def _first_sentence(text: str) -> str:
    """Return the first sentence or meaningful segment."""
    for sep in (". ", "! ", "? "):
        if sep in text:
            return text.split(sep)[0] + sep.strip()
    return text[:120]


def _extract_observation(text: str, topics: list[str]) -> str:
    """Extract a specific non-circular statement from the post.

    Prefers a substantive sentence from the middle or end so the
    generated comment refers to a *detail* rather than restating
    the whole post.
    """
    sentences = re.split(r'(?<=[.!?])\s+', text)

    # Multi-sentence: skip the first (usually the headline/topic statement)
    candidates = sentences[1:] if len(sentences) > 1 else sentences

    for s in candidates:
        s_stripped = s.strip()
        if len(s_stripped) > 30 and not s_stripped.startswith(("#", "http", "@")):
            return s_stripped[:120]

    # Single long sentence: extract a distinctive mid-sentence clause
    if len(text) > 60:
        # Find a mid-sentence break (comma, dash, colon)
        for sep in (", ", " — ", " – ", ": "):
            parts = text.split(sep, 1)
            if len(parts) > 1:
                candidate = parts[1].strip()[:120]
                # Only use if it reads like a complete-ish thought
                # (starts with a capital letter, not a conjunction/lowercase)
                if len(candidate) > 20 and candidate[0].isupper():
                    return candidate

    # Fallback: first 60 chars, stripped of leading noise
    fallback = text[:60].lstrip("#@ ").rstrip(",; ")
    return fallback if len(fallback) > 10 else text[:80]


def _is_headline_like(text: str) -> bool:
    """Check if text looks like a profile headline or job-title label, not a real post."""
    stripped = text.strip()

    # Very short label with no lowercase letters after first char
    if len(stripped) < 60 and not any(c.islower() for c in stripped[1:]):
        return True

    # Role / title pattern: "Role @ Company" or "Role • Company"
    if re.match(r'^[A-Z][a-zA-Z\s/-]+(?:\s*(?:@|•|–|—|-|at|for)\s*[A-Z])', stripped):
        return True

    # Slash-separated titles with optional spaces: "Graphic Designer / Art director / Photographer"
    if re.match(r'^[A-Z][a-zA-Z\s]+(?:/\s*[A-Z][a-zA-Z\s]*)+$', stripped):
        return True

    # Parenthetical role/company: "Senior Engineer (ex-CompanyA, CompanyB)"
    if re.match(r'^[A-Z][a-zA-Z\s/-]+\([^)]{3,}\)$', stripped):
        return True

    return False


def _compute_comment_worthiness(post: FeedPost) -> tuple[bool, float, str]:
    """Determine if a post is worth commenting on and with what confidence.

    Returns (should_comment, confidence, reason).
    """
    text = post.text.strip()
    lower = text.lower()

    # Minimum content threshold
    if len(text) < 30:
        return False, 0.0, "Post too short for substantive comment"

    # Pure hashtag posts
    if re.match(r'^[#@\s\w]+$', text) and len(text) < 60:
        return False, 0.0, "Post is only hashtags/mentions"

    # Headline/label posts — profile titles that aren't real post content
    if _is_headline_like(text):
        return False, 0.2, "Post looks like a profile headline or role label, not a real post"

    # Extremely low-substance: bare short phrase with no verb-like content
    if len(text) < 40 and not any(c.islower() for c in text[1:]):
        return False, 0.1, "Very short label-like text with no real body"

    # Noun-phrase labels: all words capitalized, none start lowercase
    # (catches cases like "Supply Chain & Logistics Management")
    words = text.strip().split()
    if len(text) < 50 >= len(words) >= 2 and all(w[0].isupper() for w in words if w not in ("&", "/", ",")):
        return False, 0.2, "Post reads as a title/label with no sentence structure"

    # Promotional/low-value signals
    promo_signals = ["sign up", "register now", "limited spots", "dm me", "link in bio"]
    if any(p in lower for p in promo_signals) and len(text) < 80:
        return False, 0.3, "Post looks like low-effort promotion"

    # Job ad / recruitment detection
    job_signals = ["we're hiring", "join our team", "senior remote role", "remote senior",
                   "apply now", "open position", "we are looking for a"]
    if any(p in lower for p in job_signals) and len(text) < 120:
        return False, 0.2, "Post is a job advertisement"

    # Score quality heuristics
    reasons = []
    confidence = 0.5

    topics = _extract_topics(text)
    category = _classify_post(text)

    if topics:
        confidence += 0.2
        reasons.append(f"Topics detected: {', '.join(topics[:3])}")
    else:
        confidence -= 0.1
        reasons.append("No clear topic detected")

    if category in ("discussion", "question"):
        confidence += 0.2
        reasons.append(f"Post invites discussion ({category})")
    elif category == "tutorial":
        confidence += 0.15
        reasons.append("Post is educational/tutorial")
    elif category == "opinion":
        confidence += 0.1
        reasons.append("Post expresses an opinion")
    else:
        reasons.append("Post is informational")

    if post.comments > 0:
        confidence += 0.05
        reasons.append("Already has comments (engagement signal)")

    if post.reactions > 20:
        confidence += 0.05
        reasons.append("High reaction count (visibility signal)")

    if len(text) > 150:
        confidence += 0.05
        reasons.append("Substantial post length")

    # Final confidence clamp and round to avoid float noise
    confidence = round(min(confidence, 1.0), 2)
    should_comment = confidence >= 0.5

    reasons_str = "; ".join(reasons)
    if should_comment:
        return True, confidence, reasons_str
    return False, confidence, reasons_str


# ---------------------------------------------------------------------------
# Comment drafting
# ---------------------------------------------------------------------------

_TEMPLATES: dict[str, list[str]] = {
    "discussion": [
        "Good question. {observation} is a key "
        "factor here — the right approach depends a lot on context.",
        "Interesting framing. {observation} is something "
        "I've been weighing too — it's rarely one-size-fits-all.",
    ],
    "question": [
        "Relevant question. {observation} is worth "
        "exploring further, especially as the landscape keeps evolving.",
        "Good question — {observation} — "
        "curious how others have approached this in practice.",
    ],
    "tutorial": [
        "Thanks for walking through this. {observation} is a detail "
        "that often gets overlooked in {topic} discussions.",
        "Solid breakdown of {topic}. {observation} "
        "is a pattern I've seen work well in real projects.",
    ],
    "opinion": [
        "I tend to agree. {observation} "
        "matches what I've seen — "
        "the tradeoffs are worth considering carefully.",
        "Interesting take. {observation} makes sense — "
        "curious how this continues to evolve.",
    ],
    "insight": [
        "Good perspective on {topic}. "
        "{observation} is worth "
        "calling out — it doesn't get enough attention.",
        "Nice one. The point about "
        "{topic} is a good reminder — "
        "{observation} is something people often overlook.",
    ],
}


_SHORT_TEMPLATES: dict[str, list[str]] = {
    "discussion": [
        "That's a good question — the right answer depends on the specifics.",
        "Interesting. Curious what approaches others have tried in practice.",
    ],
    "question": [
        "Good question. Keen to hear what the community thinks about this.",
        "Fair question. There's a lot worth considering here.",
    ],
    "tutorial": [
        "Thanks for the write-up. Practical examples like this are always useful.",
        "Nice approach. The structure here makes it easy to follow.",
    ],
    "opinion": [
        "Fair point. These tradeoffs are worth discussing more openly.",
        "I can see the reasoning. It's definitely an area worth watching.",
    ],
    "insight": [
        "Good perspective. This doesn't get raised often enough.",
        "Nice. This is worth keeping in mind.",
    ],
}


def _draft_comment(post: FeedPost) -> tuple[str, str]:
    """Generate a suggested comment for the post.

    Returns (suggested_comment, reason_summary).
    """
    text = post.text
    topics = _extract_topics(text)
    category = _classify_post(text)
    topic = topics[0] if topics else "this"

    # Check if we can extract a non-circular observation
    observation = _extract_observation(text, topics)
    is_short = len(observation) > len(text) * 0.5 or len(text) < 60

    if is_short:
        templates = _SHORT_TEMPLATES.get(category, _SHORT_TEMPLATES["insight"])
        template = templates[hash(text) % len(templates)]
        suggested = template.format(topic=topic)
    else:
        templates = _TEMPLATES.get(category, _TEMPLATES["insight"])
        template = templates[hash(text) % len(templates)]
        suggested = template.format(topic=topic, observation=observation)

    reason_summary = f"{category.replace('_', ' ').title()} post — {topic}"

    return suggested, reason_summary


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def generate_comment_suggestions(
    posts: list[FeedPost],
    min_selected: int = 2,
    max_selected: int = 3,
    third_confidence_threshold: float = 0.8,
) -> list[CommentSuggestion]:
    """Generate deterministic comment suggestions for scored feed posts.

    Always selects the top ``min_selected`` posts by confidence, plus a third
    post if its confidence meets ``third_confidence_threshold`` (default 0.8).
    This naturally produces 2–3 suggestions.

    Args:
        posts: Scored feed posts (should already be sorted by descending score).
        min_selected: Minimum number to select (always taken if available).
        max_selected: Maximum number to select (hard cap).
        third_confidence_threshold: Minimum confidence for the third seat.

    Returns:
        A list of :class:`CommentSuggestion` in the same order as the input.
    """
    suggestions: list[CommentSuggestion] = []

    for rank, post in enumerate(posts, 1):
        should_comment, confidence, reason = _compute_comment_worthiness(post)

        suggested_comment = None
        if should_comment:
            suggested_comment, reason_detail = _draft_comment(post)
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

    # Rank eligible candidates by confidence
    eligible = [
        i for i, s in enumerate(suggestions) if s.should_comment
    ]
    eligible.sort(key=lambda i: suggestions[i].confidence, reverse=True)

    # Always keep top min_selected, then add third if confident enough
    keep = set(eligible[:min_selected])
    if len(eligible) > min_selected and len(keep) < max_selected:
        third = eligible[min_selected]
        if suggestions[third].confidence >= third_confidence_threshold:
            keep.add(third)

    # Demote the rest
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


# ---------------------------------------------------------------------------
# Concrete implementations
# ---------------------------------------------------------------------------


class RuleBasedCommentGenerator:
    """Rule-based deterministic comment generator (default/fallback).

    Delegates to the existing heuristic functions in this module.
    """

    def generate_suggestions(
        self,
        posts: list[FeedPost],
        min_selected: int = 2,
        max_selected: int = 3,
        third_confidence_threshold: float = 0.8,
    ) -> list[CommentSuggestion]:
        return generate_comment_suggestions(
            posts,
            min_selected=min_selected,
            max_selected=max_selected,
            third_confidence_threshold=third_confidence_threshold,
        )


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------


def get_comment_generator(mode: str | None = None) -> CommentGenerator:
    """Resolve the configured comment generator.

    Args:
        mode: Override mode (``"local"`` or ``"llm"``).
              Falls back to ``settings.comment_generation_mode`` when ``None``.

    Returns:
        A :class:`CommentGenerator` implementation.

    The factory logs a warning and returns the rule-based generator when
    LLM mode is requested but not configured or on any error.
    """
    from linkedin_engagement.config import get_settings

    settings = get_settings()
    resolved = (mode or settings.comment_generation_mode).lower()

    if resolved == "llm":
        try:
            from linkedin_engagement.comments.llm import OpenAICompatibleLlmCommentGenerator

            base_url = settings.llm_base_url.strip()
            api_key = settings.llm_api_key.strip()
            model = settings.llm_model.strip()

            if not base_url:
                logger.warning(
                    "LLM mode requested but LLM_BASE_URL is empty — "
                    "falling back to local comment generation"
                )
            elif not api_key:
                logger.warning(
                    "LLM mode requested but LLM_API_KEY is empty — "
                    "falling back to local comment generation"
                )
            elif not model:
                logger.warning(
                    "LLM mode requested but LLM_MODEL is empty — "
                    "falling back to local comment generation"
                )
            else:
                return OpenAICompatibleLlmCommentGenerator(
                    base_url=base_url,
                    api_key=api_key,
                    model=model,
                )
        except Exception as exc:
            logger.warning(
                "Failed to initialise LLM comment generator (%s) — "
                "falling back to local",
                exc,
            )

    return RuleBasedCommentGenerator()