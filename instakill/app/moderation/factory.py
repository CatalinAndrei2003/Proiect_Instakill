
"""Factory for selecting the active spam filter."""

import os

from app.moderation.base import SpamFilter
from app.moderation.classifier import ClassifierSpamFilter
from app.moderation.llm_filter import LLMSpamFilter


def create_spam_filter(mode: str | None = None) -> SpamFilter | None:
    selected_mode = (
        mode or os.getenv("SPAM_FILTER", "classifier")
    ).strip().lower()

    if selected_mode == "classifier":
        return ClassifierSpamFilter()

    if selected_mode == "llm":
        return LLMSpamFilter()

    if selected_mode == "off":
        return None

    raise ValueError(
        "SPAM_FILTER must be 'classifier', 'llm' or 'off'"
    )
