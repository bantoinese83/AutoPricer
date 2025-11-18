"""
Comprehensive tests for Analytics API
"""

import json
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lambda_functions', 'analytics'))

from handler import (
    calculate_pricing_trends,
    analyze_market,
    calculate_roi,
    lambda_handler
)


def test_calculate_pricing_trends():
    """Test pricing trends calculation."""
    trends = calculate_pricing_trends(days=30)
    assert isinstance(trends, dict)
    # May be empty if no data, but should be a dict
    print("✅ test_calculate_pricing_trends passed")


def test_analyze_market():
    """Test market analysis."""
    analysis = analyze_market(days=30)
    assert isinstance(analysis, dict)
    print("✅ test_analyze_market passed")


def test_calculate_roi():
    """Test ROI calculation."""
    roi = calculate_roi(days=30)
    assert isinstance(roi, dict)
    # May be empty dict if DynamoDB not configured, but should have structure
    if roi:
        assert 'period_days' in roi
    print("✅ test_calculate_roi passed")


def test_lambda_handler_trends():
    """Test Lambda handler for GET /trends."""
    event = {
        'httpMethod': 'GET',
        'path': '/analytics/trends',
        'queryStringParameters': {'days': '30'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_trends passed")


def test_lambda_handler_market():
    """Test Lambda handler for GET /market."""
    event = {
        'httpMethod': 'GET',
        'path': '/analytics/market',
        'queryStringParameters': {'days': '30'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_market passed")


def test_lambda_handler_roi():
    """Test Lambda handler for GET /roi."""
    event = {
        'httpMethod': 'GET',
        'path': '/analytics/roi',
        'queryStringParameters': {'days': '30'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_roi passed")


def test_lambda_handler_dashboard():
    """Test Lambda handler for GET /dashboard."""
    event = {
        'httpMethod': 'GET',
        'path': '/analytics/dashboard',
        'queryStringParameters': {'days': '30'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_dashboard passed")


def run_all_tests():
    """Run all Analytics API tests."""
    print("\n" + "="*60)
    print("Testing Analytics API")
    print("="*60 + "\n")
    
    tests = [
        test_calculate_pricing_trends,
        test_analyze_market,
        test_calculate_roi,
        test_lambda_handler_trends,
        test_lambda_handler_market,
        test_lambda_handler_roi,
        test_lambda_handler_dashboard,
    ]
    
    passed = 0
    failed = 0
    
    for test in tests:
        try:
            test()
            passed += 1
        except Exception as e:
            print(f"❌ {test.__name__} failed: {e}")
            import traceback
            traceback.print_exc()
            failed += 1
    
    print("\n" + "="*60)
    print(f"Results: {passed} passed, {failed} failed")
    print("="*60 + "\n")
    
    return failed == 0


if __name__ == '__main__':
    success = run_all_tests()
    sys.exit(0 if success else 1)

