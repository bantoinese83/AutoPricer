#!/bin/bash
# Setup test environment with required dependencies

echo "Setting up test environment..."

# Install requests for tests that need it
pip3 install --user requests boto3 geopy 2>/dev/null || echo "Note: Some packages may already be installed"

echo "✅ Test environment ready"

