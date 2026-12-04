# src/generator/send_to_cloudwatch.py
"""Envía 12 minutos de logs simulados a CloudWatch y pide a la Lambda que los analice."""
import json
import random
import time
from datetime import datetime, timedelta, timezone

import boto3
from botocore.config import Config

from src.generator.generate import inject, normal_minute

REGION = "eu-west-1"
LOG_GROUP = "/log-anomaly/app"
FUNCTION = "log-anomaly-detector"
N_MINUTES = 12
# minuto -> tipo de anomalía inyectada (el resto son normales)
PLAN = {3: "error_spike", 5: "brute_force", 7: "latency", 9: "traffic_burst", 11: "subtle"}


def build_events(base):
    events, windows = [], []
    for i in range(N_MINUTES):
        start = base + timedelta(minutes=i)
        kind = PLAN.get(i)
        logs = normal_minute(start)
        if kind:
            logs = inject(logs, kind)
        windows.append((start, kind or "normal"))
        for log in logs:
            log = {k: v for k, v in log.items() if k != "label"}  # en producción no hay etiqueta
            ts = start + timedelta(seconds=random.uniform(0, 59.9))
            events.append({"timestamp": int(ts.timestamp() * 1000),
                           "message": json.dumps(log)})
    events.sort(key=lambda e: e["timestamp"])  # CloudWatch exige orden cronológico
    return events, windows


def send(events):
    logs = boto3.client("logs", region_name=REGION)
    stream = f"sim-{int(time.time())}"
    logs.create_log_stream(logGroupName=LOG_GROUP, logStreamName=stream)
    for i in range(0, len(events), 1000):
        logs.put_log_events(logGroupName=LOG_GROUP, logStreamName=stream,
                            logEvents=events[i:i + 1000])


def main():
    random.seed(7)
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    base = now - timedelta(minutes=N_MINUTES + 1)  # ventanas ya completas

    events, windows = build_events(base)
    print(f"Enviando {len(events)} logs a {LOG_GROUP}...")
    send(events)
    print("Esperando 30 s a que CloudWatch los indexe...")
    time.sleep(30)

    lam = boto3.client("lambda", region_name=REGION, config=Config(read_timeout=90))
    print(f"\n{'ventana':8} {'real':14} {'detectada':10} peticiones")
    for start, kind in windows:
        r = lam.invoke(FunctionName=FUNCTION,
                       Payload=json.dumps({"window_start": start.isoformat()}))
        body = json.loads(r["Payload"].read())
        if "FunctionError" in r:
            print(f"{start:%H:%M}    ERROR: {body.get('errorMessage')}")
            continue
        print(f"{start:%H:%M}    {kind:14} {str(body['anomaly']):10} {body['requests']}")


if __name__ == "__main__":
    main()