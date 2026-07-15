import hashlib
import re
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict, Any

def calculate_content_hash(payload: Dict[str, Any]) -> str:
    """
    Computes a SHA-256 hash of the critical payload fields.
    Rounds float values to 4 decimal places to ensure consistent hashing.
    """
    ranger_id = str(payload.get("ranger_id") or "unknown").strip().lower()
    # Normalize timestamp string
    timestamp = str(payload.get("timestamp") or "unknown").strip()
    sensor_type = str(payload.get("sensor_type") or "suit_telemetry").strip().lower()
    
    # Extract and round sensor readings
    def get_rounded(val) -> str:
        if val is None:
            return "None"
        try:
            return f"{float(val):.4f}"
        except (ValueError, TypeError):
            return "Invalid"

    acc_x = get_rounded(payload.get("accel_x"))
    acc_y = get_rounded(payload.get("accel_y"))
    acc_z = get_rounded(payload.get("accel_z"))
    gyro_x = get_rounded(payload.get("gyro_x"))
    gyro_y = get_rounded(payload.get("gyro_y"))
    gyro_z = get_rounded(payload.get("gyro_z"))
    
    hash_str = f"{ranger_id}|{timestamp}|{sensor_type}|{acc_x}|{acc_y}|{acc_z}|{gyro_x}|{gyro_y}|{gyro_z}"
    return hashlib.sha256(hash_str.encode('utf-8')).hexdigest()


def clean_ranger_id(ranger_id: Optional[str]) -> str:
    """
    Cleans garbled strings by removing control characters, binary bytes, 
    and keeping only letters, numbers, underscores, and dashes.
    """
    if not ranger_id:
        return "unknown"
    # Remove non-ascii and control chars
    clean_id = re.sub(r'[^\x20-\x7E]', '', str(ranger_id))
    # Keep only alphanumeric, underscores, and dashes
    clean_id = re.sub(r'[^a-zA-Z0-9_-]', '', clean_id)
    return clean_id.strip().lower()


def clean_and_normalize(payload: Dict[str, Any], received_at: datetime) -> Tuple[Dict[str, Any], bool]:
    """
    Validates the raw payload, cleans garbled text, clamps out-of-bounds readings, 
    and aligns timestamps.
    
    Returns:
        tuple: (cleaned_payload_dict, is_corrupted_flag)
    """
    is_corrupted = False
    cleaned = {}
    
    # 1. Clean Ranger & Zord IDs
    raw_ranger = payload.get("ranger_id")
    cleaned["ranger_id"] = clean_ranger_id(raw_ranger)
    if not raw_ranger or cleaned["ranger_id"] == "unknown" or len(cleaned["ranger_id"]) < 3:
        is_corrupted = True
        
    cleaned["zord_id"] = clean_ranger_id(payload.get("zord_id")) if payload.get("zord_id") else None

    # 2. Parse & Align Timestamp
    raw_ts = payload.get("timestamp")
    parsed_ts = None
    if raw_ts:
        try:
            ts_str = str(raw_ts).strip()
            if ts_str.endswith("+00:00Z") or ts_str.endswith("+0000Z"):
                ts_str = ts_str[:-1]
            elif ts_str.endswith("Z"):
                ts_str = ts_str.replace("Z", "+00:00")
            parsed_ts = datetime.fromisoformat(ts_str)
        except Exception:
            is_corrupted = True

    # Validate timestamp sanity (not way in future/past)
    now_utc = datetime.now(timezone.utc)
    if parsed_ts:
        # If timestamp is in future by more than 5 minutes or in past by more than 30 days
        time_diff_future = parsed_ts - now_utc
        time_diff_past = now_utc - parsed_ts
        if time_diff_future.total_seconds() > 300 or time_diff_past.days > 30:
            is_corrupted = True
            # Align to received_at
            parsed_ts = received_at
    else:
        # Missing or corrupted timestamp gets aligned to received_at
        is_corrupted = True
        parsed_ts = received_at
        
    cleaned["timestamp"] = parsed_ts.replace(tzinfo=None) # Keep naive in DB for simplicity

    # 3. Clean Sensor Values (Floats, Units, Bounds)
    sensor_axes = ["accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z"]
    
    # Bounds settings: Accel normal range is +/- 20.0 m/s^2, Gyro +/- 10.0 rad/s
    ACCEL_LIMIT = 20.0
    GYRO_LIMIT = 10.0

    for axis in sensor_axes:
        val = payload.get(axis)
        if val is None:
            is_corrupted = True
            cleaned[axis] = 0.0  # Fill missing with zero
            continue
            
        try:
            float_val = float(val)
            
            # Check unit conversion (e.g. if unit was explicitly stated as 'g' in payload)
            # or if data fields suggest they were sent in g-force (typically small values close to 1)
            # but standard is m/s^2. We support 'accel_unit'
            if "accel" in axis and payload.get("accel_unit") == "g":
                float_val = float_val * 9.80665

            # Bounds Check and Clamping
            limit = ACCEL_LIMIT if "accel" in axis else GYRO_LIMIT
            if abs(float_val) > limit:
                is_corrupted = True
                # Clamp value to bounds
                float_val = limit if float_val > 0 else -limit
                
            cleaned[axis] = float_val
        except (ValueError, TypeError):
            is_corrupted = True
            cleaned[axis] = 0.0  # Fallback for completely garbled numbers

    return cleaned, is_corrupted
