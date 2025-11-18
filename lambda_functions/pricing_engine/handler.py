import json
import os
import requests
import time
import logging
from typing import Dict, List, Optional
from requests.exceptions import RequestException, Timeout, ConnectionError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Configuration with validation
SLACK_WEBHOOK_URL = os.environ.get('SLACK_WEBHOOK_URL')
if not SLACK_WEBHOOK_URL:
    logger.error("SLACK_WEBHOOK_URL environment variable is required")
    raise ValueError("SLACK_WEBHOOK_URL environment variable must be set")

# Validate and set OFFER_PERCENTAGE
try:
    OFFER_PERCENTAGE = float(os.environ.get('OFFER_PERCENTAGE', '0.4'))
    if not 0 < OFFER_PERCENTAGE <= 1:
        logger.warning(f"Invalid OFFER_PERCENTAGE {OFFER_PERCENTAGE}, must be between 0 and 1, using default 0.4")
        OFFER_PERCENTAGE = 0.4
except (ValueError, TypeError) as e:
    logger.warning(f"Invalid OFFER_PERCENTAGE format: {e}, using default 0.4")
    OFFER_PERCENTAGE = 0.4

# Validate and set other configuration
try:
    SLACK_TIMEOUT = int(os.environ.get('SLACK_TIMEOUT', '10'))
    if SLACK_TIMEOUT <= 0:
        logger.warning(f"Invalid SLACK_TIMEOUT {SLACK_TIMEOUT}, using default 10")
        SLACK_TIMEOUT = 10
except (ValueError, TypeError) as e:
    logger.warning(f"Invalid SLACK_TIMEOUT format: {e}, using default 10")
    SLACK_TIMEOUT = 10

try:
    MAX_RETRIES = int(os.environ.get('MAX_RETRIES', '3'))
    if MAX_RETRIES < 0:
        logger.warning(f"Invalid MAX_RETRIES {MAX_RETRIES}, using default 3")
        MAX_RETRIES = 3
except (ValueError, TypeError) as e:
    logger.warning(f"Invalid MAX_RETRIES format: {e}, using default 3")
    MAX_RETRIES = 3


