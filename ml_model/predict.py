"""
ML Model prediction service - uses trained model to improve pricing accuracy
"""

import json
import boto3
import os
import pickle
from typing import Dict, Optional, List
import numpy as np

s3_client = boto3.client('s3', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
S3_BUCKET = os.environ.get('S3_MODEL_BUCKET', 'autopricer-ml-models')
MODEL_VERSION = os.environ.get('MODEL_VERSION', 'v1')

_model_cache = None


def load_model() -> Optional[object]:
    """Load ML model from S3 with caching."""
    global _model_cache
    
    if _model_cache:
        return _model_cache
    
    try:
        # Get latest model
        response = s3_client.list_objects_v2(
            Bucket=S3_BUCKET,
            Prefix=f"models/{MODEL_VERSION}/",
            MaxKeys=100
        )
        
        if 'Contents' not in response:
            return None
        
        # Find latest model file
        model_files = [obj for obj in response['Contents'] if obj['Key'].endswith('.pkl')]
        if not model_files:
            return None
        
        latest_model = max(model_files, key=lambda x: x['LastModified'])
        model_key = latest_model['Key']
        
        # Download and load model
        response = s3_client.get_object(Bucket=S3_BUCKET, Key=model_key)
        model_bytes = response['Body'].read()
        model = pickle.loads(model_bytes)
        
        _model_cache = model
        return model
        
    except Exception as e:
        print(f"Error loading ML model: {e}")
        return None


def predict_price(property_data: Dict, comps: List[Dict], base_value: float) -> Optional[float]:
    """Use ML model to predict optimal offer price."""
    model = load_model()
    
    if not model:
        return None
    
    try:
        # Extract features (should match training features)
        # In production, extract more features from property_data
        acreage = 0.0
        try:
            acreage_str = str(property_data.get('acreage', '0')).lower()
            acreage_clean = acreage_str.replace('acres', '').replace('acre', '').replace(',', '').strip()
            acreage_clean = ''.join(c for c in acreage_clean if c.isdigit() or c == '.')
            if acreage_clean:
                acreage = float(acreage_clean)
        except:
            pass
        
        features = [
            1.0,  # bias
            base_value / 100000,  # normalized base value
            len(comps) / 10.0,  # normalized comp count
            1.0 if property_data.get('flood_zone') else 0.0,  # flood zone flag
            acreage / 10.0,  # normalized acreage
        ]
        
        # Make prediction
        X = np.array([features])
        prediction = model.predict(X)[0]
        
        return float(prediction)
        
    except Exception as e:
        print(f"Error making ML prediction: {e}")
        return None


def should_use_ml_model() -> bool:
    """Check if ML model should be used (based on model availability and config)."""
    model = load_model()
    use_ml = os.environ.get('USE_ML_MODEL', 'false').lower() == 'true'
    return use_ml and model is not None

