variable "aws_region" {
  description = "Region for the Lambda, schedule and SSM parameter"
  type        = string
  default     = "us-east-1"
}

variable "function_name" {
  description = "Name of the Lambda function (also used as a prefix for other resources)"
  type        = string
  default     = "budget-guard"
}

variable "telegram_chat_id" {
  description = "Telegram chat ID that receives the alerts"
  type        = string
}

variable "token_param_name" {
  description = "Name of the SSM SecureString holding the bot token (created manually)"
  type        = string
  default     = "/budget-guard/telegram-token"
}

variable "monthly_limit" {
  description = "Monthly spend limit in USD"
  type        = number
  default     = 5
}

variable "ec2_regions" {
  description = "Comma-separated regions scanned for idle EC2 instances"
  type        = string
  default     = "ap-south-1,us-east-1"
}

variable "schedule_cron" {
  description = "EventBridge Scheduler cron expression"
  type        = string
  default     = "cron(0 9 * * ? *)"
}

variable "schedule_timezone" {
  description = "Time zone for the schedule"
  type        = string
  default     = "Asia/Kolkata"
}

variable "budget_email" {
  description = "Set an email to also create an AWS Budget alert; leave empty to skip"
  type        = string
  default     = ""
}
