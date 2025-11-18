"""
Tests for S3 storage utilities
"""

import json
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scraper_agent'))

from s3_storage import (
    upload_screenshot,
    archive_raw_data,
    get_s3_urls
)


def test_archive_raw_data_structure():
    """Test that archive_raw_data handles data correctly."""
    data = {
        'job_id': 'test-123',
        'property_data': {'acreage': '2.0 acres'},
        'comps': []
    }
    
    # Will return None if S3 not configured, but should not crash
    result = archive_raw_data(data, 'test-123', 'maricopa')
    assert result is None or isinstance(result, str)
    print("✅ test_archive_raw_data_structure passed")


def test_get_s3_urls():
    """Test getting S3 URLs."""
    urls = get_s3_urls('test-123')
    assert isinstance(urls, dict)
    assert 'screenshot_url' in urls
    assert 'raw_data_url' in urls
    print("✅ test_get_s3_urls passed")


def run_all_tests():
    """Run all S3 storage tests."""
    print("\n" + "="*60)
    print("Testing S3 Storage")
    print("="*60 + "\n")
    
    tests = [
        test_archive_raw_data_structure,
        test_get_s3_urls,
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

