output "api_gateway_url" {
  description = "API Gateway base URL"
  value       = "https://${aws_api_gateway_rest_api.autopricer_api.id}.execute-api.${var.aws_region}.amazonaws.com/${var.environment}"
}

output "twilio_webhook_url" {
  description = "Twilio webhook URL"
  value       = "https://${aws_api_gateway_rest_api.autopricer_api.id}.execute-api.${var.aws_region}.amazonaws.com/${var.environment}/webhook/twilio"
}

output "slack_webhook_url" {
  description = "Slack interactive components webhook URL"
  value       = "https://${aws_api_gateway_rest_api.autopricer_api.id}.execute-api.${var.aws_region}.amazonaws.com/${var.environment}/webhook/slack"
}

output "sqs_queue_url" {
  description = "SQS queue URL"
  value       = aws_sqs_queue.property_data_queue.url
}

output "dynamodb_table_name" {
  description = "DynamoDB feedback table name"
  value       = aws_dynamodb_table.feedback_table.name
}

output "ecs_cluster_name" {
  description = "ECS cluster name"
  value       = aws_ecs_cluster.scraper_cluster.name
}

