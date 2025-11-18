import json
import os
import boto3
import logging
import time
from datetime import datetime
from typing import Dict, Optional
from botocore.exceptions import ClientError, BotoCoreError

# Import webhook validation (optional - only if SLACK_SIGNING_SECRET is set)
try:
    from webhook_validation import validate_slack_signature, extract_slack_signature
    WEBHOOK_VALIDATION_AVAILABLE = True
except ImportError:
    WEBHOOK_VALIDATION_AVAILABLE = False

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize DynamoDB with error handling
AWS_REGION = os.environ.get('AWS_REGION', 'us-east-1')
TABLE_NAME = os.environ.get('FEEDBACK_TABLE_NAME', 'PropertyPricingFeedback')

if not TABLE_NAME:
    logger.error("FEEDBACK_TABLE_NAME environment variable is required")

try:
    dynamodb = boto3.resource('dynamodb', region_name=AWS_REGION)
    table = dynamodb.Table(TABLE_NAME)
    # Test connection by describing table
    try:
        table.meta.client.describe_table(TableName=TABLE_NAME)
        logger.info(f"DynamoDB table '{TABLE_NAME}' initialized successfully")
    except Exception as e:
        logger.error(f"Failed to access DynamoDB table '{TABLE_NAME}': {e}")
        table = None
except Exception as e:
    logger.error(f"Failed to initialize DynamoDB: {e}")
    dynamodb = None
    table = None


def parse_slack_interaction(event: dict) -> Dict:
    """
    Parse Slack button interaction payload with robust error handling.
    
    Slack sends interactive component payloads as URL-encoded form data.
    This function:
    - Extracts the 'payload' field which contains JSON
    - Parses the JSON to get action details
    - Handles various event formats (direct JSON, form-encoded)
    
    Args:
        event: API Gateway event containing Slack interaction payload
        
    Returns:
        Parsed payload dictionary, or empty dict if parsing fails
    """
    if not event or not isinstance(event, dict):
        logger.warning("Invalid event in parse_slack_interaction")
        return {}
    
    # Slack sends form-encoded data
    body = event.get('body', '')
    
    if not body:
        logger.warning("Empty body in Slack interaction")
        return {}
    
    # Parse form data
    payload_data = {}
    try:
        if isinstance(body, str):
            from urllib.parse import unquote_plus
            for pair in body.split('&'):
                if '=' in pair:
                    key, val = pair.split('=', 1)
                    payload_data[unquote_plus(key)] = unquote_plus(val)
        elif isinstance(body, dict):
            payload_data = body
    except Exception as e:
        logger.error(f"Error parsing form data: {e}")
        return {}
    
    # Extract the actual payload JSON
    payload_str = payload_data.get('payload') or payload_data.get('Payload') or '{}'
    
    if not payload_str or payload_str == '{}':
        # Try direct JSON if not form-encoded
        try:
            if isinstance(body, str):
                return json.loads(body)
            elif isinstance(body, dict):
                return body
        except:
            pass
        return {}
    
    try:
        payload = json.loads(payload_str)
        if not isinstance(payload, dict):
            logger.warning("Payload is not a dictionary")
            return {}
        return payload
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Slack payload JSON: {e}")
        return {}
    except Exception as e:
        logger.error(f"Unexpected error parsing payload: {e}")
        return {}


def extract_action_info(payload: dict) -> tuple:
    """
    Extract job_id and action from Slack interaction payload.
    
    Slack interactive components include action data in nested structure:
    - payload.actions[0].value contains the job_id
    - payload.actions[0].action_id contains the action type
    
    Args:
        payload: Parsed Slack payload dictionary
        
    Returns:
        Tuple of (job_id, action) or (None, None) if not found
    """
    actions = payload.get('actions', [])
    if not actions:
        return None, None
    
    action = actions[0]
    value = action.get('value', '')
    action_id = action.get('action_id', '')
    
    # Value format: "approve_{job_id}" or "reject_{job_id}" or "review_{job_id}"
    if '_' in value:
        action_type, job_id = value.split('_', 1)
        return job_id, action_type
    
    return None, None


def get_original_pricing(job_id: str) -> Dict:
    """Retrieve original pricing data for this job."""
    # In production, this would fetch from where pricing was stored
    # For now, return placeholder
    return {
        'suggested_offer': 0.0,
        'adjusted_value': 0.0
    }


