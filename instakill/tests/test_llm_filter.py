
import json

from app.moderation.llm_filter import LLMSpamFilter


def fake_transport(url, payload, timeout):
    return {
        "choices": [
            {
                "message": {
                    "content": json.dumps({
                        "verdict": "spam",
                        "category": "advertising",
                        "reason": "Suspicious promotional content."
                    })
                }
            }
        ]
    }


def test_llm_filter_returns_structured_result():
    spam_filter = LLMSpamFilter(
        url="http://localhost:1234/v1/chat/completions",
        model="test-model",
        transport=fake_transport,
    )

    result = spam_filter.check("Win a free prize!")

    assert result.verdict == "spam"
    assert result.category == "advertising"
    assert result.reason == "Suspicious promotional content."


def test_llm_filter_uses_configured_model():
    captured = {}

    def fake_transport(url, payload, timeout):
        captured["model"] = payload["model"]
        captured["timeout"] = timeout

        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({
                            "verdict": "ok",
                            "category": "normal",
                            "reason": "Ordinary conversation."
                        })
                    }
                }
            ]
        }

    spam_filter = LLMSpamFilter(
        url="http://localhost:1234/v1/chat/completions",
        model="my-local-model",
        timeout_seconds=15,
        transport=fake_transport,
    )

    result = spam_filter.check("Hello everyone!")

    assert result.verdict == "ok"
    assert captured["model"] == "my-local-model"
    assert captured["timeout"] == 15
