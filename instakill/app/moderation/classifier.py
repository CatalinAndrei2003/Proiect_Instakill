
"""RoBERTa-based spam classifier."""

from collections.abc import Callable
from typing import Any

from app.moderation.base import SpamCheckResult

MODEL_NAME = "mshenoda/roberta-spam"
MODEL_REVISION = "d0544d2a88175d3f3d3f73acff55d2adf0b9bd58"

class ClassifierSpamFilter:
    def __init__(
        self,
        classifier: Callable[..., Any] | None = None,
    ):
        # An injected classifier is useful for tests.
        # Otherwise, the model is loaded lazily on first use.
        self._classifier = classifier

    def _load_classifier(self):
        if self._classifier is None:
            from transformers import pipeline

            self._classifier = pipeline(
                "text-classification",
                model=MODEL_NAME,
                revision=MODEL_REVISION,
                device=-1,
            )

        return self._classifier

    def check(self, text: str) -> SpamCheckResult:
        classifier = self._load_classifier()

        results = classifier(
            text,
            top_k=None,
            truncation=True,
            max_length=512,
        )

        scores = {
            item["label"]: item["score"]
            for item in results
        }

        spam_probability = scores["LABEL_1"]
        verdict = "spam" if spam_probability >= 0.5 else "ok"

        return SpamCheckResult(verdict=verdict)
