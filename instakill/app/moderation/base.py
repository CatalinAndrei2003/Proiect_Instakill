
"""Shared interface and result model for spam filters."""

from typing import Literal, Protocol
from pydantic import BaseModel


class SpamCheckResult(BaseModel):
    verdict: Literal["ok", "spam"]
    category: str | None = None
    reason: str | None = None


class SpamFilter(Protocol):
    def check(self, text: str) -> SpamCheckResult:
        """Analyze text and return a spam verdict."""
        ...
