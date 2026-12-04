import joblib
import numpy as np

from src.features.build_features import FEATURE_COLS


def load_bundle(path="models/anomaly_model.joblib"):
    return joblib.load(path)


def predict(features, bundle):
    """Devuelve un DataFrame con la decisión de cada método y la combinada."""
    X = bundle["scaler"].transform(features[FEATURE_COLS])
    out = features.copy()
    out["iso"] = bundle["model"].predict(X) == -1
    out["zscore"] = np.abs(X).max(axis=1) > bundle["z_threshold"]
    out["anomaly"] = out["iso"] | out["zscore"]
    return out