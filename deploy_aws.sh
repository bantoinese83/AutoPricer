#!/bin/bash
# Complete AWS deployment script for AutoPricer

set -e

echo "🚀 Deploying AutoPricer to AWS..."

# Check prerequisites
command -v aws >/dev/null 2>&1 || { echo "AWS CLI not installed"; exit 1; }
command -v terraform >/dev/null 2>&1 || { echo "Terraform not installed"; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "Docker not installed"; exit 1; }

# Load environment variables
if [ -f .env ]; then
    export $(cat .env | grep -v '^#' | xargs)
fi

AWS_REGION=${AWS_REGION:-us-east-1}
ECR_REPO_NAME="autopricer-scraper"

echo "📦 Step 1: Building and pushing Docker image to ECR..."

# Get AWS account ID
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
ECR_REPO_URI="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${ECR_REPO_NAME}"

# Create ECR repository if it doesn't exist
aws ecr describe-repositories --repository-names ${ECR_REPO_NAME} --region ${AWS_REGION} 2>/dev/null || \
    aws ecr create-repository --repository-name ${ECR_REPO_NAME} --region ${AWS_REGION}

# Login to ECR
aws ecr get-login-password --region ${AWS_REGION} | docker login --username AWS --password-stdin ${ECR_REPO_URI}

# Build and push image
cd scraper_agent
docker build -t ${ECR_REPO_NAME}:latest .
docker tag ${ECR_REPO_NAME}:latest ${ECR_REPO_URI}:latest
docker push ${ECR_REPO_URI}:latest
cd ..

echo "📦 Step 2: Packaging Lambda functions..."

# Package Lambda functions
./deploy.sh

echo "🏗️  Step 3: Deploying infrastructure with Terraform..."

cd terraform

# Initialize Terraform
terraform init

# Create terraform.tfvars if it doesn't exist
if [ ! -f terraform.tfvars ]; then
    echo "Creating terraform.tfvars from example..."
    cp terraform.tfvars.example terraform.tfvars
    echo "⚠️  Please edit terraform.tfvars with your values before continuing"
    echo "Required: slack_webhook_url, ecr_repository_url, ecs_subnet_ids"
    read -p "Press enter after updating terraform.tfvars..."
fi

# Plan and apply
terraform plan -out=tfplan
terraform apply tfplan

# Get outputs
API_URL=$(terraform output -raw api_gateway_url)
echo ""
echo "✅ Deployment complete!"
echo ""
echo "API Gateway URL: ${API_URL}"
echo "Configure this URL in your Twilio webhook settings"
echo ""
echo "Next steps:"
echo "1. Update Twilio webhook to: ${API_URL}"
echo "2. Configure Slack interactive components to point to Feedback Handler Lambda"
echo "3. Test by sending SMS to your Twilio number"

cd ..

