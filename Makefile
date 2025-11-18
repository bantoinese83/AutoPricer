.PHONY: help install test clean build deploy package validate format lint docker-build docker-push terraform-init terraform-plan terraform-apply terraform-destroy terraform-output all

# Variables
AWS_REGION ?= us-east-1
AWS_ACCOUNT_ID := $(shell aws sts get-caller-identity --query Account --output text 2>/dev/null || echo "")
ECR_REPO_NAME := autopricer-scraper
ECR_URI := $(AWS_ACCOUNT_ID).dkr.ecr.$(AWS_REGION).amazonaws.com/$(ECR_REPO_NAME)
TERRAFORM_DIR := terraform
PYTHON := python3
PIP := pip3

# Colors for output
BLUE := \033[0;34m
GREEN := \033[0;32m
YELLOW := \033[0;33m
RED := \033[0;31m
NC := \033[0m # No Color

help: ## Show this help message
	@echo "$(BLUE)AutoPricer - Makefile Commands$(NC)"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'

# Installation
install: ## Install Python dependencies for all components
	@echo "$(BLUE)Installing dependencies...$(NC)"
	@cd lambda_functions/request_initiator && $(PIP) install -r requirements.txt
	@cd lambda_functions/pricing_engine && $(PIP) install -r requirements.txt
	@cd lambda_functions/feedback_handler && $(PIP) install -r requirements.txt
	@cd lambda_functions/admin_api && $(PIP) install -r requirements.txt
	@cd lambda_functions/analytics && $(PIP) install -r requirements.txt
	@cd scraper_agent && $(PIP) install -r requirements.txt
	@cd ml_model && $(PIP) install -r requirements.txt
	@echo "$(GREEN)✓ Dependencies installed$(NC)"

install-test: ## Install test dependencies
	@echo "$(BLUE)Installing test dependencies...$(NC)"
	@cd tests && bash setup_test_env.sh
	@echo "$(GREEN)✓ Test dependencies installed$(NC)"

# Validation & Testing
validate: ## Validate Python code syntax and imports
	@echo "$(BLUE)Validating code...$(NC)"
	@$(PYTHON) validate_code.py
	@echo "$(GREEN)✓ Code validation passed$(NC)"

test: ## Run all tests
	@echo "$(BLUE)Running tests...$(NC)"
	@cd tests && $(PYTHON) run_all_tests.py
	@echo "$(GREEN)✓ Tests completed$(NC)"

test-unit: ## Run unit tests only
	@echo "$(BLUE)Running unit tests...$(NC)"
	@cd tests && $(PYTHON) -m pytest test_*.py -v
	@echo "$(GREEN)✓ Unit tests completed$(NC)"

test-integration: ## Run integration tests (requires SKIP_INTEGRATION_TESTS=false)
	@echo "$(BLUE)Running integration tests...$(NC)"
	@cd tests && $(PYTHON) test_integration.py
	@echo "$(GREEN)✓ Integration tests completed$(NC)"

lint: ## Run linting (if configured)
	@echo "$(YELLOW)Linting not configured. Use 'make validate' for code validation.$(NC)"

format: ## Format code (if configured)
	@echo "$(YELLOW)Code formatting not configured.$(NC)"

# Packaging
package: ## Package all Lambda functions into zip files
	@echo "$(BLUE)Packaging Lambda functions...$(NC)"
	@bash deploy.sh
	@echo "$(GREEN)✓ Lambda functions packaged$(NC)"

package-lambda: package ## Alias for package

# Docker
docker-build: ## Build Docker image for scraper agent
	@echo "$(BLUE)Building Docker image...$(NC)"
	@cd scraper_agent && docker build -t $(ECR_REPO_NAME):latest .
	@echo "$(GREEN)✓ Docker image built$(NC)"

docker-push: docker-build ## Build and push Docker image to ECR
	@if [ -z "$(AWS_ACCOUNT_ID)" ]; then \
		echo "$(RED)Error: AWS credentials not configured$(NC)"; \
		exit 1; \
	fi
	@echo "$(BLUE)Pushing Docker image to ECR...$(NC)"
	@aws ecr get-login-password --region $(AWS_REGION) | docker login --username AWS --password-stdin $(ECR_URI)
	@docker tag $(ECR_REPO_NAME):latest $(ECR_URI):latest
	@docker push $(ECR_URI):latest
	@echo "$(GREEN)✓ Docker image pushed to $(ECR_URI):latest$(NC)"

docker-test: ## Test Docker image locally
	@echo "$(BLUE)Testing Docker image...$(NC)"
	@cd scraper_agent && docker run --rm -it $(ECR_REPO_NAME):latest python --version
	@echo "$(GREEN)✓ Docker image test passed$(NC)"

# Terraform
terraform-init: ## Initialize Terraform
	@echo "$(BLUE)Initializing Terraform...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform init
	@echo "$(GREEN)✓ Terraform initialized$(NC)"

terraform-plan: terraform-init ## Run Terraform plan
	@echo "$(BLUE)Running Terraform plan...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform plan
	@echo "$(GREEN)✓ Terraform plan completed$(NC)"

terraform-apply: terraform-init ## Apply Terraform configuration
	@echo "$(BLUE)Applying Terraform configuration...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform apply
	@echo "$(GREEN)✓ Terraform apply completed$(NC)"

terraform-destroy: ## Destroy Terraform infrastructure
	@echo "$(YELLOW)WARNING: This will destroy all infrastructure!$(NC)"
	@read -p "Are you sure? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		cd $(TERRAFORM_DIR) && terraform destroy; \
		echo "$(GREEN)✓ Infrastructure destroyed$(NC)"; \
	else \
		echo "$(BLUE)Cancelled$(NC)"; \
	fi

terraform-output: ## Show Terraform outputs
	@echo "$(BLUE)Terraform outputs:$(NC)"
	@cd $(TERRAFORM_DIR) && terraform output
	@echo "$(GREEN)✓ Outputs displayed$(NC)"

terraform-fmt: ## Format Terraform files
	@echo "$(BLUE)Formatting Terraform files...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform fmt -recursive
	@echo "$(GREEN)✓ Terraform files formatted$(NC)"

terraform-validate: ## Validate Terraform configuration
	@echo "$(BLUE)Validating Terraform configuration...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform validate
	@echo "$(GREEN)✓ Terraform configuration valid$(NC)"

# Deployment
deploy: package docker-push terraform-apply ## Full deployment: package, push Docker, apply Terraform
	@echo "$(GREEN)✓ Full deployment completed!$(NC)"
	@echo "$(BLUE)Getting deployment outputs...$(NC)"
	@cd $(TERRAFORM_DIR) && terraform output

deploy-lambda: package ## Deploy only Lambda functions (requires manual upload)
	@echo "$(BLUE)Lambda functions packaged. Upload to AWS:$(NC)"
	@echo "  aws lambda update-function-code --function-name autopricer-request-initiator --zip-file fileb://request_initiator.zip"
	@echo "  aws lambda update-function-code --function-name autopricer-pricing-engine --zip-file fileb://pricing_engine.zip"
	@echo "  aws lambda update-function-code --function-name autopricer-feedback-handler --zip-file fileb://feedback_handler.zip"
	@echo "  aws lambda update-function-code --function-name autopricer-admin-api --zip-file fileb://admin_api.zip"
	@echo "  aws lambda update-function-code --function-name autopricer-analytics-api --zip-file fileb://analytics_api.zip"

deploy-docker: docker-push ## Deploy only Docker image to ECR

# Local Development
local-test: ## Run local tests using test_local.sh
	@echo "$(BLUE)Running local tests...$(NC)"
	@bash test_local.sh
	@echo "$(GREEN)✓ Local tests completed$(NC)"

localstack-up: ## Start LocalStack for local AWS emulation
	@echo "$(BLUE)Starting LocalStack...$(NC)"
	@docker-compose up -d localstack
	@echo "$(GREEN)✓ LocalStack started$(NC)"

localstack-down: ## Stop LocalStack
	@echo "$(BLUE)Stopping LocalStack...$(NC)"
	@docker-compose down
	@echo "$(GREEN)✓ LocalStack stopped$(NC)"

# ML Model
ml-train: ## Train ML model
	@echo "$(BLUE)Training ML model...$(NC)"
	@cd ml_model && $(PYTHON) train_model.py
	@echo "$(GREEN)✓ ML model trained$(NC)"

ml-predict: ## Test ML model prediction
	@echo "$(BLUE)Testing ML model...$(NC)"
	@cd ml_model && $(PYTHON) -c "from predict import predict_price; print('ML model loaded successfully')"
	@echo "$(GREEN)✓ ML model test passed$(NC)"

# Cleanup
clean: ## Clean build artifacts and temporary files
	@echo "$(BLUE)Cleaning build artifacts...$(NC)"
	@rm -f *.zip
	@find . -type d -name __pycache__ -exec rm -r {} + 2>/dev/null || true
	@find . -type f -name "*.pyc" -delete
	@find . -type f -name "*.pyo" -delete
	@find . -type d -name "*.egg-info" -exec rm -r {} + 2>/dev/null || true
	@echo "$(GREEN)✓ Cleanup completed$(NC)"

clean-docker: ## Remove Docker images
	@echo "$(BLUE)Cleaning Docker images...$(NC)"
	@docker rmi $(ECR_REPO_NAME):latest 2>/dev/null || true
	@docker rmi $(ECR_URI):latest 2>/dev/null || true
	@echo "$(GREEN)✓ Docker images cleaned$(NC)"

clean-all: clean clean-docker ## Clean everything including Docker images
	@echo "$(GREEN)✓ Full cleanup completed$(NC)"

# Quick checks
check-aws: ## Check AWS credentials and configuration
	@echo "$(BLUE)Checking AWS configuration...$(NC)"
	@aws sts get-caller-identity > /dev/null 2>&1 && echo "$(GREEN)✓ AWS credentials configured$(NC)" || echo "$(RED)✗ AWS credentials not configured$(NC)"
	@echo "AWS Account ID: $(AWS_ACCOUNT_ID)"
	@echo "AWS Region: $(AWS_REGION)"

check-deps: ## Check if required dependencies are installed
	@echo "$(BLUE)Checking dependencies...$(NC)"
	@command -v aws >/dev/null 2>&1 && echo "$(GREEN)✓ AWS CLI installed$(NC)" || echo "$(RED)✗ AWS CLI not installed$(NC)"
	@command -v terraform >/dev/null 2>&1 && echo "$(GREEN)✓ Terraform installed$(NC)" || echo "$(RED)✗ Terraform not installed$(NC)"
	@command -v docker >/dev/null 2>&1 && echo "$(GREEN)✓ Docker installed$(NC)" || echo "$(RED)✗ Docker not installed$(NC)"
	@command -v $(PYTHON) >/dev/null 2>&1 && echo "$(GREEN)✓ Python installed$(NC)" || echo "$(RED)✗ Python not installed$(NC)"

# Development workflow
dev-setup: check-deps install install-test ## Complete development setup
	@echo "$(GREEN)✓ Development environment setup complete!$(NC)"

dev-test: validate test ## Run validation and tests
	@echo "$(GREEN)✓ Development tests passed$(NC)"

# Pre-deployment checks
pre-deploy: validate terraform-validate check-aws ## Run all pre-deployment checks
	@echo "$(GREEN)✓ Pre-deployment checks passed$(NC)"

# All-in-one
all: clean validate test package docker-build ## Run clean, validate, test, and package
	@echo "$(GREEN)✓ All tasks completed$(NC)"

# Quick reference
quick-start: ## Show quick start commands
	@echo "$(BLUE)Quick Start Commands:$(NC)"
	@echo ""
	@echo "  $(GREEN)Setup:$(NC)"
	@echo "    make dev-setup          # Complete development setup"
	@echo "    make check-deps         # Check dependencies"
	@echo ""
	@echo "  $(GREEN)Development:$(NC)"
	@echo "    make validate           # Validate code"
	@echo "    make test               # Run tests"
	@echo "    make dev-test           # Validate + test"
	@echo ""
	@echo "  $(GREEN)Deployment:$(NC)"
	@echo "    make pre-deploy         # Pre-deployment checks"
	@echo "    make deploy             # Full deployment"
	@echo "    make terraform-output   # Show deployment URLs"
	@echo ""
	@echo "  $(GREEN)More:$(NC)"
	@echo "    make help               # Show all commands"

