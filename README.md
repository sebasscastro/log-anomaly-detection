# Log Anomaly Detection on AWS

![CI](https://github.com/sebasscastro/log-anomaly-detection/actions/workflows/ci.yml/badge.svg)

Near real-time anomaly detection on application logs, with automatic email alerts. A serverless pipeline on AWS (Lambda, EventBridge, CloudWatch, SNS) that combines a classic z-score rule with an Isolation Forest model.

The infrastructure shown in the dashboard screenshot was deployed, tested and destroyed. The repo reproduces it end to end.

![CloudWatch dashboard](docs/img/dashboard.png)

## Problem

Sysadmin and ops teams often find out about failures or suspicious behaviour late: error spikes, brute-force logins, latency degradation, traffic bursts. This project detects them minute by minute and sends an alert with context.

## Architecture

```mermaid
flowchart LR
    A[App logs] --> B[CloudWatch Logs]
    C[EventBridge<br/>every 1 min] --> D[Lambda<br/>container image]
    B --> D
    D --> E[Feature extraction<br/>+ scoring]
    E --> F[CloudWatch Metrics<br/>+ Dashboard]
    E -->|anomaly| G[SNS]
    G --> H[Email alert]
```

Each minute the Lambda reads the logs of the previous window, aggregates them into 8 features, scores them with the model, publishes metrics, and sends an SNS alert if the window is flagged. Everything is deployed with Terraform.

**Features per 1-minute window:** request count, % 4xx, % 5xx, mean latency, p95 latency, unique IPs, failed logins, bytes sent.

## Detected anomalies

| Type | How it looks in the logs |
|---|---|
| `error_spike` | Sudden rise of 5xx responses |
| `brute_force` | Many `401` on `/login` from very few IPs |
| `latency` | p95 latency multiplied by 5-10x |
| `traffic_burst` | ~8x requests from many distinct IPs |
| `subtle` | Small changes in several variables at once (latency +25-45%, a few extra 5xx) |

## Results

Evaluated with a **temporal split**: trained on the first 7,500 minutes, tested on the last 2,500 (83 anomalous minutes the model never saw).

| Method | False alarms | Detected | Recall |
|---|---|---|---|
| Isolation Forest | 0 | 76 / 83 | 0.92 |
| Z-score (threshold 3σ) | 0 | 67 / 83 | 0.81 |
| **Combined (either fires)** | **0** | **78 / 83** | **0.94** |

Recall by anomaly type (test set):

| Type | Minutes | Isolation Forest | Z-score | Combined |
|---|---|---|---|---|
| brute_force | 17 | 1.000 | 1.000 | 1.000 |
| latency | 19 | 1.000 | 1.000 | 1.000 |
| traffic_burst | 14 | 1.000 | 1.000 | 1.000 |
| error_spike | 17 | 0.882 | 1.000 | 1.000 |
| subtle | 16 | 0.688 | 0.000 | 0.688 |

**Takeaways**

- Each method covers the other's blind spot. The z-score catches strong single-variable anomalies; the Isolation Forest catches subtle, multi-variable ones that stay within ±3σ on every feature.
- A simple baseline was enough for the obvious anomalies. The ML model earns its place only on the subtle ones, which is why the final detector combines both.
- The weak point is `subtle`: only 11 of 16 detected.

More detail in [`docs/results.md`](docs/results.md) and the [notebook](notebooks/exploracion.ipynb).

### Limitations (read before trusting the numbers)

- **Data is synthetic and clean.** Zero false alarms would be unlikely on real logs.
- `contamination=0.03` matches the anomaly rate I injected, which is something you would not know in production. The results are optimistic in that respect.
- Metrics come from the temporal split. The deployed model is retrained on all the data.
- Only 14-19 minutes per anomaly type in the test set, so per-type recall carries noticeable uncertainty.

## Design decisions

- **Lambda on a schedule instead of Kinesis.** At this volume, a per-minute batch is simpler and cheaper. Kinesis is a future improvement for high throughput.
- **Container image for Lambda.** scikit-learn + pandas exceed the zip/layer size limit. The image is pinned to the exact library versions used to train the model, because a `.joblib` can break across scikit-learn versions.
- **Model baked into the image** rather than stored in S3: fewer permissions and moving parts. Loading it from S3 would allow updates without redeploying.
- **Image pinned by digest** in Terraform, so pushing a new image triggers a Lambda update (`:latest` alone would not).
- **Least-privilege IAM:** read only the app log group, `PutMetricData` restricted to the `LogAnomaly` namespace, publish only to the alerts topic, write only its own logs.
- **Short log retention (3 days)** to keep costs near zero.
- **Pure logic separated from AWS calls**, so the analysis code is unit-tested without AWS.

## Project structure

```
src/
  generator/      # synthetic log generator + CloudWatch traffic simulator
  features/       # per-minute feature extraction
  model/          # training and prediction
  lambda_handler/ # code that runs in AWS
infra/            # Terraform (ECR, Lambda, IAM, EventBridge, SNS, dashboard)
tests/            # pytest (14 tests)
notebooks/        # exploration and evaluation
docs/             # results and images
```

## Run locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python src/generator/generate.py      # creates data/logs.jsonl
python -m src.model.train             # creates models/anomaly_model.joblib
python -m pytest -q
```

## Deploy to AWS

Requires an AWS account, the AWS CLI configured, Docker and Terraform. The Lambda needs the image to exist in ECR first, so deployment has two phases:

```bash
cd infra
echo 'alert_email = "you@example.com"' > terraform.tfvars
terraform init
terraform apply -target=aws_ecr_repository.lambda    # phase 1: registry

cd ..
REPO=$(terraform -chdir=infra output -raw ecr_repository_url)
docker build -t log-anomaly-lambda .
aws ecr get-login-password --region eu-west-1 | docker login --username AWS --password-stdin ${REPO%%/*}
docker tag log-anomaly-lambda:latest $REPO:latest
docker push $REPO:latest

cd infra
terraform apply                                       # phase 2: everything else
```

Confirm the SNS subscription from the email AWS sends you, or alerts will not arrive.

### Demo

```bash
python -m src.generator.send_to_cloudwatch
```

This sends 12 minutes of simulated logs (with injected anomalies) to CloudWatch and invokes the Lambda for each window. Alerts arrive by email and the metrics appear on the dashboard.

### Pause and clean up

```bash
terraform apply -var="schedule_enabled=false"   # stop the per-minute trigger
terraform destroy                               # remove everything
```

## Cost estimate

> TODO: fill in with real figures from AWS Cost Explorer after the demo.

At one invocation per minute (~43,000/month), Lambda and EventBridge are expected to fall within the free tier. The recurring items are ECR image storage (~300 MB), CloudWatch logs and custom metrics beyond the free tier, and SNS email. Check current AWS pricing before leaving it running. The trigger is paused by default in the demo setup.

## Future improvements

- Features relative to a moving average, to improve detection of `subtle` anomalies.
- Evaluate on real or public log datasets.
- Kinesis for high-volume ingestion.
- Load the model from S3 and add a retraining pipeline.
- Telegram or Slack alerts.
