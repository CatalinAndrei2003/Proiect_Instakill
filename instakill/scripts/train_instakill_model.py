
"""Train an InstaKill-specific MLP using chronological SQLite interactions."""

import argparse
import sqlite3
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

import numpy as np
from sympy.core.random import rng

import json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "instakill.db"
MODEL_PATH = ROOT / "instakill_model.npz"

SEED = 42
HALF_LIFE_DAYS = 3 * 365
POPULARITY_DAYS = 365
ACTIVITY_CAP = 500
AGE_CAP_DAYS = 25 * 365
MIN_HISTORY = 3
NEGATIVES_PER_LIKE = 4

FEATURES = [
    "freshness",
    "affinity",
    "topic_affinity",
    "popularity",
    "activity",
    "lifetime",
    "age",
]

PREFERENCES_PATH = ROOT / "user_preferences.json"

def load_preferences():
    """Load personalized topic preferences from JSON."""
    if not PREFERENCES_PATH.exists():
        raise FileNotFoundError(
            f"Preferences file not found: {PREFERENCES_PATH}"
        )

    with open(PREFERENCES_PATH, "r", encoding="utf-8") as file:
        return json.load(file)


def parse_timestamp(value):
    """Parse an ISO timestamp and normalize it to UTC."""
    result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))

    if result.tzinfo is None:
        return result.replace(tzinfo=timezone.utc)

    return result.astimezone(timezone.utc)


def load_database(db_path):
    """Load posts, likes and follows from SQLite."""
    if not Path(db_path).exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row

        posts = [
            dict(row)
            for row in conn.execute(
                """
                SELECT
                    p.id AS post_id,
                    p.user_id,
                    u.username,
                    p.content,
                    p.created_at
                FROM post p
                JOIN user u ON u.id = p.user_id
                ORDER BY p.created_at, p.id
                """
            )
        ]

        likes = [
            dict(row)
            for row in conn.execute(
                """
                SELECT user_id, post_id, created_at
                FROM "like"
                ORDER BY created_at, user_id, post_id
                """
            )
        ]

        follows = [
            dict(row)
            for row in conn.execute(
                """
                SELECT follower_id, followed_id, created_at
                FROM follow
                ORDER BY created_at
                """
            )
        ]

    if not posts or not likes:
        raise ValueError("The database must contain posts and likes.")

    return posts, likes, follows