def calculate_base_market_value(property_data: Dict, comps: List[Dict]) -> float:
    """
    Calculate base market value from comparable sales data.
    
    This function:
    - Parses sold prices and lot sizes from comps
    - Converts lot sizes to acres (handles both acres and sqft)
    - Calculates price per acre for each comp
    - Removes outliers (values > 2 standard deviations from mean)
    - Averages remaining comp values
    - Falls back to assessed value if no valid comps
    
    Args:
        property_data: Dictionary containing property information:
            - assessed_value: Property assessed value (fallback)
            - acreage: Property acreage (optional)
        comps: List of comparable sale dictionaries, each containing:
            - sold_price: Sale price (various formats supported)
            - lot_size_acres: Lot size in acres or sqft
            
    Returns:
        Base market value as float (in dollars)
        
    Raises:
        ValueError: If unable to calculate value and no fallback available
    """
    if not property_data or not isinstance(property_data, dict):
        logger.warning("Invalid property_data")
        return 0.0
    
    if not comps or not isinstance(comps, list):
        comps = []
    
    # Fallback: use assessed value if no comps
    if not comps:
        assessed = property_data.get('assessed_value', '0')
        if not assessed:
            logger.warning("No comps and no assessed value")
            return 0.0
        
        try:
            # Remove currency symbols, commas, and other characters
            assessed_str = str(assessed)
            assessed_clean = assessed_str.replace('$', '').replace(',', '').replace(' ', '').strip()
            # Remove any remaining non-numeric characters except decimal point
            assessed_clean = ''.join(c for c in assessed_clean if c.isdigit() or c == '.')
            if assessed_clean:
                value = float(assessed_clean)
                if value > 0:
                    logger.info(f"Using assessed value: ${value:,.2f}")
                    return value
        except (ValueError, TypeError) as e:
            logger.warning(f"Failed to parse assessed value '{assessed}': {e}")
    
    # Calculate average price per acre from comps
    total_price_per_acre = 0.0
    valid_comps = 0
    comp_values = []
    
    for i, comp in enumerate(comps):
        if not comp or not isinstance(comp, dict):
            continue
            
        try:
            # Parse price with multiple format handling
            price_raw = comp.get('sold_price') or comp.get('price') or comp.get('sale_price') or '0'
            price_str = str(price_raw).replace('$', '').replace(',', '').replace(' ', '').strip()
            # Remove any remaining non-numeric characters except decimal point
            price_str = ''.join(c for c in price_str if c.isdigit() or c == '.')
            if not price_str or price_str == '.':
                continue
            price = float(price_str)
            
            if price <= 0:
                continue
            
            # Parse acreage - handle formats like "2.0 acres", "2.5", "10,890 sqft", etc.
            acreage_raw = comp.get('lot_size_acres') or comp.get('acreage') or comp.get('size') or '0'
            acreage_str = str(acreage_raw).lower()
            
            # Handle square feet conversion
            if 'sqft' in acreage_str or 'sq ft' in acreage_str or 'square feet' in acreage_str:
                try:
                    sqft_str = ''.join(c for c in acreage_str.replace('sqft', '').replace('sq ft', '').replace('square feet', '').replace(',', '').strip() if c.isdigit() or c == '.')
                    if sqft_str:
                        sqft = float(sqft_str)
                        acreage = sqft / 43560  # Convert to acres
                    else:
                        continue
                except:
                    continue
            else:
                acreage_clean = acreage_str.replace('acres', '').replace('acre', '').replace(',', '').strip()
                acreage_clean = ''.join(c for c in acreage_clean if c.isdigit() or c == '.')
                if not acreage_clean or acreage_clean == '.':
                    continue
                acreage = float(acreage_clean)
            
            if acreage <= 0:
                continue
            
            # Calculate price per acre
            price_per_acre = price / acreage
            if price_per_acre > 0 and price_per_acre < 10000000:  # Sanity check: < $10M per acre
                total_price_per_acre += price_per_acre
                valid_comps += 1
                comp_values.append(price_per_acre)
                
        except (ValueError, TypeError, ZeroDivisionError) as e:
            logger.debug(f"Error processing comp {i}: {e}")
            continue
        except Exception as e:
            logger.warning(f"Unexpected error processing comp {i}: {e}")
            continue
    
    if valid_comps == 0:
        logger.warning("No valid comps found")
        # Fallback to assessed value
        return calculate_base_market_value(property_data, [])
    
    # Calculate average, with outlier removal
    if len(comp_values) > 2:
        # Remove outliers (values more than 2 standard deviations from mean)
        import statistics
        try:
            mean = statistics.mean(comp_values)
            stdev = statistics.stdev(comp_values) if len(comp_values) > 1 else 0
            if stdev > 0:
                filtered_values = [v for v in comp_values if abs(v - mean) <= 2 * stdev]
                if filtered_values:
                    avg_price_per_acre = statistics.mean(filtered_values)
                else:
                    avg_price_per_acre = mean
            else:
                avg_price_per_acre = mean
        except:
            avg_price_per_acre = total_price_per_acre / valid_comps
    else:
        avg_price_per_acre = total_price_per_acre / valid_comps
    
    # Get subject property acreage
    subject_acreage = 0.0
    acreage_str = property_data.get('acreage', '0')
    try:
        acreage_str_lower = str(acreage_str).lower()
        # Handle square feet
        if 'sqft' in acreage_str_lower or 'sq ft' in acreage_str_lower:
            sqft_str = ''.join(c for c in acreage_str_lower.replace('sqft', '').replace('sq ft', '').replace(',', '').strip() if c.isdigit() or c == '.')
            if sqft_str:
                subject_acreage = float(sqft_str) / 43560
        else:
            acreage_clean = acreage_str_lower.replace('acres', '').replace('acre', '').replace(',', '').strip()
            acreage_clean = ''.join(c for c in acreage_clean if c.isdigit() or c == '.')
            if acreage_clean:
                subject_acreage = float(acreage_clean)
    except (ValueError, TypeError) as e:
        logger.warning(f"Failed to parse subject acreage '{acreage_str}': {e}")
    
    if subject_acreage <= 0:
        logger.warning("Subject acreage is 0 or invalid, falling back to assessed value")
        return calculate_base_market_value(property_data, [])
    
    base_value = avg_price_per_acre * subject_acreage
    
    # Sanity check: base value should be reasonable
    if base_value <= 0:
        logger.warning(f"Calculated base value is {base_value}, falling back to assessed value")
        return calculate_base_market_value(property_data, [])
    
    if base_value > 100000000:  # > $100M seems unreasonable
        logger.warning(f"Calculated base value seems too high: ${base_value:,.2f}")
        # Still return it, but log warning
    
    logger.info(f"Calculated base market value: ${base_value:,.2f} from {valid_comps} comps")
    return base_value


