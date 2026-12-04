import json
import os
from datetime import datetime, timedelta, timezone

import boto3
import pandas as pd

from src.features.build_features import build_features
from src.model.predict import load_bundle, predict

LOG_GROUP = os.environ.get("LOG_GROUP", "/log-anomaly/app")
SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "")
MODEL_PATH = os.environ.get("MODEL_PATH", "models/anomaly_model.joblib")
INGESTION_DELAY_MIN = int(os.environ.get("INGESTION_DELAY_MIN", "1"))
NAMESPACE = "LogAnomaly"
REQUIRED = ["ip", "path", "status", "latency_ms", "bytes"]

_bundle = None


def get_bundle():
    """Carga el modelo una sola vez y lo reutiliza en invocaciones 'calientes'."""
    global _bundle
    if _bundle is None:
        _bundle = load_bundle(MODEL_PATH)
    return _bundle


# ---------- Lógica pura (se testea sin AWS) ----------

def parse_events(events):
    """Convierte eventos de CloudWatch en dicts, ignorando líneas inválidas."""
    rows = []
    for e in events:
        try:
            row = json.loads(e["message"])
        except (json.JSONDecodeError, KeyError, TypeError):
            continue
        if isinstance(row, dict) and all(k in row for k in REQUIRED):
            rows.append(row)
    return rows


def analyze(events, window_start, bundle):
    """Devuelve la fila de resultados del minuto, o None si no hay logs válidos."""
    rows = parse_events(events)
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df["ts"] = window_start.isoformat()  # todos los logs pertenecen a esta ventana
    return predict(build_features(df), bundle).iloc[0]


def format_alert(row, window_start):
    detectors = [name for name, key in
                 (("Isolation Forest", "iso"), ("Z-score", "zscore")) if row[key]]
    return (
        f"Anomalía detectada en la ventana {window_start:%Y-%m-%d %H:%M} UTC\n"
        f"Detectores: {', '.join(detectors)}\n\n"
        f"Peticiones: {int(row['requests'])}\n"
        f"% 4xx: {row['pct_4xx']:.1%}\n"
        f"% 5xx: {row['pct_5xx']:.1%}\n"
        f"Latencia media: {row['latency_mean']:.0f} ms\n"
        f"Latencia p95: {row['latency_p95']:.0f} ms\n"
        f"IPs únicas: {int(row['unique_ips'])}\n"
        f"Logins fallidos: {int(row['failed_logins'])}\n"
    )


# ---------- Llamadas a AWS ----------

def fetch_events(window_start, window_end):
    logs = boto3.client("logs")
    paginator = logs.get_paginator("filter_log_events")
    events = []
    for page in paginator.paginate(
        logGroupName=LOG_GROUP,
        startTime=int(window_start.timestamp() * 1000),
        endTime=int(window_end.timestamp() * 1000) - 1,  # endTime es inclusivo
    ):
        events.extend(page["events"])
    return events


def publish_metrics(window_start, row):
    data = [{
        "MetricName": "Requests", "Timestamp": window_start, "Unit": "Count",
        "Value": 0.0 if row is None else float(row["requests"]),
    }]
    if row is not None:
        data += [
            {"MetricName": "AnomalyFlag", "Timestamp": window_start,
             "Value": 1.0 if bool(row["anomaly"]) else 0.0},
            {"MetricName": "Pct5xx", "Timestamp": window_start,
             "Value": float(row["pct_5xx"]) * 100, "Unit": "Percent"},
            {"MetricName": "LatencyP95", "Timestamp": window_start,
             "Value": float(row["latency_p95"]), "Unit": "Milliseconds"},
        ]
    boto3.client("cloudwatch").put_metric_data(Namespace=NAMESPACE, MetricData=data)


def send_alert(message):
    if not SNS_TOPIC_ARN:
        print("SNS_TOPIC_ARN no configurado; alerta no enviada")
        return
    boto3.client("sns").publish(
        TopicArn=SNS_TOPIC_ARN, Subject="Anomalía en logs", Message=message
    )


def lambda_handler(event, context):
    event = event or {}
    if "window_start" in event:  # permite probar con una ventana concreta
        start = datetime.fromisoformat(event["window_start"])
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
    else:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        start = now - timedelta(minutes=INGESTION_DELAY_MIN + 1)
    end = start + timedelta(minutes=1)

    row = analyze(fetch_events(start, end), start, get_bundle())
    publish_metrics(start, row)

    anomaly = row is not None and bool(row["anomaly"])
    if anomaly:
        send_alert(format_alert(row, start))
    return {"window": start.isoformat(), "anomaly": anomaly,
            "requests": 0 if row is None else int(row["requests"])}