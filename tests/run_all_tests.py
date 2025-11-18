#!/usr/bin/env python3
"""
Comprehensive test suite runner for all AutoPricer components
"""

import sys
import os
import subprocess
from pathlib import Path

# Test modules
TEST_MODULES = [
    'test_request_initiator',
    'test_pricing_engine',
    'test_scraper_agent',
    'test_admin_api',
    'test_analytics',
    'test_s3_storage',
]


def run_test_module(module_name):
    """Run a single test module."""
    print(f"\n{'='*60}")
    print(f"Running {module_name}")
    print('='*60)
    
    test_file = Path(__file__).parent / f"{module_name}.py"
    
    if not test_file.exists():
        print(f"❌ Test file not found: {test_file}")
        return False
    
    try:
        result = subprocess.run(
            [sys.executable, str(test_file)],
            capture_output=True,
            text=True,
            timeout=60
        )
        
        print(result.stdout)
        if result.stderr:
            print("STDERR:", result.stderr)
        
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        print(f"❌ {module_name} timed out")
        return False
    except Exception as e:
        print(f"❌ Error running {module_name}: {e}")
        return False


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("AutoPricer Comprehensive Test Suite")
    print("="*70)
    
    # Change to tests directory
    os.chdir(Path(__file__).parent)
    
    results = {}
    total_passed = 0
    total_failed = 0
    
    for module in TEST_MODULES:
        success = run_test_module(module)
        results[module] = success
        if success:
            total_passed += 1
        else:
            total_failed += 1
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    for module, success in results.items():
        status = "✅ PASSED" if success else "❌ FAILED"
        print(f"{status:12} {module}")
    
    print("="*70)
    print(f"Total: {len(TEST_MODULES)} modules")
    print(f"Passed: {total_passed}")
    print(f"Failed: {total_failed}")
    print("="*70)
    
    if total_failed == 0:
        print("\n🎉 All tests passed!")
        return 0
    else:
        print(f"\n⚠️  {total_failed} test module(s) failed")
        return 1


if __name__ == '__main__':
    sys.exit(main())

