
"""Application service for comparing spam filters."""

from time import perf_counter

from app.moderation.base import SpamFilter


class ModerationService:
    def __init__(
        self,
        classifier_filter: SpamFilter,
        llm_filter: SpamFilter,
    ):
        self.classifier_filter = classifier_filter
        self.llm_filter = llm_filter

    @staticmethod
    def _run_filter(spam_filter: SpamFilter, text: str) -> dict:
        start = perf_counter()

        try:
            result = spam_filter.check(text)

            response = {
                "verdict": result.verdict,
                "latency_ms": round(
                    (perf_counter() - start) * 1000, 2
                ),
            }

            if result.category is not None:
                response["category"] = result.category

            if result.reason is not None:
                response["reason"] = result.reason

            return response

        except Exception:
            return {
                "verdict": None,
                "latency_ms": round(
                    (perf_counter() - start) * 1000, 2
                ),
            }

    def check(self, text: str) -> dict:
        return {
            "classifier": self._run_filter(
                self.classifier_filter, text
            ),
            "llm": self._run_filter(
                self.llm_filter, text
            ),
        }
