# Pricing adjustment rules
# These could be moved to a database for easier tuning

ADJUSTMENT_RULES = {
    'zoning_risk': {
        'keywords': ['floodplain', 'wetland', 'unbuildable', 'conservation', 'restricted'],
        'adjustment': -0.25  # -25%
    },
    'no_road_access': {
        'adjustment': -0.30  # -30%
    },
    'flood_zone': {
        'adjustment': -0.20  # -20%
    },
    'small_lot_premium': {
        'threshold': 0.5,  # acres
        'adjustment': 0.10  # +10%
    },
    'large_parcel_discount': {
        'threshold': 20.0,  # acres
        'adjustment': -0.10  # -10%
    }
}

