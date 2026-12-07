
from app.moderation.base import SpamCheckResult
from app.moderation.service import ModerationService


class FakeClassifier:
    def check(self, text):
        return SpamCheckResult(verdict="spam")


class FakeLLM:
    def check(self, text):
        return SpamCheckResult(
            verdict="ok",
            category="normal",
            reason="Ordinary conversation."
        )


class FailingClassifier:
    def check(self, text):
        raise RuntimeError("Model unavailable")


def test_both_filters_return_results():
    service = ModerationService(
        classifier_filter=FakeClassifier(),
        llm_filter=FakeLLM(),
    )

    result = service.check("Test post")

    assert result["classifier"]["verdict"] == "spam"
    assert result["llm"]["verdict"] == "ok"
    assert result["llm"]["category"] == "normal"
    assert result["llm"]["reason"] == "Ordinary conversation."
    assert result["classifier"]["latency_ms"] >= 0
    assert result["llm"]["latency_ms"] >= 0


def test_one_filter_failure_does_not_stop_the_other():
    service = ModerationService(
        classifier_filter=FailingClassifier(),
        llm_filter=FakeLLM(),
    )

    result = service.check("Test post")

    assert result["classifier"]["verdict"] is None
    assert result["llm"]["verdict"] == "ok"
