from pydantic import BaseModel, Field
from typing import List, Optional, Any, Dict
from datetime import datetime
from uuid import UUID

# --- Database Entity Schemas ---

class RangerSchema(BaseModel):
    id: str
    name: str
    color: str
    status: str

    class Config:
        from_attributes = True

class ZordSchema(BaseModel):
    id: str
    name: str
    ranger_id: str

    class Config:
        from_attributes = True

class IngestionBatchSchema(BaseModel):
    id: UUID
    source: str
    received_at: datetime
    record_count: int
    corrupted_count: int
    duplicate_count: int
    status: str

    class Config:
        from_attributes = True

class CleanReadingSchema(BaseModel):
    id: UUID
    raw_reading_id: UUID
    ranger_id: str
    timestamp: datetime
    accel_x: Optional[float] = None
    accel_y: Optional[float] = None
    accel_z: Optional[float] = None
    gyro_x: Optional[float] = None
    gyro_y: Optional[float] = None
    gyro_z: Optional[float] = None
    activity_label: Optional[str] = None
    confidence: Optional[float] = None
    is_duplicate_of: Optional[UUID] = None

    class Config:
        from_attributes = True

class ActivityWindowSchema(BaseModel):
    id: UUID
    ranger_id: str
    window_start: datetime
    window_end: datetime
    activity_label: str
    confidence: float
    feature_vector: Optional[Dict[str, Any]] = None

    class Config:
        from_attributes = True


# --- API Request Payload Schemas (Loose Validation) ---

class StreamReadingInput(BaseModel):
    # We make these optional/Any to allow raw corrupted telemetry to be accepted by the API
    # and cleaned in the background.
    ranger_id: Any = None
    zord_id: Any = None
    timestamp: Any = None
    accel_x: Any = None
    accel_y: Any = None
    accel_z: Any = None
    gyro_x: Any = None
    gyro_y: Any = None
    gyro_z: Any = None
    sensor_type: Any = "suit_telemetry"

class StreamIngestRequest(BaseModel):
    readings: List[Dict[str, Any]]


# --- Strict Telemetry Schema (Used in Worker for data cleaning) ---

class StrictTelemetryPayload(BaseModel):
    ranger_id: str
    zord_id: Optional[str] = None
    timestamp: datetime
    accel_x: float
    accel_y: float
    accel_z: float
    gyro_x: float
    gyro_y: float
    gyro_z: float
    sensor_type: str = "suit_telemetry"


# --- API Responses ---

class RangerStatusResponse(BaseModel):
    ranger_id: str
    name: str
    color: str
    status: str
    latest_activity: Optional[str] = "Unknown"
    confidence: Optional[float] = 0.0
    last_active: Optional[datetime] = None
    wellness_flag: str  # GREEN, YELLOW, RED (RED if DOWN/LAYING for long)

class WellnessAlert(BaseModel):
    ranger_id: str
    ranger_name: str
    color: str
    last_activity: str
    duration_seconds: float
    alert_level: str  # RED or YELLOW
    timestamp: datetime

class AnalyticsSummaryResponse(BaseModel):
    total_records: int
    corrupted_count: int
    duplicate_count: int
    corruption_rate: float  # percentage
    duplicate_rate: float   # percentage
    activity_breakdown: Dict[str, int]

class TimeRangeBucket(BaseModel):
    bucket_start: datetime
    activity_distribution: Dict[str, int]

class IngestionBatchStatusResponse(BaseModel):
    id: UUID
    source: str
    received_at: datetime
    record_count: int
    corrupted_count: int
    duplicate_count: int
    status: str
    progress: float  # percentage processed
    error_message: Optional[str] = None