def build_examples(posts, likes, follows, preferences, cutoff, seed=SEED):
    """
    Build chronological positive and negative examples.

    All features are computed before the likes at the current timestamp
    are added to the historical state.
    """
    rng = np.random.default_rng(seed)

    # Use only interactions strictly before the evaluation cutoff.
    cutoff_time = parse_timestamp(cutoff)

    likes = [
        like for like in likes
        if parse_timestamp(like["created_at"]) < cutoff_time
    ]

    if not likes:
        raise ValueError(
            "No likes found before the specified cutoff."
        )

    print(
        f"Likes available for training: {len(likes)}"
    )
    print(
        f"Training cutoff: {cutoff_time.isoformat()}"
    )

    posts_by_id = {
        int(post["post_id"]): post
        for post in posts
    }

    post_authors = {
        int(post["post_id"]): int(post["user_id"])
        for post in posts
    }

    user_names = {
        int(post["user_id"]): post["username"]
        for post in posts
    }

    post_dates = {
        int(post["post_id"]): parse_timestamp(post["created_at"])
        for post in posts
    }

    # Never use an item that the user liked at any point as a negative.
    ever_liked = defaultdict(set)

    for like in likes:
        ever_liked[int(like["user_id"])].add(int(like["post_id"]))

    # Chronological 70% / 15% / 15% split.
    event_times = np.array([
        parse_timestamp(like["created_at"]).timestamp()
        for like in likes
    ])

    t_val, t_test = np.quantile(event_times, [0.70, 0.85])

    follow_events = [
        (
            parse_timestamp(row["created_at"]),
            int(row["follower_id"]),
            int(row["followed_id"]),
        )
        for row in follows
    ]

    follow_events.sort(key=lambda item: item[0])

    followed_by_user = defaultdict(set)
    follow_index = 0

    # Historical state.
    user_like_counts = defaultdict(int)
    liked_authors = defaultdict(set)
    lifetime_counts = defaultdict(int)
    recent_counts = defaultdict(int)
    recent_window = deque()

    # Posts are sorted by creation time.
    sorted_posts = sorted(
        posts,
        key=lambda post: (
            post_dates[int(post["post_id"])],
            int(post["post_id"]),
        ),
    )

    available_index = 0
    available_posts = []

    split_x = {"train": [], "val": [], "test": []}
    split_y = {"train": [], "val": [], "test": []}

    def calculate_features(post_id, user_id, now, available_ids,
                           followed, liked_author_set,
                           max_recent, max_lifetime):
        """Reproduce the six InstaKill serving features."""

        post_id = int(post_id)
        author_id = post_authors[post_id]

        age_days = max(
            0.0,
            (now - post_dates[post_id]).total_seconds() / 86400.0,
        )

        freshness = 0.5 ** (age_days / HALF_LIFE_DAYS)

        affinity = (
            1.0 if author_id in followed
            else 0.5 if author_id in liked_author_set
            else 0.0
        )

        username = user_names[user_id]

        content = posts_by_id[post_id]["content"].lower()

        all_topics = {
            topic
            for topics in preferences.values()
            for topic in topics
        }

        topic = next(
            (topic for topic in all_topics if topic in content),
            None
        )

        topic_affinity = (
            1.0
            if topic is not None
               and topic in preferences.get(username, [])
            else 0.0
        )

        popularity = (
            recent_counts[post_id] / max(max_recent, 1)
        )

        activity = min(
            1.0,
            np.log1p(user_like_counts[user_id])
            / np.log1p(ACTIVITY_CAP),
        )

        lifetime = (
            np.log1p(lifetime_counts[post_id])
            / np.log1p(max(max_lifetime, 1))
        )

        age = min(1.0, age_days / AGE_CAP_DAYS)

        return [
            freshness,
            affinity,
            topic_affinity,
            popularity,
            activity,
            lifetime,
            age,
        ]

    # Group likes by timestamp. Likes at the same moment must not
    # become history for one another.
    for timestamp_text, event_group in groupby(
        likes,
        key=lambda row: row["created_at"],
    ):
        now = parse_timestamp(timestamp_text)
        current_events = list(event_group)

        # Add only follows that existed strictly before this moment.
        while (
            follow_index < len(follow_events)
            and follow_events[follow_index][0] < now
        ):
            _, follower_id, followed_id = follow_events[follow_index]
            followed_by_user[follower_id].add(followed_id)
            follow_index += 1

        # Expire likes outside the 365-day popularity window.
        window_start = now - timedelta(days=POPULARITY_DAYS)

        while recent_window and recent_window[0][0] < window_start:
            _, old_post_id = recent_window.popleft()
            recent_counts[old_post_id] -= 1

        # Add only posts that existed before this moment.
        while (
            available_index < len(sorted_posts)
            and post_dates[int(
                sorted_posts[available_index]["post_id"]
            )] < now
        ):
            available_posts.append(
                int(sorted_posts[available_index]["post_id"])
            )
            available_index += 1

        available_ids = set(available_posts)

        max_recent = max(
            (recent_counts[pid] for pid in available_ids),
            default=0,
        )

        max_lifetime = max(
            (lifetime_counts[pid] for pid in available_ids),
            default=0,
        )

        # Build examples using the state before this timestamp.
        for like in current_events:
            user_id = int(like["user_id"])
            positive_id = int(like["post_id"])

            if positive_id not in posts_by_id:
                continue

            if user_like_counts[user_id] < MIN_HISTORY:
                continue

            followed = followed_by_user[user_id]
            liked_author_set = liked_authors[user_id]

            # Candidate rules follow the feed service:
            # exclude own posts and restrict to followed authors
            # when the user has follow relationships.
            candidates = [
                pid
                for pid in available_posts
                if post_authors[pid] != user_id
                and (not followed or post_authors[pid] in followed)
            ]

            if positive_id not in candidates:
                continue

            negative_pool = [
                pid
                for pid in candidates
                if pid != positive_id
                and pid not in ever_liked[user_id]
            ]

            if not negative_pool:
                continue

            negative_count = min(
                NEGATIVES_PER_LIKE,
                len(negative_pool),
            )

            negatives = rng.choice(
                negative_pool,
                size=negative_count,
                replace=False,
            ).tolist()

            selected_ids = [positive_id] + negatives

            rows = [
                calculate_features(
                    pid,
                    user_id,
                    now,
                    available_ids,
                    followed,
                    liked_author_set,
                    max_recent,
                    max_lifetime,
                )
                for pid in selected_ids
            ]

            timestamp_number = now.timestamp()

            if timestamp_number < t_val:
                split = "train"
            elif timestamp_number < t_test:
                split = "val"
            else:
                split = "test"

            split_x[split].extend(rows)
            split_y[split].extend(
                [1.0] + [0.0] * negative_count
            )

        # Only after all examples at this timestamp have been built
        # do the current likes become historical information.
        for like in current_events:
            user_id = int(like["user_id"])
            post_id = int(like["post_id"])

            user_like_counts[user_id] += 1
            liked_authors[user_id].add(post_authors[post_id])

            lifetime_counts[post_id] += 1
            recent_counts[post_id] += 1
            recent_window.append((now, post_id))

    result = {}

    for split in ("train", "val", "test"):
        if split_x[split]:
            result[f"{split}_x"] = np.asarray(
                split_x[split],
                dtype=np.float64,
            )
            result[f"{split}_y"] = np.asarray(
                split_y[split],
                dtype=np.float64,
            )
        else:
            result[f"{split}_x"] = np.empty((0, 7))
            result[f"{split}_y"] = np.empty((0,))

    return result


