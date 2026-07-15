import os
import zipfile
import requests
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report

# We import settings locally or define target path
MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model.joblib")
DATASET_URL = "https://archive.ics.uci.edu/ml/machine-learning-databases/00240/UCI%20HAR%20Dataset.zip"
ZIP_PATH = "UCI_HAR_Dataset.zip"
EXTRACT_DIR = "UCI_HAR_Dataset_Extracted"

def download_dataset():
    if os.path.exists(ZIP_PATH):
        print("Dataset zip already exists.")
        return True
    
    print(f"Downloading dataset from {DATASET_URL}...")
    try:
        response = requests.get(DATASET_URL, timeout=30, stream=True)
        response.raise_for_status()
        with open(ZIP_PATH, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        print("Download complete.")
        return True
    except Exception as e:
        print(f"Failed to download dataset: {e}")
        return False

def extract_dataset():
    if os.path.exists(EXTRACT_DIR):
        print("Dataset already extracted.")
        return True
    
    print(f"Extracting dataset to {EXTRACT_DIR}...")
    try:
        with zipfile.ZipFile(ZIP_PATH, 'r') as zip_ref:
            zip_ref.extractall(EXTRACT_DIR)
        print("Extraction complete.")
        return True
    except Exception as e:
        print(f"Failed to extract dataset: {e}")
        return False

def load_inertial_signal(file_path):
    # Load 128-element vectors from text file
    df = pd.read_csv(file_path, header=None, sep=r"\s+")
    return df.values

def extract_features_vectorized(signals):
    """
    signals: list of numpy arrays, each of shape (N, 128)
    Returns: numpy array of shape (N, 24) representing [mean, std, min, max] for each signal
    """
    features = []
    for sig in signals:
        features.append(np.mean(sig, axis=1))
        features.append(np.std(sig, axis=1))
        features.append(np.min(sig, axis=1))
        features.append(np.max(sig, axis=1))
    return np.column_stack(features)

def train_on_real_data():
    base_path = os.path.join(EXTRACT_DIR, "UCI HAR Dataset")
    if not os.path.exists(base_path):
        # Handle cases where the zip extracts directly or to another subfolder
        base_path = EXTRACT_DIR
        for root, dirs, files in os.walk(EXTRACT_DIR):
            if "train" in dirs:
                base_path = root
                break
                
    print(f"Loading data from {base_path}...")
    
    # Files to load (6 sensors/signals) - Use total_acc_* (raw with gravity) to match simulator features
    signal_files = [
        "total_acc_x", "total_acc_y", "total_acc_z",
        "body_gyro_x", "body_gyro_y", "body_gyro_z"
    ]
    
    # Load Train Data
    train_signals = []
    for sig in signal_files:
        path = os.path.join(base_path, "train", "Inertial Signals", f"{sig}_train.txt")
        train_signals.append(load_inertial_signal(path))
        
    y_train = pd.read_csv(os.path.join(base_path, "train", "y_train.txt"), header=None, sep=r"\s+").values.ravel()
    
    # Load Test Data
    test_signals = []
    for sig in signal_files:
        path = os.path.join(base_path, "test", "Inertial Signals", f"{sig}_test.txt")
        test_signals.append(load_inertial_signal(path))
        
    y_test = pd.read_csv(os.path.join(base_path, "test", "y_test.txt"), header=None, sep=r"\s+").values.ravel()
    
    print("Extracting statistical features...")
    X_train = extract_features_vectorized(train_signals)
    X_test = extract_features_vectorized(test_signals)
    
    print(f"Train features shape: {X_train.shape}, Test features shape: {X_test.shape}")
    
    print("Training RandomForestClassifier...")
    clf = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=-1)
    clf.fit(X_train, y_train)
    
    # Evaluate
    preds = clf.predict(X_test)
    print("\nClassification Report on Real Test Set:")
    print(classification_report(y_test, preds))
    
    print(f"Saving model to {MODEL_PATH}...")
    joblib.dump(clf, MODEL_PATH)
    print("Training complete successfully.")

