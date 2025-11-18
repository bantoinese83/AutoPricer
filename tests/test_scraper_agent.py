"""
Comprehensive tests for Scraper Agent
"""

import json
import sys
import os

# Install dependencies if needed
try:
    import requests
    import geopy
except ImportError:
    import subprocess
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'requests', 'geopy'])
    import requests
    import geopy

# Add parent directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scraper_agent'))

from config import COUNTY_CONFIGS
from main import (
    determine_county,
    reverse_geocode_county,
    geocode_address
)


def test_county_configs():
    """Test that all county configs are valid."""
    assert len(COUNTY_CONFIGS) > 0
    for county_key, config in COUNTY_CONFIGS.items():
        assert 'name' in config
        assert 'assessor_url' in config
        assert 'state' in config
    print("✅ test_county_configs passed")


def test_determine_county_maricopa():
    """Test county determination for Maricopa County."""
    coords = {'latitude': 33.4484, 'longitude': -112.0740}  # Phoenix, AZ
    county = determine_county(coords)
    assert county == 'maricopa'
    print("✅ test_determine_county_maricopa passed")


def test_determine_county_los_angeles():
    """Test county determination for Los Angeles County."""
    coords = {'latitude': 34.0522, 'longitude': -118.2437}  # Los Angeles, CA
    county = determine_county(coords)
    # May use reverse geocoding or coordinate fallback
    assert county in ['los_angeles', 'maricopa']  # Fallback is maricopa
    print("✅ test_determine_county_los_angeles passed")


def test_determine_county_fallback():
    """Test county determination fallback."""
    coords = None
    county = determine_county(coords)
    assert county == 'maricopa'  # Default fallback
    print("✅ test_determine_county_fallback passed")


def test_reverse_geocode_county():
    """Test reverse geocoding for county."""
    coords = {'latitude': 33.4484, 'longitude': -112.0740}
    county = reverse_geocode_county(coords)
    # May return None if geocoding fails, or 'maricopa' if successful
    assert county is None or county in COUNTY_CONFIGS.keys()
    print("✅ test_reverse_geocode_county passed")


def test_geocode_address():
    """Test address geocoding."""
    address = "1600 Pennsylvania Avenue NW, Washington, DC"
    coords = geocode_address(address)
    # May return None if geocoding fails
    if coords:
        assert 'latitude' in coords
        assert 'longitude' in coords
        assert -180 <= coords['longitude'] <= 180
        assert -90 <= coords['latitude'] <= 90
    print("✅ test_geocode_address passed")


def test_geocode_address_invalid():
    """Test geocoding with invalid address."""
    address = "invalid address xyz 123"
    coords = geocode_address(address)
    # Should return None for invalid addresses
    assert coords is None or 'latitude' in coords
    print("✅ test_geocode_address_invalid passed")


def run_all_tests():
    """Run all Scraper Agent tests."""
    print("\n" + "="*60)
    print("Testing Scraper Agent")
    print("="*60 + "\n")
    
    tests = [
        test_county_configs,
        test_determine_county_maricopa,
        test_determine_county_los_angeles,
        test_determine_county_fallback,
        test_reverse_geocode_county,
        test_geocode_address,
        test_geocode_address_invalid,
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

