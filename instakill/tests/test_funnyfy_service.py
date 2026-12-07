
import pytest

from app.services.funnyfy_service import (
    FunnyfyService,
    FunnyfyUnavailable,
    FunnyfyInvalidToolCall,
)


def valid_tool_response():
    return {
        "choices": [
            {
                "message": {
                    "tool_calls": [
                        {
                            "function": {
                                "name": "propose_rewrite",
                                "arguments": (
                                    '{"rewritten_text": '
                                    '"Am transformat cafeaua in combustibil!", '
                                    '"style": "pun"}'
                                ),
                            }
                        }
                    ]
                }
            }
        ]
    }


def test_funnyfy_success():
    service = FunnyfyService(
        url="http://localhost:1234/v1/chat/completions",
        model="test-model",
        transport=lambda url, payload, timeout: valid_tool_response(),
    )

    result = service.rewrite("Imi place cafeaua.")

    assert result["original"] == "Imi place cafeaua."
    assert result["rewritten"] == (
        "Am transformat cafeaua in combustibil!"
    )
    assert result["style"] == "pun"
    assert result["model"] == "test-model"


def test_funnyfy_timeout():
    def timeout_transport(url, payload, timeout):
        raise TimeoutError("Request timed out")

    service = FunnyfyService(
        url="http://localhost:1234/v1/chat/completions",
        model="test-model",
        transport=timeout_transport,
    )

    with pytest.raises(FunnyfyUnavailable):
        service.rewrite("Test")


def test_funnyfy_plain_text_response():
    calls = []

    def plain_text_transport(url, payload, timeout):
        calls.append(payload)
        return {
            "choices": [
                {
                    "message": {
                        "content": "Acesta este doar un text simplu."
                    }
                }
            ]
        }

    service = FunnyfyService(
        url="http://localhost:1234/v1/chat/completions",
        model="test-model",
        transport=plain_text_transport,
    )

    with pytest.raises(FunnyfyInvalidToolCall):
        service.rewrite("Test")

    # Prima încercare plus o reîncercare.
    assert len(calls) == 2


def test_funnyfy_invalid_arguments():
    calls = []

    def invalid_arguments_transport(url, payload, timeout):
        calls.append(payload)
        return {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "propose_rewrite",
                                    "arguments": (
                                        '{"rewritten_text": "", '
                                        '"style": "invalid"}'
                                    ),
                                }
                            }
                        ]
                    }
                }
            ]
        }

    service = FunnyfyService(
        url="http://localhost:1234/v1/chat/completions",
        model="test-model",
        transport=invalid_arguments_transport,
    )

    with pytest.raises(FunnyfyInvalidToolCall):
        service.rewrite("Test")

    assert len(calls) == 2

            
