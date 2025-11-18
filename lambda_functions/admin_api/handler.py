"""
Admin API for viewing pricing decisions, reviewing feedback, and adjusting pricing rules
"""

import json
import os
import boto3
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from botocore.exceptions import ClientError

logger = logging.getLogger()
logger.setLevel(logging.INFO)

# Initialize DynamoDB
try:
    dynamodb = boto3.resource('dynamodb', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
    FEEDBACK_TABLE = dynamodb.Table(os.environ.get('FEEDBACK_TABLE_NAME', 'PropertyPricingFeedback'))
except Exception as e:
    logger.error(f"Failed to initialize DynamoDB: {e}")
    FEEDBACK_TABLE = None

# Initialize S3 for retrieving archived data
try:
    s3_client = boto3.client('s3', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
    S3_BUCKET = os.environ.get('S3_BUCKET_NAME', 'autopricer-data')
except Exception as e:
    logger.error(f"Failed to initialize S3: {e}")
    s3_client = None
    S3_BUCKET = None


def get_pricing_decisions(limit: int = 50, start_date: Optional[str] = None, 
                         end_date: Optional[str] = None, action: Optional[str] = None) -> List[Dict]:
    """Retrieve pricing decisions from feedback table."""
    if not FEEDBACK_TABLE:
        return []
    
    try:
        # Scan table with filters
        scan_kwargs = {'Limit': limit}
        filter_expression = None
        
        conditions = []
        if start_date:
            conditions.append(f"timestamp >= :start_date")
        if end_date:
            conditions.append(f"timestamp <= :end_date")
        if action:
            conditions.append(f"action = :action")
        
        if conditions:
            filter_expression = " AND ".join(conditions)
            expression_values = {}
            if start_date:
                expression_values[':start_date'] = start_date
            if end_date:
                expression_values[':end_date'] = end_date
            if action:
                expression_values[':action'] = action
            
            scan_kwargs['FilterExpression'] = filter_expression
            scan_kwargs['ExpressionAttributeValues'] = expression_values
        
        response = FEEDBACK_TABLE.scan(**scan_kwargs)
        items = response.get('Items', [])
        
        # Sort by timestamp descending
        items.sort(key=lambda x: x.get('timestamp', ''), reverse=True)
        
        return items
        
    except Exception as e:
        logger.error(f"Error retrieving pricing decisions: {e}")
        return []


def get_feedback_stats(days: int = 30) -> Dict:
    """Get feedback statistics for the last N days."""
    if not FEEDBACK_TABLE:
        return {}
    
    try:
        cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
        
        response = FEEDBACK_TABLE.scan(
            FilterExpression="timestamp >= :cutoff",
            ExpressionAttributeValues={':cutoff': cutoff_date}
        )
        
        items = response.get('Items', [])
        
        stats = {
            'total_decisions': len(items),
            'approved': sum(1 for item in items if item.get('action') == 'approve'),
            'rejected': sum(1 for item in items if item.get('action') == 'reject'),
            'reviewed': sum(1 for item in items if item.get('action') == 'review'),
            'average_final_price': 0.0,
            'decisions_by_date': {}
        }
        
        # Calculate average final price
        prices = [float(item.get('final_price', 0)) for item in items if item.get('final_price')]
        if prices:
            stats['average_final_price'] = sum(prices) / len(prices)
        
        # Group by date
        for item in items:
            timestamp = item.get('timestamp', '')
            if timestamp:
                date = timestamp.split('T')[0]
                stats['decisions_by_date'][date] = stats['decisions_by_date'].get(date, 0) + 1
        
        return stats
        
    except Exception as e:
        logger.error(f"Error calculating feedback stats: {e}")
        return {}


def update_pricing_rules(rules: Dict) -> bool:
    """Update pricing adjustment rules (stored in DynamoDB or Parameter Store)."""
    # For now, store in DynamoDB. In production, use Systems Manager Parameter Store
    if not FEEDBACK_TABLE:
        return False
    
    try:
        # Store rules in a separate table or as a single item
        # This is a simplified version - in production, use a proper rules table
        rules_table_name = os.environ.get('RULES_TABLE_NAME', 'PricingRules')
        try:
            rules_table = dynamodb.Table(rules_table_name)
            rules_table.put_item(
                Item={
                    'rule_id': 'current',
                    'rules': json.dumps(rules),
                    'updated_at': datetime.utcnow().isoformat()
                }
            )
            logger.info("Pricing rules updated")
            return True
        except:
            # If table doesn't exist, log warning
            logger.warning(f"Rules table {rules_table_name} not found")
            return False
            
    except Exception as e:
        logger.error(f"Error updating pricing rules: {e}")
        return False


def get_pricing_rules() -> Dict:
    """Retrieve current pricing rules."""
    rules_table_name = os.environ.get('RULES_TABLE_NAME', 'PricingRules')
    try:
        rules_table = dynamodb.Table(rules_table_name)
        response = rules_table.get_item(Key={'rule_id': 'current'})
        if 'Item' in response:
            return json.loads(response['Item'].get('rules', '{}'))
    except:
        pass
    
    # Return default rules
    return {
        'zoning_risk_adjustment': -0.25,
        'no_road_access_adjustment': -0.30,
        'flood_zone_high_risk_adjustment': -0.25,
        'flood_zone_moderate_adjustment': -0.15,
        'small_lot_premium': 0.10,
        'large_parcel_discount': -0.10,
        'offer_percentage': 0.4
    }


def lambda_handler(event, context):
    """Admin API Lambda handler."""
    try:
        http_method = event.get('httpMethod') or event.get('requestContext', {}).get('http', {}).get('method', 'GET')
        path = event.get('path') or event.get('rawPath', '/')
        query_params = event.get('queryStringParameters') or {}
        
        # Parse path
        if path.startswith('/admin'):
            path = path[6:]  # Remove /admin prefix
        
        # Route requests
        if path == '/decisions' and http_method == 'GET':
            limit = int(query_params.get('limit', 50))
            start_date = query_params.get('start_date')
            end_date = query_params.get('end_date')
            action = query_params.get('action')
            
            decisions = get_pricing_decisions(limit, start_date, end_date, action)
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({
                    'decisions': decisions,
                    'count': len(decisions)
                })
            }
        
        elif path == '/stats' and http_method == 'GET':
            days = int(query_params.get('days', 30))
            stats = get_feedback_stats(days)
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(stats)
            }
        
        elif path == '/rules' and http_method == 'GET':
            rules = get_pricing_rules()
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(rules)
            }
        
        elif path == '/rules' and http_method == 'PUT':
            try:
                body = json.loads(event.get('body', '{}'))
                success = update_pricing_rules(body)
                
                if success:
                    return {
                        'statusCode': 200,
                        'headers': {'Content-Type': 'application/json'},
                        'body': json.dumps({'status': 'updated', 'rules': body})
                    }
                else:
                    return {
                        'statusCode': 500,
                        'headers': {'Content-Type': 'application/json'},
                        'body': json.dumps({'error': 'Failed to update rules'})
                    }
            except json.JSONDecodeError:
                return {
                    'statusCode': 400,
                    'headers': {'Content-Type': 'application/json'},
                    'body': json.dumps({'error': 'Invalid JSON in request body'})
                }
        
        else:
            return {
                'statusCode': 404,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'error': 'Not found'})
            }
            
    except Exception as e:
        logger.error(f"Admin API error: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': str(e)})
        }

