import logging
from datetime import datetime, timezone
from uuid import UUID
from celery.utils.log import get_task_logger
from app.worker import celery_app
from app.database import SessionLocal
from app.models import IngestionBatch, RawReading, CleanReading, ActivityWindow, Ranger
from app.utils.normalizer import clean_and_normalize, calculate_content_hash, clean_ranger_id
from app.utils.replay import run_replay
from app.ml.classifier import classifier
from app.config import settings

logger = get_task_logger(__name__)

@celery_app.task(name="app.tasks.process_ingestion_batch")
def process_ingestion_batch(batch_id_str: str):
    """
    Asynchronously processes a raw ingestion batch.
    1. Identifies and flags duplicate readings using content hashes.
    2. Validates schema and cleans/normalizes sensor readings.
    3. Writes cleaned data to clean_readings.
    4. Computes sliding windows of 128 samples (with 50% overlap),
       runs ML classification, and saves activity windows.
    5. Updates IngestionBatch statistics.
    """
    logger.info(f"Starting ingestion processing for batch {batch_id_str}")
    db = SessionLocal()
    try:
        batch_id = UUID(batch_id_str)
        batch = db.query(IngestionBatch).filter(IngestionBatch.id == batch_id).first()
        if not batch:
            logger.error(f"Batch {batch_id_str} not found in database.")
            return False
            
        batch.status = "processing"
        db.commit()
        
        # Get raw readings in this batch
        raw_readings = db.query(RawReading).filter(RawReading.ingestion_batch_id == batch_id).all()
        
        record_count = len(raw_readings)
        corrupted_count = 0
        duplicate_count = 0
        
        # Batch query for prior duplicate hashes to avoid N+1 queries
        prior_duplicate_map = {}
        all_hashes = [raw.content_hash for raw in raw_readings if raw.content_hash]
        if all_hashes:
            prior_duplicates = db.query(RawReading.content_hash, RawReading.id).filter(
                RawReading.content_hash.in_(all_hashes),
                RawReading.ingestion_batch_id != batch.id
            ).all()
            prior_duplicate_map = {row.content_hash: row.id for row in prior_duplicates}
            
        seen_hashes_in_batch = {}
        clean_records_to_insert = []
        rangers_to_process = set()
        known_rangers = {"red_ranger", "blue_ranger", "black_ranger", "yellow_ranger", "pink_ranger", "green_ranger"}
            
        for raw in raw_readings:
            # 0. Verify the ranger ID maps to a known Ranger
            cleaned_ranger = clean_ranger_id(raw.ranger_id)
            if cleaned_ranger not in known_rangers:
                corrupted_count += 1
                continue
                
            rangers_to_process.add(cleaned_ranger)
            
            # A. Duplicate packet check (by content hash)
            content_hash = raw.content_hash
            is_dup = False
            dup_raw_id = None
            
            # Check if duplicate exists within this batch
            if content_hash in seen_hashes_in_batch:
                is_dup = True
                dup_raw_id = seen_hashes_in_batch[content_hash]
            elif content_hash in prior_duplicate_map:
                is_dup = True
                dup_raw_id = prior_duplicate_map[content_hash]
            else:
                # Not a duplicate, register hash
                seen_hashes_in_batch[content_hash] = raw.id
                    
            if is_dup:
                duplicate_count += 1
                
                # Write placeholder duplicate clean record
                # Even if it is duplicate, we record it and link it to the duplicate source
                # Set sensor values to None or source values
                clean_rec = CleanReading(
                    raw_reading_id=raw.id,
                    ranger_id=cleaned_ranger,
                    timestamp=raw.received_at, # Default to received time
                    is_duplicate_of=dup_raw_id
                )
                clean_records_to_insert.append(clean_rec)
                continue
                
            # B. Schema validation, cleaning and normalization
            cleaned_payload, is_corrupted = clean_and_normalize(raw.payload_raw, raw.received_at)
            
            if is_corrupted:
                corrupted_count += 1
                
            clean_rec = CleanReading(
                raw_reading_id=raw.id,
                ranger_id=cleaned_payload["ranger_id"],
                timestamp=cleaned_payload["timestamp"],
                accel_x=cleaned_payload.get("accel_x"),
                accel_y=cleaned_payload.get("accel_y"),
                accel_z=cleaned_payload.get("accel_z"),
                gyro_x=cleaned_payload.get("gyro_x"),
                gyro_y=cleaned_payload.get("gyro_y"),
                gyro_z=cleaned_payload.get("gyro_z"),
                is_duplicate_of=None
            )
            clean_records_to_insert.append(clean_rec)
            
        # Bulk save clean readings
        db.add_all(clean_records_to_insert)
        db.commit()
        
        # C. Sliding Window Activity Classification
        # For each Ranger touched by this batch, process their chronological timeline of clean readings
        for ranger_id in rangers_to_process:
            process_ranger_windows(db, ranger_id)
            
        # Update batch summary stats
        batch.record_count = int(record_count)
        batch.corrupted_count = int(corrupted_count)
        batch.duplicate_count = int(duplicate_count)
        batch.status = "completed"
        db.commit()
        
        logger.info(f"Completed ingestion processing for batch {batch_id_str}: {record_count} records ({corrupted_count} corrupted, {duplicate_count} duplicates)")
        return True
        
    except Exception as e:
        logger.exception(f"Error processing ingestion batch {batch_id_str}: {e}")
        db.rollback()
        try:
            batch = db.query(IngestionBatch).filter(IngestionBatch.id == UUID(batch_id_str)).first()
            if batch:
                batch.status = "failed"
                batch.error_message = str(e)
                db.commit()
        except Exception:
            pass
        return False
    finally:
        db.close()

