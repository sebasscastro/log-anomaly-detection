variable "region" {
  type    = string
  default = "eu-west-1"
}

variable "alert_email" {
  type        = string
  description = "Email que recibe las alertas"
}

variable "schedule_enabled" {
  type    = bool
  default = true
}