output "ecr_repository_url" {
  value = aws_ecr_repository.lambda.repository_url
}

output "sns_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.app.name
}

output "lambda_name" {
  value = aws_lambda_function.detector.function_name
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards/dashboard/log-anomaly"
}