
"""MLP inference for the learned InstaKill feed strategy."""

from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[2] / "like_model.npz"

EXPECTED_FEATURES = [
    "freshness",
    "affinity",
    "popularity",
    "activity",
    "lifetime",
    "age",
]

@lru_cache(maxsize=1)
def load_model():
    """Load and validate the trained MLP model."""

    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model file not found: {MODEL_PATH}"
        )

    with np.load(MODEL_PATH, allow_pickle=False) as data:
        model = {
            name: data[name].copy()
            for name in data.files
        }

    required = {"W1", "b1", "W2", "b2", "mu", "sd", "features"}
    missing = required - set(model)

    if missing:
        raise ValueError(
            f"Model is missing parameters: {sorted(missing)}"
        )

    features = model["features"].tolist()

    if features != EXPECTED_FEATURES:
        raise ValueError("Unexpected feature order in the MLP model.")

    if model["W1"].shape != (6, 16):
        raise ValueError("Invalid W1 shape.")

    if model["b1"].shape != (16,):
        raise ValueError("Invalid b1 shape.")

    if model["W2"].shape != (16, 1):
        raise ValueError("Invalid W2 shape.")

    if model["b2"].shape != (1,):
        raise ValueError("Invalid b2 shape.")

    if model["mu"].shape != (6,) or model["sd"].shape != (6,):
        raise ValueError("Invalid normalization parameters.")

    if not all(
        np.isfinite(model[name]).all()
        for name in ("W1", "b1", "W2", "b2", "mu", "sd")
    ):
        raise ValueError("Model contains non-finite parameters.")

    if np.any(model["sd"] <= 0):
        raise ValueError("Invalid standard deviation values.")

    return model


def predict(features):
    """
    Predict P(like) for one or more posts.

    Args:
        features: Array with shape (N, 6), using the notebook feature order.

    Returns:
        NumPy array containing one probability per post.
    """

    model = load_model()

    features = np.asarray(features, dtype=np.float64)

    if features.ndim == 1:
        features = features.reshape(1, -1)

    if features.ndim != 2 or features.shape[1] != 6:
        raise ValueError(
            "Features must have shape (N, 6)."
        )

    if not np.isfinite(features).all():
        raise ValueError("Features contain non-finite values.")

    # Standardization from the training notebook.
    x = (features - model["mu"]) / model["sd"]

    # Hidden layer: tanh activation.
    hidden = np.tanh(
        x @ model["W1"] + model["b1"]
    )

    # Output layer.
    z = (
        hidden @ model["W2"] + model["b2"]
    )[:, 0]

    # Sigmoid activation.
    probabilities = 1.0 / (
        1.0 + np.exp(-np.clip(z, -60, 60))
    )

    return probabilities
