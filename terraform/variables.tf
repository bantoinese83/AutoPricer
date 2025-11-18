variable "aws_region" {
  description = "AWS region for resources"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Environment name (dev, staging, prod)"
  type        = string
  default     = "dev"
}

variable "slack_webhook_url" {
  description = "Slack webhook URL for notifications"
  type        = string
  sensitive   = true
}

variable "ecr_repository_url" {
  description = "ECR repository URL for scraper agent image"
  type        = string
}

variable "ecs_subnet_ids" {
  description = "Subnet IDs for ECS tasks"
  type        = list(string)
}

variable "create_s3_bucket" {
  description = "Whether to create S3 bucket for data storage"
  type        = bool
  default     = true
}

variable "s3_bucket_name" {
  description = "Existing S3 bucket name (if not creating new)"
  type        = string
  default     = ""
}

variable "vpc_id" {
  description = "VPC ID for ECS tasks (optional, recommended for production)"
  type        = string
  default     = ""
}

variable "vpc_security_group_ids" {
  description = "Security group IDs for ECS tasks (optional)"
  type        = list(string)
  default     = []
}

