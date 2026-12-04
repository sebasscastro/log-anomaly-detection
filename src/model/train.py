import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from src.features.build_features import FEATURE_COLS, build_features


def main():
    df = pd.read_json("data/logs.jsonl", lines=True)
    features = build_features(df)

    scaler = StandardScaler().fit(features[FEATURE_COLS])
    X = scaler.transform(features[FEATURE_COLS])

    model = IsolationForest(n_estimators=200, contamination=0.03, random_state=42)
    model.fit(X)

    joblib.dump(
        {"scaler": scaler, "model": model, "z_threshold": 3.0},
        "models/anomaly_model.joblib",
    )
    print("Modelo guardado en models/anomaly_model.joblib")


if __name__ == "__main__":
    main()