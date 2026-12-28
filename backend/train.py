"""Train and evaluate the clinical analytics demo models."""

from pathlib import Path

import pandas as pd

from backend.diabetes_model import evaluate_models, feature_importance, load_dataset, save_model


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "diabetes.csv"
MODEL_PATH = ROOT / "artifacts" / "diabetes_model.joblib"


def main() -> None:
    DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not DATA_PATH.exists():
        data = load_dataset()
        data.to_csv(DATA_PATH, index=False)
        print(f"Downloaded {len(data)} rows to {DATA_PATH}")
    else:
        data = load_dataset(DATA_PATH)

    models, metrics, _, x_test, _, y_test = evaluate_models(data)
    results = pd.DataFrame(metrics).T.sort_values("roc_auc", ascending=False)
    print("\nHeld-out test metrics (threshold = 0.50):")
    print(results.to_string(float_format=lambda value: f"{value:.3f}"))

    selected_name = "Random Forest"
    save_model(models[selected_name], metrics[selected_name], MODEL_PATH)
    print(f"\nSaved {selected_name} pipeline to {MODEL_PATH}")
    print("\nRandom Forest feature importance:")
    print(feature_importance(models[selected_name], x_test, y_test).to_string())


if __name__ == "__main__":
    main()