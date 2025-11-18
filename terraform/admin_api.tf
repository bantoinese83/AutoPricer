# Admin API Gateway and Lambda

resource "aws_lambda_function" "admin_api" {
  filename         = "../admin_api.zip"
  function_name    = "autopricer-admin-api"
  role            = aws_iam_role.admin_api_role.arn
  handler         = "handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 30

  environment {
    variables = {
      FEEDBACK_TABLE_NAME = aws_dynamodb_table.feedback_table.name
      RULES_TABLE_NAME    = aws_dynamodb_table.pricing_rules_table.name
      S3_BUCKET_NAME      = local.data_bucket_id
      AWS_REGION          = var.aws_region
    }
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

resource "aws_iam_role" "admin_api_role" {
  name = "autopricer-admin-api-role"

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

resource "aws_iam_role_policy" "admin_api_policy" {
  name = "autopricer-admin-api-policy"
  role = aws_iam_role.admin_api_role.id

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
          "dynamodb:Scan",
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:Query"
        ]
        Resource = [
          aws_dynamodb_table.feedback_table.arn,
          aws_dynamodb_table.pricing_rules_table.arn
        ]
      },
      {
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:ListBucket"
        ]
        Resource = var.create_s3_bucket ? [
          aws_s3_bucket.data_bucket[0].arn,
          "${aws_s3_bucket.data_bucket[0].arn}/*"
        ] : [
          "arn:aws:s3:::${local.data_bucket_id}",
          "arn:aws:s3:::${local.data_bucket_id}/*"
        ]
      }
    ]
  })
}

# Pricing Rules Table
resource "aws_dynamodb_table" "pricing_rules_table" {
  name           = "PricingRules"
  billing_mode   = "PAY_PER_REQUEST"
  hash_key       = "rule_id"

  attribute {
    name = "rule_id"
    type = "S"
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# S3 Bucket for data storage (defined in main.tf if not already)
# This is a reference - create in main.tf or here
resource "aws_s3_bucket" "data_bucket" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = "${var.environment}-autopricer-data-${substr(uuid(), 0, 8)}"

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

# Use existing bucket reference if created elsewhere
locals {
  data_bucket_id = var.s3_bucket_name != "" ? var.s3_bucket_name : (var.create_s3_bucket ? aws_s3_bucket.data_bucket[0].id : "autopricer-data")
}

resource "aws_s3_bucket_versioning" "data_bucket_versioning" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.data_bucket[0].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "data_bucket_lifecycle" {
  count  = var.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.data_bucket[0].id

  rule {
    id     = "delete_old_screenshots"
    status = "Enabled"

    expiration {
      days = 90
    }

    filter {
      prefix = "screenshots/"
    }
  }

  rule {
    id     = "transition_raw_data"
    status = "Enabled"

    transition {
      days          = 30
      storage_class = "STANDARD_IA"
    }

    filter {
      prefix = "raw-data/"
    }
  }
}

# Admin API Gateway
resource "aws_api_gateway_resource" "admin" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_rest_api.autopricer_api.root_resource_id
  path_part   = "admin"
}

resource "aws_api_gateway_resource" "admin_decisions" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_resource.admin.id
  path_part   = "decisions"
}

resource "aws_api_gateway_method" "admin_decisions_get" {
  rest_api_id   = aws_api_gateway_rest_api.autopricer_api.id
  resource_id   = aws_api_gateway_resource.admin_decisions.id
  http_method   = "GET"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "admin_decisions_lambda" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  resource_id = aws_api_gateway_resource.admin_decisions.id
  http_method = aws_api_gateway_method.admin_decisions_get.http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.admin_api.invoke_arn
}

resource "aws_lambda_permission" "admin_api_gateway" {
  statement_id  = "AllowExecutionFromAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.admin_api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.autopricer_api.execution_arn}/*/*"
}

