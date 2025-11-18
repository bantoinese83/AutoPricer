"""
Advanced Analytics API: Pricing trends, market analysis, ROI calculations
"""

import json
import os
import boto3
import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from collections import defaultdict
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


def calculate_pricing_trends(days: int = 30) -> Dict:
    """Calculate pricing trends over time."""
    if not FEEDBACK_TABLE:
        return {}
    
    try:
        cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
        
        response = FEEDBACK_TABLE.scan(
            FilterExpression="timestamp >= :cutoff AND attribute_exists(final_price)",
            ExpressionAttributeValues={':cutoff': cutoff_date}
        )
        
        items = response.get('Items', [])
        
        # Group by date
        daily_prices = defaultdict(list)
        for item in items:
            timestamp = item.get('timestamp', '')
            if timestamp:
                date = timestamp.split('T')[0]
                price = item.get('final_price')
                if price:
                    daily_prices[date].append(float(price))
        
        # Calculate trends
        trends = []
        for date in sorted(daily_prices.keys()):
            prices = daily_prices[date]
            trends.append({
                'date': date,
                'average_price': sum(prices) / len(prices),
                'min_price': min(prices),
                'max_price': max(prices),
                'count': len(prices)
            })
        
        # Calculate overall trend
        if len(trends) >= 2:
            first_avg = trends[0]['average_price']
            last_avg = trends[-1]['average_price']
            trend_direction = 'up' if last_avg > first_avg else 'down'
            trend_percentage = ((last_avg - first_avg) / first_avg) * 100
        else:
            trend_direction = 'stable'
            trend_percentage = 0.0
        
        return {
            'period_days': days,
            'total_decisions': len(items),
            'daily_trends': trends,
            'overall_trend': {
                'direction': trend_direction,
                'percentage_change': round(trend_percentage, 2)
            }
        }
        
    except Exception as e:
        logger.error(f"Error calculating pricing trends: {e}")
        return {}


def analyze_market(days: int = 30) -> Dict:
    """Perform market analysis."""
    if not FEEDBACK_TABLE:
        return {}
    
    try:
        cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
        
        response = FEEDBACK_TABLE.scan(
            FilterExpression="timestamp >= :cutoff",
            ExpressionAttributeValues={':cutoff': cutoff_date}
        )
        
        items = response.get('Items', [])
        
        # Analyze by action type
        approved = [item for item in items if item.get('action') == 'approve']
        rejected = [item for item in items if item.get('action') == 'reject']
        reviewed = [item for item in items if item.get('action') == 'review']
        
        # Calculate approval rate
        total = len(items)
        approval_rate = (len(approved) / total * 100) if total > 0 else 0
        
        # Price analysis
        approved_prices = [float(item.get('final_price', 0)) for item in approved if item.get('final_price')]
        rejected_prices = [float(item.get('final_price', 0)) for item in rejected if item.get('final_price')]
        
        analysis = {
            'period_days': days,
            'total_deals': total,
            'approval_rate': round(approval_rate, 2),
            'approved_count': len(approved),
            'rejected_count': len(rejected),
            'reviewed_count': len(reviewed),
            'price_analysis': {}
        }
        
        if approved_prices:
            analysis['price_analysis']['approved'] = {
                'average': sum(approved_prices) / len(approved_prices),
                'min': min(approved_prices),
                'max': max(approved_prices),
                'median': sorted(approved_prices)[len(approved_prices) // 2]
            }
        
        if rejected_prices:
            analysis['price_analysis']['rejected'] = {
                'average': sum(rejected_prices) / len(rejected_prices),
                'min': min(rejected_prices),
                'max': max(rejected_prices),
                'median': sorted(rejected_prices)[len(rejected_prices) // 2]
            }
        
        return analysis
        
    except Exception as e:
        logger.error(f"Error analyzing market: {e}")
        return {}


def calculate_roi(days: int = 30) -> Dict:
    """Calculate ROI metrics."""
    if not FEEDBACK_TABLE:
        return {}
    
    try:
        cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
        
        response = FEEDBACK_TABLE.scan(
            FilterExpression="timestamp >= :cutoff AND action = :action",
            ExpressionAttributeValues={
                ':cutoff': cutoff_date,
                ':action': 'approve'
            }
        )
        
        approved_items = response.get('Items', [])
        
        if not approved_items:
            return {
                'period_days': days,
                'total_invested': 0,
                'estimated_roi': 0,
                'deals_approved': 0
            }
        
        # Calculate total invested (sum of approved prices)
        total_invested = sum(float(item.get('final_price', 0)) for item in approved_items if item.get('final_price'))
        
        # Estimate ROI (simplified - in production, use actual sale data)
        # Assume average 30% profit margin on land flips
        estimated_profit_margin = 0.30
        estimated_profit = total_invested * estimated_profit_margin
        estimated_roi_percentage = (estimated_profit / total_invested * 100) if total_invested > 0 else 0
        
        # Calculate per-deal metrics
        deals_with_prices = [item for item in approved_items if item.get('final_price')]
        avg_deal_size = total_invested / len(deals_with_prices) if deals_with_prices else 0
        avg_profit_per_deal = estimated_profit / len(deals_with_prices) if deals_with_prices else 0
        
        return {
            'period_days': days,
            'total_invested': round(total_invested, 2),
            'estimated_profit': round(estimated_profit, 2),
            'estimated_roi_percentage': round(estimated_roi_percentage, 2),
            'deals_approved': len(approved_items),
            'average_deal_size': round(avg_deal_size, 2),
            'average_profit_per_deal': round(avg_profit_per_deal, 2),
            'profit_margin_assumption': estimated_profit_margin
        }
        
    except Exception as e:
        logger.error(f"Error calculating ROI: {e}")
        return {}


def lambda_handler(event, context):
    """Analytics API Lambda handler."""
    try:
        http_method = event.get('httpMethod') or event.get('requestContext', {}).get('http', {}).get('method', 'GET')
        path = event.get('path') or event.get('rawPath', '/')
        query_params = event.get('queryStringParameters') or {}
        
        # Parse path
        if path.startswith('/analytics'):
            path = path[10:]  # Remove /analytics prefix
        
        days = int(query_params.get('days', 30))
        
        # Route requests
        if path == '/trends' and http_method == 'GET':
            trends = calculate_pricing_trends(days)
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(trends)
            }
        
        elif path == '/market' and http_method == 'GET':
            analysis = analyze_market(days)
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(analysis)
            }
        
        elif path == '/roi' and http_method == 'GET':
            roi = calculate_roi(days)
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(roi)
            }
        
        elif path == '/dashboard' and http_method == 'GET':
            # Combined dashboard data
            dashboard = {
                'trends': calculate_pricing_trends(days),
                'market': analyze_market(days),
                'roi': calculate_roi(days),
                'generated_at': datetime.utcnow().isoformat()
            }
            
            return {
                'statusCode': 200,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps(dashboard)
            }
        
        else:
            return {
                'statusCode': 404,
                'headers': {'Content-Type': 'application/json'},
                'body': json.dumps({'error': 'Not found'})
            }
            
    except Exception as e:
        logger.error(f"Analytics API error: {e}", exc_info=True)
        return {
            'statusCode': 500,
            'headers': {'Content-Type': 'application/json'},
            'body': json.dumps({'error': str(e)})
        }

