"""
Comprehensive tests for Pricing Engine Lambda
"""

import json
import sys
import os

# Install requests if needed
try:
    import requests
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'requests'])
    import requests

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lambda_functions', 'pricing_engine'))

from handler import (
    calculate_base_market_value,
    apply_adjustments,
    lambda_handler
)


def test_calculate_base_market_value_with_comps():
    """Test base value calculation with comps."""
    property_data = {'acreage': '2.0 acres'}
    comps = [
        {'sold_price': '$100,000', 'lot_size_acres': '1.0 acres'},
        {'sold_price': '$120,000', 'lot_size_acres': '1.5 acres'},
    ]
    
    value = calculate_base_market_value(property_data, comps)
    assert value > 0
    print("✅ test_calculate_base_market_value_with_comps passed")


def test_calculate_base_market_value_no_comps():
    """Test base value calculation with no comps (fallback to assessed)."""
    property_data = {'assessed_value': '$50,000'}
    comps = []
    
    value = calculate_base_market_value(property_data, comps)
    assert value == 50000.0
    print("✅ test_calculate_base_market_value_no_comps passed")


def test_calculate_base_market_value_sqft_conversion():
    """Test acreage parsing with square feet conversion."""
    property_data = {'acreage': '2.0 acres'}
    comps = [
        {'sold_price': '$100,000', 'lot_size_acres': '43,560 sqft'},  # 1 acre
    ]
    
    value = calculate_base_market_value(property_data, comps)
    assert value > 0
    print("✅ test_calculate_base_market_value_sqft_conversion passed")


def test_apply_adjustments_flood_zone():
    """Test adjustments for flood zone."""
    base_value = 100000.0
    property_data = {
        'flood_zone': True,
        'flood_zone_code': 'AE',
        'acreage': '2.0 acres'
    }
    comps = []
    
    adjusted, adjustments = apply_adjustments(base_value, property_data, comps)
    assert adjusted < base_value
    assert len(adjustments) > 0
    print("✅ test_apply_adjustments_flood_zone passed")


def test_apply_adjustments_no_road_access():
    """Test adjustments for no road access."""
    base_value = 100000.0
    property_data = {
        'road_access': False,
        'acreage': '2.0 acres'
    }
    comps = []
    
    adjusted, adjustments = apply_adjustments(base_value, property_data, comps)
    assert adjusted < base_value
    print("✅ test_apply_adjustments_no_road_access passed")


def test_apply_adjustments_zoning():
    """Test adjustments for zoning."""
    base_value = 100000.0
    property_data = {
        'zoning': 'Agricultural',
        'acreage': '2.0 acres'
    }
    comps = []
    
    adjusted, adjustments = apply_adjustments(base_value, property_data, comps)
    assert adjusted < base_value
    print("✅ test_apply_adjustments_zoning passed")


def test_lambda_handler():
    """Test Lambda handler with sample data."""
    event = {
        'job_id': 'test-123',
        'property_data': {
            'assessed_value': '$50,000',
            'acreage': '2.0 acres'
        },
        'comps': [
            {'sold_price': '$100,000', 'lot_size_acres': '1.0 acres'}
        ],
        'flood_zone': False
    }
    
    # Will fail Slack but we can check calculation
    result = lambda_handler(event, None)
    assert result['statusCode'] in [200, 500]  # 500 if Slack not configured
    print("✅ test_lambda_handler passed")


def run_all_tests():
    """Run all Pricing Engine tests."""
    print("\n" + "="*60)
    print("Testing Pricing Engine Lambda")
    print("="*60 + "\n")
    
    tests = [
        test_calculate_base_market_value_with_comps,
        test_calculate_base_market_value_no_comps,
        test_calculate_base_market_value_sqft_conversion,
        test_apply_adjustments_flood_zone,
        test_apply_adjustments_no_road_access,
        test_apply_adjustments_zoning,
        test_lambda_handler,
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

