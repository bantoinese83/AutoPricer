import json
import sys
import time
import boto3
import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError
from typing import Dict, List, Optional
import os
import traceback
import logging
from functools import wraps

from config import COUNTY_CONFIGS, SCRAPER_CONFIG
from s3_storage import upload_screenshot, archive_raw_data

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def retry_on_failure(max_retries: Optional[int] = None, exceptions: tuple = (Exception,)):
    """Decorator to retry function calls on failure with exponential backoff."""
    if max_retries is None:
        max_retries = SCRAPER_CONFIG['max_retries']

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            last_exception = None
            for attempt in range(max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries:
                        delay = SCRAPER_CONFIG['retry_delay_base'] ** attempt
                        logger.warning(f"{func.__name__} failed (attempt {attempt + 1}/{max_retries + 1}): {e}. Retrying in {delay}s...")
                        time.sleep(delay)
                    else:
                        logger.error(f"{func.__name__} failed after {max_retries + 1} attempts: {e}")
            raise last_exception
        return wrapper
    return decorator


def reverse_geocode_county(coords: Dict, max_retries: Optional[int] = None) -> Optional[str]:
    """Use reverse geocoding to determine county from coordinates."""
    if max_retries is None:
        max_retries = SCRAPER_CONFIG['geocode_max_retries']

    if not coords or not isinstance(coords, dict):
        return None

    try:
        lat = float(coords.get('latitude', 0))
        lng = float(coords.get('longitude', 0))
    except (ValueError, TypeError):
        return None

    # Validate coordinates
    if not (-180 <= lng <= 180 and -90 <= lat <= 90):
        return None

    for attempt in range(max_retries):
        try:
            geolocator = Nominatim(user_agent=SCRAPER_CONFIG['user_agent'])
            location = geolocator.reverse((lat, lng), timeout=SCRAPER_CONFIG['geocode_timeout'], exactly_one=True)
            
            if location and hasattr(location, 'raw'):
                address_components = location.raw.get('address', {})
                # Try multiple field names for county
                county = (address_components.get('county') or 
                          address_components.get('state_district') or
                          address_components.get('region'))
                
                if county:
                    # Normalize county name to match config keys
                    county_lower = str(county).lower()
                    # Map common county name variations to config keys
                    county_mapping = {
                        'maricopa county': 'maricopa',
                        'maricopa': 'maricopa',
                        'los angeles county': 'los_angeles',
                        'los angeles': 'los_angeles',
                        'harris county': 'harris',
                        'harris': 'harris',
                        'orange county': 'orange',
                        'orange': 'orange',
                        'dallas county': 'dallas',
                        'dallas': 'dallas',
                        'san diego county': 'san_diego',
                        'san diego': 'san_diego',
                        'miami-dade county': 'miami_dade',
                        'miami dade county': 'miami_dade',
                        'miami-dade': 'miami_dade',
                        'miami dade': 'miami_dade',
                    }
                    
                    for key, value in county_mapping.items():
                        if key in county_lower:
                            return value
                    
                    # If not in mapping, try to match by state and partial name
                    state = address_components.get('state', '').lower()
                    if 'arizona' in state or 'az' in state:
                        if 'maricopa' in county_lower:
                            return 'maricopa'
                    elif 'california' in state or 'ca' in state:
                        if 'los angeles' in county_lower or 'la' in county_lower:
                            return 'los_angeles'
                        elif 'orange' in county_lower:
                            return 'orange'
                        elif 'san diego' in county_lower:
                            return 'san_diego'
                    elif 'texas' in state or 'tx' in state:
                        if 'harris' in county_lower:
                            return 'harris'
                        elif 'dallas' in county_lower:
                            return 'dallas'
                    elif 'florida' in state or 'fl' in state:
                        if 'miami' in county_lower or 'dade' in county_lower:
                            return 'miami_dade'
                    
                    return None
                    
        except (GeocoderTimedOut, GeocoderServiceError) as e:
            if attempt < max_retries - 1:
                time.sleep(SCRAPER_CONFIG['retry_delay_base'] ** attempt)
                continue
        except Exception as e:
            print(f"Reverse geocoding error: {e}")
            if attempt < max_retries - 1:
                time.sleep(1)
                continue
    
    return None


def determine_county(coords: Optional[Dict], address: Optional[str] = None) -> Optional[str]:
    """Determine county from coordinates using reverse geocoding with fallback."""
    # First try reverse geocoding for accurate county detection
    if coords:
        county = reverse_geocode_county(coords)
        if county:
            return county
        
        # Fallback to coordinate ranges if reverse geocoding fails
        try:
            lat = float(coords.get('latitude', 0))
            lng = float(coords.get('longitude', 0))
            
            if 33.0 <= lat <= 34.5 and -113.0 <= lng <= -111.0:
                return 'maricopa'
            elif 33.5 <= lat <= 34.5 and -118.5 <= lng <= -118.0:
                return 'los_angeles'
            elif 29.5 <= lat <= 30.0 and -96.0 <= lng <= -95.0:
                return 'harris'
        except (ValueError, TypeError):
            pass
    
    # If we have address but no coords, try geocoding first
    if address and not coords:
        coords = geocode_address(address)
        if coords:
            return determine_county(coords)
    
    # Default fallback
    return 'maricopa'


def geocode_address(address: str, max_retries: int = 3) -> Optional[Dict]:
    """Geocode address to get lat/lng with robust error handling."""
    if not address or not isinstance(address, str) or len(address.strip()) < 5:
        print(f"Invalid address for geocoding: {address}")
        return None
    
    address = address.strip()[:200]  # Limit length
    
    for attempt in range(max_retries):
        try:
            geolocator = Nominatim(user_agent="autopricer_scraper/1.0")
            location = geolocator.geocode(address, timeout=10, exactly_one=True)
            
            if location and hasattr(location, 'latitude') and hasattr(location, 'longitude'):
                lat = float(location.latitude)
                lng = float(location.longitude)
                
                # Validate coordinates are reasonable (within US bounds roughly)
                if -180 <= lng <= 180 and -90 <= lat <= 90:
                    return {
                        'latitude': lat,
                        'longitude': lng,
                        'formatted_address': str(location.address) if hasattr(location, 'address') else address
                    }
                else:
                    print(f"Invalid coordinates: {lat}, {lng}")
                    
        except Exception as e:
            if attempt < max_retries - 1:
                print(f"Geocoding error (attempt {attempt + 1}/{max_retries}): {e}")
                time.sleep(SCRAPER_CONFIG['retry_delay_base'] ** attempt)  # Exponential backoff
                continue
            else:
                print(f"Geocoding failed after {max_retries} attempts: {e}")
    
    return None


def init_driver() -> webdriver.Chrome:
    """Initialize headless Chrome driver."""
    chrome_options = Options()
    if SCRAPER_CONFIG['headless_browser']:
        chrome_options.add_argument('--headless')
    chrome_options.add_argument('--no-sandbox')
    chrome_options.add_argument('--disable-dev-shm-usage')
    chrome_options.add_argument('--disable-gpu')
    chrome_options.add_argument('--window-size=1920,1080')
    chrome_options.add_argument(f'user-agent={SCRAPER_CONFIG["user_agent"]}')
    
    # In production, might need to set chromedriver path
    driver = webdriver.Chrome(options=chrome_options)
    driver.implicitly_wait(SCRAPER_CONFIG['selenium_implicit_wait'])
    return driver


def scrape_maricopa_assessor(driver: webdriver.Chrome, search_term: str, search_type: str = 'APN') -> Dict:
    """Scrape Maricopa County Assessor site for property data."""
    data = {}
    
    try:
        # Maricopa uses a unified search endpoint
        driver.get(f'https://mcassessor.maricopa.gov/mcs/?q={search_term}')
        time.sleep(SCRAPER_CONFIG['page_load_delay'])
        
        # Check if parcel was found
        try:
            error_alert = driver.find_element(By.CSS_SELECTOR, "alert, .alert, [role='alert']")
            if 'not found' in error_alert.text.lower():
                print(f"Parcel not found: {search_term}")
                return data
        except:
            pass
        
        # Wait for property details to load
        # Maricopa shows results in various formats - try multiple selectors
        try:
            # Try to find property details section
            WebDriverWait(driver, 10).until(
                EC.any_of(
                    EC.presence_of_element_located((By.CLASS_NAME, "property-details")),
                    EC.presence_of_element_located((By.CSS_SELECTOR, "[data-property-id]")),
                    EC.presence_of_element_located((By.CSS_SELECTOR, "table"))
                )
            )
        except TimeoutException:
            print("Timeout waiting for property details")
            return data
        
        # Extract acreage - try multiple patterns
        acreage_patterns = [
            "//*[contains(text(), 'Acres') or contains(text(), 'Acreage')]/following-sibling::*[1]",
            "//*[contains(text(), 'Acres') or contains(text(), 'Acreage')]/parent::*/following-sibling::*//text()[normalize-space()]",
            "//td[contains(., 'Acres')]/following-sibling::td[1]",
        ]
        for pattern in acreage_patterns:
            try:
                elem = driver.find_element(By.XPATH, pattern)
                acreage_text = elem.text.strip()
                if acreage_text:
                    data['acreage'] = acreage_text
                    break
            except:
                continue
        
        # Extract legal description
        try:
            legal_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Legal Description') or contains(text(), 'Legal Desc')]/following-sibling::*[1] | //td[contains(., 'Legal')]/following-sibling::td[1]")
            data['legal_description'] = legal_elem.text.strip()
        except:
            pass
        
        # Extract assessed value
        try:
            value_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Assessed') or contains(text(), 'Full Cash Value')]/following-sibling::*[1] | //td[contains(., 'Value')]/following-sibling::td[1]")
            data['assessed_value'] = value_elem.text.strip()
        except:
            pass
        
        # Extract owner name
        try:
            owner_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Owner')]/following-sibling::*[1] | //td[contains(., 'Owner')]/following-sibling::td[1]")
            data['owner_name'] = owner_elem.text.strip()
        except:
            pass
        
        # Take screenshot for debugging and upload to S3
        screenshot_path = f'maricopa_results_{int(time.time())}.png'
        try:
            driver.save_screenshot(screenshot_path)
            # Upload to S3 if configured
            screenshot_url = upload_screenshot(screenshot_path, search_term, 'maricopa')
            if screenshot_url:
                data['screenshot_url'] = screenshot_url
            # Clean up local file
            if os.path.exists(screenshot_path):
                os.remove(screenshot_path)
        except Exception as e:
            print(f"Error handling screenshot: {e}")
        
    except Exception as e:
        print(f"Error scraping Maricopa assessor: {e}")
    
    return data


def scrape_la_assessor(driver: webdriver.Chrome, search_term: str, search_type: str = 'APN') -> Dict:
    """Scrape Los Angeles County Assessor site for property data."""
    data = {}
    
    try:
        # LA County Assessor portal
        driver.get('https://portal.assessor.lacounty.gov/')
        time.sleep(2)
        
        # Find search input
        search_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "searchInput"))
        )
        search_input.clear()
        search_input.send_keys(search_term)
        search_input.submit()
        
        time.sleep(SCRAPER_CONFIG['page_load_delay'])
        
        # Extract property data - LA County has different structure
        try:
            acreage_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Acres')]/following-sibling::*[1]")
            data['acreage'] = acreage_elem.text.strip()
        except:
            pass
        
        try:
            value_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Assessed Value')]/following-sibling::*[1]")
            data['assessed_value'] = value_elem.text.strip()
        except:
            pass
        
    except Exception as e:
        print(f"Error scraping LA assessor: {e}")
    
    return data


