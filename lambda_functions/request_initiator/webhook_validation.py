"""
Webhook signature validation for Twilio.

This module provides functions to validate Twilio webhook signatures
to ensure requests are authentic and haven't been tampered with.
"""
import hmac
import hashlib
import base64
import os
from typing import Optional
from urllib.parse import urlparse, parse_qsl


def validate_twilio_signature(
    url: str,
    params: dict,
    signature: Optional[str] = None
) -> bool:
    """
    Validate Twilio webhook signature.
    
    Args:
        url: The full URL that Twilio requested (including query string)
        params: Dictionary of POST parameters
        signature: The X-Twilio-Signature header value
        
    Returns:
        True if signature is valid, False otherwise
        
    Reference:
        https://www.twilio.com/docs/usage/webhooks/webhooks-security
    """
    # Get Twilio auth token from environment
    auth_token = os.environ.get('TWILIO_AUTH_TOKEN')
    if not auth_token:
        # If no auth token configured, skip validation (not recommended for production)
        return True
    
    if not signature:
        return False
    
    # Create the signature string
    # Sort parameters alphabetically and concatenate key=value pairs
    sorted_params = sorted(params.items())
    param_string = ''.join(f'{k}{v}' for k, v in sorted_params)
    
    # Create the signature base string
    signature_base = url + param_string
    
    # Compute HMAC-SHA1
    computed_signature = hmac.new(
        auth_token.encode('utf-8'),
        signature_base.encode('utf-8'),
        hashlib.sha1
    ).digest()
    
    # Base64 encode
    computed_signature_b64 = base64.b64encode(computed_signature).decode('utf-8')
    
    # Compare signatures (use constant-time comparison to prevent timing attacks)
    return hmac.compare_digest(computed_signature_b64, signature)


def extract_twilio_signature(event: dict) -> Optional[str]:
    """
    Extract Twilio signature from API Gateway event.
    
    Args:
        event: API Gateway event dictionary
        
    Returns:
        Signature string or None if not found
    """
    headers = event.get('headers', {}) or {}
    
    # API Gateway may lowercase headers
    signature = (
        headers.get('X-Twilio-Signature') or
        headers.get('x-twilio-signature') or
        headers.get('X-TWILIO-SIGNATURE')
    )
    
    return signature

