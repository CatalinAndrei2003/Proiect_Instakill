
from app.moderation.classifier import ClassifierSpamFilter


def fake_classifier_spam(text, **kwargs):
    return [
        {"label": "LABEL_0", "score": 0.1},
        {"label": "LABEL_1", "score": 0.9},
    ]


def fake_classifier_normal(text, **kwargs):
    return [
        {"label": "LABEL_0", "score": 0.9},
        {"label": "LABEL_1", "score": 0.1},
    ]


def test_classifier_detects_spam():
    spam_filter = ClassifierSpamFilter(
        classifier=fake_classifier_spam
    )

    result = spam_filter.check("Win a free prize!")

    assert result.verdict == "spam"


def test_classifier_detects_normal_post():
    spam_filter = ClassifierSpamFilter(
        classifier=fake_classifier_normal
    )

    result = spam_filter.check("Hello, how are you?")

    assert result.verdict == "ok"
