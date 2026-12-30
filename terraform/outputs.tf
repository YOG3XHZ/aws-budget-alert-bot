output "lambda_function_name" {
  value = aws_lambda_function.budget_guard.function_name
}

output "lambda_arn" {
  value = aws_lambda_function.budget_guard.arn
}

output "schedule_name" {
  value = aws_scheduler_schedule.daily.name
}

output "log_group" {
  value = aws_cloudwatch_log_group.lambda.name
}
