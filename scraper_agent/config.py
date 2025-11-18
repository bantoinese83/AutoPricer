# County assessor site configurations
# TODO: Move to database or external config file

import os

# Global scraper configuration
SCRAPER_CONFIG = {
    'geocode_timeout': int(os.environ.get('GEOCODE_TIMEOUT', '10')),
    'geocode_max_retries': int(os.environ.get('GEOCODE_MAX_RETRIES', '2')),
    'selenium_implicit_wait': int(os.environ.get('SELENIUM_IMPLICIT_WAIT', '5')),
    'page_load_delay': int(os.environ.get('PAGE_LOAD_DELAY', '3')),
    'element_wait_timeout': int(os.environ.get('ELEMENT_WAIT_TIMEOUT', '10')),
    'retry_delay_base': int(os.environ.get('RETRY_DELAY_BASE', '2')),
    'max_retries': int(os.environ.get('MAX_RETRIES', '3')),
    'user_agent': os.environ.get('USER_AGENT', 'autopricer_scraper/1.0'),
    'headless_browser': os.environ.get('HEADLESS_BROWSER', 'true').lower() == 'true',
    'rate_limit_delay': int(os.environ.get('RATE_LIMIT_DELAY', '60')),
}


def validate_config() -> None:
    """Validate scraper configuration values."""
    if SCRAPER_CONFIG['geocode_timeout'] <= 0:
        raise ValueError(f"GEOCODE_TIMEOUT must be positive, got {SCRAPER_CONFIG['geocode_timeout']}")

    if SCRAPER_CONFIG['geocode_max_retries'] < 0:
        raise ValueError(f"GEOCODE_MAX_RETRIES must be non-negative, got {SCRAPER_CONFIG['geocode_max_retries']}")

    if SCRAPER_CONFIG['selenium_implicit_wait'] <= 0:
        raise ValueError(f"SELENIUM_IMPLICIT_WAIT must be positive, got {SCRAPER_CONFIG['selenium_implicit_wait']}")

    if SCRAPER_CONFIG['page_load_delay'] < 0:
        raise ValueError(f"PAGE_LOAD_DELAY must be non-negative, got {SCRAPER_CONFIG['page_load_delay']}")

    if SCRAPER_CONFIG['element_wait_timeout'] <= 0:
        raise ValueError(f"ELEMENT_WAIT_TIMEOUT must be positive, got {SCRAPER_CONFIG['element_wait_timeout']}")

    if SCRAPER_CONFIG['retry_delay_base'] <= 1:
        raise ValueError(f"RETRY_DELAY_BASE must be > 1 for exponential backoff, got {SCRAPER_CONFIG['retry_delay_base']}")

    if SCRAPER_CONFIG['max_retries'] < 0:
        raise ValueError(f"MAX_RETRIES must be non-negative, got {SCRAPER_CONFIG['max_retries']}")

    if not SCRAPER_CONFIG['user_agent'].strip():
        raise ValueError("USER_AGENT cannot be empty")

    if SCRAPER_CONFIG['rate_limit_delay'] < 0:
        raise ValueError(f"RATE_LIMIT_DELAY must be non-negative, got {SCRAPER_CONFIG['rate_limit_delay']}")


# Validate configuration on import
validate_config()

COUNTY_CONFIGS = {
    'maricopa': {
        'name': 'Maricopa County, AZ',
        'assessor_url': 'https://mcassessor.maricopa.gov/mcs/',
        'search_method': 'unified',  # Uses unified search endpoint
        'state': 'AZ',
        'selectors': {
            'search_input': 'input[type="search"], input[placeholder*="Search"]',
            'search_button': 'button[type="submit"], button:contains("Search")',
            'results_container': '.property-details, [data-property-id], table',
        }
    },
    'los_angeles': {
        'name': 'Los Angeles County, CA',
        'assessor_url': 'https://portal.assessor.lacounty.gov/',
        'search_method': 'unified',
        'state': 'CA',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-details',
        }
    },
    'harris': {
        'name': 'Harris County, TX',
        'assessor_url': 'https://www.hcad.org/',
        'search_method': 'unified',
        'state': 'TX',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-info',
        }
    },
    'orange': {
        'name': 'Orange County, CA',
        'assessor_url': 'https://www.ocgov.com/gov/assessor',
        'search_method': 'unified',
        'state': 'CA',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-details',
        }
    },
    'dallas': {
        'name': 'Dallas County, TX',
        'assessor_url': 'https://www.dallascad.org/',
        'search_method': 'unified',
        'state': 'TX',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-info',
        }
    },
    'san_diego': {
        'name': 'San Diego County, CA',
        'assessor_url': 'https://www.sdassessor.com/',
        'search_method': 'unified',
        'state': 'CA',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-details',
        }
    },
    'miami_dade': {
        'name': 'Miami-Dade County, FL',
        'assessor_url': 'https://www.miamidade.gov/pa/',
        'search_method': 'unified',
        'state': 'FL',
        'selectors': {
            'search_input': '#searchInput',
            'search_button': 'button[type="submit"]',
            'results_container': '.property-details',
        }
    }
    # Add more counties as needed
}

