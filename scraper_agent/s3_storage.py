"""
S3 storage utilities for scraper screenshots and raw data archiving
"""

import boto3
import os
import json
from datetime import datetime
from typing import Dict, Optional
from botocore.exceptions import ClientError, BotoCoreError

# Initialize S3 client
try:
    s3_client = boto3.client('s3', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
except Exception as e:
    print(f"Failed to initialize S3 client: {e}")
    s3_client = None

S3_BUCKET = os.environ.get('S3_BUCKET_NAME', 'autopricer-data')
S3_SCREENSHOTS_PREFIX = 'screenshots/'
S3_RAW_DATA_PREFIX = 'raw-data/'


def upload_screenshot(file_path: str, job_id: str, county: str) -> Optional[str]:
    """Upload screenshot to S3 and return S3 URL."""
    if not s3_client or not S3_BUCKET:
        print("S3 not configured, skipping screenshot upload")
        return None
    
    if not os.path.exists(file_path):
        print(f"Screenshot file not found: {file_path}")
        return None
    
    try:
        # Create S3 key with timestamp
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        s3_key = f"{S3_SCREENSHOTS_PREFIX}{county}/{job_id}_{timestamp}.png"
        
        # Upload file
        s3_client.upload_file(
            file_path,
            S3_BUCKET,
            s3_key,
            ExtraArgs={'ContentType': 'image/png'}
        )
        
        # Generate URL
        s3_url = f"s3://{S3_BUCKET}/{s3_key}"
        public_url = f"https://{S3_BUCKET}.s3.amazonaws.com/{s3_key}"
        
        print(f"Uploaded screenshot to {s3_url}")
        return public_url
        
    except ClientError as e:
        print(f"S3 upload error: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error uploading screenshot: {e}")
        return None


def archive_raw_data(data: Dict, job_id: str, county: str) -> Optional[str]:
    """Archive raw scraper data to S3 as JSON."""
    if not s3_client or not S3_BUCKET:
        print("S3 not configured, skipping data archive")
        return None
    
    try:
        # Create S3 key with timestamp
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        s3_key = f"{S3_RAW_DATA_PREFIX}{county}/{job_id}_{timestamp}.json"
        
        # Serialize data
        json_data = json.dumps(data, indent=2, default=str)
        
        # Upload to S3
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=s3_key,
            Body=json_data,
            ContentType='application/json',
            Metadata={
                'job_id': job_id,
                'county': county,
                'timestamp': timestamp
            }
        )
        
        s3_url = f"s3://{S3_BUCKET}/{s3_key}"
        print(f"Archived raw data to {s3_url}")
        return s3_url
        
    except ClientError as e:
        print(f"S3 archive error: {e}")
        return None
    except Exception as e:
        print(f"Unexpected error archiving data: {e}")
        return None


def get_s3_urls(job_id: str) -> Dict[str, Optional[str]]:
    """Retrieve S3 URLs for a job's screenshots and raw data."""
    if not s3_client or not S3_BUCKET:
        return {'screenshot_url': None, 'raw_data_url': None}
    
    try:
        # Search for files with this job_id
        screenshot_url = None
        raw_data_url = None
        
        # List screenshots
        try:
            response = s3_client.list_objects_v2(
                Bucket=S3_BUCKET,
                Prefix=f"{S3_SCREENSHOTS_PREFIX}",
                MaxKeys=1000
            )
            if 'Contents' in response:
                for obj in response['Contents']:
                    if job_id in obj['Key']:
                        screenshot_url = f"https://{S3_BUCKET}.s3.amazonaws.com/{obj['Key']}"
                        break
        except:
            pass
        
        # List raw data
        try:
            response = s3_client.list_objects_v2(
                Bucket=S3_BUCKET,
                Prefix=f"{S3_RAW_DATA_PREFIX}",
                MaxKeys=1000
            )
            if 'Contents' in response:
                for obj in response['Contents']:
                    if job_id in obj['Key']:
                        raw_data_url = f"https://{S3_BUCKET}.s3.amazonaws.com/{obj['Key']}"
                        break
        except:
            pass
        
        return {
            'screenshot_url': screenshot_url,
            'raw_data_url': raw_data_url
        }
        
    except Exception as e:
        print(f"Error retrieving S3 URLs: {e}")
        return {'screenshot_url': None, 'raw_data_url': None}

