# Detección de anomalías en logs sobre AWS

[🇬🇧 English](README.md) | 🇪🇸 Español

![CI](https://github.com/sebasscastro/log-anomaly-detection/actions/workflows/ci.yml/badge.svg)

Detección de anomalías en logs de aplicación casi en tiempo real, con alertas automáticas por correo. Es un pipeline serverless en AWS (Lambda, EventBridge, CloudWatch, SNS) que combina una regla clásica de z-score con un modelo Isolation Forest.

La infraestructura de la captura se desplegó, se probó y se destruyó. El repo permite reproducirla de principio a fin.

![Dashboard de CloudWatch](docs/img/dashboard.png)

## Problema

Los equipos de sistemas suelen enterarse tarde de fallos o comportamientos sospechosos: picos de errores, fuerza bruta en el login, degradación de latencia o ráfagas de tráfico. Este proyecto los detecta minuto a minuto y envía una alerta con contexto.

## Arquitectura

```mermaid
flowchart LR
    A[Logs de la app] --> B[CloudWatch Logs]
    C[EventBridge<br/>cada 1 min] --> D[Lambda<br/>imagen de contenedor]
    B --> D
    D --> E[Extracción de features<br/>+ puntuación]
    E --> F[Métricas de CloudWatch<br/>+ Dashboard]
    E -->|anomalía| G[SNS]
    G --> H[Alerta por email]
```

Cada minuto, la Lambda lee los logs de la ventana anterior, los agrega en 8 features, los puntúa con el modelo, publica métricas y envía una alerta por SNS si la ventana se marca como anómala. Todo se despliega con Terraform.

**Features por ventana de 1 minuto:** número de peticiones, % 4xx, % 5xx, latencia media, latencia p95, IPs únicas, logins fallidos y bytes enviados.

## Anomalías detectadas

| Tipo | Cómo se ve en los logs |
|---|---|
| `error_spike` | Subida repentina de respuestas 5xx |
| `brute_force` | Muchos `401` en `/login` desde muy pocas IPs |
| `latency` | Latencia p95 multiplicada por 5-10 |
| `traffic_burst` | ~8 veces más peticiones desde muchas IPs distintas |
| `subtle` | Cambios pequeños en varias variables a la vez (latencia +25-45 %, algunos 5xx extra) |

## Resultados

Evaluado con una **separación temporal**: entrenado con los primeros 7.500 minutos y probado con los últimos 2.500 (83 minutos anómalos que el modelo nunca vio).

| Método | Falsas alarmas | Detectadas | Recall |
|---|---|---|---|
| Isolation Forest | 0 | 76 / 83 | 0,92 |
| Z-score (umbral 3σ) | 0 | 67 / 83 | 0,81 |
| **Combinado (salta cualquiera)** | **0** | **78 / 83** | **0,94** |

Recall por tipo de anomalía (conjunto de test):

| Tipo | Minutos | Isolation Forest | Z-score | Combinado |
|---|---|---|---|---|
| brute_force | 17 | 1,000 | 1,000 | 1,000 |
| latency | 19 | 1,000 | 1,000 | 1,000 |
| traffic_burst | 14 | 1,000 | 1,000 | 1,000 |
| error_spike | 17 | 0,882 | 1,000 | 1,000 |
| subtle | 16 | 0,688 | 0,000 | 0,688 |

**Conclusiones**

- Cada método cubre el punto ciego del otro. El z-score detecta anomalías fuertes de una sola variable; el Isolation Forest detecta las sutiles y multivariable, que quedan dentro de ±3σ en cada feature por separado.
- Un baseline simple bastó para las anomalías evidentes. El modelo de ML se justifica solo en las sutiles, por eso el detector final combina ambos.
- El punto débil es `subtle`: solo se detectan 11 de 16.

Más detalle en [`docs/results.md`](docs/results.md) y en el [notebook](notebooks/exploracion.ipynb).

### Limitaciones (léelas antes de fiarte de los números)

- **Los datos son sintéticos y limpios.** Con logs reales sería poco probable tener cero falsas alarmas.
- `contamination=0.03` coincide con la tasa de anomalías que inyecté, algo que en producción no se sabría. En ese aspecto los resultados son optimistas.
- Las métricas vienen de la separación temporal. El modelo desplegado se reentrena con todos los datos.
- Solo hay 14-19 minutos por tipo de anomalía en el test, así que el recall por tipo tiene una incertidumbre apreciable.

## Decisiones de diseño

- **Lambda programada en vez de Kinesis.** Con este volumen, un lote por minuto es más simple y barato. Kinesis queda como mejora para alto rendimiento.
- **Imagen de contenedor para la Lambda.** scikit-learn + pandas superan el límite de tamaño de zip/layers. La imagen fija las versiones exactas de las librerías usadas al entrenar, porque un `.joblib` puede romperse entre versiones de scikit-learn.
- **Modelo dentro de la imagen** en lugar de en S3: menos permisos y menos piezas. Cargarlo desde S3 permitiría actualizarlo sin redesplegar.
- **Imagen fijada por digest** en Terraform, para que subir una imagen nueva actualice la Lambda (con `:latest` solo no ocurriría).
- **IAM de mínimo privilegio:** solo lee el log group de la app, `PutMetricData` restringido al namespace `LogAnomaly`, publica solo en el topic de alertas y escribe solo sus propios logs.
- **Retención corta de logs (3 días)** para mantener el coste cerca de cero.
- **Lógica pura separada de las llamadas a AWS**, para testear el análisis sin AWS.

## Estructura del proyecto

```
src/
  generator/      # generador de logs sintéticos + simulador de tráfico en CloudWatch
  features/       # extracción de features por minuto
  model/          # entrenamiento y predicción
  lambda_handler/ # código que se ejecuta en AWS
infra/            # Terraform (ECR, Lambda, IAM, EventBridge, SNS, dashboard)
tests/            # pytest (14 tests)
notebooks/        # exploración y evaluación
docs/             # resultados e imágenes
```

## Ejecutar en local

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python src/generator/generate.py      # crea data/logs.jsonl
python -m src.model.train             # crea models/anomaly_model.joblib
python -m pytest -q
```

## Desplegar en AWS

Requiere una cuenta de AWS, la AWS CLI configurada, Docker y Terraform. La Lambda necesita que la imagen exista antes en ECR, así que el despliegue tiene dos fases:

```bash
cd infra
echo 'alert_email = "tu@correo.com"' > terraform.tfvars
terraform init
terraform apply -target=aws_ecr_repository.lambda    # fase 1: registro

cd ..
REPO=$(terraform -chdir=infra output -raw ecr_repository_url)
docker build -t log-anomaly-lambda .
aws ecr get-login-password --region eu-west-1 | docker login --username AWS --password-stdin ${REPO%%/*}
docker tag log-anomaly-lambda:latest $REPO:latest
docker push $REPO:latest

cd infra
terraform apply                                       # fase 2: el resto
```

Confirma la suscripción de SNS desde el correo que te envía AWS, o las alertas no llegarán.

### Demo

```bash
python -m src.generator.send_to_cloudwatch
```

Envía 12 minutos de logs simulados (con anomalías inyectadas) a CloudWatch e invoca la Lambda para cada ventana. Las alertas llegan por correo y las métricas aparecen en el dashboard.

### Pausar y limpiar

```bash
terraform apply -var="schedule_enabled=false"   # detiene el disparador por minuto
terraform destroy                               # elimina todo
```

## Estimación de costes

> TODO: completar con cifras reales de AWS Cost Explorer tras la demo.

Con una invocación por minuto (~43.000 al mes), Lambda y EventBridge deberían quedar dentro del nivel gratuito. Los elementos recurrentes son el almacenamiento de la imagen en ECR (~300 MB), los logs y métricas personalizadas de CloudWatch por encima del nivel gratuito, y el correo de SNS. Consulta los precios actuales de AWS antes de dejarlo en marcha. En la configuración de demo el disparador está pausado.

## Mejoras futuras

- Features relativas a una media móvil, para mejorar la detección de anomalías `subtle`.
- Evaluar con datasets de logs reales o públicos.
- Kinesis para ingesta de alto volumen.
- Cargar el modelo desde S3 y añadir un pipeline de reentrenamiento.
- Alertas por Telegram o Slack.
