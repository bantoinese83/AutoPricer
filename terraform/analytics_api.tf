# Analytics API Gateway and Lambda

resource "aws_lambda_function" "analytics_api" {
  filename         = "../analytics_api.zip"
  function_name    = "autopricer-analytics-api"
  role            = aws_iam_role.analytics_api_role.arn
  handler         = "handler.lambda_handler"
  runtime         = "python3.11"
  timeout         = 30

  environment {
    variables = {
      FEEDBACK_TABLE_NAME = aws_dynamodb_table.feedback_table.name
      AWS_REGION          = var.aws_region
    }
  }

  tags = {
    Environment = var.environment
    Project     = "AutoPricer"
  }
}

resource "aws_iam_role" "analytics_api_role" {
  name = "autopricer-analytics-api-role"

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

resource "aws_iam_role_policy" "analytics_api_policy" {
  name = "autopricer-analytics-api-policy"
  role = aws_iam_role.analytics_api_role.id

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
          "dynamodb:Query"
        ]
        Resource = aws_dynamodb_table.feedback_table.arn
      }
    ]
  })
}

# Analytics API Gateway
resource "aws_api_gateway_resource" "analytics" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_rest_api.autopricer_api.root_resource_id
  path_part   = "analytics"
}

resource "aws_api_gateway_resource" "analytics_trends" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  parent_id   = aws_api_gateway_resource.analytics.id
  path_part   = "trends"
}

resource "aws_api_gateway_method" "analytics_trends_get" {
  rest_api_id   = aws_api_gateway_rest_api.autopricer_api.id
  resource_id   = aws_api_gateway_resource.analytics_trends.id
  http_method   = "GET"
  authorization = "NONE"
}

resource "aws_api_gateway_integration" "analytics_trends_lambda" {
  rest_api_id = aws_api_gateway_rest_api.autopricer_api.id
  resource_id = aws_api_gateway_resource.analytics_trends.id
  http_method = aws_api_gateway_method.analytics_trends_get.http_method

  integration_http_method = "POST"
  type                    = "AWS_PROXY"
  uri                     = aws_lambda_function.analytics_api.invoke_arn
}

resource "aws_lambda_permission" "analytics_api_gateway" {
  statement_id  = "AllowExecutionFromAPIGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.analytics_api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_api_gateway_rest_api.autopricer_api.execution_arn}/*/*"
}

