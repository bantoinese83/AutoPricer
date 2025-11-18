#!/usr/bin/env python3
"""
Local test script for scraper agent
Usage: python scripts/test_scraper.py ADDRESS "123 Main St, Phoenix, AZ"
       python scripts/test_scraper.py APN "123-45-678"
"""

import sys
import os
import json

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from scraper_agent.main import main

if __name__ == '__main__':
    if len(sys.argv) < 3:
        print("Usage: python test_scraper.py <ADDRESS|APN> <value>")
        print("Example: python test_scraper.py ADDRESS '123 Main St, Phoenix, AZ'")
        print("Example: python test_scraper.py APN '123-45-678'")
        sys.exit(1)
    
    # Set up environment for local testing
    os.environ.setdefault('SQS_QUEUE_URL', 'http://localhost:4566/000000000000/PropertyDataQueue')
    
    # Override sys.argv to match what main() expects
    sys.argv = ['main.py', sys.argv[1], sys.argv[2]]
    
    try:
        main()
    except KeyboardInterrupt:
        print("\nTest interrupted")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