# ---------------------------------------------------------
# MLP: forward pass, loss and manual backpropagation
# ---------------------------------------------------------

def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -60, 60)))


def init_params(n_features, hidden, seed=SEED):
    rng = np.random.default_rng(seed)

    return {
        "W1": rng.normal(
            0.0, 1 / np.sqrt(n_features),
            (n_features, hidden),
        ),
        "b1": np.zeros(hidden),
        "W2": rng.normal(
            0.0, 1 / np.sqrt(hidden),
            (hidden, 1),
        ),
        "b2": np.zeros(1),
    }


def forward(params, x):
    z1 = x @ params["W1"] + params["b1"]
    a1 = np.tanh(z1)
    z2 = (a1 @ params["W2"] + params["b2"])[:, 0]

    cache = {
        "x": x,
        "a1": a1,
        "z2": z2,
    }

    return z2, cache


def bce_loss(logits, y, positive_weight=1.0):
    losses = (
        (1.0 - y) * np.logaddexp(0.0, logits)
        + positive_weight * y * np.logaddexp(0.0, -logits)
    )
    return float(np.mean(losses))


def backward(params, cache, y, positive_weight=1.0):
    """Manual gradient of weighted binary cross-entropy."""

    x = cache["x"]
    a1 = cache["a1"]
    logits = cache["z2"]

    n = len(y)

    sample_weights = np.where(y == 1.0, positive_weight, 1.0)
    dz2 = (sigmoid(logits) - y) * sample_weights / n

    dW2 = a1.T @ dz2[:, None]
    db2 = np.sum(dz2).reshape(1)

    da1 = dz2[:, None] @ params["W2"].T
    dz1 = da1 * (1.0 - a1 ** 2)

    dW1 = x.T @ dz1
    db1 = np.sum(dz1, axis=0)

    return {
        "W1": dW1,
        "b1": db1,
        "W2": dW2,
        "b2": db2,
    }


