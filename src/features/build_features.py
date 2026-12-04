import pandas as pd

FEATURE_COLS = [
    "requests", "pct_4xx", "pct_5xx", "latency_mean",
    "latency_p95", "unique_ips", "failed_logins", "bytes_sent",
]


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Agrupa logs por minuto y calcula las features."""
    df = df.copy()
    df["ts"] = pd.to_datetime(df["ts"])
    df["is_4xx"] = df["status"].between(400, 499)
    df["is_5xx"] = df["status"] >= 500
    df["failed_login"] = (df["path"] == "/login") & (df["status"] == 401)

    agg = dict(
        requests=("status", "size"),
        pct_4xx=("is_4xx", "mean"),
        pct_5xx=("is_5xx", "mean"),
        latency_mean=("latency_ms", "mean"),
        latency_p95=("latency_ms", lambda s: s.quantile(0.95)),
        unique_ips=("ip", "nunique"),
        failed_logins=("failed_login", "sum"),
        bytes_sent=("bytes", "sum"),
    )
    if "label" in df.columns:  # solo existe en datos de entrenamiento
        agg["label"] = ("label", "first")

    return df.groupby("ts").agg(**agg)