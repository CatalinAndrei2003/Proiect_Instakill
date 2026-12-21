
import numpy as np

from app.feed.learned_model import load_model, predict

model = load_model()

print("Model loaded successfully!")
print("W1 shape:", model["W1"].shape)
print("W2 shape:", model["W2"].shape)

# Golden rows exported by the Week 5 notebook.
golden_features = np.array([
    [0.020159, 0.15, 0.0, 0.222999, 0.518748, 0.675891],
    [0.387413, 0.1, 0.0, 0.222999, 0.0, 0.164167],
    [0.023264, 0.1, 0.0, 0.222999, 0.459336, 0.651094],
])

expected = np.array([
    0.162449,
    0.015622,
    0.114899,
])

actual = predict(golden_features)

print("\nExpected:", expected)
print("Actual:  ", actual)

assert np.allclose(actual, expected, atol=1e-5)

print("\nAll golden tests passed!")
