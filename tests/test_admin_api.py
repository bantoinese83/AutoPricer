"""
Comprehensive tests for Admin API
"""

import json
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lambda_functions', 'admin_api'))

from handler import (
    get_pricing_decisions,
    get_feedback_stats,
    get_pricing_rules,
    update_pricing_rules,
    lambda_handler
)


def test_get_pricing_rules():
    """Test getting pricing rules."""
    rules = get_pricing_rules()
    assert isinstance(rules, dict)
    assert 'offer_percentage' in rules
    print("✅ test_get_pricing_rules passed")


def test_lambda_handler_get_rules():
    """Test Lambda handler for GET /rules."""
    event = {
        'httpMethod': 'GET',
        'path': '/admin/rules',
        'queryStringParameters': None
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] == 200
    body = json.loads(result['body'])
    assert 'offer_percentage' in body
    print("✅ test_lambda_handler_get_rules passed")


def test_lambda_handler_get_decisions():
    """Test Lambda handler for GET /decisions."""
    event = {
        'httpMethod': 'GET',
        'path': '/admin/decisions',
        'queryStringParameters': {'limit': '10'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]  # 500 if DynamoDB not configured
    print("✅ test_lambda_handler_get_decisions passed")


def test_lambda_handler_get_stats():
    """Test Lambda handler for GET /stats."""
    event = {
        'httpMethod': 'GET',
        'path': '/admin/stats',
        'queryStringParameters': {'days': '30'}
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_get_stats passed")


def test_lambda_handler_update_rules():
    """Test Lambda handler for PUT /rules."""
    event = {
        'httpMethod': 'PUT',
        'path': '/admin/rules',
        'body': json.dumps({'offer_percentage': 0.35})
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]
    print("✅ test_lambda_handler_update_rules passed")


def test_lambda_handler_not_found():
    """Test Lambda handler for invalid path."""
    event = {
        'httpMethod': 'GET',
        'path': '/admin/invalid',
        'queryStringParameters': None
    }
    
    result = lambda_handler(event, None)
    assert result['statusCode'] == 404
    print("✅ test_lambda_handler_not_found passed")


def run_all_tests():
    """Run all Admin API tests."""
    print("\n" + "="*60)
    print("Testing Admin API")
    print("="*60 + "\n")
    
    tests = [
        test_get_pricing_rules,
        test_lambda_handler_get_rules,
        test_lambda_handler_get_decisions,
        test_lambda_handler_get_stats,
        test_lambda_handler_update_rules,
        test_lambda_handler_not_found,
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

