import json
import re
import boto3
import uuid
import os
import time
import logging
from typing import Dict, Optional, Tuple
from botocore.exceptions import ClientError, BotoCoreError

# Import webhook validation (optional - only if TWILIO_AUTH_TOKEN is set)
try:
    from webhook_validation import validate_twilio_signature, extract_twilio_signature
    WEBHOOK_VALIDATION_AVAILABLE = True
except ImportError:
    WEBHOOK_VALIDATION_AVAILABLE = False

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize SQS client with error handling
try:
    sqs = boto3.client('sqs', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
except Exception as e:
    logger.error(f"Failed to initialize SQS client: {e}")
    sqs = None

QUEUE_URL = os.environ.get('SQS_QUEUE_URL')
if not QUEUE_URL:
    logger.error("SQS_QUEUE_URL environment variable is required")
    # Don't raise here - let it fail gracefully in send_to_queue

MAX_MESSAGE_LENGTH = 1000  # Twilio SMS max length

# Twilio sends form-encoded data, but API Gateway converts it to JSON
def parse_twilio_payload(event: dict) -> Tuple[Optional[str], Optional[str]]:
    """Extract phone number and message body from Twilio webhook with robust error handling."""
    if not event or not isinstance(event, dict):
        logger.warning("Invalid event: not a dictionary")
        return None, None
    
    try:
        # Handle API Gateway proxy integration format
        if 'body' in event and isinstance(event['body'], str):
            try:
                body = json.loads(event['body'])
            except json.JSONDecodeError:
                # Fallback: might be form-encoded string
                body = {}
                try:
                    # URL decode form data
                    from urllib.parse import unquote_plus
                    for pair in event['body'].split('&'):
                        if '=' in pair:
                            key, val = pair.split('=', 1)
                            body[unquote_plus(key)] = unquote_plus(val)
                except Exception as e:
                    logger.warning(f"Failed to parse form data: {e}")
                    body = {}
        elif 'body' in event and isinstance(event['body'], dict):
            body = event['body']
        else:
            body = event.get('body', {})
        
        # Extract phone number with fallbacks
        from_number = (body.get('From') or 
                      body.get('from') or 
                      event.get('From') or 
                      event.get('from'))
        
        # Extract message body with fallbacks and validation
        message_body = (body.get('Body') or 
                       body.get('body') or 
                       body.get('Message') or
                       event.get('Body') or 
                       event.get('body') or 
                       event.get('Message') or
                       '')
        
        # Validate message length
        if isinstance(message_body, str):
            if len(message_body) > MAX_MESSAGE_LENGTH:
                logger.warning(f"Message too long: {len(message_body)} chars")
                message_body = message_body[:MAX_MESSAGE_LENGTH]
            message_body = message_body.strip()
        else:
            message_body = str(message_body).strip()
        
        return from_number, message_body if message_body else None
        
    except Exception as e:
        logger.error(f"Error parsing Twilio payload: {e}")
        return None, None


def extract_apn(text: str) -> Optional[str]:
    """
    Extract APN (Assessor's Parcel Number) from text using common patterns.
    
    This function identifies APN formats like:
    - XXX-XXX-XXX (e.g., 123-45-678)
    - XXXX-XXX-XX (e.g., 1234-56-789)
    - XXXXXXXXX (e.g., 123456789)
    
    The function includes validation to prevent false positives:
    - Minimum 9 digits required
    - Excludes APNs that appear within address contexts
    - Excludes patterns that resemble dates or phone numbers
    
    Args:
        text: Input text that may contain an APN
        
    Returns:
        Extracted APN string if found and valid, None otherwise
        
    Examples:
        >>> extract_apn("APN: 123-45-678")
        '123-45-678'
        >>> extract_apn("123 Main St")
        None
    """
    if not text or not isinstance(text, str):
        return None
    
    # Normalize text - remove extra whitespace
    text = ' '.join(text.split())
    
    # Common APN formats: XXX-XXX-XXX, XXXX-XXX-XX, XXXXXXXXX, etc.
    patterns = [
        r'\b\d{3,4}[-.]\d{2,3}[-.]\d{2,4}\b',  # 123-45-678 or 1234-56-789
        r'\b\d{3}[-.]\d{3}[-.]\d{3}\b',  # 123-456-789
        r'\b\d{9,12}\b',  # 123456789 or longer (but not part of an address)
    ]
    
    for pattern in patterns:
        try:
            matches = re.finditer(pattern, text)
            for match in matches:
                apn_candidate = match.group().replace('.', '-')
                
                # Validate APN format
                if len(apn_candidate.replace('-', '')) < 9:
                    continue
                
                # Don't match if it looks like part of an address (has street name nearby)
                start, end = match.span()
                context = text[max(0, start-15):min(len(text), end+15)].lower()
                address_indicators = ['st', 'street', 'ave', 'avenue', 'rd', 'road', 'dr', 'drive', 
                                     'ln', 'lane', 'blvd', 'boulevard', 'way', 'circle', 'court']
                if any(word in context for word in address_indicators):
                    continue
                
                # Don't match if it's clearly a date or phone number
                if re.search(r'\d{1,2}[/-]\d{1,2}[/-]\d{2,4}', context):  # Date pattern
                    continue
                if re.search(r'\(\d{3}\)', context):  # Phone number pattern
                    continue
                
                return apn_candidate
        except Exception as e:
            logger.warning(f"Error in APN extraction pattern {pattern}: {e}")
            continue
    
    return None


def extract_address(text: str) -> Optional[str]:
    """
    Extract street address from text with robust cleaning and validation.
    
    This function:
    - Removes common introductory/trailing phrases
    - Identifies address patterns (street number, street name, street type)
    - Optionally extracts city and state
    - Validates that extracted text is not just an APN
    - Ensures minimum address length
    
    Supported address formats:
    - "123 Main St"
    - "123 Main St, Phoenix, AZ"
    - "123 Main Street, Phoenix AZ 85001"
    
    Args:
        text: Input text that may contain an address
        
    Returns:
        Cleaned address string if found and valid, None otherwise
        
    Examples:
        >>> extract_address("Property at 123 Main St, Phoenix")
        '123 Main St, Phoenix'
        >>> extract_address("123-45-678")
        None
    """
    if not text or not isinstance(text, str):
        return None
    
    # Normalize text
    text = ' '.join(text.split())
    
    if len(text) < 5:  # Too short to be a valid address
        return None
    
    try:
        # Remove common intro phrases more aggressively
        clean_text = re.sub(r'^(i want to sell|i want|info on|property at|land at|address:|apn:)\s*', 
                           '', text, flags=re.IGNORECASE)
        # Remove trailing phrases
        clean_text = re.sub(r'\s+(i want to sell|for sale|property).*$', '', clean_text, flags=re.IGNORECASE)
        clean_text = clean_text.strip()
        
        if not clean_text or len(clean_text) < 5:
            return None
        
        # Basic validation: should have at least a number and some text
        # Street addresses typically have numbers followed by street names
        address_pattern = r'\d+\s+[A-Za-z0-9\s]+(?:street|st|avenue|ave|road|rd|drive|dr|lane|ln|way|blvd|boulevard|circle|cir|court|ct|place|pl|parkway|pkwy)'
        
        if re.search(address_pattern, clean_text, re.IGNORECASE):
            # Extract just the address part
            match = re.search(address_pattern, clean_text, re.IGNORECASE)
            if match:
                address_part = match.group().strip()
                # Include city/state if present after the address
                address_end = match.end()
                remaining = clean_text[address_end:].strip()
                # If there's city/state info, include it
                city_state_match = re.search(r'([A-Za-z\s]+),\s*([A-Z]{2})', remaining)
                if city_state_match:
                    return f"{address_part} {city_state_match.group()}".strip()
                return address_part
        
        # Fallback: if it has a number and looks like an address, return it
        # But exclude if it's just an APN
        if re.search(r'\d+', clean_text) and len(clean_text.split()) >= 3:
            # Make sure it's not just an APN
            text_no_spaces = clean_text.replace(' ', '').replace(',', '')
            if not re.match(r'^\d+[-.]?\d+[-.]?\d+$', text_no_spaces):
                # Additional validation: should have at least one letter
                if re.search(r'[A-Za-z]', clean_text):
                    return clean_text
    except Exception as e:
        logger.warning(f"Error extracting address: {e}")
    
    return None


def validate_input(message_body: str) -> Tuple[Optional[str], Optional[str]]:
    """Extract and validate APN or address from message."""
    if not message_body:
        return None, None
    
    # Prioritize APN if found
    apn = extract_apn(message_body)
    if apn:
        return 'APN', apn
    
    # Fallback to address extraction
    address = extract_address(message_body)
    if address:
        return 'ADDRESS', address
    
    return None, None


def send_to_queue(job_payload: dict, max_retries: int = 3) -> bool:
    """Send job to SQS queue with retry logic and comprehensive error handling."""
    if not sqs:
        logger.error("SQS client not initialized")
        return False
    
    if not job_payload or not isinstance(job_payload, dict):
        logger.error("Invalid job payload")
        return False
    
    if not QUEUE_URL:
        logger.error("SQS queue URL not configured")
        return False
    
    # Validate required fields
    required_fields = ['job_id', 'input_type', 'input_data']
    for field in required_fields:
        if field not in job_payload or not job_payload[field]:
            logger.error(f"Missing required field: {field}")
            return False
    
    # Validate job_id format
    if not isinstance(job_payload['job_id'], str) or len(job_payload['job_id']) > 128:
        logger.error("Invalid job_id format")
        return False
    
    # Serialize message body with error handling
    try:
        message_body = json.dumps(job_payload, ensure_ascii=False)
        if len(message_body) > 262144:  # SQS 256KB limit
            logger.error("Message body too large for SQS")
            return False
    except (TypeError, ValueError) as e:
        logger.error(f"Failed to serialize job payload: {e}")
        return False
    
    # Retry logic
    for attempt in range(max_retries):
        try:
            response = sqs.send_message(
                QueueUrl=QUEUE_URL,
                MessageBody=message_body,
                MessageAttributes={
                    'job_id': {
                        'StringValue': str(job_payload['job_id'])[:256],
                        'DataType': 'String'
                    },
                    'input_type': {
                        'StringValue': str(job_payload['input_type'])[:256],
                        'DataType': 'String'
                    }
                }
            )
            
            # Validate response
            if 'MessageId' in response:
                logger.info(f"Successfully queued job {job_payload['job_id']}")
                return True
            else:
                logger.warning(f"Unexpected SQS response: {response}")
                
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            if error_code in ['AWS.SimpleQueueService.NonExistentQueue', 'InvalidParameterValue']:
                logger.error(f"SQS queue error (non-retryable): {error_code}")
                return False
            elif attempt < max_retries - 1:
                logger.warning(f"SQS send failed (attempt {attempt + 1}/{max_retries}): {e}")
                time.sleep(2 ** attempt)  # Exponential backoff
                continue
            else:
                logger.error(f"SQS send failed after {max_retries} attempts: {e}")
                return False
        except BotoCoreError as e:
            if attempt < max_retries - 1:
                logger.warning(f"BotoCore error (attempt {attempt + 1}/{max_retries}): {e}")
                time.sleep(2 ** attempt)
                continue
            else:
                logger.error(f"BotoCore error after {max_retries} attempts: {e}")
                return False
        except Exception as e:
            logger.error(f"Unexpected error sending to queue: {e}")
            return False
    
    return False


def lambda_handler(event, context):
    """
    Main Lambda handler for Twilio webhook with comprehensive error handling.
    
    This function:
    1. Validates webhook signature (if TWILIO_AUTH_TOKEN is configured)
    2. Parses SMS payload from Twilio
    3. Extracts APN or address
    4. Queues job to SQS
    
    Args:
        event: API Gateway event containing Twilio webhook payload
        context: Lambda context object
        
    Returns:
        API Gateway response with status code and body
    """
    # Validate context
    request_id = None
    if context:
        try:
            request_id = context.aws_request_id
        except:
            request_id = str(uuid.uuid4())
    else:
        request_id = str(uuid.uuid4())
    
    logger.info(f"Processing request: {request_id}")
    
    try:
        # Validate event
        if not event:
            logger.error("Empty event received")
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Empty event'})
            }
        
        # Validate webhook signature (if enabled)
        if WEBHOOK_VALIDATION_AVAILABLE and os.environ.get('TWILIO_AUTH_TOKEN'):
            signature = extract_twilio_signature(event)
            if signature:
                # Get request URL
                request_url = event.get('requestContext', {}).get('path', '')
                if not request_url:
                    # Construct from API Gateway context
                    domain = event.get('requestContext', {}).get('domainName', '')
                    path = event.get('requestContext', {}).get('path', '')
                    request_url = f"https://{domain}{path}"
                
                # Parse body to get parameters
                body_str = event.get('body', '')
                if isinstance(body_str, str):
                    from urllib.parse import parse_qsl
                    params = dict(parse_qsl(body_str))
                else:
                    params = body_str if isinstance(body_str, dict) else {}
                
                if not validate_twilio_signature(request_url, params, signature):
                    logger.warning(f"Invalid Twilio signature for request {request_id}")
                    return {
                        'statusCode': 403,
                        'body': json.dumps({'error': 'Invalid signature'})
                    }
                logger.info(f"Twilio signature validated for request {request_id}")
        
        # Parse Twilio payload
        from_number, message_body = parse_twilio_payload(event)
        
        if not message_body:
            logger.warning("No message body found in event")
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'No message body found',
                    'request_id': request_id
                })
            }
        
        # Validate input
        input_type, input_data = validate_input(message_body)
        
        if not input_type or not input_data:
            logger.warning(f"Could not extract valid input from message: {message_body[:50]}")
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'status': 'validation_failed',
                    'message': 'Could not extract address or APN from message. Please send either a property address or APN.',
                    'request_id': request_id
                })
            }
        
        # Validate input_data length
        if len(input_data) > 500:
            logger.warning(f"Input data too long: {len(input_data)} chars")
            return {
                'statusCode': 400,
                'body': json.dumps({
                    'error': 'Input data too long',
                    'request_id': request_id
                })
            }
        
        # Create job payload
        try:
            job_id = str(uuid.uuid4())
            job_payload = {
                'job_id': job_id,
                'input_type': input_type,
                'input_data': input_data[:500],  # Truncate if needed
                'source_sms_number': from_number or 'unknown',
                'timestamp': request_id,
                'request_id': request_id
            }
        except Exception as e:
            logger.error(f"Failed to create job payload: {e}")
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Failed to create job',
                    'request_id': request_id
                })
            }
        
        # Send to queue
        success = send_to_queue(job_payload)
        
        if not success:
            logger.error(f"Failed to queue job {job_id}")
            return {
                'statusCode': 500,
                'body': json.dumps({
                    'error': 'Failed to queue job. Please try again later.',
                    'request_id': request_id
                })
            }
        
        logger.info(f"Successfully queued job {job_id}")
        return {
            'statusCode': 200,
            'body': json.dumps({
                'status': 'queued',
                'job_id': job_id,
                'message': 'Your request has been received and is being processed.'
            })
        }
        
    except json.JSONDecodeError as e:
        logger.error(f"JSON decode error: {e}")
        return {
            'statusCode': 400,
            'body': json.dumps({
                'error': 'Invalid JSON in request',
                'request_id': request_id
            })
        }
    except KeyError as e:
        logger.error(f"Missing key in event: {e}")
        return {
            'statusCode': 400,
            'body': json.dumps({
                'error': f'Missing required field: {str(e)}',
                'request_id': request_id
            })
        }
    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': json.dumps({
                'error': 'Internal server error',
                'request_id': request_id
            })
        }

