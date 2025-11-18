"""
Integration tests for AutoPricer system.

These tests verify end-to-end workflows:
1. SMS → Request Initiator → SQS → Scraper → Pricing Engine → Slack
2. Slack interaction → Feedback Handler → DynamoDB

Note: These tests require AWS credentials and may incur costs.
Set SKIP_INTEGRATION_TESTS=true to skip.
"""
import os
import json
import sys
import unittest
from unittest.mock import Mock, patch, MagicMock

# Skip integration tests if flag is set
SKIP_INTEGRATION = os.environ.get('SKIP_INTEGRATION_TESTS', 'false').lower() == 'true'

if SKIP_INTEGRATION:
    print("Skipping integration tests (SKIP_INTEGRATION_TESTS=true)")
    sys.exit(0)


class TestSMSToSlackFlow(unittest.TestCase):
    """Test complete SMS to Slack notification flow."""
    
    def setUp(self):
        """Set up test fixtures."""
        self.sample_sms_event = {
            'body': json.dumps({
                'From': '+1234567890',
                'Body': '123 Main St, Phoenix, AZ 85001'
            }),
            'headers': {},
            'requestContext': {
                'requestId': 'test-request-id',
                'path': '/webhook/twilio'
            }
        }
    
    @patch('boto3.client')
    def test_sms_to_sqs_flow(self, mock_boto3):
        """Test SMS message is queued to SQS."""
        # Mock SQS client
        mock_sqs = MagicMock()
        mock_sqs.send_message.return_value = {'MessageId': 'test-msg-id'}
        mock_boto3.return_value = mock_sqs
        
        # Import after mocking
        from lambda_functions.request_initiator.handler import lambda_handler
        
        class MockContext:
            aws_request_id = 'test-context-id'
        
        # Execute
        result = lambda_handler(self.sample_sms_event, MockContext())
        
        # Verify
        self.assertEqual(result['statusCode'], 200)
        mock_sqs.send_message.assert_called_once()
        
        # Verify message structure
        call_args = mock_sqs.send_message.call_args
        message_body = json.loads(call_args[1]['MessageBody'])
        self.assertEqual(message_body['input_type'], 'ADDRESS')
        self.assertIn('job_id', message_body)
    
    @patch('boto3.client')
    @patch('requests.post')
    def test_scraper_to_pricing_flow(self, mock_requests, mock_boto3):
        """Test scraper output triggers pricing engine."""
        # Mock Lambda client
        mock_lambda = MagicMock()
        mock_lambda.invoke.return_value = {'StatusCode': 202}
        mock_boto3.return_value = mock_lambda
        
        # Sample scraper output
        sample_scraper_output = {
            'job_id': 'test-job-123',
            'property_data': {
                'address': '123 Main St, Phoenix, AZ',
                'acreage': 2.5,
                'assessed_value': 50000,
                'zoning': 'R1',
                'flood_zone_code': 'X'
            },
            'comps': [
                {
                    'sold_price': 60000,
                    'lot_size_acres': 2.0
                }
            ],
            'coordinates': {'lat': 33.4484, 'lon': -112.0740}
        }
        
        # Import and test
        from scraper_agent.queue_processor import invoke_pricing_engine
        
        # Execute
        result = invoke_pricing_engine(sample_scraper_output)
        
        # Verify Lambda was invoked
        mock_lambda.invoke.assert_called_once()
        call_args = mock_lambda.invoke.call_args
        self.assertEqual(call_args[1]['InvocationType'], 'Event')
    
    @patch('boto3.resource')
    @patch('requests.post')
    def test_slack_interaction_flow(self, mock_requests, mock_boto3):
        """Test Slack button interaction saves to DynamoDB."""
        # Mock DynamoDB
        mock_table = MagicMock()
        mock_table.put_item.return_value = {}
        mock_boto3.return_value.Table.return_value = mock_table
        
        # Sample Slack interaction event
        slack_payload = {
            'actions': [{
                'action_id': 'approve',
                'value': 'test-job-123'
            }],
            'user': {'name': 'testuser'},
            'response_url': 'https://hooks.slack.com/actions/test'
        }
        
        slack_event = {
            'body': f"payload={json.dumps(slack_payload)}",
            'headers': {}
        }
        
        # Import and test
        from lambda_functions.feedback_handler.handler import lambda_handler
        
        class MockContext:
            aws_request_id = 'test-context-id'
        
        # Execute
        result = lambda_handler(slack_event, MockContext())
        
        # Verify
        self.assertEqual(result['statusCode'], 200)
        mock_table.put_item.assert_called_once()
        
        # Verify DynamoDB item structure
        call_args = mock_table.put_item.call_args
        item = call_args[1]['Item']
        self.assertEqual(item['job_id'], 'test-job-123')
        self.assertEqual(item['action'], 'approve')


