
"""Deterministic demo seeder with personalized synthetic interactions."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import random
import sys
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db.database import init_db, get_connection


USERS = [f"user{i:02d}" for i in range(1, 16)]

TOPICS = [
    "machine learning and neural networks",
    "python programming tips",
    "unity game development",
    "campus life and study",
    "movie recommendations",
    "software engineering",
    "computer architecture",
    "AI research project",
    "gaming news",
    "data science experiment",
]

SEED = 42
POST_COUNT = 100
FOLLOW_COUNT = 6
HISTORICAL_LIKES = 10
HELD_OUT_LIKES = 3


def weighted_sample(items, weights, count, rng):
    """Sample items without replacement using individual weights."""

    pool = list(zip(items, weights))
    selected = []

    for _ in range(min(count, len(pool))):
        current_weights = [weight for _, weight in pool]

        index = rng.choices(
            range(len(pool)),
            weights=current_weights,
            k=1
        )[0]

        item, _ = pool.pop(index)
        selected.append(item)

    return selected


def seed():
    init_db()

    rng = random.Random(SEED)

    with get_connection() as conn:

        # -------------------------------------------------
        # 1. Create the 15 demo users
        # -------------------------------------------------

        for username in USERS:
            conn.execute(
                """
                INSERT OR IGNORE INTO user(username, created_at)
                VALUES (?, ?)
                """,
                (username, "2025-01-01T00:00:00Z")
            )

        user_rows = conn.execute(
            "SELECT id, username FROM user"
        ).fetchall()

        ids = {
            row["username"]: row["id"]
            for row in user_rows
            if row["username"] in USERS
        }

        if len(ids) != len(USERS):
            raise ValueError("Could not find all 15 demo users.")

        # -------------------------------------------------
        # 2. Ensure exactly 100 posts
        # -------------------------------------------------

        existing_posts = conn.execute(
            "SELECT id FROM post ORDER BY id"
        ).fetchall()

        if len(existing_posts) > POST_COUNT:
            raise ValueError(
                "Database contains more than 100 posts. "
                "Please check the database before seeding."
            )

        start = datetime(
            2025, 1, 19, 0, 0, tzinfo=timezone.utc
        )

        for i in range(len(existing_posts), POST_COUNT):
            timestamp = (
                start + timedelta(minutes=i * 10)
            ).strftime("%Y-%m-%dT%H:%M:%SZ")

            conn.execute(
                """
                INSERT INTO post(user_id, content, created_at)
                VALUES (?, ?, ?)
                """,
                (
                    ids[USERS[i % len(USERS)]],
                    f"Post {i}: {TOPICS[i % len(TOPICS)]} "
                    "- sharing notes and ideas.",
                    timestamp
                )
            )

        post_rows = conn.execute(
            """
            SELECT id, user_id, content, created_at
            FROM post
            ORDER BY id
            """
        ).fetchall()

        if len(post_rows) != POST_COUNT:
            raise ValueError("Expected exactly 100 posts.")

        post_authors = {
            row["id"]: row["user_id"]
            for row in post_rows
        }

        topic_by_post = {}

        for index, row in enumerate(post_rows):
            content = row["content"].lower()

            topic = next(
                (
                    topic for topic in TOPICS
                    if topic in content
                ),
                TOPICS[index % len(TOPICS)]
            )

            topic_by_post[row["id"]] = topic

        # -------------------------------------------------
        # 3. Generate personalized user preferences
        # -------------------------------------------------

        preferences = {}

        for user_index, username in enumerate(USERS):
            start_index = (user_index * 3) % len(TOPICS)

            preferred_topics = {
                TOPICS[(start_index + offset) % len(TOPICS)]
                for offset in range(3)
            }

            preferences[username] = preferred_topics

            # Save personalized preferences for the MLP.
            preferences_path = (
                    Path(__file__).resolve().parents[1]
                    / "user_preferences.json"
            )

            with open(preferences_path, "w", encoding="utf-8") as file:
                json.dump(
                    {
                        username: sorted(topics)
                        for username, topics in preferences.items()
                    },
                    file,
                    indent=4,
                    ensure_ascii=False
                )

        # -------------------------------------------------
        # 4. Rebuild follow relationships
        # -------------------------------------------------

        conn.execute("DELETE FROM follow")

        followed_authors = {}

        for username in USERS:
            user_id = ids[username]

            other_users = [
                ids[other]
                for other in USERS
                if other != username
            ]

            selected_authors = rng.sample(
                other_users,
                FOLLOW_COUNT
            )

            followed_authors[user_id] = set(selected_authors)

            for author_id in selected_authors:
                conn.execute(
                    """
                    INSERT INTO follow(
                        follower_id,
                        followed_id,
                        created_at
                    )
                    VALUES (?, ?, ?)
                    """,
                    (
                        user_id,
                        author_id,
                        "2025-01-01T00:00:00Z"
                    )
                )

        # -------------------------------------------------
        # 5. Rebuild personalized likes
        # -------------------------------------------------

        conn.execute('DELETE FROM "like"')

        historical_start = datetime(
            2025, 1, 19, 18, 0, tzinfo=timezone.utc
        )

        heldout_start = datetime(
            2025, 1, 20, 0, 30, tzinfo=timezone.utc
        )

        for user_index, username in enumerate(USERS):
            user_id = ids[username]

            followed = followed_authors[user_id]
            preferred = preferences[username]

            # Only posts from followed authors are eligible.
            eligible_posts = [
                post_id
                for post_id, author_id in post_authors.items()
                if author_id in followed
                and author_id != user_id
            ]

            weights = [
                10.0 if topic_by_post[post_id] in preferred else 1.0
                for post_id in eligible_posts
            ]

            selected = weighted_sample(
                eligible_posts,
                weights,
                HISTORICAL_LIKES + HELD_OUT_LIKES,
                rng
            )

            if len(selected) != HISTORICAL_LIKES + HELD_OUT_LIKES:
                raise ValueError(
                    f"Not enough eligible posts for {username}."
                )

            historical = selected[:HISTORICAL_LIKES]
            heldout = selected[HISTORICAL_LIKES:]

            # Historical interactions
            for j, post_id in enumerate(historical):
                timestamp = (
                    historical_start
                    + timedelta(minutes=user_index * 10 + j)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")

                conn.execute(
                    """
                    INSERT INTO "like"(user_id, post_id, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, post_id, timestamp)
                )

            # Held-out interactions, after the evaluation cutoff
            for j, post_id in enumerate(heldout):
                timestamp = (
                    heldout_start
                    + timedelta(minutes=user_index * 3 + j)
                ).strftime("%Y-%m-%dT%H:%M:%SZ")

                conn.execute(
                    """
                    INSERT INTO "like"(user_id, post_id, created_at)
                    VALUES (?, ?, ?)
                    """,
                    (user_id, post_id, timestamp)
                )

        # -------------------------------------------------
        # 6. Print database summary
        # -------------------------------------------------

        users_count = conn.execute(
            "SELECT COUNT(*) FROM user"
        ).fetchone()[0]

        posts_count = conn.execute(
            "SELECT COUNT(*) FROM post"
        ).fetchone()[0]

        likes_count = conn.execute(
            'SELECT COUNT(*) FROM "like"'
        ).fetchone()[0]

        follows_count = conn.execute(
            "SELECT COUNT(*) FROM follow"
        ).fetchone()[0]

    print("\nDatabase successfully seeded!")
    print(f"Users: {users_count}")
    print(f"Posts: {posts_count}")
    print(f"Likes: {likes_count}")
    print(f"Follow relationships: {follows_count}")

    print("\nPersonalized preferences:")

    for username, topics in preferences.items():
        print(f"{username}: {', '.join(sorted(topics))}")


if __name__ == "__main__":
    seed()