def generate_synthetic_data() -> tuple[np.ndarray, np.ndarray]:
    """
    Generates realistic synthetic data simulating the 6 activity classes.
    Classes:
    1: WALKING (Patrol) -> Moderate-high variance, alternating patterns
    2: WALKING_UPSTAIRS (Terrain traversal) -> High variance, upward acceleration
    3: WALKING_DOWNSTAIRS (Terrain traversal) -> High variance, downward shocks
    4: SITTING (Resting / recovering) -> Very low variance, gravity along z-axis (~9.8 m/s^2)
    5: STANDING (Idle / guard stance) -> Very low variance, gravity along z-axis (~9.8 m/s^2) but slightly different posture
    6: LAYING (Down) -> Very low variance, gravity along y-axis or x-axis (~9.8 m/s^2 on y, close to 0 on z)
    """
    print("Generating synthetic dataset...")
    np.random.seed(42)
    
    n_samples_per_class = 300
    n_classes = 6
    n_total = n_samples_per_class * n_classes
    
    # Features: 24 (6 signals * [mean, std, min, max])
    # Signals: acc_x, acc_y, acc_z, gyro_x, gyro_y, gyro_z
    X = []
    y = []
    
    # We will generate raw windows first, then run feature extraction to be mathematically consistent
    for label in range(1, n_classes + 1):
        for _ in range(n_samples_per_class):
            window = np.zeros((128, 6))
            
            # Base noise level
            noise_acc = 0.05
            noise_gyro = 0.02
            
            if label == 1: # WALKING
                # Periodic acceleration patterns
                t = np.linspace(0, 5, 128)
                window[:, 0] = np.sin(2 * np.pi * 1.5 * t) + np.random.normal(0, 0.4, 128)
                window[:, 1] = 0.5 * np.cos(2 * np.pi * 1.5 * t) + np.random.normal(0, 0.3, 128)
                window[:, 2] = 9.8 + 0.3 * np.sin(2 * np.pi * 3.0 * t) + np.random.normal(0, 0.3, 128)
                window[:, 3:] = np.random.normal(0, 0.8, (128, 3)) # active gyro
            elif label in [2, 3]: # UPSTAIRS / DOWNSTAIRS
                # High energy acceleration
                t = np.linspace(0, 5, 128)
                mult = 1.3 if label == 2 else 1.5
                window[:, 0] = mult * np.sin(2 * np.pi * 2.0 * t) + np.random.normal(0, 0.8, 128)
                window[:, 1] = mult * np.cos(2 * np.pi * 2.0 * t) + np.random.normal(0, 0.7, 128)
                window[:, 2] = 9.8 + (1.2 if label == 2 else -1.2) * np.sin(2 * np.pi * 2.0 * t) + np.random.normal(0, 0.9, 128)
                window[:, 3:] = np.random.normal(0, 1.5, (128, 3)) # high gyro
            elif label == 4: # SITTING
                # Static, gravity on z
                window[:, 0] = np.random.normal(0.2, noise_acc, 128)
                window[:, 1] = np.random.normal(-0.1, noise_acc, 128)
                window[:, 2] = np.random.normal(9.6, noise_acc, 128)
                window[:, 3:] = np.random.normal(0, noise_gyro, (128, 3))
            elif label == 5: # STANDING
                # Static, gravity on z, slightly different offsets
                window[:, 0] = np.random.normal(-0.1, noise_acc, 128)
                window[:, 1] = np.random.normal(0.1, noise_acc, 128)
                window[:, 2] = np.random.normal(9.8, noise_acc, 128)
                window[:, 3:] = np.random.normal(0, noise_gyro, (128, 3))
            elif label == 6: # LAYING
                # Static, gravity on Y-axis (ranger is laying down)
                window[:, 0] = np.random.normal(0.1, noise_acc, 128)
                window[:, 1] = np.random.normal(9.8, noise_acc, 128) # GRAVITY ON Y
                window[:, 2] = np.random.normal(0.2, noise_acc, 128) # Z IS CLOSE TO ZERO
                window[:, 3:] = np.random.normal(0, noise_gyro, (128, 3))
                
            # Compute statistical features for this window
            features = []
            for col in range(6):
                sig = window[:, col]
                features.extend([np.mean(sig), np.std(sig), np.min(sig), np.max(sig)])
            
            X.append(features)
            y.append(label)
            
    return np.array(X), np.array(y)

def train_on_synthetic_data():
    X, y = generate_synthetic_data()
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.25, random_state=42)
    
    print("Training RandomForestClassifier on synthetic data...")
    clf = RandomForestClassifier(n_estimators=100, random_state=42, n_jobs=-1)
    clf.fit(X_train, y_train)
    
    preds = clf.predict(X_test)
    print("\nClassification Report on Synthetic Test Set:")
    print(classification_report(y_test, preds))
    
    print(f"Saving model to {MODEL_PATH}...")
    joblib.dump(clf, MODEL_PATH)
    print("Training complete successfully.")

def main():
    # Enforce training on real UCI HAR dataset only
    print("Forced execution: training on real UCI HAR dataset...")
    if not download_dataset():
        raise RuntimeError("Failed to download real UCI HAR dataset.")
    if not extract_dataset():
        raise RuntimeError("Failed to extract real UCI HAR dataset.")
    train_on_real_data()

if __name__ == "__main__":
    main()