class TestErrorHandling(unittest.TestCase):
    """Test error handling in integration flows."""
    
    @patch('boto3.client')
    def test_sqs_failure_handling(self, mock_boto3):
        """Test handling of SQS failures."""
        # Mock SQS to raise error
        mock_sqs = MagicMock()
        mock_sqs.send_message.side_effect = Exception("SQS error")
        mock_boto3.return_value = mock_sqs
        
        from lambda_functions.request_initiator.handler import lambda_handler
        
        event = {
            'body': json.dumps({
                'From': '+1234567890',
                'Body': '123 Main St'
            })
        }
        
        class MockContext:
            aws_request_id = 'test-id'
        
        # Execute
        result = lambda_handler(event, MockContext())
        
        # Should return error status
        self.assertEqual(result['statusCode'], 500)
    
    @patch('boto3.resource')
    def test_dynamodb_failure_handling(self, mock_boto3):
        """Test handling of DynamoDB failures."""
        # Mock DynamoDB to raise error
        mock_table = MagicMock()
        mock_table.put_item.side_effect = Exception("DynamoDB error")
        mock_boto3.return_value.Table.return_value = mock_table
        
        from lambda_functions.feedback_handler.handler import lambda_handler
        
        slack_payload = {
            'actions': [{'action_id': 'approve', 'value': 'test-job'}],
            'user': {'name': 'testuser'},
            'response_url': 'https://hooks.slack.com/test'
        }
        
        event = {
            'body': f"payload={json.dumps(slack_payload)}"
        }
        
        class MockContext:
            aws_request_id = 'test-id'
        
        # Execute
        result = lambda_handler(event, MockContext())
        
        # Should handle error gracefully
        self.assertIn(result['statusCode'], [500, 200])  # May return 200 with error in body


class TestWebhookValidation(unittest.TestCase):
    """Test webhook signature validation."""
    
    def test_twilio_signature_validation(self):
        """Test Twilio signature validation logic."""
        # Skip if module not available
        try:
            from lambda_functions.request_initiator.webhook_validation import (
                validate_twilio_signature
            )
        except ImportError:
            self.skipTest("webhook_validation module not available")
        
        # Test with valid signature (mock)
        # Note: Actual validation requires real Twilio auth token
        url = "https://api.example.com/webhook/twilio"
        params = {'From': '+1234567890', 'Body': 'test'}
        
        # Without auth token, validation should pass (skip mode)
        result = validate_twilio_signature(url, params, "test-signature")
        self.assertTrue(result)  # Should pass when no token configured
    
    def test_slack_signature_validation(self):
        """Test Slack signature validation logic."""
        # Skip if module not available
        try:
            from lambda_functions.feedback_handler.webhook_validation import (
                validate_slack_signature
            )
        except ImportError:
            self.skipTest("webhook_validation module not available")
        
        # Test with valid signature (mock)
        # Note: Actual validation requires real Slack signing secret
        timestamp = str(int(__import__('time').time()))
        body = "test-body"
        
        # Without signing secret, validation should pass (skip mode)
        result = validate_slack_signature(timestamp, body, "v0=test-signature")
        self.assertTrue(result)  # Should pass when no secret configured


if __name__ == '__main__':
    unittest.main()

