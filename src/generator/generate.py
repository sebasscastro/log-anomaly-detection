# src/generator/generate.py
import random
import json
from datetime import datetime, timedelta
from pathlib import Path

ANOMALY_TYPES = ["error_spike", "brute_force", "latency", "traffic_burst", "subtle"]


def normal_minute(ts):
    """Genera los logs de un minuto de tráfico normal."""
    n = max(1, int(random.gauss(120, 15)))
    logs = []
    for _ in range(n):
        status = random.choices([200, 404, 500], [0.95, 0.045, 0.005])[0]
        logs.append({
            "ts": ts.isoformat(),
            "ip": f"10.0.{random.randint(0, 5)}.{random.randint(1, 50)}",
            "path": random.choice(["/", "/api/items", "/api/cart", "/login"]),
            "status": status,
            "latency_ms": max(5, random.gauss(80, 20)),
            "bytes": random.randint(300, 5000),
            "label": "normal",
        })
    return logs


def inject(logs, kind):
    """Convierte un minuto normal en un minuto con anomalía de tipo `kind`."""
    for log in logs:
        log["label"] = kind
        if kind == "error_spike" and random.random() < 0.35:
            log["status"] = 500
        elif kind == "latency":
            log["latency_ms"] *= random.uniform(5, 10)
        elif kind == "brute_force" and random.random() < 0.6:
            log.update(path="/login", status=401,
                       ip=f"192.168.1.{random.randint(1, 3)}")
        elif kind == "subtle":
            # Cambios pequeños en varias variables a la vez
            log["latency_ms"] *= random.uniform(1.25, 1.45)
            if random.random() < 0.03:
                log["status"] = 500

    if kind == "traffic_burst":
        extra = []
        ts = datetime.fromisoformat(logs[0]["ts"])
        for _ in range(8):
            extra += normal_minute(ts)
        for log in extra:
            log["label"] = kind
            log["ip"] = f"172.16.{random.randint(0, 255)}.{random.randint(1, 254)}"
        logs += extra
    return logs


def generate(minutes=10000, anomaly_rate=0.03, seed=42):
    random.seed(seed)
    start = datetime(2026, 1, 1)
    out = []
    for m in range(minutes):
        ts = start + timedelta(minutes=m)
        logs = normal_minute(ts)
        if random.random() < anomaly_rate:
            logs = inject(logs, random.choice(ANOMALY_TYPES))
        out.extend(logs)
    return out


if __name__ == "__main__":
    Path("data").mkdir(exist_ok=True)
    with open("data/logs.jsonl", "w") as f:
        for row in generate():
            f.write(json.dumps(row) + "\n")
    print("Generado data/logs.jsonl")