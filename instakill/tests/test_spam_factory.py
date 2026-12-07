
from app.moderation.factory import create_spam_filter
from app.moderation.classifier import ClassifierSpamFilter
from app.moderation.llm_filter import LLMSpamFilter


def test_factory_selects_classifier():
    spam_filter = create_spam_filter("classifier")

    assert isinstance(spam_filter, ClassifierSpamFilter)


def test_factory_selects_llm():
    spam_filter = create_spam_filter("llm")

    assert isinstance(spam_filter, LLMSpamFilter)


def test_factory_can_disable_filter():
    spam_filter = create_spam_filter("off")

    assert spam_filter is None


def test_factory_rejects_invalid_mode():
    try:
        create_spam_filter("unknown")
        assert False, "Expected ValueError"
    except ValueError:
        pass