def scrape_harris_assessor(driver: webdriver.Chrome, search_term: str, search_type: str = 'APN') -> Dict:
    """Scrape Harris County (TX) Assessor site for property data."""
    data = {}
    
    try:
        # Harris County uses HCAD
        driver.get('https://www.hcad.org/')
        time.sleep(2)
        
        # Search functionality
        search_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.ID, "searchInput"))
        )
        search_input.clear()
        search_input.send_keys(search_term)
        search_input.submit()
        
        time.sleep(SCRAPER_CONFIG['page_load_delay'])
        
        # Extract data
        try:
            acreage_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Acres')]/following-sibling::*[1]")
            data['acreage'] = acreage_elem.text.strip()
        except:
            pass
        
        try:
            value_elem = driver.find_element(By.XPATH, "//*[contains(text(), 'Appraised Value')]/following-sibling::*[1]")
            data['assessed_value'] = value_elem.text.strip()
        except:
            pass
        
    except Exception as e:
        print(f"Error scraping Harris assessor: {e}")
    
    return data


def scrape_zillow_comps(driver: webdriver.Chrome, address: str, coords: Optional[Dict] = None) -> List[Dict]:
    """Scrape Zillow for comparable land sales."""
    comps = []
    
    try:
        # Use Zillow's map search for land sales
        # Format: https://www.zillow.com/homes/for_sale/?searchQueryState={...}
        if coords:
            lat = coords.get('latitude')
            lng = coords.get('longitude')
            # Search for land/lot sales near coordinates
            search_url = f"https://www.zillow.com/homes/for_sale/?searchQueryState=%7B%22mapBounds%22%3A%7B%22west%22%3A{lng-0.1}%2C%22east%22%3A{lng+0.1}%2C%22south%22%3A{lat-0.1}%2C%22north%22%3A{lat+0.1}%7D%2C%22isMapVisible%22%3Atrue%2C%22filterState%22%3A%7B%22sort%22%3A%7B%22value%22%3A%22days%22%7D%2C%22ah%22%3A%7B%22value%22%3Atrue%7D%7D%2C%22isListVisible%22%3Atrue%7D"
        else:
            # Fallback to address search
            search_url = f"https://www.zillow.com/homes/{address.replace(' ', '-')}/"
        
        driver.get(search_url)
        time.sleep(4)
        
        # Handle various popups/banners
        try:
            cookie_btn = driver.find_element(By.CSS_SELECTOR, "#truste-consent-button, button[data-testid='cookie-banner-close']")
            cookie_btn.click()
            time.sleep(1)
        except:
            pass
        
        try:
            # Filter for sold properties and land/lots
            # Zillow UI changes frequently, so we use flexible selectors
            filter_btn = driver.find_element(By.CSS_SELECTOR, "button[data-testid='filter-button'], .filter-button")
            filter_btn.click()
            time.sleep(2)
            
            # Select "Sold" status
            sold_checkbox = driver.find_element(By.CSS_SELECTOR, "input[value='sold'], label:contains('Sold')")
            if not sold_checkbox.is_selected():
                sold_checkbox.click()
            time.sleep(1)
            
            # Select "Lot/Land" property type
            land_checkbox = driver.find_element(By.CSS_SELECTOR, "input[value='land'], label:contains('Lot/Land')")
            if not land_checkbox.is_selected():
                land_checkbox.click()
            time.sleep(1)
            
            # Apply filters
            apply_btn = driver.find_element(By.CSS_SELECTOR, "button[data-testid='apply-filters'], button:contains('Apply')")
            apply_btn.click()
            time.sleep(SCRAPER_CONFIG['page_load_delay'])
        except:
            # If filtering fails, continue with whatever results we have
            pass
        
        # Extract comps from results
        try:
            # Zillow uses various selectors - try multiple patterns
            listing_cards = driver.find_elements(By.CSS_SELECTOR, 
                "[data-testid='property-card'], .property-card, .list-card, [data-test='property-card']")
            
            for card in listing_cards[:5]:  # Limit to 5 comps
                comp_data = {}
                
                try:
                    # Extract price
                    price_elem = card.find_element(By.CSS_SELECTOR, 
                        "[data-test='property-card-price'], .list-card-price, .PropertyCardWrapper__StyledPriceLine")
                    price_text = price_elem.text.strip()
                    comp_data['sold_price'] = price_text
                except:
                    continue
                
                try:
                    # Extract lot size
                    lot_elem = card.find_element(By.CSS_SELECTOR, 
                        "[data-test='property-card-lot-size'], .list-card-details li")
                    lot_text = lot_elem.text.strip()
                    # Parse acreage from text like "2.5 acres" or "10,890 sqft"
                    comp_data['lot_size_acres'] = lot_text
                except:
                    pass
                
                try:
                    # Extract sold date
                    date_elem = card.find_element(By.CSS_SELECTOR, 
                        "[data-test='property-card-sold-date'], .list-card-variable-text")
                    comp_data['sold_date'] = date_elem.text.strip()
                except:
                    pass
                
                if comp_data.get('sold_price'):
                    comps.append(comp_data)
                    
        except Exception as e:
            print(f"Error extracting Zillow comps: {e}")
        
    except Exception as e:
        print(f"Error scraping Zillow: {e}")
    
    return comps


