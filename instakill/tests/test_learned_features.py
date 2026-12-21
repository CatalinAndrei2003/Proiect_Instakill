
from datetime import datetime, timezone

from app.feed.learned_model import load_model
from app.feed.ranking import build_learned_features


model = load_model()

now = datetime(2026, 12, 15, tzinfo=timezone.utc)

candidates = [
    {
        "post_id": 1,
        "user_id": 2,
        "content": "First post",
        "created_at": "2026-12-10T00:00:00Z",
    },
    {
        "post_id": 2,
        "user_id": 3,
        "content": "Second post",
        "created_at": "2025-12-15T00:00:00Z",
    },
]

post_stats = {
    1: {"recent": 10, "lifetime": 20},
    2: {"recent": 5, "lifetime": 50},
}

features = build_learned_features(
    candidates=candidates,
    followed_authors={2},
    liked_authors={3},
    user_likes_count=25,
    post_stats=post_stats,
    now=now,
    model=model,
)

print("Features shape:", features.shape)
print("Features:\n", features)

assert features.shape == (2, 6)
assert (features >= 0).all()
assert (features <= 1).all()

assert features[0, 1] == 1.0
assert features[1, 1] == 0.5

print("\nAll feature tests passed!")