def apply_adjustments(base_value: float, property_data: Dict, comps: List[Dict]) -> tuple:
    """
    Apply adjustment rules to base market value based on property characteristics.
    
    Adjustments are applied for:
    - Zoning: Residential vs commercial/agricultural
    - Flood zone: Severity-based adjustments (high-risk zones get larger discounts)
    - Road access: Properties without road access get discount
    - Size: Very small or very large parcels get adjustments
    
    Args:
        base_value: Base market value from comps (in dollars)
        property_data: Dictionary containing:
            - zoning: Property zoning code/description
            - flood_zone_code: FEMA flood zone code (e.g., 'AE', 'X')
            - road_access: Boolean or string indicating road access
            - acreage: Property size in acres
        comps: List of comparable sales (used for context)
        
    Returns:
        Tuple of (adjusted_value, list_of_adjustment_descriptions):
        - adjusted_value: Final adjusted value (in dollars)
        - list_of_adjustment_descriptions: Human-readable list of adjustments applied
    """
    if not isinstance(base_value, (int, float)) or base_value <= 0:
        logger.warning(f"Invalid base_value: {base_value}")
        return 0.0, []
    
    if not property_data or not isinstance(property_data, dict):
        logger.warning("Invalid property_data in apply_adjustments")
        return base_value, []
    
    adjusted_value = float(base_value)
    adjustments_applied = []
    
    try:
        # Zoning check
        legal_desc = str(property_data.get('legal_description', '')).lower()
        zoning = str(property_data.get('zoning', '')).lower()
        
        unfavorable_keywords = ['floodplain', 'wetland', 'unbuildable', 'conservation', 'restricted', 
                               'preservation', 'environmental', 'hazard']
        if any(keyword in legal_desc or keyword in zoning for keyword in unfavorable_keywords):
            adjusted_value *= 0.75  # -25%
            adjustments_applied.append('Zoning Risk')
            logger.info("Applied zoning risk adjustment")
    except Exception as e:
        logger.warning(f"Error in zoning check: {e}")
    
    try:
        # Road access check
        road_access = property_data.get('road_access')
        if road_access is False or (isinstance(road_access, str) and road_access.lower() in ['no', 'false', 'none']):
            adjusted_value *= 0.70  # -30%
            adjustments_applied.append('No Road Access')
            logger.info("Applied no road access adjustment")
    except Exception as e:
        logger.warning(f"Error in road access check: {e}")
    
    try:
        # Size-based adjustment
        acreage_str = property_data.get('acreage', '0')
        if acreage_str:
            acreage_clean = str(acreage_str).lower().replace('acres', '').replace('acre', '').replace(',', '').strip()
            acreage_clean = ''.join(c for c in acreage_clean if c.isdigit() or c == '.')
            if acreage_clean:
                acreage = float(acreage_clean)
                if 0 < acreage < 0.5:
                    adjusted_value *= 1.10  # +10% premium for small buildable lots
                    adjustments_applied.append('Small Lot Premium')
                    logger.info(f"Applied small lot premium for {acreage} acres")
                elif acreage > 20:
                    adjusted_value *= 0.90  # -10% for very large parcels
                    adjustments_applied.append('Large Parcel Discount')
                    logger.info(f"Applied large parcel discount for {acreage} acres")
    except (ValueError, TypeError) as e:
        logger.debug(f"Could not parse acreage for size adjustment: {e}")
    except Exception as e:
        logger.warning(f"Error in size-based adjustment: {e}")
    
    try:
        # Flood zone check
        flood_zone = property_data.get('flood_zone', False)
        flood_zone_code = str(property_data.get('flood_zone_code', '')).upper()
        
        if flood_zone or flood_zone_code:
            # Different adjustments based on flood zone severity
            high_risk_zones = ['A', 'AE', 'AO', 'AH', 'A99', 'V', 'VE']
            if flood_zone_code in high_risk_zones:
                adjusted_value *= 0.75  # -25% for high-risk zones
                adjustments_applied.append(f'Flood Zone ({flood_zone_code})')
                logger.info(f"Applied high-risk flood zone adjustment: {flood_zone_code}")
            elif flood_zone_code:
                adjusted_value *= 0.85  # -15% for moderate-risk zones
                adjustments_applied.append(f'Flood Zone ({flood_zone_code})')
                logger.info(f"Applied moderate-risk flood zone adjustment: {flood_zone_code}")
            else:
                adjusted_value *= 0.85  # -15% default for flood zone
                adjustments_applied.append('Flood Zone')
                logger.info("Applied default flood zone adjustment")
    except Exception as e:
        logger.warning(f"Error in flood zone check: {e}")
    
    # Ensure adjusted value is positive
    if adjusted_value <= 0:
        logger.error(f"Adjusted value is {adjusted_value}, using base value")
        return base_value, adjustments_applied
    
    logger.info(f"Base value: ${base_value:,.2f}, Adjusted value: ${adjusted_value:,.2f}")
    return adjusted_value, adjustments_applied


