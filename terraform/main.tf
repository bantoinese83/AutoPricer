terraform {
  required_version = ">= 1.0"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
}

# SQS Queue for job processing
resource "aws_sqs_queue" "property_data_queue" {
  name                      = "PropertyDataQueue"
  message_retention_seconds = 1209600 # 14 days
  visibility_timeout_seconds = 300   # 5 minutes for scraper processing
  
  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# DynamoDB Table for feedback storage
resource "aws_dynamodb_table" "feedback_table" {
  name           = "PropertyPricingFeedback"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "job_id"

  attribute {
    name = "job_id"
    type = "S"
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# IAM Role for Request Initiator Lambda
resource "aws_iam_role" "request_initiator_role" {
  name = "autopricer-request-initiator-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

resource "aws_iam_role_policy" "request_initiator_policy" {
  name = "autopricer-request-initiator-policy"
  role = aws_iam_role.request_initiator_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect = "Allow"
        Action = [
          "sqs:SendMessage"
        ]
        Resource = aws_sqs_queue.property_data_queue.arn
      }
    ]
  })
}

# Lambda: Request Initiator
resource "aws_lambda_function" "request_initiator" {
  filename         = "../request_initiator.zip"
  function_name    = "autopricer-request-initiator"
  role            = aws_iam_role.request_initiator_role.arn
  handler         = "handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 30

    environment {
      variables = {
        SQS_QUEUE_URL    = aws_sqs_queue.property_data_queue.url
        AWS_REGION       = var.aws_region
        TWILIO_AUTH_TOKEN = ""  # Optional: Set via AWS Secrets Manager or Parameter Store
      }
    }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# IAM Role for Pricing Engine Lambda
resource "aws_iam_role" "pricing_engine_role" {
  name = "autopricer-pricing-engine-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

resource "aws_iam_role_policy" "pricing_engine_policy" {
  name = "autopricer-pricing-engine-policy"
  role = aws_iam_role.pricing_engine_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      }
    ]
  })
}

# Lambda: Pricing Engine
resource "aws_lambda_function" "pricing_engine" {
  filename         = "../pricing_engine.zip"
  function_name    = "autopricer-pricing-engine"
  role            = aws_iam_role.pricing_engine_role.arn
  handler         = "handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 60

  environment {
    variables = {
      SLACK_WEBHOOK_URL = var.slack_webhook_url
      OFFER_PERCENTAGE  = "0.4"
    }
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# IAM Role for Feedback Handler Lambda
resource "aws_iam_role" "feedback_handler_role" {
  name = "autopricer-feedback-handler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
    }]
  })
}

resource "aws_iam_role_policy" "feedback_handler_policy" {
  name = "autopricer-feedback-handler-policy"
  role = aws_iam_role.feedback_handler_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup",
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "arn:aws:logs:*:*:*"
      },
      {
        Effect = "Allow"
        Action = [
          "dynamodb:PutItem",
          "dynamodb:GetItem",
          "dynamodb:UpdateItem"
        ]
        Resource = aws_dynamodb_table.feedback_table.arn
      }
    ]
  })
}

# Lambda: Feedback Handler
resource "aws_lambda_function" "feedback_handler" {
  filename         = "../feedback_handler.zip"
  function_name    = "autopricer-feedback-handler"
  role            = aws_iam_role.feedback_handler_role.arn
  handler         = "handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 30

  environment {
    variables = {
      FEEDBACK_TABLE_NAME = aws_dynamodb_table.feedback_table.name
      AWS_REGION          = var.aws_region
      SLACK_SIGNING_SECRET = ""  # Optional: Set via AWS Secrets Manager or Parameter Store
    }
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# API Gateway for Twilio webhook
resource "aws_api_gateway_rest_api" "autopricer_api" {
  name        = "autopricer-api"
  description = "API Gateway for AutoPricer Twilio webhook"

  endpoint_configuration {
    types = ["REGIONAL"]
  }
}

resource "aws_api_gateway_resource" "webhook" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_rest_api.autopricer_api.root_resource_id
  path_part   = "webhook"
}

resource "aws_api_gateway_resource" "twilio" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_resource.webhook.id
  path_part   = "twilio"
}

resource "aws_api_gateway_method" "twilio_post" {
  rest_api_id   = aws_api_gateway_rest_api.autopricer_api.id
  resource_id   = aws_api_gateway_resource.twilio.id
  http_method   = "POST"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "twilio_lambda" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  resource_id = aws_api_gateway_resource.twilio.id
  http_method = aws_api_gateway_method.twilio_post.http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.request_initiator.invoke_arn
}

resource "aws_lambda_permission" "api_gateway_invoke" {
  statement_id  = "AllowExecutionFromAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.request_initiator.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.autopricer_api.execution_arn}/*/*"
}

# Slack webhook endpoint for interactive components
resource "aws_api_gateway_resource" "slack" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_resource.webhook.id
  path_part   = "slack"
}

resource "aws_api_gateway_method" "slack_post" {
  rest_api_id   = aws_api_gateway_rest_api.autopricer_api.id
  resource_id   = aws_api_gateway_resource.slack.id
  http_method   = "POST"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "slack_lambda" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  resource_id = aws_api_gateway_resource.slack.id
  http_method = aws_api_gateway_method.slack_post.http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.feedback_handler.invoke_arn
}