def train(params, x, y, x_val, y_val,
          epochs=30, learning_rate=0.01,
          batch_size=128, seed=SEED,
          positive_weight=1.0):

    rng = np.random.default_rng(seed)

    best_params = {
        name: value.copy()
        for name, value in params.items()
    }

    best_val_loss = float("inf")
    history = []

    for epoch in range(1, epochs + 1):
        order = rng.permutation(len(x))

        for start in range(0, len(x), batch_size):
            indices = order[start:start + batch_size]

            _, cache = forward(params, x[indices])
            gradients = backward(
                params,
                cache,
                y[indices],
                positive_weight
            )

            for name in params:
                params[name] -= (
                    learning_rate * gradients[name]
                )

        train_logits, _ = forward(params, x)
        train_loss = bce_loss(train_logits, y, positive_weight)

        if len(x_val):
            val_logits, _ = forward(params, x_val)
            val_loss = bce_loss(val_logits, y_val)

            if val_loss < best_val_loss:
                best_val_loss = val_loss
                best_params = {
                    name: value.copy()
                    for name, value in params.items()
                }
        else:
            val_loss = float("nan")
            best_params = {
                name: value.copy()
                for name, value in params.items()
            }

        history.append((epoch, train_loss, val_loss))

        print(
            f"Epoch {epoch:02d}/{epochs} | "
            f"train loss: {train_loss:.4f} | "
            f"validation loss: {val_loss:.4f}"
        )

    return best_params, history

def evaluate(params, x, y, threshold=0.5):
    if not len(x):
        return None

    logits, _ = forward(params, x)
    loss = bce_loss(logits, y)

    predictions = sigmoid(logits) >= threshold
    actual = y.astype(bool)

    tp = int(np.sum(predictions & actual))
    tn = int(np.sum(~predictions & ~actual))
    fp = int(np.sum(predictions & ~actual))
    fn = int(np.sum(~predictions & actual))

    accuracy = (tp + tn) / len(y)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0

    f1 = (
        2 * precision * recall / (precision + recall)
        if precision + recall else 0.0
    )

    return {
        "loss": loss,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }

