"""
Webhook signature validation for Slack.

This module provides functions to validate Slack webhook signatures
to ensure requests are authentic and haven't been tampered with.
"""
import hmac
import hashlib
import time
import os
from typing import Optional


def validate_slack_signature(
    timestamp: str,
    body: str,
    signature: Optional[str] = None
) -> bool:
    """
    Validate Slack request signature.
    
    Args:
        timestamp: X-Slack-Request-Timestamp header value
        body: Raw request body (string)
        signature: X-Slack-Signature header value (format: v0=<hash>)
        
    Returns:
        True if signature is valid, False otherwise
        
    Reference:
        https://api.slack.com/authentication/verifying-requests-from-slack
    """
    # Get Slack signing secret from environment
    signing_secret = os.environ.get('SLACK_SIGNING_SECRET')
    if not signing_secret:
        # If no signing secret configured, skip validation (not recommended for production)
        return True
    
    if not signature or not timestamp:
        return False
    
    # Check timestamp to prevent replay attacks (5 minutes tolerance)
    try:
        request_time = int(timestamp)
        current_time = int(time.time())
        if abs(current_time - request_time) > 300:  # 5 minutes
            return False
    except (ValueError, TypeError):
        return False
    
    # Extract signature hash (format: v0=<hash>)
    if not signature.startswith('v0='):
        return False
    
    expected_signature = signature[3:]  # Remove 'v0=' prefix
    
    # Create signature base string
    sig_basestring = f'v0:{timestamp}:{body}'
    
    # Compute HMAC-SHA256
    computed_signature = hmac.new(
        signing_secret.encode('utf-8'),
        sig_basestring.encode('utf-8'),
        hashlib.sha256
    ).hexdigest()
    
    # Compare signatures (use constant-time comparison to prevent timing attacks)
    return hmac.compare_digest(computed_signature, expected_signature)


def extract_slack_signature(event: dict) -> tuple[Optional[str], Optional[str]]:
    """
    Extract Slack signature and timestamp from API Gateway event.
    
    Args:
        event: API Gateway event dictionary
        
    Returns:
        Tuple of (signature, timestamp) or (None, None) if not found
    """
    headers = event.get('headers', {}) or {}
    
    # API Gateway may lowercase headers
    signature = (
        headers.get('X-Slack-Signature') or
        headers.get('x-slack-signature') or
        headers.get('X-SLACK-SIGNATURE')
    )
    
    timestamp = (
        headers.get('X-Slack-Request-Timestamp') or
        headers.get('x-slack-request-timestamp') or
        headers.get('X-SLACK-REQUEST-TIMESTAMP')
    )
    
    return signature, timestamp

