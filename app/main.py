import os
import csv
import json
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Optional, Any, Dict
from uuid import UUID, uuid4

from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, or_
from sqlalchemy.orm import Session
from contextlib import asynccontextmanager

from app.config import settings
from app.database import engine, Base, get_db, SessionLocal
from app.models import Ranger, Zord, IngestionBatch, RawReading, CleanReading, ActivityWindow
from app.schemas import (
    StreamIngestRequest, CleanReadingSchema, RangerStatusResponse,
    WellnessAlert, AnalyticsSummaryResponse, IngestionBatchStatusResponse, TimeRangeBucket
)
from app.utils.normalizer import calculate_content_hash
from app.tasks import process_ingestion_batch, replay_batch_task

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Create tables on startup if they don't exist
    logger.info("Initializing database tables...")
    Base.metadata.create_all(bind=engine)
    
    # Auto-seed database if empty
    db = SessionLocal()
    try:
        ranger_count = db.query(Ranger).count()
        if ranger_count == 0:
            logger.info("Database is empty. Seeding baseline Rangers and Zords...")
            rangers = [
                Ranger(id="red_ranger", name="Jason Lee Scott", color="Red", status="active"),
                Ranger(id="blue_ranger", name="Billy Cranston", color="Blue", status="active"),
                Ranger(id="black_ranger", name="Zack Taylor", color="Black", status="active"),
                Ranger(id="yellow_ranger", name="Trini Kwan", color="Yellow", status="active"),
                Ranger(id="pink_ranger", name="Kimberly Hart", color="Pink", status="active"),
                Ranger(id="green_ranger", name="Tommy Oliver", color="Green", status="active")
            ]
            db.add_all(rangers)
            
            zords = [
                Zord(id="tyrannosaurus", name="Tyrannosaurus Dinozord", ranger_id="red_ranger"),
                Zord(id="triceratops", name="Triceratops Dinozord", ranger_id="blue_ranger"),
                Zord(id="mastodon", name="Mastodon Dinozord", ranger_id="black_ranger"),
                Zord(id="sabertooth_tiger", name="Sabertooth Tiger Dinozord", ranger_id="yellow_ranger"),
                Zord(id="pterodactyl", name="Pterodactyl Dinozord", ranger_id="pink_ranger"),
                Zord(id="dragonzord", name="Dragonzord", ranger_id="green_ranger")
            ]
            db.add_all(zords)
            db.commit()
            logger.info("Auto-seeding completed.")
    except Exception as e:
        logger.error(f"Failed to auto-seed database: {e}")
        db.rollback()
    finally:
        db.close()
        
    yield

app = FastAPI(
    title="Morphin Grid Telemetry Pipeline API",
    description="Backend API for Power Ranger suit telemetry cleaning, validation, and activity classification.",
    version="1.0.0",
    lifespan=lifespan
)

# Enable CORS for frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Helper to map database connection configuration
API_URL = os.getenv("API_URL", "http://api:8000")

def remove_nul_characters(data: Any) -> Any:
    if isinstance(data, dict):
        return {remove_nul_characters(k): remove_nul_characters(v) for k, v in data.items()}
    elif isinstance(data, list):
        return [remove_nul_characters(x) for x in data]
    elif isinstance(data, str):
        return data.replace("\x00", "")
    return data


# --- Ingestion Endpoints ---

@app.post("/ingest/stream", status_code=202)
def ingest_stream(payload: StreamIngestRequest, db: Session = Depends(get_db)):
    """
    Ingests live suit telemetry as a stream of JSON records.
    Validates basic packet structure, saves raw data immediately, 
    and triggers the background worker process.
    """
    if not payload.readings:
        raise HTTPException(status_code=400, detail="Empty readings list")

    try:
        # Create Ingestion Batch
        batch = IngestionBatch(
            id=uuid4(),
            source="stream",
            status="pending"
        )
        db.add(batch)
        
        raw_readings = []
        for r in payload.readings:
            r = remove_nul_characters(r)
            # Basic validation
            ranger_id = r.get("ranger_id") or "unknown"
            zord_id = r.get("zord_id")
            sensor_type = r.get("sensor_type") or "suit_telemetry"
            
            # Compute hash of raw payload
            content_hash = calculate_content_hash(r)
            
            raw_reading = RawReading(
                id=uuid4(),
                ranger_id=ranger_id,
                zord_id=zord_id,
                sensor_type=sensor_type,
                payload_raw=r,
                ingestion_batch_id=batch.id,
                content_hash=content_hash
            )
            raw_readings.append(raw_reading)
            
        db.add_all(raw_readings)
        db.commit()
        
        # Enqueue processing task to Celery
        process_ingestion_batch.delay(str(batch.id))
        
        return {
            "batch_id": batch.id,
            "status": "pending",
            "record_count": len(raw_readings)
        }
    except Exception as e:
        logger.error(f"Stream ingestion error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Streaming ingestion failed: {e}")