def find_best_threshold(params, x_val, y_val):
    logits, _ = forward(params, x_val)
    probabilities = sigmoid(logits)

    positive_probs = probabilities[y_val == 1]
    negative_probs = probabilities[y_val == 0]

    print("\nProbability distribution:")

    print(
        f"Positive examples: "
        f"min={positive_probs.min():.4f}, "
        f"max={positive_probs.max():.4f}, "
        f"mean={positive_probs.mean():.4f}"
    )

    print(
        f"Negative examples: "
        f"min={negative_probs.min():.4f}, "
        f"max={negative_probs.max():.4f}, "
        f"mean={negative_probs.mean():.4f}"
    )

    best_threshold = 0.5
    best_f1 = -1.0

    print("\nFeature analysis by class:")

    positive_rows = x_val[y_val == 1]
    negative_rows = x_val[y_val == 0]

    for index, feature in enumerate(FEATURES):

        positive_mean = positive_rows[:, index].mean()
        negative_mean = negative_rows[:, index].mean()

        difference = positive_mean - negative_mean

        print(
            f"{feature:12s} | "
            f"Positive: {positive_mean:8.4f} | "
            f"Negative: {negative_mean:8.4f} | "
            f"Difference: {difference:8.4f}"
        )

    print("\nThreshold analysis:")

    for threshold in np.arange(0.05, 0.51, 0.05):
        predictions = probabilities >= threshold
        actual = y_val.astype(bool)

        tp = np.sum(predictions & actual)
        fp = np.sum(predictions & ~actual)
        fn = np.sum(~predictions & actual)

        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0

        f1 = (
            2 * precision * recall / (precision + recall)
            if precision + recall else 0.0
        )

        print(
            f"Threshold: {threshold:.2f} | "
            f"Precision: {precision:.4f} | "
            f"Recall: {recall:.4f} | "
            f"F1: {f1:.4f}"
        )

        if f1 > best_f1:
            best_f1 = f1
            best_threshold = threshold

    return best_threshold

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--cutoff",required=True, help="Use only likes strictly before this ISO timestamp.")
    args = parser.parse_args()

    print("Loading InstaKill database...")
    posts, likes, follows = load_database(args.db)
    preferences = load_preferences()

    print(f"Posts: {len(posts)}")
    print(f"Likes: {len(likes)}")
    print(f"Follow relationships: {len(follows)}")

    print("\nBuilding chronological training examples...")
    data = build_examples(
        posts,
        likes,
        follows,
        preferences=preferences,
        cutoff=args.cutoff,
        seed=args.seed,
    )

    x_train = data["train_x"]
    y_train = data["train_y"]
    x_val = data["val_x"]
    y_val = data["val_y"]
    x_test = data["test_x"]
    y_test = data["test_y"]

    print("\nDataset sizes:")
    for name, x in (
        ("Train", x_train),
        ("Validation", x_val),
        ("Test", x_test),
    ):
        print(f"{name}: {len(x)} examples")

    if len(x_train) < 10:
        raise ValueError(
            "Not enough training examples. "
            "Check the number and timestamps of posts and likes."
        )

    if not len(x_val):
        print(
            "\nWARNING: No validation examples. "
            "The final training epoch will be used."
        )

    # Standardization is calculated only from training data.
    mu = x_train.mean(axis=0)
    sd = x_train.std(axis=0) + 1e-9

    x_train = (x_train - mu) / sd
    x_val = (x_val - mu) / sd
    x_test = (x_test - mu) / sd

    print("\nFeature standard deviations:")
    for name, value in zip(FEATURES, sd):
        print(f"{name:12s}: {value:.8f}")

    if np.any(sd < 1e-8):
        print(
            "\nWARNING: At least one feature is almost constant. "
            "It may provide little useful information."
        )

    hidden = 16
    learning_rate = 0.01

    # Calculate the positive class weight.
    positive_count = np.sum(y_train == 1.0)
    negative_count = np.sum(y_train == 0.0)

    positive_weight = negative_count / max(positive_count, 1)

    print(f"\nPositive class weight: {positive_weight:.2f}")

    params = init_params(
        n_features=len(FEATURES),
        hidden=hidden,
        seed=args.seed,
    )

    print("\nTraining MLP...")
    model, history = train(
        params,
        x_train,
        y_train,
        x_val,
        y_val,
        epochs=args.epochs,
        learning_rate=learning_rate,
        seed=args.seed,
        positive_weight=positive_weight,
    )

    best_threshold = find_best_threshold(model, x_val, y_val)

    print(f"\nSelected threshold: {best_threshold:.2f}")

    train_metrics = evaluate(
        model, x_train, y_train, best_threshold
    )

    val_metrics = evaluate(
        model, x_val, y_val, best_threshold
    )

    test_metrics = evaluate(
        model, x_test, y_test, best_threshold
    )

    print("\nFinal metrics:")

    for name, metrics in (
            ("TRAIN", train_metrics),
            ("VALIDATION", val_metrics),
            ("TEST", test_metrics),
    ):
        if metrics is None:
            print(f"\n{name}: No examples available.")
            continue

        print(f"\n{name}:")
        print(f"Loss:      {metrics['loss']:.4f}")
        print(f"Accuracy:  {metrics['accuracy']:.4f}")
        print(f"Precision: {metrics['precision']:.4f}")
        print(f"Recall:    {metrics['recall']:.4f}")
        print(f"F1-score:  {metrics['f1']:.4f}")

        print("\nConfusion Matrix:")
        print("                 Predicted")
        print("                 No    Yes")
        print(
            f"Actual No:     {metrics['tn']:4d}  "
            f"{metrics['fp']:4d}"
        )
        print(
            f"Actual Yes:    {metrics['fn']:4d}  "
            f"{metrics['tp']:4d}"
        )

    # Save to a separate file. like_model.npz is untouched.
    np.savez(
        MODEL_PATH,
        **model,
        mu=mu,
        sd=sd,
        features=np.array(FEATURES),
        half_life_days=HALF_LIFE_DAYS,
        popularity_days=POPULARITY_DAYS,
        activity_cap=ACTIVITY_CAP,
        age_cap_days=AGE_CAP_DAYS,
    )

    print(f"\nModel saved to: {MODEL_PATH}")
    print(f"MLP parameters: {sum(v.size for v in model.values())}")

if __name__ == "__main__":
    main()
