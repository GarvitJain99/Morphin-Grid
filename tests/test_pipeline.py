import os
from uuid import uuid4
os.environ["DATABASE_URL"] = "sqlite:///file:testdb?mode=memory&cache=shared"
os.environ["ENVIRONMENT"] = "testing"

import pytest
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db, engine
from app.main import app
from app.models import Ranger, Zord, IngestionBatch, RawReading, CleanReading, ActivityWindow
from app.utils.normalizer import clean_ranger_id, clean_and_normalize, calculate_content_hash
from app.utils.corruption import inject_corruption
from app.ml.classifier import classifier

# Reuse application SQLite engine for testing session
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="function")
def db_session():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    
    # Seed a test ranger and zord
    ranger = Ranger(id="red_ranger", name="Jason Lee Scott", color="Red", status="active")
    zord = Zord(id="tyrannosaurus", name="Tyrannosaurus Dinozord", ranger_id="red_ranger")
    db.add(ranger)
    db.add(zord)
    db.commit()
    
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(scope="function")
def client(db_session):
    # Override get_db dependency in FastAPI app
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
            
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# --- Unit Tests for Normalization and Hashing ---

def test_clean_ranger_id():
    assert clean_ranger_id("red_ranger") == "red_ranger"
    assert clean_ranger_id("Red_Ranger!#12") == "red_ranger12"
    assert clean_ranger_id("Tommy\x00\x01_Green") == "tommy_green"
    assert clean_ranger_id("") == "unknown"


def test_calculate_content_hash():
    payload1 = {
        "ranger_id": "Red_Ranger",
        "timestamp": "2026-07-07T12:00:00Z",
        "accel_x": 1.234567,
        "accel_y": -2.345678,
        "accel_z": 9.81,
        "gyro_x": 0.01,
        "gyro_y": 0.02,
        "gyro_z": 0.03
    }
    # Payload 2 is identical but has slightly different float decimal representations
    # (after 4 decimal places it is the same)
    payload2 = {
        "ranger_id": "red_ranger",
        "timestamp": "2026-07-07T12:00:00Z",
        "accel_x": 1.234599,
        "accel_y": -2.345699,
        "accel_z": 9.81001,
        "gyro_x": 0.01,
        "gyro_y": 0.02,
        "gyro_z": 0.03
    }
    hash1 = calculate_content_hash(payload1)
    hash2 = calculate_content_hash(payload2)
    assert hash1 == hash2


def test_clean_and_normalize():
    received_at = datetime.now()
    
    # Test valid reading
    valid_payload = {
        "ranger_id": "red_ranger",
        "timestamp": "2026-07-07T12:00:00Z",
        "accel_x": 1.5,
        "accel_y": -2.0,
        "accel_z": 9.8,
        "gyro_x": 0.1,
        "gyro_y": 0.2,
        "gyro_z": 0.3
    }
    cleaned, is_corrupted = clean_and_normalize(valid_payload, received_at)
    assert not is_corrupted
    assert cleaned["ranger_id"] == "red_ranger"
    assert cleaned["accel_x"] == 1.5
    assert cleaned["timestamp"] == datetime.fromisoformat("2026-07-07T12:00:00")

    # Test corrupted payload (out of range, missing fields, garbled ID)
    corrupted_payload = {
        "ranger_id": "red_ran\x00ger!#",
        "timestamp": "INVALID_TIMESTAMP",
        "accel_x": 500.0, # out of range (limit is 20)
        "accel_y": None,   # missing
        "accel_z": 9.8,
        "gyro_x": 0.1,
        "gyro_y": 0.2,
        "gyro_z": 0.3
    }
    cleaned_c, is_corrupted_c = clean_and_normalize(corrupted_payload, received_at)
    assert is_corrupted_c
    assert cleaned_c["ranger_id"] == "red_ranger"
    assert cleaned_c["timestamp"] == received_at.replace(tzinfo=None)
    assert cleaned_c["accel_x"] == 20.0  # Clamped to ACCEL_LIMIT
    assert cleaned_c["accel_y"] == 0.0   # Missing filled with default


# --- Integration/API Tests ---

