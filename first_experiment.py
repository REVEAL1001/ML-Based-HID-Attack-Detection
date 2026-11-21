import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    ConfusionMatrixDisplay,
)

# STEP 1: Generate artificial training data.
# The random seed makes our experiment reproducible.
rng = np.random.default_rng(42)

n = 500

# Human-like sessions: slower, generally more variable.
human = pd.DataFrame({
    "mean_interval_ms": rng.normal(210, 65, n).clip(10),
    "std_interval_ms": rng.normal(75, 25, n).clip(1),
    "mean_dwell_ms": rng.normal(105, 30, n).clip(5),
    "pause_fraction": rng.beta(3, 9, n),
    "label": 0,
})

# Machine-like sessions: some overlap with humans.
machine = pd.DataFrame({
    "mean_interval_ms": rng.normal(110, 70, n).clip(1),
    "std_interval_ms": rng.normal(35, 25, n).clip(1),
    "mean_dwell_ms": rng.normal(55, 35, n).clip(1),
    "pause_fraction": rng.beta(2, 15, n),
    "label": 1,
})

data = pd.concat([human, machine], ignore_index=True)

# STEP 2: Separate features from labels.
features = [
    "mean_interval_ms",
    "std_interval_ms",
    "mean_dwell_ms",
    "pause_fraction",
]

X = data[features]
y = data["label"]

# STEP 3: Set aside 20% for testing.
X_train, X_test, y_train, y_test = train_test_split(
    X, y,
    test_size=0.20,
    random_state=42,
    stratify=y,
)

# STEP 4: Train the Random Forest.
model = RandomForestClassifier(
    n_estimators=100,
    random_state=42,
    n_jobs=-1,
)
model.fit(X_train, y_train)

# STEP 5: Evaluate on unseen test rows.
predictions = model.predict(X_test)

print("\n=== FIRST ML EXPERIMENT ===")
print(f"Training sessions: {len(X_train)}")
print(f"Testing sessions:  {len(X_test)}")
print(f"Accuracy: {accuracy_score(y_test, predictions):.2%}")

print("\nClassification report:")
print(classification_report(
    y_test, predictions,
    target_names=["Human-like", "Machine-like"],
    zero_division=0,
))

# STEP 6: Show which features the model uses.
print("\nFeature importance:")
for name, importance in zip(
    features, model.feature_importances_
):
    print(f"{name}: {importance:.3f}")

# STEP 7: Predict one new example.
sample = pd.DataFrame([{
    "mean_interval_ms": 20,
    "std_interval_ms": 4,
    "mean_dwell_ms": 10,
    "pause_fraction": 0.01,
}])

result = model.predict(sample)[0]
probability = model.predict_proba(sample)[0, 1]

print("\nNew sample prediction:")
print("Class:", "Machine-like" if result == 1 else "Human-like")
print(f"Machine-like probability: {probability:.2%}")

# STEP 8: Display a confusion matrix.
ConfusionMatrixDisplay.from_predictions(
    y_test,
    predictions,
    display_labels=["Human-like", "Machine-like"],
    cmap="Blues",
    values_format="d",
)

plt.title("First Experiment: Confusion Matrix")
plt.tight_layout()
plt.savefig("confusion_matrix.png", dpi=150)
plt.show()