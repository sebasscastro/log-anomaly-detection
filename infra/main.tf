terraform {
  required_version = ">= 1.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.region
}

# Repositorio donde subiremos la imagen de la Lambda
resource "aws_ecr_repository" "lambda" {
  name         = "log-anomaly-lambda"
  force_delete = true # permite terraform destroy aunque tenga imágenes
}

# Log group de la app simulada (retención corta para no pagar)
resource "aws_cloudwatch_log_group" "app" {
  name              = "/log-anomaly/app"
  retention_in_days = 3
}

# Topic de alertas + suscripción por email
resource "aws_sns_topic" "alerts" {
  name = "log-anomaly-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}