@app.post("/ingest/file", status_code=202)
async def ingest_file(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """
    Ingests telemetry records in bulk via CSV or JSON file uploads.
    Accepts multipart uploads, saves raw telemetry, and triggers Celery processing.
    """
    contents = await file.read()
    filename = file.filename.lower()
    
    readings = []
    
    try:
        if filename.endswith(".csv"):
            decoded = contents.decode("utf-8-sig", errors="replace")
            reader = csv.DictReader(decoded.splitlines())
            for row in reader:
                # Convert numeric strings only for sensor axes to prevent mangling string IDs
                sensor_axes = {"accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z"}
                parsed_row = {}
                for k, v in row.items():
                    if v == "" or v is None:
                        parsed_row[k] = None
                    elif k in sensor_axes:
                        try:
                            parsed_row[k] = float(v)
                        except ValueError:
                            parsed_row[k] = v
                    else:
                        parsed_row[k] = str(v)
                readings.append(parsed_row)
        elif filename.endswith(".json"):
            readings = json.loads(contents.decode("utf-8", errors="replace"))
            if not isinstance(readings, list):
                readings = [readings]
        else:
            raise HTTPException(status_code=400, detail="Unsupported file format. Please upload CSV or JSON.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse file: {str(e)}")

    if not readings:
        raise HTTPException(status_code=400, detail="No records found in file.")

    try:
        # Create Ingestion Batch
        batch = IngestionBatch(
            id=uuid4(),
            source=f"file: {file.filename}",
            status="pending"
        )
        db.add(batch)
        
        raw_readings = []
        for r in readings:
            r = remove_nul_characters(r)
            ranger_id = str(r.get("ranger_id") or "unknown")
            zord_id = str(r.get("zord_id")) if r.get("zord_id") else None
            sensor_type = str(r.get("sensor_type") or "suit_telemetry")
            
            content_hash = calculate_content_hash(r)
            
            raw_reading = RawReading(
                id=uuid4(),
                ranger_id=ranger_id,
                zord_id=zord_id,
                sensor_type=sensor_type,
                payload_raw=r,
                ingestion_batch_id=batch.id,
                content_hash=content_hash
            )
            raw_readings.append(raw_reading)
            
        db.add_all(raw_readings)
        db.commit()
        
        # Enqueue processing task
        process_ingestion_batch.delay(str(batch.id))
        
        return {
            "batch_id": batch.id,
            "status": "pending",
            "record_count": len(raw_readings)
        }
    except Exception as e:
        logger.error(f"File ingestion database error: {e}")
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Database write failed: {e}")


# --- Query Endpoints ---

@app.get("/readings", response_model=List[CleanReadingSchema])
def get_readings(
    ranger_id: Optional[str] = None,
    zord_id: Optional[str] = None,
    activity: Optional[str] = None,
    from_time: Optional[datetime] = Query(None, alias="from"),
    to_time: Optional[datetime] = Query(None, alias="to"),
    limit: int = Query(100, ge=1, le=1000),
    db: Session = Depends(get_db)
):
    """
    Queries clean readings with rich filtering options.
    """
    query = db.query(CleanReading)
    
    if ranger_id:
        query = query.filter(CleanReading.ranger_id == ranger_id)
    if zord_id:
        # Resolve from raw_readings if needed, or query direct
        query = query.join(RawReading, CleanReading.raw_reading_id == RawReading.id).filter(RawReading.zord_id == zord_id)
    if activity:
        query = query.filter(CleanReading.activity_label == activity)
    if from_time:
        query = query.filter(CleanReading.timestamp >= from_time)
    if to_time:
        query = query.filter(CleanReading.timestamp <= to_time)
        
    # Return sorted by timestamp desc
    return query.order_by(CleanReading.timestamp.desc()).limit(limit).all()


@app.get("/readings/search", response_model=List[CleanReadingSchema])
def search_readings(q: str = Query(..., min_length=1), db: Session = Depends(get_db)):
    """
    Free-text/metadata search over rangers, zords, and activities.
    """
    query = db.query(CleanReading).join(RawReading, CleanReading.raw_reading_id == RawReading.id).filter(
        or_(
            CleanReading.ranger_id.ilike(f"%{q}%"),
            CleanReading.activity_label.ilike(f"%{q}%"),
            RawReading.zord_id.ilike(f"%{q}%"),
            RawReading.sensor_type.ilike(f"%{q}%")
        )
    )
    return query.order_by(CleanReading.timestamp.desc()).limit(100).all()


@app.get("/rangers/{ranger_id}/status", response_model=RangerStatusResponse)
def get_ranger_status(ranger_id: str, db: Session = Depends(get_db)):
    """
    Returns latest known activity and calculates real-time wellness status for a Ranger.
    RED: Sustained LAYING (Down) status for last N windows.
    YELLOW: Latest activity is Down but not sustained, or confidence is low.
    GREEN: Normal activity status.
    """
    ranger = db.query(Ranger).filter(Ranger.id == ranger_id).first()
    if not ranger:
        raise HTTPException(status_code=404, detail=f"Ranger {ranger_id} not found.")

    # Get latest window
    latest_window = db.query(ActivityWindow).filter(
        ActivityWindow.ranger_id == ranger_id
    ).order_by(ActivityWindow.window_start.desc()).first()

    # Default values
    latest_activity = "Unknown"
    confidence = 0.0
    last_active = None
    wellness_flag = "GREEN"

    if latest_window:
        latest_activity = latest_window.activity_label
        confidence = latest_window.confidence
        last_active = latest_window.window_end
        
        # Calculate wellness status
        # Get last N windows
        recent_windows = db.query(ActivityWindow).filter(
            ActivityWindow.ranger_id == ranger_id
        ).order_by(ActivityWindow.window_start.desc()).limit(settings.WELLNESS_LAYING_WINDOW_COUNT).all()
        
        # Count consecutive LAYING (Down) status
        down_count = 0
        for w in recent_windows:
            if w.activity_label == "Down" and w.confidence >= settings.WELLNESS_CONFIDENCE_THRESHOLD:
                down_count += 1
            else:
                break
                
        if down_count >= settings.WELLNESS_LAYING_WINDOW_COUNT:
            wellness_flag = "RED"  # Ranger Down!
        elif latest_activity == "Down":
            wellness_flag = "YELLOW"  # Warning sign
        else:
            wellness_flag = "GREEN"

    return RangerStatusResponse(
        ranger_id=ranger.id,
        name=ranger.name,
        color=ranger.color,
        status=ranger.status,
        latest_activity=latest_activity,
        confidence=confidence,
        last_active=last_active,
        wellness_flag=wellness_flag
    )


# --- Analytics Endpoints ---

@app.get("/analytics/summary", response_model=AnalyticsSummaryResponse)
def get_analytics_summary(db: Session = Depends(get_db)):
    """
    Returns high-level statistics across all ingestion batches and readings.
    """
    # Summary of batches
    batch_stats = db.query(
        func.sum(IngestionBatch.record_count),
        func.sum(IngestionBatch.corrupted_count),
        func.sum(IngestionBatch.duplicate_count)
    ).first()
    
    total_records = int(batch_stats[0] or 0)
    corrupted_count = int(batch_stats[1] or 0)
    duplicate_count = int(batch_stats[2] or 0)
    
    corruption_rate = (corrupted_count / total_records * 100.0) if total_records > 0 else 0.0
    duplicate_rate = (duplicate_count / total_records * 100.0) if total_records > 0 else 0.0

    # Activity breakdown (from non-duplicate clean readings)
    activities = db.query(
        CleanReading.activity_label,
        func.count(CleanReading.id)
    ).filter(
        CleanReading.activity_label.isnot(None),
        CleanReading.is_duplicate_of.is_(None)
    ).group_by(CleanReading.activity_label).all()
    
    activity_breakdown = {act: count for act, count in activities if act}
    
    return AnalyticsSummaryResponse(
        total_records=total_records,
        corrupted_count=corrupted_count,
        duplicate_count=duplicate_count,
        corruption_rate=round(corruption_rate, 2),
        duplicate_rate=round(duplicate_rate, 2),
        activity_breakdown=activity_breakdown
    )


@app.get("/analytics/timerange")
def get_timerange_analytics(
    from_time: datetime = Query(..., alias="from"),
    to_time: datetime = Query(..., alias="to"),
    bucket: str = "1h",
    db: Session = Depends(get_db)
):
    """
    Returns aggregated activity distributions bucketed by time.
    """
    # Fetch all clean readings in the time range
    readings = db.query(CleanReading.timestamp, CleanReading.activity_label).filter(
        CleanReading.timestamp >= from_time,
        CleanReading.timestamp <= to_time,
        CleanReading.activity_label.isnot(None),
        CleanReading.is_duplicate_of.is_(None)
    ).all()
    
    # Python-based bucketing for database flexibility (works on SQLite and Postgres)
    buckets = {}
    
    # Stride resolution helper
    def get_bucket_time(dt: datetime, resolution: str) -> datetime:
        if resolution == "5m":
            minute = (dt.minute // 5) * 5
            return dt.replace(minute=minute, second=0, microsecond=0)
        elif resolution == "1h":
            return dt.replace(minute=0, second=0, microsecond=0)
        elif resolution == "1d":
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        else: # Default hourly
            return dt.replace(minute=0, second=0, microsecond=0)
            
    for ts, label in readings:
        b_time = get_bucket_time(ts, bucket)
        if b_time not in buckets:
            buckets[b_time] = {}
        buckets[b_time][label] = buckets[b_time].get(label, 0) + 1
        
    # Format response
    formatted_buckets = []
    for b_time, counts in sorted(buckets.items()):
        formatted_buckets.append({
            "bucket_start": b_time.isoformat(),
            "activity_distribution": counts
        })
        
    return formatted_buckets


@app.get("/analytics/wellness-alerts", response_model=List[WellnessAlert])
def get_wellness_alerts(db: Session = Depends(get_db)):
    """
    Lists all Rangers currently flagged with active RED or YELLOW warnings.
    """
    alerts = []
    rangers = db.query(Ranger).all()
    
    for r in rangers:
        status_res = get_ranger_status(r.id, db)
        if status_res.wellness_flag in ["RED", "YELLOW"]:
            # Estimate down duration
            duration = 0.0
            if status_res.wellness_flag == "RED":
                # Find last consecutive Down windows
                windows = db.query(ActivityWindow).filter(
                    ActivityWindow.ranger_id == r.id
                ).order_by(ActivityWindow.window_start.desc()).all()
                
                down_streak = []
                for w in windows:
                    if w.activity_label == "Down":
                        down_streak.append(w)
                    else:
                        break
                
                if down_streak:
                    earliest_down = down_streak[-1].window_start
                    latest_down = down_streak[0].window_end
                    duration = (latest_down - earliest_down).total_seconds()
            else:
                # Yellow
                duration = 2.56  # Just 1 window
                
            alerts.append(WellnessAlert(
                ranger_id=r.id,
                ranger_name=r.name,
                color=r.color,
                last_activity=status_res.latest_activity,
                duration_seconds=duration,
                alert_level=status_res.wellness_flag,
                timestamp=status_res.last_active or datetime.now(timezone.utc).replace(tzinfo=None)
            ))
            
    return alerts


# --- Admin/Ops Endpoints ---

@app.get("/batches", response_model=List[IngestionBatchStatusResponse])
def list_batches(limit: int = Query(20, ge=1, le=100), db: Session = Depends(get_db)):
    """
    Returns a list of recent ingestion batches.
    """
    batches = db.query(IngestionBatch).order_by(IngestionBatch.received_at.desc()).limit(limit).all()
    res = []
    for b in batches:
        progress = 0.0
        if b.status == "completed":
            progress = 100.0
        elif b.status == "failed":
            progress = 0.0
        elif b.status == "processing":
            progress = 50.0
        else:
            progress = 10.0
            
        res.append(IngestionBatchStatusResponse(
            id=b.id,
            source=b.source,
            received_at=b.received_at,
            record_count=int(b.record_count),
            corrupted_count=int(b.corrupted_count),
            duplicate_count=int(b.duplicate_count),
            status=b.status,
            progress=progress,
            error_message=b.error_message
        ))
    return res


@app.get("/batches/{batch_id}", response_model=IngestionBatchStatusResponse)
def get_batch_status(batch_id: UUID, db: Session = Depends(get_db)):
    """
    Returns progress metrics and metadata for an ingestion batch.
    """
    batch = db.query(IngestionBatch).filter(IngestionBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id} not found.")
        
    progress = 0.0
    if batch.status == "completed":
        progress = 100.0
    elif batch.status == "failed":
        progress = 0.0
    elif batch.status == "processing":
        progress = 50.0  # Simple mock progress
    else:
        progress = 10.0
        
    return IngestionBatchStatusResponse(
        id=batch.id,
        source=batch.source,
        received_at=batch.received_at,
        record_count=int(batch.record_count),
        corrupted_count=int(batch.corrupted_count),
        duplicate_count=int(batch.duplicate_count),
        status=batch.status,
        progress=progress,
        error_message=batch.error_message
    )


@app.post("/replay/{batch_id}", status_code=202)
def replay_batch(
    batch_id: UUID, 
    speed: str = Query("10x", description="Speed factor, e.g. 1x, 5x, 10x"),
    db: Session = Depends(get_db)
):
    """
    Replays a historical batch of raw telemetry back through the ingestion pipeline 
    at an adjustable speed (e.g. 10x real-time).
    """
    batch = db.query(IngestionBatch).filter(IngestionBatch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail=f"Batch {batch_id} not found.")

    # Parse speed factor
    try:
        clean_speed_str = speed.lower().replace("x", "")
        speed_val = float(clean_speed_str)
    except ValueError:
        speed_val = 10.0

    # Dispatch Celery replay task
    replay_batch_task.delay(str(batch_id), speed_val, API_URL)
    
    return {
        "message": f"Started replay for batch {batch_id} at {speed_val}x speed.",
        "batch_id": batch_id,
        "speed": speed_val
    }