def save_feedback(job_id: str, action: str, user: str, final_price: Optional[float] = None, max_retries: int = 3) -> bool:
    """
    Save feedback to DynamoDB with retry logic and exponential backoff.
    
    This function:
    - Validates input parameters
    - Creates DynamoDB item with feedback data
    - Implements retry logic for transient failures
    - Handles DynamoDB-specific errors
    
    Args:
        job_id: Unique job identifier
        action: Action taken ('approve', 'reject', or 'review')
        user: Slack username who took the action
        final_price: Optional final price if action was 'approve'
        max_retries: Maximum number of retry attempts (default: 3)
        
    Returns:
        True if feedback was successfully saved, False otherwise
    """
    if not table:
        logger.error("DynamoDB table not initialized")
        return False
    
    if not job_id or not isinstance(job_id, str) or len(job_id) > 128:
        logger.error(f"Invalid job_id: {job_id}")
        return False
    
    if not action or action not in ['approve', 'reject', 'review']:
        logger.warning(f"Invalid action: {action}")
        action = 'review'  # Default to review for invalid actions
    
    if not user:
        user = 'unknown'
    
    # Validate final_price
    if final_price is not None:
        try:
            final_price = float(final_price)
            if final_price < 0 or final_price > 1000000000:  # Sanity check
                logger.warning(f"Final price out of reasonable range: {final_price}")
                final_price = None
        except (ValueError, TypeError):
            logger.warning(f"Invalid final_price: {final_price}")
            final_price = None
    
    item = {
        'job_id': str(job_id)[:128],
        'timestamp': datetime.utcnow().isoformat(),
        'action': str(action)[:50],
        'user': str(user)[:100],
    }
    
    if final_price is not None:
        item['final_price'] = final_price
    
    # Retry logic
    for attempt in range(max_retries):
        try:
            table.put_item(Item=item)
            logger.info(f"Successfully saved feedback for job {job_id}")
            return True
        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            if error_code == 'ResourceNotFoundException':
                logger.error(f"DynamoDB table not found: {TABLE_NAME}")
                return False
            elif attempt < max_retries - 1:
                logger.warning(f"DynamoDB error (attempt {attempt + 1}/{max_retries}): {error_code}")
                time.sleep(2 ** attempt)
                continue
            else:
                logger.error(f"DynamoDB error after {max_retries} attempts: {error_code}")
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
            logger.error(f"Unexpected error saving feedback: {e}")
            return False
    
    return False


def send_slack_response(response_url: str, message: str):
    """
    Send response message back to Slack using response_url.
    
    Slack provides a response_url in interactive component payloads
    that allows sending follow-up messages without a webhook.
    
    Args:
        response_url: Slack response URL from interaction payload
        message: Message text to send
        
    Note:
        This function does not raise exceptions - errors are logged only
    """
    import requests
    
    payload = {
        'text': message,
        'replace_original': True
    }
    
    try:
        requests.post(response_url, json=payload, timeout=5)
    except Exception as e:
        print(f"Error sending Slack response: {e}")


def lambda_handler(event, context):
    """
    Main Lambda handler for Slack feedback interactions.
    
    This function:
    1. Validates webhook signature (if SLACK_SIGNING_SECRET is configured)
    2. Parses Slack interaction payload
    3. Extracts action (approve/reject/review) and job_id
    4. Saves feedback to DynamoDB
    5. Sends confirmation to Slack
    
    Args:
        event: API Gateway event containing Slack interaction payload
        context: Lambda context object
        
    Returns:
        API Gateway response with status code and body
    """
    try:
        # Validate webhook signature (if enabled)
        if WEBHOOK_VALIDATION_AVAILABLE and os.environ.get('SLACK_SIGNING_SECRET'):
            signature, timestamp = extract_slack_signature(event)
            body_str = event.get('body', '')
            if isinstance(body_str, dict):
                # Convert dict to string for validation
                from urllib.parse import urlencode
                body_str = urlencode(body_str)
            
            if signature and timestamp:
                if not validate_slack_signature(timestamp, body_str, signature):
                    logger.warning("Invalid Slack signature")
                    return {
                        'statusCode': 403,
                        'body': json.dumps({'error': 'Invalid signature'})
                    }
                logger.info("Slack signature validated")
        
        payload = parse_slack_interaction(event)
        
        job_id, action = extract_action_info(payload)
        if not job_id or not action:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Invalid action payload'})
            }
        
        user = payload.get('user', {}).get('name', 'unknown')
        response_url = payload.get('response_url')
        
        # Handle different actions
        if action == 'approve':
            # Could prompt for final price, but for now just log approval
            save_feedback(job_id, 'approve', user)
            message = f"✅ Offer approved by {user}"
            
        elif action == 'reject':
            save_feedback(job_id, 'reject', user)
            message = f"❌ Offer rejected by {user}"
            
        elif action == 'review':
            save_feedback(job_id, 'review', user)
            message = f"🔍 Flagged for manual review by {user}"
            
        else:
            return {
                'statusCode': 400,
                'body': json.dumps({'error': 'Unknown action'})
            }
        
        # Send response back to Slack
        if response_url:
            send_slack_response(response_url, message)
        
        return {
            'statusCode': 200,
            'body': json.dumps({
                'status': 'processed',
                'job_id': job_id,
                'action': action
            })
        }
        
    except Exception as e:
        print(f"Feedback handler error: {str(e)}")
        return {
            'statusCode': 500,
            'body': json.dumps({'error': f'Internal error: {str(e)}'})
        }

