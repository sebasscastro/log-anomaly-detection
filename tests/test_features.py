import pandas as pd

from src.features.build_features import build_features


def make_logs():
    base = {"ts": "2026-01-01T00:00:00"}
    rows = [
        {**base, "ip": "1.1.1.1", "path": "/", "status": 200, "latency_ms": 100.0, "bytes": 500},
        {**base, "ip": "1.1.1.1", "path": "/login", "status": 401, "latency_ms": 200.0, "bytes": 300},
        {**base, "ip": "2.2.2.2", "path": "/", "status": 500, "latency_ms": 300.0, "bytes": 200},
        {**base, "ip": "2.2.2.2", "path": "/", "status": 404, "latency_ms": 400.0, "bytes": 100},
        {"ts": "2026-01-01T00:01:00", "ip": "3.3.3.3", "path": "/", "status": 200,
         "latency_ms": 50.0, "bytes": 10},
    ]
    return pd.DataFrame(rows)


def test_one_row_per_minute():
    features = build_features(make_logs())
    assert len(features) == 2


def test_first_minute_values():
    row = build_features(make_logs()).iloc[0]
    assert row["requests"] == 4
    assert row["pct_4xx"] == 0.5
    assert row["pct_5xx"] == 0.25
    assert row["latency_mean"] == 250.0
    assert row["unique_ips"] == 2
    assert row["failed_logins"] == 1
    assert row["bytes_sent"] == 1100


def test_no_label_column_without_labels():
    assert "label" not in build_features(make_logs()).columns