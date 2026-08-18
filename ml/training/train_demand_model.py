import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.metrics import mean_absolute_error, r2_score, root_mean_squared_error

ML_DIR = Path(__file__).resolve().parents[1]
DATASET = ML_DIR / "data" / "demand_dataset.csv"
MODELS_DIR = ML_DIR / "models"
EVAL_DIR = ML_DIR / "evaluation"

FEATURES = [
    "hour_sin",
    "hour_cos",
    "day_of_week",
    "server_load",
    "ambient_temperature",
    "humidity",
    "cooling_load",
    "water_demand",
]
TARGETS = {
    "cooling_load": "cooling_load_next",
    "water_demand": "water_demand_next",
}
CADENCE_MINUTES = 30
SEED = 42
TEST_SPLIT = 0.2


def _metrics(y_true, y_pred) -> dict:
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 2),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 2),
        "r2": round(float(r2_score(y_true, y_pred)), 4),
    }


def _persistence_baseline(y: pd.Series) -> dict:
    actual = y.iloc[1:]
    predicted = y.iloc[:-1]
    return _metrics(actual, predicted)


def evaluate_model(model, X, y, baseline: dict) -> dict:
    y_pred = model.predict(X)
    metrics = _metrics(y, y_pred)
    improvement = round((1.0 - metrics["mae"] / baseline["mae"]) * 100.0, 1) if baseline["mae"] else 0.0
    metrics["mae_improvement_vs_baseline_pct"] = improvement
    return metrics


def save_plot(actual, predicted, path: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not available; skipping plot")
        return
    points = min(len(actual), 400)
    plt.figure(figsize=(12, 4))
    plt.plot(range(points), actual[:points], label="actual", linewidth=1)
    plt.plot(range(points), predicted[:points], label="predicted", linewidth=1, alpha=0.8)
    plt.xlabel("test sample")
    plt.ylabel("water demand (L/min)")
    plt.legend()
    plt.title("Dharanetra demand forecast — actual vs predicted")
    plt.tight_layout()
    plt.savefig(path, dpi=120)
    plt.close()
    print(f"Saved plot to {path}")


def _make_models() -> dict:
    return {
        "random_forest": RandomForestRegressor(n_estimators=350, random_state=SEED, n_jobs=-1),
        "gradient_boosting": GradientBoostingRegressor(n_estimators=350, random_state=SEED),
    }


def main() -> None:
    started = time.perf_counter()
    df = pd.read_csv(DATASET)
    df["hour_sin"] = df["hour"].map(lambda h: math.sin(2.0 * math.pi * h / 24.0))
    df["hour_cos"] = df["hour"].map(lambda h: math.cos(2.0 * math.pi * h / 24.0))
    df["cooling_load_next"] = df["cooling_load"].shift(-1)
    df["water_demand_next"] = df["water_demand"].shift(-1)
    df = df.dropna(subset=["cooling_load_next", "water_demand_next"]).reset_index(drop=True)

    split_at = int(len(df) * (1.0 - TEST_SPLIT))
    train_df = df.iloc[:split_at]
    test_df = df.iloc[split_at:]

    X_train = train_df[FEATURES].to_numpy()
    X_test = test_df[FEATURES].to_numpy()
    print(f"Rows: {len(df)} (train {len(train_df)}, test {len(test_df)})")

    baselines = {name: _persistence_baseline(train_df[col]) for name, col in TARGETS.items()}

    results = {}
    fitted = {}
    for name, target in TARGETS.items():
        y_train = train_df[target].to_numpy()
        y_test = test_df[target].to_numpy()
        print(f"Training targets for {name}...")
        for model_name, estimator in _make_models().items():
            estimator.fit(X_train, y_train)
            metrics = evaluate_model(estimator, X_test, y_test, baselines[name])
            print(
                f"  {model_name:>18} {name:>14}: "
                f"MAE {metrics['mae']:>7.2f}  RMSE {metrics['rmse']:>7.2f}  "
                f"R2 {metrics['r2']:.4f}  (+{metrics['mae_improvement_vs_baseline_pct']:.1f}%)"
            )
            results[f"{model_name}_{name}"] = metrics
            fitted[f"{model_name}_{name}"] = estimator

    demand_r2 = {
        model_name: results[f"{model_name}_water_demand"]["r2"]
        for model_name in ("random_forest", "gradient_boosting")
    }
    chosen = max(demand_r2, key=lambda key: demand_r2[key])
    print(f"Chosen model for serving: {chosen}")

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    cooling_estimator = fitted[f"{chosen}_cooling_load"]
    demand_estimator = fitted[f"{chosen}_water_demand"]
    cooling_predictions = cooling_estimator.predict(X_test)
    demand_predictions = demand_estimator.predict(X_test)
    cooling_range = (float(cooling_predictions.min()), float(cooling_predictions.max()))
    demand_range = (float(demand_predictions.min()), float(demand_predictions.max()))
    print(
        f"Saneity check — cooling_load predictions range {cooling_range} "
        f"(expect ~20-100), water_demand range {demand_range} (expect > 0)"
    )
    assert 20.0 <= cooling_predictions.min() and cooling_predictions.max() <= 120.0
    assert demand_predictions.min() > 0.0
    joblib.dump(cooling_estimator, MODELS_DIR / "demand_forecast_cooling.joblib")
    joblib.dump(demand_estimator, MODELS_DIR / "demand_forecast_demand.joblib")

    test_metrics_demand = evaluate_model(
        demand_estimator, X_test, test_df[TARGETS["water_demand"]].to_numpy(), baselines["water_demand"]
    )
    test_metrics_cooling = evaluate_model(
        cooling_estimator, X_test, test_df[TARGETS["cooling_load"]].to_numpy(), baselines["cooling_load"]
    )
    feature_importance = list(
        zip(
            FEATURES,
            [round(float(value), 4) for value in demand_estimator.feature_importances_],
        )
    )
    feature_importance.sort(key=lambda item: item[1], reverse=True)

    trained_at = datetime.now(timezone.utc).isoformat()
    metadata = {
        "model": chosen,
        "model_version": f"{chosen}-v1",
        "trained_at": trained_at,
        "cadence_minutes": CADENCE_MINUTES,
        "features": FEATURES,
        "targets": TARGETS,
        "models": {
            "cooling": "demand_forecast_cooling.joblib",
            "demand": "demand_forecast_demand.joblib",
        },
        "metrics": {
            "water_demand": test_metrics_demand,
            "cooling_load": test_metrics_cooling,
            "baseline_persistence": baselines,
        },
        "feature_importance": feature_importance,
        "rows": int(len(df)),
        "train_rows": int(len(train_df)),
        "test_rows": int(len(test_df)),
        "split": TEST_SPLIT,
        "seed": SEED,
    }
    (MODELS_DIR / "demand_metadata.json").write_text(json.dumps(metadata, indent=2))
    (EVAL_DIR / "metrics.json").write_text(json.dumps({"chosen": chosen, "models": demand_r2, "baseline": baselines}, indent=2))

    actual = test_df[TARGETS["water_demand"]].to_numpy()
    predicted = demand_estimator.predict(X_test)
    save_plot(actual, predicted, EVAL_DIR / "forecast_demand_plot.png")

    elapsed = time.perf_counter() - started
    print(f"Saved models and metadata to {MODELS_DIR}")
    print(f"Completed in {elapsed:.1f}s")


if __name__ == "__main__":
    main()