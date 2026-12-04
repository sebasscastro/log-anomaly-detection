import json
import random
from datetime import datetime, timezone

import pandas as pd
import pytest
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from src.features.build_features import FEATURE_COLS, build_features
from src.generator.generate import generate, inject, normal_minute
from src.lambda_handler.handler import analyze, format_alert

START = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def bundle():
    features = build_features(pd.DataFrame(generate(minutes=400)))
    scaler = StandardScaler().fit(features[FEATURE_COLS])
    model = IsolationForest(n_estimators=100, contamination=0.03, random_state=42)
    model.fit(scaler.transform(features[FEATURE_COLS]))
    return {"scaler": scaler, "model": model, "z_threshold": 3.0}


def minute_events(kind=None, seed=1):
    random.seed(seed)
    logs = normal_minute(datetime(2026, 3, 1, 12, 0))
    if kind:
        logs = inject(logs, kind)
    return [{"message": json.dumps(log)} for log in logs]


def test_empty_minute_returns_none(bundle):
    assert analyze([], START, bundle) is None


def test_malformed_lines_are_ignored(bundle):
    events = [{"message": "esto no es json"}, {"message": json.dumps({"x": 1})}]
    assert analyze(events, START, bundle) is None


@pytest.mark.parametrize("kind", ["brute_force", "latency", "traffic_burst", "error_spike"])
def test_anomalies_are_flagged(bundle, kind):
    row = analyze(minute_events(kind), START, bundle)
    assert bool(row["anomaly"])


def test_normal_minutes_rarely_flagged(bundle):
    flagged = sum(
        bool(analyze(minute_events(seed=s), START, bundle)["anomaly"])
        for s in range(20)
    )
    assert flagged <= 3


def test_alert_message_has_window_and_detector(bundle):
    row = analyze(minute_events("latency"), START, bundle)
    msg = format_alert(row, START)
    assert "12:00 UTC" in msg
    assert "Detectores:" in msg