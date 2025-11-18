#!/usr/bin/env python3
"""
Run all local tests for AutoPricer
"""

import sys
import os
import subprocess

def run_test(name, command):
    """Run a test and return success status"""
    print(f"\n{'='*60}")
    print(f"TEST: {name}")
    print('='*60)
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True)
        print(result.stdout)
        if result.stderr:
            print("STDERR:", result.stderr)
        return result.returncode == 0
    except Exception as e:
        print(f"Error running test: {e}")
        return False

def main():
    print("🧪 AutoPricer Local Test Suite")
    print("="*60)
    
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(base_dir)
    
    results = {}
    
    # Test 1: Request Initiator Parsing
    results['Request Initiator'] = run_test(
        "Request Initiator - Input Parsing",
        "source lambda_functions/request_initiator/venv/bin/activate 2>/dev/null || (cd lambda_functions/request_initiator && python3 -m venv venv && source venv/bin/activate && pip install -q -r requirements.txt); source lambda_functions/request_initiator/venv/bin/activate && python3 -c \"import sys; sys.path.insert(0, 'lambda_functions/request_initiator'); from handler import validate_input; tests = [('123-45-678', 'APN'), ('123 Main St, Phoenix, AZ', 'ADDRESS'), ('APN: 123-45-678', 'APN')]; [print(f'✅ {t[0]} → {validate_input(t[0])[0]} (expected {t[1]})') for t in tests if validate_input(t[0])[0] == t[1]] or print('❌ Some tests failed')\""
    )
    
    # Test 2: Pricing Engine Calculation
    results['Pricing Engine'] = run_test(
        "Pricing Engine - Calculation Logic",
        "source lambda_functions/pricing_engine/venv/bin/activate 2>/dev/null || (cd lambda_functions/pricing_engine && python3 -m venv venv && source venv/bin/activate && pip install -q -r requirements.txt); source lambda_functions/pricing_engine/venv/bin/activate && python3 scripts/test_pricing_calc.py"
    )
    
    # Summary
    print(f"\n{'='*60}")
    print("TEST SUMMARY")
    print('='*60)
    
    all_passed = True
    for test_name, passed in results.items():
        status = "✅ PASS" if passed else "❌ FAIL"
        print(f"{status}: {test_name}")
        if not passed:
            all_passed = False
    
    print('='*60)
    if all_passed:
        print("🎉 All tests passed!")
        return 0
    else:
        print("⚠️  Some tests failed")
        return 1

if __name__ == '__main__':
    sys.exit(main())

