# Digest real de la imagen subida: si haces push de una imagen nueva,
# Terraform detecta el cambio y actualiza la Lambda (con :latest no lo haría)
data "aws_ecr_image" "lambda" {
  repository_name = aws_ecr_repository.lambda.name
  image_tag       = "latest"
}

# Log group propio de la Lambda, con retención corta
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/log-anomaly-detector"
  retention_in_days = 3
}

# Rol que asume la Lambda
resource "aws_iam_role" "lambda" {
  name = "log-anomaly-lambda-role"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "lambda.amazonaws.com" }
    }]
  })
}

# Mínimo privilegio: solo lo que usa el handler
resource "aws_iam_role_policy" "lambda" {
  name = "log-anomaly-lambda-policy"
  role = aws_iam_role.lambda.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "ReadAppLogs"
        Effect   = "Allow"
        Action   = "logs:FilterLogEvents"
        Resource = "${aws_cloudwatch_log_group.app.arn}:*"
      },
      {
        Sid      = "PublishMetricsOnlyInOurNamespace"
        Effect   = "Allow"
        Action   = "cloudwatch:PutMetricData"
        Resource = "*"
        Condition = {
          StringEquals = { "cloudwatch:namespace" = "LogAnomaly" }
        }
      },
      {
        Sid      = "SendAlerts"
        Effect   = "Allow"
        Action   = "sns:Publish"
        Resource = aws_sns_topic.alerts.arn
      },
      {
        Sid      = "WriteOwnLogs"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.lambda.arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "detector" {
  function_name = "log-anomaly-detector"
  role          = aws_iam_role.lambda.arn
  package_type  = "Image"
  image_uri     = "${aws_ecr_repository.lambda.repository_url}@${data.aws_ecr_image.lambda.image_digest}"
  architectures = ["x86_64"]
  memory_size   = 1024
  timeout       = 60

  environment {
    variables = {
      LOG_GROUP     = aws_cloudwatch_log_group.app.name
      SNS_TOPIC_ARN = aws_sns_topic.alerts.arn
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_iam_role_policy.lambda]
}

# Disparador: cada minuto
resource "aws_cloudwatch_event_rule" "every_minute" {
  name                = "log-anomaly-every-minute"
  schedule_expression = "rate(1 minute)"
  state               = var.schedule_enabled ? "ENABLED" : "DISABLED"
}

resource "aws_cloudwatch_event_target" "lambda" {
  rule = aws_cloudwatch_event_rule.every_minute.name
  arn  = aws_lambda_function.detector.arn
}

resource "aws_lambda_permission" "eventbridge" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.detector.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.every_minute.arn
}