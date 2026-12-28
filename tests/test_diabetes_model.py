import numpy as np
import pandas as pd

from backend.diabetes_model import FEATURES, clean_features, evaluate_models


def test_zero_measurements_are_treated_as_missing():
    patient = pd.DataFrame(
        [{feature: 1.0 for feature in FEATURES}], columns=FEATURES
    )
    patient.loc[0, ["Glucose", "BloodPressure", "SkinThickness", "Insulin", "BMI"]] = 0

    cleaned = clean_features(patient)

    assert cleaned.loc[0, "Glucose"] != cleaned.loc[0, "Glucose"]
    assert cleaned.loc[0, "Age"] == 1.0


def test_evaluation_returns_both_models_and_medical_metrics():
    rng = np.random.default_rng(42)
    row_count = 120
    data = pd.DataFrame(rng.uniform(1, 100, size=(row_count, len(FEATURES))), columns=FEATURES)
    data["Outcome"] = np.tile([0, 1], row_count // 2)
    data.loc[::7, "Glucose"] = 0

    models, metrics, _, _, _, _ = evaluate_models(data)

    assert set(models) == {"Logistic Regression", "Random Forest"}
    assert set(metrics["Random Forest"]) == {"accuracy", "recall", "precision", "roc_auc"}
    assert all(np.isfinite(value) for value in metrics["Random Forest"].values())