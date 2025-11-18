#!/bin/bash
# Quick deployment script for Lambda functions

set -e

echo "Deploying AutoPricer Lambda functions..."

# Request Initiator
echo "Packaging Request Initiator..."
cd lambda_functions/request_initiator
pip install -r requirements.txt -t .
zip -r ../../request_initiator.zip . -x "*.pyc" "__pycache__/*" "*.zip"
cd ../..

# Pricing Engine
echo "Packaging Pricing Engine..."
cd lambda_functions/pricing_engine
pip install -r requirements.txt -t .
zip -r ../../pricing_engine.zip . -x "*.pyc" "__pycache__/*" "*.zip"
cd ../..

# Feedback Handler
echo "Packaging Feedback Handler..."
cd lambda_functions/feedback_handler
pip install -r requirements.txt -t .
zip -r ../../feedback_handler.zip . -x "*.pyc" "__pycache__/*" "*.zip"
cd ../..

# Admin API
echo "Packaging Admin API..."
cd lambda_functions/admin_api
pip install -r requirements.txt -t .
zip -r ../../admin_api.zip . -x "*.pyc" "__pycache__/*" "*.zip"
cd ../..

# Analytics API
echo "Packaging Analytics API..."
cd lambda_functions/analytics
pip install -r requirements.txt -t .
zip -r ../../analytics_api.zip . -x "*.pyc" "__pycache__/*" "*.zip"
cd ../..

echo "Packaging complete. Upload zip files to Lambda via AWS Console or CLI:"
echo "  aws lambda update-function-code --function-name request-initiator --zip-file fileb://request_initiator.zip"
echo "  aws lambda update-function-code --function-name pricing-engine --zip-file fileb://pricing_engine.zip"
echo "  aws lambda update-function-code --function-name feedback-handler --zip-file fileb://feedback_handler.zip"
echo "  aws lambda update-function-code --function-name admin-api --zip-file fileb://admin_api.zip"
echo "  aws lambda update-function-code --function-name analytics-api --zip-file fileb://analytics_api.zip"

