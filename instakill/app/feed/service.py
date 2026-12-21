
"""Feed orchestration shared by API and evaluation."""

import json
from pathlib import Path

from datetime import datetime, timezone

from app.repositories.social_repository import SocialRepository
from app.feed.ranking import (
    build_signals,
    rank_feed,
    build_learned_features,
)
from app.feed.learned_model import load_model, predict

DEFAULT_WEIGHTS = {
    "freshness": 0.45,
    "affinity": 0.40,
    "popularity": 0.15,
}

class FeedService:

    def __init__(self, repository=None):
        self.repo = repository or SocialRepository()

    def get_feed(
        self,
        user_id: int,
        limit: int = 20,
        strategy: str = "for_you",
        now: datetime | None = None,
    ):
        # Validate user.
        user = self.repo.get_user(user_id)

        if user is None:
            raise LookupError("user not found")

        # Validate limit.
        if not 1 <= limit <= 50:
            raise ValueError("limit must be between 1 and 50")

        # Validate strategy.
        if strategy not in {"for_you", "chronological", "learned"}:
            raise ValueError("unknown strategy")

        # Current evaluation or request time.
        current = now or datetime.now(timezone.utc)

        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        else:
            current = current.astimezone(timezone.utc)

        # Retrieve feed data from repository.
        follows, liked, liked_authors, all_posts = (
            self.repo.feed_data(user_id)
        )

        # Exclude own posts and posts already liked.
        candidates = [
            post
            for post in all_posts
            if int(post["user_id"]) != user_id
            and int(post["post_id"]) not in liked
        ]

        # Followed authors form the normal candidate set.
        # Cold-start users see all public posts.
        if follows:
            candidates = [
                post
                for post in candidates
                if int(post["user_id"]) in follows
            ]

        # --------------------------------------------------
        # CHRONOLOGICAL STRATEGY
        # --------------------------------------------------
        if strategy == "chronological":

            result = sorted(
                candidates,
                key=lambda post: (
                    post["created_at"],
                    -int(post["post_id"]),
                ),
                reverse=True,
            )

            result = [
                {
                    key: post[key]
                    for key in (
                        "post_id",
                        "user_id",
                        "content",
                        "created_at",
                    )
                }
                for post in result[:limit]
            ]

        # --------------------------------------------------
        # LEARNED STRATEGY - MLP
        # --------------------------------------------------
        elif strategy == "learned":

            # Load the trained neural network.
            model = load_model()

            preferences_path = (
                    Path(__file__).resolve().parents[2]
                    / "user_preferences.json"
            )

            with open(preferences_path, "r", encoding="utf-8") as file:
                preferences = json.load(file)

            username = user.username

            # Retrieve historical statistics without
            # using interactions after the evaluation time.
            user_likes_count, post_stats = (
                self.repo.learned_signal_data(
                    user_id,
                    current,
                )
            )

            # Build the six input features for every candidate.
            features = build_learned_features(
                candidates=candidates,
                followed_authors=follows,
                liked_authors=liked_authors,
                user_likes_count=user_likes_count,
                post_stats=post_stats,
                now=current,
                model=model,
                username=username,
                preferences=preferences,
            )

            # Predict P(like) using the trained MLP.
            scores = predict(features)

            # Associate each probability with its post.
            scored_posts = [
                {
                    **post,
                    "score": float(score),
                }
                for post, score in zip(candidates, scores)
            ]

            # Highest probability first.
            # Equal scores: smaller post_id first.
            result = sorted(
                scored_posts,
                key=lambda post: (
                    -post["score"],
                    int(post["post_id"]),
                ),
            )[:limit]

            result = [
                {
                    key: post[key]
                    for key in (
                        "post_id",
                        "user_id",
                        "content",
                        "created_at",
                        "score",
                    )
                }
                for post in result
            ]

        # --------------------------------------------------
        # FOR YOU STRATEGY
        # --------------------------------------------------
        else:

            signals = build_signals(
                candidates,
                follows,
                liked_authors,
                current,
            )

            result = rank_feed(
                candidates,
                signals,
                current,
                DEFAULT_WEIGHTS,
                limit,
            )

            result = [
                {
                    key: post[key]
                    for key in (
                        "post_id",
                        "user_id",
                        "content",
                        "created_at",
                        "score",
                    )
                }
                for post in result
            ]

        return {
            "user_id": user_id,
            "strategy": strategy,
            "results": result,
        }