resource "aws_lambda_permission" "slack_api_gateway_invoke" {
  statement_id  = "AllowExecutionFromAPIGatewaySlack"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.feedback_handler.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.autopricer_api.execution_arn}/*/*"
}

resource "aws_api_gateway_deployment" "autopricer_deployment" {
  depends_on = [
    aws_api_gateway_integration.twilio_lambda,
    aws_api_gateway_integration.slack_lambda
  ]

  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  stage_name  = var.environment
  
  # Force new deployment when resources change
  triggers = {
    redeployment = sha1(jsonencode([
      aws_api_gateway_resource.twilio.id,
      aws_api_gateway_resource.slack.id,
      aws_api_gateway_method.twilio_post.id,
      aws_api_gateway_method.slack_post.id,
    ]))
  }

  lifecycle {
    create_before_destroy = true
  }
}

# ECS Cluster for Scraper Agent
resource "aws_ecs_cluster" "scraper_cluster" {
  name = "autopricer-scraper-cluster"

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# ECS Task Definition for Scraper
resource "aws_ecs_task_definition" "scraper_task" {
  family                   = "autopricer-scraper"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = "1024"
  memory                   = "2048"
  execution_role_arn       = aws_iam_role.ecs_execution_role.arn
  task_role_arn            = aws_iam_role.ecs_task_role.arn

  container_definitions = jsonencode([{
    name  = "scraper-agent"
    image = "${var.ecr_repository_url}:latest"
    
    environment = [
      {
        name  = "SQS_QUEUE_URL"
        value = aws_sqs_queue.property_data_queue.url
      },
      {
        name  = "AWS_REGION"
        value = var.aws_region
      },
      {
        name  = "PRICING_ENGINE_FUNCTION"
        value = aws_lambda_function.pricing_engine.function_name
      },
      {
        name  = "S3_BUCKET_NAME"
        value = var.s3_bucket_name != "" ? var.s3_bucket_name : (var.create_s3_bucket ? "autopricer-data-${var.environment}" : "autopricer-data")
      }
    ]
    
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-group"         = aws_cloudwatch_log_group.scraper_logs.name
        "awslogs-region"        = var.aws_region
        "awslogs-stream-prefix" = "ecs"
      }
    }
  }])
}

# IAM Role for ECS Task Execution
resource "aws_iam_role" "ecs_execution_role" {
  name = "autopricer-ecs-execution-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "ecs-tasks.amazonaws.com"
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ecs_execution_policy" {
  role       = aws_iam_role.ecs_execution_role.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# IAM Role for ECS Task
resource "aws_iam_role" "ecs_task_role" {
  name = "autopricer-ecs-task-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Action = "sts:AssumeRole"
      Effect = "Allow"
      Principal = {
        Service = "ecs-tasks.amazonaws.com"
      }
    }]
  })
}

resource "aws_iam_role_policy" "ecs_task_policy" {
  name = "autopricer-ecs-task-policy"
  role = aws_iam_role.ecs_task_role.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "sqs:ReceiveMessage",
          "sqs:DeleteMessage",
          "sqs:GetQueueAttributes"
        ]
        Resource = aws_sqs_queue.property_data_queue.arn
      },
      {
        Effect = "Allow"
        Action = [
          "logs:CreateLogStream",
          "logs:PutLogEvents"
        ]
        Resource = "${aws_cloudwatch_log_group.scraper_logs.arn}:*"
      },
      {
        Effect = "Allow"
        Action = [
          "lambda:InvokeFunction"
        ]
        Resource = aws_lambda_function.pricing_engine.arn
      },
      {
        Effect = "Allow"
        Action = [
          "s3:PutObject",
          "s3:GetObject"
        ]
        Resource = "arn:aws:s3:::${var.s3_bucket_name != "" ? var.s3_bucket_name : "autopricer-data"}/*"
      }
    ]
  })
}

# CloudWatch Log Group for Scraper
resource "aws_cloudwatch_log_group" "scraper_logs" {
  name              = "/ecs/autopricer-scraper"
  retention_in_days = 7
}

# Security Group for ECS Tasks (if VPC is configured)
resource "aws_security_group" "ecs_tasks" {
  count       = var.vpc_id != "" ? 1 : 0
  name        = "autopricer-ecs-tasks-sg"
  description = "Security group for AutoPricer ECS tasks"
  vpc_id      = var.vpc_id

  # Allow outbound HTTPS for external APIs
  egress {
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
    description = "HTTPS outbound for external APIs"
  }

  # Allow outbound HTTP for external APIs
  egress {
    from_port   = 80
    to_port     = 80
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
    description = "HTTP outbound for external APIs"
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# ECS Service for Scraper (runs continuously)
resource "aws_ecs_service" "scraper_service" {
  name            = "autopricer-scraper-service"
  cluster         = aws_ecs_cluster.scraper_cluster.id
  task_definition = aws_ecs_task_definition.scraper_task.arn
  desired_count   = 1
  launch_type     = "FARGATE"

  # Network configuration (if VPC is provided)
  dynamic "network_configuration" {
    for_each = var.vpc_id != "" ? [1] : []
    content {
      subnets          = var.ecs_subnet_ids
      security_groups  = length(var.vpc_security_group_ids) > 0 ? var.vpc_security_group_ids : [aws_security_group.ecs_tasks[0].id]
      assign_public_ip = true  # Required for Fargate to access internet without NAT Gateway
    }
  }
  
  # Allow tasks to pull from ECR
  depends_on = [aws_iam_role_policy.ecs_execution_policy]
}

