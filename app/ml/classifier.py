import os
import joblib
import numpy as np
import logging
from typing import List, Dict, Any, Tuple
from app.config import settings

logger = logging.getLogger(__name__)

# Class labels mapped to Morphin Grid themed designations
ACTIVITY_LABELS = {
    1: "Patrol",              # WALKING
    2: "Terrain traversal",   # WALKING_UPSTAIRS
    3: "Terrain traversal",   # WALKING_DOWNSTAIRS
    4: "Resting / recovering",# SITTING
    5: "Idle / guard stance", # STANDING
    6: "Down"                 # LAYING (triggers wellness alerts)
}

class TelemetryClassifier:
    def __init__(self):
        self.model = None
        self._load_model()
        
    def _load_model(self):
        model_path = settings.MODEL_PATH
        if not os.path.exists(model_path):
            logger.info("ML model not found. Triggering training...")
            try:
                # Trigger training dynamically
                from app.ml.train import main as train_model
                train_model()
            except Exception as e:
                logger.error(f"Failed to auto-train model: {e}")
                
        if os.path.exists(model_path):
            try:
                self.model = joblib.load(model_path)
                logger.info(f"ML Classifier loaded successfully from {model_path}")
            except Exception as e:
                logger.error(f"Error loading model file: {e}")
        else:
            logger.warning("Classifier model not available. Inference will fall back to dummy predictions.")

    def extract_features(self, readings: List[Dict[str, Any]]) -> np.ndarray:
        """
        Extracts 24 statistical features from a window of exactly 128 readings.
        """
        # Ensure we have the sensor dimensions we need
        axes = ["accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z"]
        
        features = []
        for axis in axes:
            vals = [float(r.get(axis) or 0.0) for r in readings]
            features.extend([
                np.mean(vals),
                np.std(vals),
                np.min(vals),
                np.max(vals)
            ])
            
        return np.array(features).reshape(1, -1)  # shape (1, 24)

    def predict(self, readings: List[Dict[str, Any]]) -> Tuple[str, float]:
        """
        Predicts activity and confidence score for a window of telemetry readings.
        
        Returns:
            Tuple[str, float]: (activity_label, confidence)
        """
        if len(readings) == 0:
            return "Unknown", 0.0
            
        if not self.model:
            # Fallback to dummy heuristic if model failed to train or load
            # Check if laying down (high y-accel, low z-accel)
            acc_y = np.mean([float(r.get("accel_y") or 0.0) for r in readings])
            acc_z = np.mean([float(r.get("accel_z") or 0.0) for r in readings])
            std_acc = np.std([float(r.get("accel_x") or 0.0) for r in readings])
            
            if abs(acc_y) > 7.0 and abs(acc_z) < 2.0 and std_acc < 0.2:
                return "Down", 0.90
            elif std_acc < 0.1:
                return "Idle / guard stance", 0.95
            else:
                return "Patrol", 0.80

        try:
            X = self.extract_features(readings)
            pred_class = int(self.model.predict(X)[0])
            probs = self.model.predict_proba(X)[0]
            
            # Confidence is the probability of the predicted class
            # Map predicted class to its index in classes_
            class_idx = list(self.model.classes_).index(pred_class)
            confidence = float(probs[class_idx])
            
            activity = ACTIVITY_LABELS.get(pred_class, "Unknown")
            return activity, confidence
        except Exception as e:
            logger.error(f"Inference error: {e}")
            return "Unknown", 0.0

# Initialize global classifier instance
classifier = TelemetryClassifier()
