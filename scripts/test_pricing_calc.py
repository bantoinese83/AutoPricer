#!/usr/bin/env python3
"""
Test pricing calculation logic without Slack API calls
"""

import sys
import os
import json

# Add to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lambda_functions', 'pricing_engine'))

from handler import calculate_base_market_value, apply_adjustments

# Load sample data
sample_file = os.path.join(os.path.dirname(__file__), '..', 'test_data', 'sample_scraper_output.json')

with open(sample_file) as f:
    scraper_data = json.load(f)

property_data = scraper_data['property_data']
comps = scraper_data['comps']

print("=" * 60)
print("PRICING ENGINE TEST")
print("=" * 60)
print()

print(f"Property: {scraper_data['input_data']}")
print(f"Acreage: {property_data.get('acreage', 'N/A')}")
print(f"Assessed Value: {property_data.get('assessed_value', 'N/A')}")
print(f"Flood Zone: {scraper_data.get('flood_zone', False)}")
print()

print("Comparable Sales:")
for i, comp in enumerate(comps, 1):
    print(f"  Comp {i}: {comp.get('sold_price', 'N/A')} | {comp.get('lot_size_acres', 'N/A')} | {comp.get('sold_date', 'N/A')}")
print()

# Calculate base value
base_value = calculate_base_market_value(property_data, comps)
print(f"Base Market Value: ${base_value:,.2f}")
print()

# Apply adjustments
adjusted_value, adjustments = apply_adjustments(base_value, property_data, comps)
print(f"Adjusted Market Value: ${adjusted_value:,.2f}")

if adjustments:
    print(f"Adjustments Applied: {', '.join(adjustments)}")
else:
    print("No adjustments applied")
print()

# Calculate offer
offer_percentage = 0.4
suggested_offer = adjusted_value * offer_percentage
print(f"Suggested Offer ({offer_percentage*100:.0f}%): ${suggested_offer:,.2f}")
print()

print("=" * 60)
print("✅ Pricing calculation test complete!")
print("=" * 60)