def format_comps_text(comps: List[Dict]) -> str:
    """Format comps list as readable text."""
    if not comps:
        return "No comparable sales found"
    
    comp_lines = []
    for i, comp in enumerate(comps[:5], 1):  # Limit to 5 comps
        price = comp.get('sold_price', 'N/A')
        size = comp.get('lot_size_acres', 'N/A')
        date = comp.get('sold_date', 'N/A')
        comp_lines.append(f"Comp {i}: {price} | {size} Acres | Sold {date}")
    
    return "\n".join(comp_lines)


def build_slack_blocks(job_id: str, property_data: Dict, suggested_offer: float, 
                      adjusted_value: float, adjustments: List[str], comps: List[Dict]) -> Dict:
    """
    Build Slack Block Kit message with property details and interactive buttons.
    
    Creates a rich, formatted Slack message containing:
    - Property address and APN
    - Property details (acreage, zoning, flood zone)
    - Comparable sales summary
    - Pricing breakdown (base value, adjustments, suggested offer)
    - Interactive buttons (Approve/Reject/Review)
    
    Args:
        job_id: Unique job identifier
        property_data: Dictionary containing property information
        suggested_offer: Calculated offer price (in dollars)
        adjusted_value: Market value after adjustments (in dollars)
        adjustments: List of adjustment descriptions
        comps: List of comparable sales dictionaries
        
    Returns:
        Dictionary containing Slack Block Kit blocks structure
    """
    address = property_data.get('input_data', 'Unknown Address')
    acreage = property_data.get('acreage', 'N/A')
    county = property_data.get('county', 'Unknown')
    
    adjustments_text = ", ".join(adjustments) if adjustments else "None"
    
    blocks = [
        {
            "type": "header",
            "text": {
                "type": "plain_text",
                "text": f"🏠 Property Pricing: {address}"
            }
        },
        {
            "type": "section",
            "fields": [
                {
                    "type": "mrkdwn",
                    "text": f"*Suggested Offer:*\n${suggested_offer:,.0f}"
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Adjusted Market Value:*\n${adjusted_value:,.0f}"
                },
                {
                    "type": "mrkdwn",
                    "text": f"*Acreage:*\n{acreage}"
                },
                {
                    "type": "mrkdwn",
                    "text": f"*County:*\n{county}"
                }
            ]
        },
        {
            "type": "divider"
        },
        {
            "type": "context",
            "elements": [
                {
                    "type": "mrkdwn",
                    "text": f"⚠️ Pricing adjustments: {adjustments_text}"
                }
            ]
        },
        {
            "type": "section",
            "text": {
                "type": "mrkdwn",
                "text": f"*Comparable Sales:*\n```{format_comps_text(comps)}```"
            }
        },
        {
            "type": "divider"
        },
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "✅ Approve Offer"
                    },
                    "style": "primary",
                    "value": f"approve_{job_id}",
                    "action_id": "approve_offer"
                },
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "❌ Reject"
                    },
                    "style": "danger",
                    "value": f"reject_{job_id}",
                    "action_id": "reject_offer"
                },
                {
                    "type": "button",
                    "text": {
                        "type": "plain_text",
                        "text": "🔍 Manual Review"
                    },
                    "value": f"review_{job_id}",
                    "action_id": "manual_review"
                }
            ]
        }
    ]
    
    return {"blocks": blocks}