def test_api_stream_ingest(client, db_session):
    payload = {
        "readings": [
            {
                "ranger_id": "red_ranger",
                "zord_id": "tyrannosaurus",
                "timestamp": "2026-07-07T12:00:00Z",
                "accel_x": 1.0,
                "accel_y": -1.0,
                "accel_z": 9.8,
                "gyro_x": 0.0,
                "gyro_y": 0.0,
                "gyro_z": 0.0
            }
        ]
    }
    response = client.post("/ingest/stream", json=payload)
    assert response.status_code == 202
    res_data = response.json()
    assert "batch_id" in res_data
    assert res_data["status"] == "pending"
    assert res_data["record_count"] == 1
    
    # Check that a raw reading was written in the db
    raw = db_session.query(RawReading).first()
    assert raw is not None
    assert raw.ranger_id == "red_ranger"
    assert raw.payload_raw["accel_x"] == 1.0


def test_api_get_ranger_status_not_found(client):
    response = client.get("/rangers/pink_ranger/status")
    assert response.status_code == 404


def test_api_get_ranger_status_exists(client, db_session):
    # Retrieve status for seeded red_ranger
    response = client.get("/rangers/red_ranger/status")
    assert response.status_code == 200
    res_data = response.json()
    assert res_data["ranger_id"] == "red_ranger"
    assert res_data["name"] == "Jason Lee Scott"
    assert res_data["latest_activity"] == "Unknown"
    assert res_data["wellness_flag"] == "GREEN"


def test_ml_classifier_extract_features():
    # Generate 128 mock readings
    readings = [{"accel_x": 1.0, "accel_y": 2.0, "accel_z": 9.8, "gyro_x": 0.0, "gyro_y": 0.0, "gyro_z": 0.0} for _ in range(128)]
    feats = classifier.extract_features(readings)
    assert feats.shape == (1, 24)
    # Mean of accel_x should be 1.0
    assert feats[0, 0] == 1.0
    # Std of accel_x should be 0.0
    assert feats[0, 1] == 0.0


def test_worker_processing_pipeline(db_session):
    # The db_session fixture already seeds red_ranger and tyrannosaurus!


    # 1. Create Ingestion Batch
    batch = IngestionBatch(id=uuid4(), source="test_worker_pipeline", status="pending")
    db_session.add(batch)
    db_session.commit()
    
    # 2. Add raw readings: let's add 128 readings to trigger window classification!
    # They should have sequential timestamps to form a valid contiguous window.
    start_time = datetime(2026, 7, 7, 12, 0, 0)
    raw_readings = []
    
    # Add 130 sequential readings (so it is > 128 window size)
    for i in range(130):
        ts = start_time + timedelta(milliseconds=i * 20)  # 50Hz sample rate
        payload = {
            "ranger_id": "red_ranger",
            "zord_id": "tyrannosaurus",
            "timestamp": ts.isoformat() + "Z",
            "accel_x": 0.0,  # Resting/Sitting values
            "accel_y": 0.0,
            "accel_z": 9.8,  # gravity on Z
            "gyro_x": 0.0,
            "gyro_y": 0.0,
            "gyro_z": 0.0,
            "sensor_type": "suit_telemetry"
        }
        
        from app.utils.normalizer import calculate_content_hash
        content_hash = calculate_content_hash(payload)
        
        raw = RawReading(
            id=uuid4(),
            ranger_id="red_ranger",
            zord_id="tyrannosaurus",
            sensor_type="suit_telemetry",
            payload_raw=payload,
            ingestion_batch_id=batch.id,
            content_hash=content_hash,
            received_at=datetime.utcnow()
        )
        raw_readings.append(raw)
        
    db_session.add_all(raw_readings)
    db_session.commit()
    
    # 3. Invoke process_ingestion_batch synchronously
    from app.tasks import process_ingestion_batch
    result = process_ingestion_batch(str(batch.id))
    assert result is True
    
    # Refresh DB session to fetch changes
    db_session.expire_all()
    
    updated_batch = db_session.query(IngestionBatch).filter(IngestionBatch.id == batch.id).first()
    assert updated_batch.status == "completed"
    assert int(updated_batch.record_count) == 130
    assert int(updated_batch.duplicate_count) == 0
    assert int(updated_batch.corrupted_count) == 0
    
    # 4. Verify that CleanReading and ActivityWindow records were created in database!
    clean_count = db_session.query(CleanReading).filter(CleanReading.ranger_id == "red_ranger").count()
    assert clean_count == 130
    
    window = db_session.query(ActivityWindow).filter(ActivityWindow.ranger_id == "red_ranger").first()
    assert window is not None
    # Check that it extracted features and classified
    assert window.activity_label in ["Resting / recovering", "Idle / guard stance", "Patrol", "Down"]
    assert window.confidence > 0.0