def process_ranger_windows(db, ranger_id: str):
    """
    Looks at all clean readings for a Ranger, processes window segments,
    classifies activities, and saves them to activity_windows.
    """
    # 1. Fetch clean readings for this Ranger that are NOT duplicates, sorted by timestamp
    # We fetch ALL clean readings of the ranger. To make windowing efficient, we can query
    # readings that are not yet classified, plus a buffer of the last 64 classified readings to support overlap.
    
    # Let's find the last window's end time
    last_window = db.query(ActivityWindow).filter(
        ActivityWindow.ranger_id == ranger_id
    ).order_by(ActivityWindow.window_end.desc()).first()
    
    query = db.query(CleanReading).filter(
        CleanReading.ranger_id == ranger_id,
        CleanReading.is_duplicate_of.is_(None)
    )
    
    if last_window:
        # Fetch readings starting from 2.56s before the last window's end time to reconstruct overlap
        overlap_start = last_window.window_end - (last_window.window_end - last_window.window_start) / 2
        query = query.filter(CleanReading.timestamp >= overlap_start)
        
    readings = query.order_by(CleanReading.timestamp.asc()).all()
    
    if len(readings) < settings.window_size_samples:
        logger.debug(f"Ranger {ranger_id} has only {len(readings)} readings. Need {settings.window_size_samples} for classification.")
        return
        
    # Sliding window logic
    idx = 0
    window_sz = settings.window_size_samples       # 128
    stride = settings.window_overlap_samples       # 64
    
    while idx + window_sz <= len(readings):
        window_slice = readings[idx : idx + window_sz]
        
        # Check continuity of the window
        first_ts = window_slice[0].timestamp
        last_ts = window_slice[-1].timestamp
        duration = (last_ts - first_ts).total_seconds()
        
        # For a 50Hz sample rate, 128 samples should be ~2.56 seconds.
        # We allow a loose window of up to 5.0 seconds to accommodate minor telemetry delays.
        # If there's a huge gap (e.g. > 5.0s), it's not contiguous, so we slide forward by 1.
        if duration > 5.0:
            idx += 1
            continue
            
        # Convert window slice into dictionary format for ML classifier
        window_dicts = []
        for r in window_slice:
            window_dicts.append({
                "accel_x": r.accel_x,
                "accel_y": r.accel_y,
                "accel_z": r.accel_z,
                "gyro_x": r.gyro_x,
                "gyro_y": r.gyro_y,
                "gyro_z": r.gyro_z
            })
            
        # Check if this window was already saved (to avoid duplicate windows)
        existing_window = db.query(ActivityWindow).filter(
            ActivityWindow.ranger_id == ranger_id,
            ActivityWindow.window_start == first_ts,
            ActivityWindow.window_end == last_ts
        ).first()
        
        if existing_window:
            activity_label = existing_window.activity_label
            confidence = existing_window.confidence
        else:
            # Run Classifier
            activity_label, confidence = classifier.predict(window_dicts)
            
            # Build feature vector representation for database logging
            feats = classifier.extract_features(window_dicts).tolist()[0]
            feature_vector = {
                "mean_acc_x": feats[0], "std_acc_x": feats[1], "min_acc_x": feats[2], "max_acc_x": feats[3],
                "mean_acc_y": feats[4], "std_acc_y": feats[5], "min_acc_y": feats[6], "max_acc_y": feats[7],
                "mean_acc_z": feats[8], "std_acc_z": feats[9], "min_acc_z": feats[10], "max_acc_z": feats[11],
                "mean_gyro_x": feats[12], "std_gyro_x": feats[13], "min_gyro_x": feats[14], "max_gyro_x": feats[15],
                "mean_gyro_y": feats[16], "std_gyro_y": feats[17], "min_gyro_y": feats[18], "max_gyro_y": feats[19],
                "mean_gyro_z": feats[20], "std_gyro_z": feats[21], "min_gyro_z": feats[22], "max_gyro_z": feats[23]
            }
            
            act_window = ActivityWindow(
                ranger_id=ranger_id,
                window_start=first_ts,
                window_end=last_ts,
                activity_label=activity_label,
                confidence=confidence,
                feature_vector=feature_vector
            )
            db.add(act_window)
            
        # Update individual readings' activity label and confidence by overwriting with the most recent window's predictions
        for r in window_slice:
            r.activity_label = activity_label
            r.confidence = confidence
                
        # Advance by stride (50% overlap)
        idx += stride
        
    db.commit()


@celery_app.task(name="app.tasks.replay_batch_task")
def replay_batch_task(batch_id_str: str, speed: float, api_url: str):
    """
    Celery task that reads a batch of raw readings and replays them back
    to the ingestion endpoint of the API.
    """
    logger.info(f"Replaying batch {batch_id_str} at speed {speed}x to {api_url}")
    db = SessionLocal()
    try:
        batch_id = UUID(batch_id_str)
        # Fetch raw readings
        readings = db.query(RawReading).filter(RawReading.ingestion_batch_id == batch_id).all()
        if not readings:
            logger.error(f"No readings found to replay for batch {batch_id_str}")
            return False
            
        # Convert DB models to serializable dicts
        serializable_readings = []
        for r in readings:
            serializable_readings.append({
                "received_at": r.received_at,
                "payload_raw": r.payload_raw
            })
            
        # Close DB connection before sleep loop
        db.close()
        
        # Run replay loop
        run_replay(serializable_readings, speed, api_url)
        return True
    except Exception as e:
        logger.exception(f"Error replaying batch {batch_id_str}: {e}")
        return False
    finally:
        try:
            db.close()
        except Exception:
            pass