def lambda_handler(event, context):
    """
    Main Lambda handler for pricing engine.
    
    This function:
    1. Receives scraped property data from scraper agent
    2. Calculates base market value from comparable sales
    3. Applies adjustment rules (zoning, flood, access, size)
    4. Optionally uses ML model for pricing prediction
    5. Calculates suggested offer (default: 40% of adjusted value)
    6. Formats and posts interactive message to Slack
    
    Args:
        event: Event dictionary containing:
            - property_data: Scraped property information
            - comps: List of comparable sales
            - job_id: Unique job identifier
        context: Lambda context object
        
    Returns:
        Dictionary with statusCode and body indicating success/failure
    """
    request_id = None
    if context:
        try:
            request_id = context.aws_request_id
        except:
            request_id = 'unknown'
    else:
        request_id = 'unknown'
    
    logger.info(f"Processing pricing request: {request_id}")
    
    try:
        # Validate event
        if not event:
            logger.error("Empty event received")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Empty event', 'request_id': request_id})
            }
        
        # Parse scraper output from event with multiple format handling
        scraper_data = None
        try:
            if isinstance(event.get('body'), str):
                scraper_data = json.loads(event['body'])
            elif isinstance(event.get('body'), dict):
                scraper_data = event['body']
            elif isinstance(event, dict) and 'property_data' in event:
                scraper_data = event
            else:
                scraper_data = event.get('body') or event
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse event body as JSON: {e}")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid JSON in event body', 'request_id': request_id})
            }
        
        if not scraper_data or not isinstance(scraper_data, dict):
            logger.error("Invalid scraper_data format")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid scraper data format', 'request_id': request_id})
            }
        
        # Extract and validate property data
        property_data = scraper_data.get('property_data', {})
        if not isinstance(property_data, dict):
            logger.warning("property_data is not a dict, using empty dict")
            property_data = {}
        
        # Safely set required fields
        property_data['input_data'] = str(scraper_data.get('input_data', 'Unknown Address'))[:200]
        property_data['county'] = str(scraper_data.get('county', 'Unknown'))[:100]
        property_data['flood_zone'] = bool(scraper_data.get('flood_zone', False))
        property_data['flood_zone_code'] = str(scraper_data.get('flood_zone_code', ''))[:10]
        
        # Extract comps with validation
        comps = scraper_data.get('comps', [])
        if not isinstance(comps, list):
            logger.warning("comps is not a list, using empty list")
            comps = []
        
        # Extract job_id with fallback
        job_id = str(scraper_data.get('job_id', request_id))[:128]
        
        logger.info(f"Processing job {job_id} for property: {property_data.get('input_data')}")
        
        # Calculate pricing
        base_value = calculate_base_market_value(property_data, comps)
        
        if base_value == 0:
            logger.warning(f"Unable to calculate base market value for job {job_id}")
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Unable to calculate base market value. Missing comps or assessed value.',
                    'job_id': job_id,
                    'request_id': request_id
                })
            }
        
        # Apply adjustments
        try:
            adjusted_value, adjustments = apply_adjustments(base_value, property_data, comps)
        except Exception as e:
            logger.error(f"Error applying adjustments: {e}")
            adjusted_value = base_value
            adjustments = []
        
        # Calculate suggested offer (with optional ML enhancement)
        try:
            # Try ML model prediction if available
            ml_offer = None
            pricing_method = 'rule_based'
            
            try:
                # Import ML prediction (may not be available in Lambda package)
                import sys
                import os
                # Add ml_model to path if it exists
                ml_model_path = os.path.join(os.path.dirname(__file__), '..', '..', 'ml_model')
                if os.path.exists(ml_model_path):
                    sys.path.insert(0, ml_model_path)
                
                from predict import predict_price, should_use_ml_model
                
                if should_use_ml_model():
                    ml_offer = predict_price(property_data, comps, adjusted_value)
                    if ml_offer and ml_offer > 0:
                        logger.info(f"ML model prediction: ${ml_offer:,.2f}")
                        pricing_method = 'ml_model'
            except ImportError:
                # ML model not available, use rule-based
                logger.debug("ML model not available, using rule-based pricing")
            except Exception as e:
                logger.warning(f"ML prediction failed, using rule-based: {e}")
            
            # Use ML offer if available, otherwise use rule-based
            if ml_offer and ml_offer > 0:
                suggested_offer = ml_offer
            else:
                suggested_offer = adjusted_value * OFFER_PERCENTAGE
            
            result['pricing_method'] = pricing_method
            
            if suggested_offer <= 0:
                logger.error(f"Invalid suggested offer: {suggested_offer}")
                suggested_offer = base_value * OFFER_PERCENTAGE
        except Exception as e:
            logger.error(f"Error calculating suggested offer: {e}")
            suggested_offer = base_value * OFFER_PERCENTAGE
            result['pricing_method'] = 'rule_based_fallback'
        
        # Validate Slack webhook URL
        if not SLACK_WEBHOOK_URL:
            logger.error("Slack webhook URL not configured")
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Slack webhook URL not configured',
                    'job_id': job_id,
                    'request_id': request_id
                })
            }
        
        # Build Slack message with error handling
        try:
            slack_payload = build_slack_blocks(
                job_id, property_data, suggested_offer, 
                adjusted_value, adjustments, comps
            )
            
            # Validate Slack payload
            if not slack_payload or 'blocks' not in slack_payload:
                logger.error("Failed to build Slack payload")
                return {
                    'statusCode': 500,
                    'body': json.dumps({
                        'error': 'Failed to build Slack message',
                        'job_id': job_id,
                        'request_id': request_id
                    })
                }
        except Exception as e:
            logger.error(f"Error building Slack blocks: {e}")
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Failed to format Slack message',
                    'job_id': job_id,
                    'request_id': request_id
                })
            }
        
        # Post to Slack with retry logic
        success = False
        last_error = None
        
        for attempt in range(MAX_RETRIES):
            try:
                response = requests.post(
                    SLACK_WEBHOOK_URL,
                    json=slack_payload,
                    headers={'Content-Type': 'application/json'},
                    timeout=SLACK_TIMEOUT
                )
                
                if response.status_code == 200:
                    success = True
                    logger.info(f"Successfully posted to Slack for job {job_id}")
                    break
                elif response.status_code == 429:  # Rate limited
                    retry_after = int(response.headers.get('Retry-After', 60))
                    if attempt < MAX_RETRIES - 1:
                        logger.warning(f"Slack rate limited, retrying after {retry_after}s")
                        time.sleep(retry_after)
                        continue
                else:
                    last_error = f"Slack API returned {response.status_code}: {response.text[:200]}"
                    logger.warning(last_error)
                    if attempt < MAX_RETRIES - 1:
                        time.sleep(2 ** attempt)  # Exponential backoff
                        continue
                        
            except Timeout:
                last_error = "Slack API timeout"
                logger.warning(f"{last_error} (attempt {attempt + 1}/{MAX_RETRIES})")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
            except ConnectionError:
                last_error = "Slack API connection error"
                logger.warning(f"{last_error} (attempt {attempt + 1}/{MAX_RETRIES})")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
            except RequestException as e:
                last_error = f"Slack API request error: {str(e)}"
                logger.warning(f"{last_error} (attempt {attempt + 1}/{MAX_RETRIES})")
                if attempt < MAX_RETRIES - 1:
                    time.sleep(2 ** attempt)
                    continue
            except Exception as e:
                last_error = f"Unexpected error posting to Slack: {str(e)}"
                logger.error(last_error)
                break
        
        if not success:
            logger.error(f"Failed to post to Slack after {MAX_RETRIES} attempts: {last_error}")
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Failed to post to Slack',
                    'job_id': job_id,
                    'details': last_error
                })
            }
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'status': 'posted_to_slack',
                'job_id': job_id,
                'suggested_offer': suggested_offer
            })
        }
        
    except Exception as e:
        print(f"Pricing engine error: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': f'Internal error: {str(e)}'})
        }

