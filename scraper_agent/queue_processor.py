import json
import boto3
import subprocess
import sys
import os
from typing import Dict

sqs = boto3.client('sqs')
lambda_client = boto3.client('lambda')
QUEUE_URL = os.environ.get('SQS_QUEUE_URL', 'PropertyDataQueue')
PRICING_FUNCTION = os.environ.get('PRICING_ENGINE_FUNCTION', 'autopricer-pricing-engine')


def invoke_pricing_engine(scraper_output: Dict):
    """
    Invoke pricing engine Lambda function with scraper output.
    
    Args:
        scraper_output: Dictionary containing:
            - job_id: Unique job identifier
            - property_data: Scraped property information
            - comps: List of comparable sales
            - coordinates: Property coordinates
            - flood_zone: Flood zone information
    """
    try:
        response = lambda_client.invoke(
            FunctionName=PRICING_FUNCTION,
            InvocationType='Event',  # Async invocation
            Payload=json.dumps(scraper_output)
        )
        print(f"Pricing engine invoked: {response['StatusCode']}")
    except Exception as e:
        print(f"Error invoking pricing engine: {e}")
        raise


def process_queue_message():
    """Pull message from SQS and trigger scraper."""
    try:
        # Receive message from queue
        response = sqs.receive_message(
            QueueUrl=QUEUE_URL,
            MaxNumberOfMessages=1,
            WaitTimeSeconds=20  # Long polling
        )
        
        messages = response.get('Messages', [])
        if not messages:
            return
        
        message = messages[0]
        receipt_handle = message['ReceiptHandle']
        body = json.loads(message['Body'])
        
        job_id = body.get('job_id')
        input_type = body.get('input_type')
        input_data = body.get('input_data')
        
        print(f"Processing job {job_id}: {input_type} = {input_data}")
        
        # Run scraper agent (pass job_id as third argument)
        result = subprocess.run(
            ['python', 'main.py', input_type, input_data, job_id],
            capture_output=True,
            text=True,
            cwd='/app'
        )
        
        if result.returncode == 0:
            # Parse scraper output
            try:
                scraper_output = json.loads(result.stdout)
                scraper_output['job_id'] = job_id
                
                # Invoke pricing engine Lambda
                invoke_pricing_engine(scraper_output)
                
                # Delete message from queue
                sqs.delete_message(
                    QueueUrl=QUEUE_URL,
                    ReceiptHandle=receipt_handle
                )
                print(f"Successfully processed job {job_id}")
            except json.JSONDecodeError as e:
                print(f"Failed to parse scraper output: {e}")
                # Message will become visible again after visibility timeout
            except Exception as e:
                print(f"Failed to invoke pricing engine: {e}")
                # Message will become visible again after visibility timeout
        else:
            print(f"Scraper failed: {result.stderr}")
            # Message will become visible again after visibility timeout
        
    except Exception as e:
        print(f"Error processing queue: {e}")


if __name__ == '__main__':
    # Validate required environment variables
    if not QUEUE_URL:
        print("ERROR: SQS_QUEUE_URL environment variable is required")
        sys.exit(1)
    
    if not PRICING_FUNCTION:
        print("ERROR: PRICING_ENGINE_FUNCTION environment variable is required")
        sys.exit(1)
    
    print(f"Starting queue processor...")
    print(f"Queue URL: {QUEUE_URL}")
    print(f"Pricing Function: {PRICING_FUNCTION}")
    
    # Run continuously with error recovery
    consecutive_errors = 0
    max_consecutive_errors = 10
    
    while True:
        try:
            process_queue_message()
            consecutive_errors = 0  # Reset on success
        except KeyboardInterrupt:
            print("\nShutting down gracefully...")
            break
        except Exception as e:
            consecutive_errors += 1
            print(f"Error in queue processor (attempt {consecutive_errors}/{max_consecutive_errors}): {e}")
            import traceback
            traceback.print_exc()
            
            if consecutive_errors >= max_consecutive_errors:
                print(f"Too many consecutive errors ({max_consecutive_errors}). Exiting.")
                sys.exit(1)
            
            # Exponential backoff on errors
            import time
            wait_time = min(2 ** consecutive_errors, 60)  # Max 60 seconds
            print(f"Waiting {wait_time} seconds before retry...")
            time.sleep(wait_time)

