"""Training and inference helpers for the Pima diabetes demo."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


FEATURES = [
    "Pregnancies",
    "Glucose",
    "BloodPressure",
    "SkinThickness",
    "Insulin",
    "BMI",
    "DiabetesPedigreeFunction",
    "Age",
]
TARGET = "Outcome"
ZERO_AS_MISSING = ["Glucose", "BloodPressure", "SkinThickness", "Insulin", "BMI"]
DATA_URL = (
    "https://raw.githubusercontent.com/jbrownlee/Datasets/master/"
    "pima-indians-diabetes.data.csv"
)
DATA_COLUMNS = FEATURES + [TARGET]


def load_dataset(path: str | Path | None = None) -> pd.DataFrame:
    """Load the public Pima dataset or a local CSV with the expected columns."""
    if path is None:
        data = pd.read_csv(DATA_URL, header=None, names=DATA_COLUMNS)
    else:
        data = pd.read_csv(path)
        if not set(DATA_COLUMNS).issubset(data.columns):
            if data.shape[1] == len(DATA_COLUMNS):
                data.columns = DATA_COLUMNS
            else:
                missing = sorted(set(DATA_COLUMNS) - set(data.columns))
                raise ValueError(f"Dataset is missing required columns: {missing}")

    data = data[DATA_COLUMNS].copy()
    data[FEATURES] = data[FEATURES].apply(pd.to_numeric, errors="coerce")
    data[TARGET] = pd.to_numeric(data[TARGET], errors="coerce")
    data = data.dropna(subset=[TARGET])
    data[TARGET] = data[TARGET].astype(int)
    return data


def clean_features(features: pd.DataFrame) -> pd.DataFrame:
    """Represent physiologically invalid zero measurements as missing values."""
    cleaned = features[FEATURES].copy()
    cleaned[ZERO_AS_MISSING] = cleaned[ZERO_AS_MISSING].replace(0, np.nan)
    return cleaned


def build_models() -> dict[str, Pipeline]:
    """Create comparable baseline classifiers with preprocessing in-pipeline."""
    return {
        "Logistic Regression": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", StandardScaler()),
                ("classifier", LogisticRegression(max_iter=1000, random_state=42)),
            ]
        ),
        "Random Forest": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median")),
                (
                    "classifier",
                    RandomForestClassifier(
                        n_estimators=300,
                        min_samples_leaf=3,
                        class_weight="balanced",
                        random_state=42,
                    ),
                ),
            ]
        ),
    }


def evaluate_models(
    data: pd.DataFrame, test_size: float = 0.2, random_state: int = 42
) -> tuple[dict[str, Pipeline], dict[str, dict[str, float]], pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    """Fit both baselines on a stratified split and return held-out metrics."""
    x = clean_features(data[FEATURES])
    y = data[TARGET].astype(int)
    x_train, x_test, y_train, y_test = train_test_split(
        x, y, test_size=test_size, stratify=y, random_state=random_state
    )

    models = build_models()
    metrics: dict[str, dict[str, float]] = {}
    for name, model in models.items():
        model.fit(x_train, y_train)
        probabilities = model.predict_proba(x_test)[:, 1]
        predictions = (probabilities >= 0.5).astype(int)
        metrics[name] = {
            "accuracy": float(accuracy_score(y_test, predictions)),
            "recall": float(recall_score(y_test, predictions, zero_division=0)),
            "precision": float(precision_score(y_test, predictions, zero_division=0)),
            "roc_auc": float(roc_auc_score(y_test, probabilities)),
        }
    return models, metrics, x_train, x_test, y_train, y_test


def save_model(model: Pipeline, metrics: dict[str, float], path: str | Path) -> None:
    """Persist the selected pipeline and its evaluation metadata."""
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "metrics": metrics,
            "threshold": 0.5,
        },
        output,
    )


def load_model(path: str | Path) -> dict[str, Any]:
    """Load a locally generated trusted model artifact."""
    return joblib.load(path)


def feature_importance(model: Pipeline, x_test: pd.DataFrame, y_test: pd.Series) -> pd.Series:
    """Return impurity-based Random Forest importance in readable feature order."""
    classifier = model.named_steps["classifier"]
    if not hasattr(classifier, "feature_importances_"):
        raise ValueError("Feature importance is available here for Random Forest only.")
    return pd.Series(classifier.feature_importances_, index=FEATURES).sort_values(ascending=False)