def check_flood_zone(coords: Dict, max_retries: int = 2) -> Dict:
    """Check if property is in flood zone using FEMA API with robust error handling."""
    result = {
        'in_flood_zone': False,
        'zone_code': None,
        'risk_level': None
    }
    
    if not coords or not isinstance(coords, dict):
        return result
    
    try:
        lat = float(coords.get('latitude', 0))
        lng = float(coords.get('longitude', 0))
    except (ValueError, TypeError):
        print("Invalid coordinates for flood zone check")
        return result
    
    # Validate coordinates
    if not (-180 <= lng <= 180 and -90 <= lat <= 90):
        print(f"Coordinates out of valid range: {lat}, {lng}")
        return result
    
    # Option 1: Use FEMA Flood Map Service Center API (free, no key required)
    for attempt in range(max_retries):
        try:
            fema_url = "https://hazards.fema.gov/gis/nfhl/rest/services/public/NFHL/MapServer/28/query"
            params = {
                'geometry': f"{lng},{lat}",
                'geometryType': 'esriGeometryPoint',
                'spatialRel': 'esriSpatialRelIntersects',
                'outFields': 'FLD_ZONE,DFIRM_ID,ZONE_SUBTY',
                'f': 'json',
                'returnGeometry': 'false'
            }
            
            response = requests.get(fema_url, params=params, timeout=10)
            
            if response.status_code == 200:
                try:
                    data = response.json()
                    features = data.get('features', [])
                    if features and len(features) > 0:
                        attributes = features[0].get('attributes', {})
                        if attributes:
                            zone_code = str(attributes.get('FLD_ZONE', '')).strip()
                            # Zone codes: A, AE, AO, etc. indicate flood zones
                            # X, X500 are minimal risk
                            if zone_code and zone_code.upper() not in ['X', 'X500', 'D', '', 'NONE']:
                                result['in_flood_zone'] = True
                                result['zone_code'] = zone_code.upper()
                                result['risk_level'] = str(attributes.get('ZONE_SUBTY', '')).strip()
                                break
                except (json.JSONDecodeError, KeyError, IndexError) as e:
                    print(f"Error parsing FEMA response: {e}")
                    if attempt < max_retries - 1:
                        time.sleep(1)
                        continue
            elif response.status_code == 429:  # Rate limited
                if attempt < max_retries - 1:
                    time.sleep(SCRAPER_CONFIG['rate_limit_delay'])
                    continue
            else:
                print(f"FEMA API returned {response.status_code}")
                
        except requests.Timeout:
            print(f"FEMA API timeout (attempt {attempt + 1}/{max_retries})")
            if attempt < max_retries - 1:
                time.sleep(SCRAPER_CONFIG['retry_delay_base'] ** attempt)
                continue
        except requests.ConnectionError:
            print(f"FEMA API connection error (attempt {attempt + 1}/{max_retries})")
            if attempt < max_retries - 1:
                time.sleep(SCRAPER_CONFIG['retry_delay_base'] ** attempt)
                continue
        except Exception as e:
            print(f"FEMA API error: {e}")
            if attempt < max_retries - 1:
                time.sleep(1)
                continue
    
    # Option 2: Fallback to National Flood Data API (requires API key)
    if not result['in_flood_zone']:
        api_key = os.environ.get('FLOOD_API_KEY')
        if api_key:
            try:
                nfd_url = "https://api.nationalflooddata.com/v3/flood/zone"
                headers = {'X-API-KEY': str(api_key)}
                params = {'lat': lat, 'lon': lng}
                response = requests.get(nfd_url, headers=headers, params=params, timeout=10)
                if response.status_code == 200:
                    try:
                        data = response.json()
                        zone = str(data.get('zone', '')).strip().upper()
                        if zone and zone not in ['X', 'D', '']:
                            result['in_flood_zone'] = True
                            result['zone_code'] = zone
                    except (json.JSONDecodeError, KeyError):
                        pass
            except Exception as e:
                print(f"National Flood Data API error: {e}")
    
    return result


