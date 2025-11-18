"""
Machine Learning model training pipeline for pricing accuracy improvement
Uses feedback data to train and improve pricing predictions
"""

import json
import boto3
import os
import pickle
from datetime import datetime, timedelta
from typing import Dict, List, Tuple
import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize DynamoDB
dynamodb = boto3.resource('dynamodb', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
FEEDBACK_TABLE = dynamodb.Table(os.environ.get('FEEDBACK_TABLE_NAME', 'PropertyPricingFeedback'))

# S3 for model storage
s3_client = boto3.client('s3', region_name=os.environ.get('AWS_REGION', 'us-east-1'))
S3_BUCKET = os.environ.get('S3_MODEL_BUCKET', 'autopricer-ml-models')
MODEL_VERSION = os.environ.get('MODEL_VERSION', 'v1')


def load_training_data(days: int = 90) -> List[Dict]:
    """Load training data from feedback table."""
    cutoff_date = (datetime.utcnow() - timedelta(days=days)).isoformat()
    
    try:
        response = FEEDBACK_TABLE.scan(
            FilterExpression="timestamp >= :cutoff AND attribute_exists(final_price)",
            ExpressionAttributeValues={':cutoff': cutoff_date}
        )
        return response.get('Items', [])
    except Exception as e:
        logger.error(f"Error loading training data: {e}")
        return []


def extract_features(feedback_item: Dict, property_data: Dict) -> np.ndarray:
    """Extract features from feedback and property data."""
    # In production, this would fetch property_data from S3 or another source
    # For now, use available data from feedback item
    
    features = []
    
    # Basic features (if available in feedback metadata)
    final_price = float(feedback_item.get('final_price', 0))
    action = feedback_item.get('action', '')
    
    # Feature engineering
    # Note: In production, you'd have access to full property_data
    # For now, create placeholder features
    
    # These would come from property_data in production:
    # - acreage
    # - assessed_value
    # - flood_zone
    # - zoning
    # - comp_count
    # - avg_comp_price_per_acre
    # etc.
    
    # Placeholder features (replace with actual property data)
    features = [
        1.0,  # bias term
        final_price / 100000 if final_price > 0 else 0,  # normalized price
        1.0 if action == 'approve' else 0.0,  # approved
        1.0 if action == 'reject' else 0.0,  # rejected
    ]
    
    return np.array(features)


def prepare_training_data(feedback_items: List[Dict]) -> Tuple[np.ndarray, np.ndarray]:
    """Prepare features and targets for training."""
    X = []
    y = []
    
    for item in feedback_items:
        final_price = item.get('final_price')
        if not final_price:
            continue
        
        # Extract features (in production, fetch property_data)
        # For now, use simplified features
        features = extract_features(item, {})
        X.append(features)
        y.append(float(final_price))
    
    return np.array(X), np.array(y)


def train_model(X: np.ndarray, y: np.ndarray) -> RandomForestRegressor:
    """Train Random Forest model."""
    # Split data
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )
    
    # Train model
    model = RandomForestRegressor(
        n_estimators=100,
        max_depth=10,
        min_samples_split=5,
        random_state=42,
        n_jobs=-1
    )
    
    model.fit(X_train, y_train)
    
    # Evaluate
    y_pred = model.predict(X_test)
    mae = mean_absolute_error(y_test, y_pred)
    mse = mean_squared_error(y_test, y_pred)
    r2 = r2_score(y_test, y_pred)
    
    logger.info(f"Model Performance:")
    logger.info(f"  MAE: ${mae:,.2f}")
    logger.info(f"  MSE: ${mse:,.2f}")
    logger.info(f"  R²: {r2:.4f}")
    
    return model


def save_model(model: RandomForestRegressor, metrics: Dict) -> str:
    """Save trained model to S3."""
    try:
        # Serialize model
        model_bytes = pickle.dumps(model)
        
        # Create S3 key
        timestamp = datetime.utcnow().strftime('%Y%m%d_%H%M%S')
        s3_key = f"models/{MODEL_VERSION}/model_{timestamp}.pkl"
        
        # Upload model
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=s3_key,
            Body=model_bytes,
            Metadata={
                'version': MODEL_VERSION,
                'timestamp': timestamp,
                'metrics': json.dumps(metrics)
            }
        )
        
        # Save metadata
        metadata_key = f"models/{MODEL_VERSION}/metadata_{timestamp}.json"
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=metadata_key,
            Body=json.dumps(metrics),
            ContentType='application/json'
        )
        
        logger.info(f"Model saved to s3://{S3_BUCKET}/{s3_key}")
        return s3_key
        
    except Exception as e:
        logger.error(f"Error saving model: {e}")
        return None


def main():
    """Main training pipeline."""
    logger.info("Starting ML model training pipeline")
    
    # Load training data
    logger.info("Loading training data...")
    training_data = load_training_data(days=90)
    
    if len(training_data) < 10:
        logger.warning(f"Not enough training data: {len(training_data)} samples. Need at least 10.")
        return
    
    logger.info(f"Loaded {len(training_data)} training samples")
    
    # Prepare data
    logger.info("Preparing training data...")
    X, y = prepare_training_data(training_data)
    
    if len(X) < 10:
        logger.warning("Not enough valid training samples after preparation")
        return
    
    # Train model
    logger.info("Training model...")
    model = train_model(X, y)
    
    # Calculate metrics
    y_pred = model.predict(X)
    metrics = {
        'mae': float(mean_absolute_error(y, y_pred)),
        'mse': float(mean_squared_error(y, y_pred)),
        'r2': float(r2_score(y, y_pred)),
        'training_samples': len(X),
        'timestamp': datetime.utcnow().isoformat(),
        'version': MODEL_VERSION
    }
    
    # Save model
    logger.info("Saving model...")
    s3_key = save_model(model, metrics)
    
    if s3_key:
        logger.info(f"Training complete! Model saved to {s3_key}")
        logger.info(f"Metrics: {json.dumps(metrics, indent=2)}")
    else:
        logger.error("Failed to save model")


if __name__ == '__main__':
    main()

