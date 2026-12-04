import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from src.features.build_features import FEATURE_COLS
from src.model.predict import predict


def normal_features(n=500, seed=0):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "requests": rng.normal(120, 15, n),
        "pct_4xx": rng.normal(0.045, 0.02, n),
        "pct_5xx": rng.normal(0.005, 0.005, n),
        "latency_mean": rng.normal(80, 3, n),
        "latency_p95": rng.normal(110, 5, n),
        "unique_ips": rng.normal(60, 5, n),
        "failed_logins": rng.normal(1, 1, n),
        "bytes_sent": rng.normal(300000, 20000, n),
    })


def make_bundle(train):
    scaler = StandardScaler().fit(train[FEATURE_COLS])
    model = IsolationForest(n_estimators=100, contamination=0.03, random_state=42)
    model.fit(scaler.transform(train[FEATURE_COLS]))
    return {"scaler": scaler, "model": model, "z_threshold": 3.0}


def test_output_has_decision_columns():
    train = normal_features()
    out = predict(train, make_bundle(train))
    assert {"iso", "zscore", "anomaly"} <= set(out.columns)


def test_obvious_anomaly_is_flagged():
    train = normal_features()
    bundle = make_bundle(train)
    bad = train.iloc[[0]].copy()
    bad["pct_5xx"] = 0.4  # 40% de errores 500
    assert predict(bad, bundle)["anomaly"].iloc[0]


def test_few_false_alarms_on_normal_data():
    train = normal_features()
    bundle = make_bundle(train)
    out = predict(normal_features(seed=1), bundle)
    assert out["anomaly"].mean() < 0.10