def main():
    """Main scraper agent entry point."""
    if len(sys.argv) < 3:
        logger.error('Missing arguments: input_type input_data [job_id]')
        print(json.dumps({'error': 'Missing arguments: input_type input_data [job_id]'}))
        sys.exit(1)

    input_type = sys.argv[1].upper()
    input_data = sys.argv[2].strip()
    job_id = sys.argv[3] if len(sys.argv) > 3 else input_data  # Use input_data as fallback for job_id

    # Validate input
    if input_type not in ['APN', 'ADDRESS']:
        logger.error(f'Invalid input_type: {input_type}. Must be APN or ADDRESS')
        print(json.dumps({'error': f'Invalid input_type: {input_type}. Must be APN or ADDRESS'}))
        sys.exit(1)

    if not input_data:
        logger.error('input_data cannot be empty')
        print(json.dumps({'error': 'input_data cannot be empty'}))
        sys.exit(1)
    
    driver = None
    result = {
        'job_id': job_id,
        'input_type': input_type,
        'input_data': input_data,
        'property_data': {},
        'comps': [],
        'coordinates': None,
        'flood_zone': False,
        'errors': []
    }
    
    try:
        driver = init_driver()
        
        # Geocode if address (or geocode APN location if we have it)
        coords = None
        if input_type == 'ADDRESS':
            coords = geocode_address(input_data)
        elif input_type == 'APN':
            # For APN, we might need to geocode after getting address from assessor
            pass
        
        if coords:
            result['coordinates'] = coords
            flood_data = check_flood_zone(coords)
            result['flood_zone'] = flood_data.get('in_flood_zone', False)
            result['flood_zone_code'] = flood_data.get('zone_code')
        
        # Determine county and scrape assessor site
        county_key = determine_county(coords, input_data if input_type == 'ADDRESS' else None) or 'maricopa'
        county_config = COUNTY_CONFIGS.get(county_key)
        
        if county_config:
            if county_key == 'maricopa':
                assessor_data = scrape_maricopa_assessor(driver, input_data, input_type)
                result['property_data'].update(assessor_data)
            elif county_key == 'los_angeles':
                assessor_data = scrape_la_assessor(driver, input_data, input_type)
                result['property_data'].update(assessor_data)
            elif county_key == 'harris':
                assessor_data = scrape_harris_assessor(driver, input_data, input_type)
                result['property_data'].update(assessor_data)
            # Additional counties can be added here as scrapers are implemented
            else:
                print(f"County {county_key} configured but scraper not yet implemented")
        
        # Scrape Zillow for comps
        search_address = input_data if input_type == 'ADDRESS' else result.get('coordinates', {}).get('formatted_address', '')
        if search_address or coords:
            comps = scrape_zillow_comps(driver, search_address or '', coords)
            result['comps'] = comps
        
        # Archive raw data to S3
        county_name = county_key or 'unknown'
        s3_url = archive_raw_data(result, job_id, county_name)
        if s3_url:
            result['raw_data_s3_url'] = s3_url
        
    except Exception as e:
        result['errors'].append(str(e))
        print(f"Scraper error: {e}")
        traceback.print_exc()
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass
    
    # Output JSON to stdout for container orchestrator
    # Ensure result always has required fields
    if 'job_id' not in result:
        result['job_id'] = job_id if 'job_id' in locals() else 'unknown'
    
    # Always output valid JSON, even on error
    try:
        output = json.dumps(result, indent=2)
        print(output)
        return result
    except (TypeError, ValueError) as e:
        # Fallback if result contains non-serializable data
        error_result = {
            'job_id': result.get('job_id', 'unknown'),
            'success': False,
            'error': f'Failed to serialize result: {str(e)}',
            'errors': result.get('errors', []) + [str(e)]
        }
        print(json.dumps(error_result, indent=2))
        return error_result


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

