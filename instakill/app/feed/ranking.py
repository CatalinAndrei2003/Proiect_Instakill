"""Pure feed ranking. Heap-based top-k, deterministic post_id tie-break."""
import heapq, math
from datetime import datetime, timezone
import numpy as np

def rank_feed(candidates, signals, now, weights, limit):
    # Inputs are read-only; each row is copied before adding score.
    heap=[]
    for post in candidates:
        pid=int(post['post_id']); s=signals.get(pid,{})
        score=sum(float(weights.get(name,0.0))*float(value) for name,value in s.items())
        item={**post,'score':float(score)}
        # min heap retains best k; tie: lower post_id ranks ahead
        key=(score,-pid)
        if len(heap)<limit: heapq.heappush(heap,(key,item))
        elif key>heap[0][0]: heapq.heapreplace(heap,(key,item))
    return [item for _,item in sorted(heap,key=lambda pair:(-pair[0][0],-pair[0][1]))]

def build_signals(candidates, followed_authors, liked_authors, now):
    signals={}
    for p in candidates:
        try:
            from datetime import datetime, timezone
            created=datetime.fromisoformat(str(p['created_at']).replace('Z','+00:00'))
            current=now if now.tzinfo else now.replace(tzinfo=timezone.utc)
            age=max(0.0,(current-created).total_seconds()/3600)
        except Exception: age=24*365
        freshness=math.exp(-age/24.0)
        author=int(p['user_id'])
        affinity=1.0 if author in followed_authors else (0.5 if author in liked_authors else 0.0)
        popularity=math.log1p(max(0,int(p.get('likes',0))))/math.log(101)
        signals[int(p['post_id'])]={'freshness':freshness,'affinity':affinity,'popularity':min(1.0,popularity)}
    return signals

def build_learned_features(
    candidates,
    followed_authors,
    liked_authors,
    user_likes_count,
    post_stats,
    now,
    model,
):
    """
    Build the six MLP features in the exact notebook order.

    Affinity is adapted to InstaKill:
    followed author = 1.0
    previously liked author = 0.5
    otherwise = 0.0
    """

    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    half_life_days = float(model["half_life_days"])
    activity_cap = float(model["activity_cap"])
    age_cap_days = float(model["age_cap_days"])

    if half_life_days <= 0 or activity_cap <= 0 or age_cap_days <= 0:
        raise ValueError("Invalid MLP signal constants.")

    max_recent = max(
        (stats["recent"] for stats in post_stats.values()),
        default=0,
    )

    max_lifetime = max(
        (stats["lifetime"] for stats in post_stats.values()),
        default=0,
    )

    activity = min(
        1.0,
        np.log1p(user_likes_count) / np.log1p(activity_cap),
    )

    rows = []

    for post in candidates:
        post_id = int(post["post_id"])
        author_id = int(post["user_id"])

        created_at = datetime.fromisoformat(
            str(post["created_at"]).replace("Z", "+00:00")
        )

        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        else:
            created_at = created_at.astimezone(timezone.utc)

        age_days = max(
            0.0,
            (now - created_at).total_seconds() / 86400.0,
        )

        stats = post_stats.get(
            post_id,
            {"recent": 0, "lifetime": 0},
        )

        freshness = 0.5 ** (age_days / half_life_days)

        affinity = (
            1.0 if author_id in followed_authors
            else 0.5 if author_id in liked_authors
            else 0.0
        )

        popularity = (
            stats["recent"] / max(max_recent, 1)
        )

        lifetime = (
            np.log1p(stats["lifetime"])
            / np.log1p(max(max_lifetime, 1))
        )

        age = min(1.0, age_days / age_cap_days)

        rows.append([
            freshness,
            affinity,
            popularity,
            activity,
            lifetime,
            age,
        ])

    return np.asarray(rows, dtype=np.float64).reshape(-1, 6)
