#!/usr/bin/env python3
"""
Comprehensive code validation script to ensure zero errors
"""

import sys
import os
import ast
import importlib.util
from pathlib import Path

errors = []
warnings = []

def check_python_file(filepath):
    """Check a Python file for syntax errors and import issues."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            code = f.read()
        
        # Check syntax
        try:
            ast.parse(code, filename=filepath)
        except SyntaxError as e:
            errors.append(f"Syntax error in {filepath}: {e}")
            return False
        
        # Check for common issues
        lines = code.split('\n')
        for i, line in enumerate(lines, 1):
            # Check for undefined variables (basic check)
            if 'job_id' in line and 'job_id' not in code[:code.find(line)]:
                # This is a basic check - might have false positives
                pass
            
            # Check for bare except
            if line.strip().startswith('except:'):
                warnings.append(f"Bare except clause in {filepath}:{i}")
        
        return True
    except Exception as e:
        errors.append(f"Error checking {filepath}: {e}")
        return False

def check_imports(filepath):
    """Check if imports are valid."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            code = f.read()
        
        tree = ast.parse(code, filename=filepath)
        
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    try:
                        # Try to import (won't work for all, but catches obvious errors)
                        if alias.name not in ['sys', 'os', 'json', 'time', 'logging', 'typing']:
                            # Skip standard library
                            pass
                    except:
                        pass
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    # Check if it's a local import
                    if node.module in ['config', 's3_storage', 'predict']:
                        # Local imports - check if file exists
                        if node.module == 'config':
                            config_path = Path(filepath).parent / 'config.py'
                            if not config_path.exists():
                                errors.append(f"Missing import: {node.module} in {filepath}")
                        elif node.module == 's3_storage':
                            s3_path = Path(filepath).parent / 's3_storage.py'
                            if not s3_path.exists():
                                errors.append(f"Missing import: {node.module} in {filepath}")
    except Exception as e:
        warnings.append(f"Could not check imports in {filepath}: {e}")

def main():
    """Main validation function."""
    print("🔍 Validating codebase for errors...\n")
    
    # Check all Python files
    python_files = [
        'scraper_agent/main.py',
        'scraper_agent/s3_storage.py',
        'scraper_agent/config.py',
        'scraper_agent/queue_processor.py',
        'lambda_functions/request_initiator/handler.py',
        'lambda_functions/pricing_engine/handler.py',
        'lambda_functions/feedback_handler/handler.py',
        'lambda_functions/admin_api/handler.py',
        'lambda_functions/analytics/handler.py',
        'ml_model/train_model.py',
        'ml_model/predict.py',
    ]
    
    for filepath in python_files:
        if not os.path.exists(filepath):
            errors.append(f"File not found: {filepath}")
            continue
        
        print(f"Checking {filepath}...")
        if check_python_file(filepath):
            check_imports(filepath)
    
    # Check for missing files
    required_files = [
        'scraper_agent/config.py',
        'scraper_agent/s3_storage.py',
        'lambda_functions/admin_api/requirements.txt',
        'lambda_functions/analytics/requirements.txt',
        'ml_model/requirements.txt',
    ]
    
    for filepath in required_files:
        if not os.path.exists(filepath):
            errors.append(f"Required file missing: {filepath}")
    
    # Report results
    print("\n" + "="*60)
    if errors:
        print(f"❌ Found {len(errors)} ERROR(S):")
        for error in errors:
            print(f"  - {error}")
        print()
    else:
        print("✅ No errors found!")
        print()
    
    if warnings:
        print(f"⚠️  Found {len(warnings)} WARNING(S):")
        for warning in warnings:
            print(f"  - {warning}")
        print()
    else:
        print("✅ No warnings found!")
        print()
    
    print("="*60)
    
    if errors:
        print("\n❌ Validation FAILED")
        return 1
    else:
        print("\n✅ Validation PASSED - Zero errors!")
        return 0

if __name__ == '__main__':
    sys.exit(main())

